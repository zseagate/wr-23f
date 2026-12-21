#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去重 + 重新探活设备收藏。

1. 去重：同名同 URL 的条目只留第一条（设备原始 139 里就有 News98、美国中文电台各重复一次）
2. 探活：全部非 Skytune 台（含换过的 CCTV/BBC/RTHK），**按台自适应窗口**：
   - 慢启动台（bbci.co.uk / myalicdn / akamaized / akamaihd 域名，或 BBC/CCTV/香港电台/RTHK/SBS
     名称）基础窗口 30s
   - 其余台基础窗口 15s
   - 探测结果为 silent/buffering（连上但没数据）时加倍重试，封顶 60s
   - HTTP 404 / bad-m3u8 等确定性失败不重试
3. --apply 时备份 -> 删重复 + 删失效（用当前索引，从后往前）

用法:
  python3 tools/dedupe_probe.py            # 演练
  python3 tools/dedupe_probe.py --apply    # 执行
  python3 tools/dedupe_probe.py --no-probe # 只去重，不探活
"""
import argparse, json, os, re, sys, time, html
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe                 # noqa: E402
from import_to_wr23f import get             # noqa: E402
import region as RG                         # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")


def device_rows():
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r'myFavChannelList\.push\(\["(.*?)","(.*?)",(\d)', t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": html.unescape(mm.group(2)), "skytune": mm.group(3) == "1"})
    return rows


def find_dupes(rows):
    """返回要删的重复条目（同名同 URL 的第 2+ 条）。"""
    seen = Counter((r["name"], r["url"]) for r in rows)
    dupes = []
    first = set()
    for r in rows:
        k = (r["name"], r["url"])
        if seen[k] > 1 and k not in first:
            first.add(k)
            continue
        if seen[k] > 1:
            dupes.append(r)
    return dupes


# 慢启动 HLS 的台：基础窗口就要 30 秒（实测 CCTV ~25s、BBC ~20s、RTHK ~30s）
SLOW_HOSTS = ("bbci.co.uk", "myalicdn.com", "akamaized.net", "akamaihd.net")
SLOW_NAME = ("BBC", "CCTV", "香港电台", "RTHK", "SBS")
RETRYABLE = ("silent", "buffering")   # 只重试"连上但没数据"，HTTP 404 等确定性失败不重试


def base_seconds(r, default):
    """按台给基础探活窗口：慢启动台 30s，其余 default。"""
    u = r["url"].lower()
    if any(h in u for h in SLOW_HOSTS) or any(k in r["name"] for k in SLOW_NAME):
        return max(default, 30)
    return default


def probe_one(r, default, cap):
    """探测单台：基础窗口 -> silent 时加倍重试（封顶 cap），记录最终窗口。"""
    w = base_seconds(r, default)
    p = probe(r["url"], seconds=w)
    tries = 0
    while p.get("status") in RETRYABLE and w < cap and tries < 3:
        tries += 1
        w = min(w * 2, cap)
        time.sleep(0.5)
        p = probe(r["url"], seconds=w)
    p["window"] = w
    return p


def probe_public(rows, default=15, cap=60):
    pub = [r for r in rows if not r["skytune"] and r["url"].startswith("http")]
    print("非 Skytune 台 %d 条，探测（基础 %d 秒，慢启动台 30s，silent 加倍重试封顶 %ds）..."
          % (len(pub), default, cap))
    res = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:
        for r, p in zip(pub, ex.map(lambda x: probe_one(x, default, cap), pub)):
            res[r["index"]] = p
    for r in pub:
        p = res[r["index"]]
        if p.get("window", 0) > base_seconds(r, default):
            print("   ~ [%3d] %-24s silent 重试到 %ds -> %s" %
                  (r["index"], r["name"][:24], p["window"], p["status"]))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-probe", action="store_true")
    ap.add_argument("--seconds", type=int, default=15,
                    help="非慢启动台的基础探活窗口（默认 15）")
    ap.add_argument("--max-seconds", type=int, default=60,
                    help="silent 重试的封顶窗口（默认 60）")
    args = ap.parse_args()

    rows = device_rows()
    print("设备当前 %d 条" % len(rows))

    dupes = find_dupes(rows)
    print("去重：待删 %d 条" % len(dupes))
    for r in dupes:
        print("   [%3d] %-30s %s" % (r["index"], r["name"][:30],
                                     "Skytune" if r["skytune"] else r["url"][:40]))

    dead = []
    if not args.no_probe:
        res = probe_public(rows, default=args.seconds, cap=args.max_seconds)
        dead = [r for r in rows
                if not r["skytune"] and r["url"].startswith("http")
                and res.get(r["index"], {}).get("status") != "ok"]
        print("\n探活：非 Skytune %d 条，失效 %d 条" %
              (sum(1 for r in rows if not r["skytune"] and r["url"].startswith("http")),
               len(dead)))
        for r in dead:
            p = res.get(r["index"], {})
            print("   -- [%3d] %-30s win=%ds %s" %
                  (r["index"], r["name"][:30], p.get("window", 0),
                   str(p.get("err", "") or p.get("status", ""))[:40]))
        with open(os.path.join(LISTS, "device-probe.jsonl"), "w", encoding="utf-8") as f:
            for r in rows:
                if not r["skytune"] and r["url"].startswith("http"):
                    row = dict(r)
                    row.update(res.get(r["index"], {}))
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")

    to_del = dupes + dead
    if not args.apply:
        print("\n(演练；加 --apply 执行：删 %d 条 -> %d 条)" %
              (len(to_del), len(rows) - len(to_del)))
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    ok = 0
    for r in sorted(to_del, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d] %s: %s" % (r["index"], r["name"], e))
    print("删除 %d/%d" % (ok, len(to_del)))
    final = device_rows()
    print("当前 %d 条" % len(final))


if __name__ == "__main__":
    main()
