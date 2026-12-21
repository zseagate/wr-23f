#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清扫"时好时坏"的台：每条最多播 3 次，任何一次 server disconnected 即删。

判定：
  playing / buffering     -> 通过（拿到流了）
  server disconnected     -> 不稳定（删）
  connecting 超过 12s     -> 重试；3 次都 connecting -> 按不稳定删

用法:
  python3 tools/purge_unstable.py            # 演练（只测不删）
  python3 tools/purge_unstable.py --apply    # 测 + 删不稳定 + 重排
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
MAX_TRIES = 3
SLOW_HOSTS = ("bbci.co.uk", "myalicdn.com", "akamaized.net", "akamaihd.net")
SLOW_NAME = ("BBC", "CCTV", "香港电台", "RTHK", "AIR")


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


def play_once(idx, window):
    """播一次，返回最终状态。"""
    try:
        get("/doApi.cgi?AI=16&CI=%d" % idx, timeout=25)
    except Exception as e:
        return "fail:" + str(e)[:30]
    for _ in range(window // 5):
        time.sleep(5)
        try:
            p = get("/php/playing.php")
        except Exception:
            continue
        m = re.search(r'"chStatus"\s*:\s*"(.*?)"', p)
        st = m.group(1) if m else ""
        if "playing" in st or "buffering" in st:
            return st
        if "disconnected" in st:
            return st
    return "connecting-timeout"


def row_window(r):
    u = r["url"].lower()
    if r["skytune"]:
        return 20                       # Skytune 云端解析慢
    if any(h in u for h in SLOW_HOSTS) or any(k in r["name"] for k in SLOW_NAME):
        return 25                       # 慢启动 HLS
    return 12


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = device_rows()
    print("设备 %d 条，逐条播 %d 次内判定稳定性（约 %.0f 分钟）..."
          % (len(rows), MAX_TRIES, len(rows) * MAX_TRIES * 18 / 60))
    unstable = []
    for i, r in enumerate(rows, 1):
        w = row_window(r)
        final = None
        for t in range(MAX_TRIES):
            final = play_once(r["index"], w)
            if "disconnected" in final:
                break
            if "playing" in final or "buffering" in final:
                break
            time.sleep(1)
        tag = "XX" if ("disconnected" in final or "timeout" in final) else "OK"
        if tag == "XX":
            unstable.append(r)
            print("  [%3d/%d] %s %-24s 第%d次: %s" % (i, len(rows), tag, r["name"][:24], t + 1, final), flush=True)
        else:
            print("  [%3d/%d] %s %-24s %s" % (i, len(rows), tag, r["name"][:24], final), flush=True)

    print("\n不稳定 %d / %d" % (len(unstable), len(rows)))
    for r in unstable:
        print("   -- [%3d] %s" % (r["index"], r["name"]))

    if not args.apply:
        print("\n(演练；加 --apply 删除不稳定 + 重排)")
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    ok = 0
    for r in sorted(unstable, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d]: %s" % (r["index"], e))
    print("删除 %d/%d" % (ok, len(unstable)))

    cur = device_rows()
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    import importlib
    resort = importlib.import_module("resort")
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]), resort.within_key(r)))
    target = resort.occ([(r["name"], r["url"]) for r in survivors])
    ck = resort.occ([(r["name"], r["url"]) for r in cur])
    moves = 0
    for i, tk in enumerate(target):
        j = ck.index(tk)
        if j == i:
            continue
        try:
            get("/moveCh.cgi?CI=%d&DI=%d&EX=0" % (j, i))
            time.sleep(0.3)
        except Exception as e:
            print("  move fail %d->%d: %s" % (j, i, e))
            break
        ck.insert(i, ck.pop(j))
        moves += 1
    print("重排 %d 次" % moves)
    final = device_rows()
    print("最终 %d 条；一致：%s" %
          (len(final), "是" if resort.occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
