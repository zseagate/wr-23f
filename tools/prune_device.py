#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检测并清理 WR-23F 上已失效的收藏频道（释放 150 个收藏槽位）。

用法:
  python3 tools/prune_device.py            # 演练：只报告
  python3 tools/prune_device.py --apply    # 真正删除失效频道（自动备份）
"""
import argparse, os, json, os, re, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE
UA = "Mozilla/5.0"


def get(path, timeout=8):
    req = urllib.request.Request(DEVICE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def device_list():
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r"myFavChannelList\.push\(\[\"(.*?)\",\"(.*?)\",(\d)", t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": mm.group(2), "skytune": mm.group(3) == "1"})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--seconds", type=int, default=8)
    args = ap.parse_args()
    rows = device_list()
    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("当前 %d 条，已备份 -> %s" % (len(rows), backup))

    cand = [r for r in rows if not r["skytune"] and r["url"].startswith("http")]
    print("其中 %d 条带公开 URL，开始探测 ..." % len(cand))
    res = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for r, p in zip(cand, ex.map(lambda x: probe(x["url"], seconds=args.seconds), cand)):
            res[r["index"]] = p
    dead = [(r, res[r["index"]]) for r in cand if res[r["index"]]["status"] != "ok"]
    alive = [(r, res[r["index"]]) for r in cand if res[r["index"]]["status"] == "ok"]
    print("\n可用 %d 条，失效 %d 条：\n" % (len(alive), len(dead)))
    for r, p in alive:
        print("  OK  [%3d] %-42s %-14s %5dkbps  %s" %
              (r["index"], r["name"][:42], p["status"], p.get("kbps", 0), p.get("kind", "")))
    print()
    for r, p in dead:
        print("  --  [%3d] %-42s %-14s %s" %
              (r["index"], r["name"][:42], p["status"], p.get("err", "")[:46]))
    with open(os.path.join(LISTS, "device-probe.jsonl"), "w", encoding="utf-8") as f:
        for r in cand:
            row = dict(r)
            row.update(res[r["index"]])
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    if not args.apply:
        print("\n(演练模式；加 --apply 删除)")
        return
    ok = 0
    for r, _ in sorted(dead, key=lambda x: -x[0]["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            ok += 1
            time.sleep(0.25)
        except Exception as e:
            print("  del fail %s: %s" % (r["name"], e))
    print("已删除 %d 条，剩余约 %d 条" % (ok, len(rows) - ok))


if __name__ == "__main__":
    main()
