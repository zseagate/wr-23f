#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设备 Skytune 台实播验证：逐条播放 + 查 playing.php，标记失效台。

Skytune 台 URL 是占位符（****** Channel URL is maintained by Skytune），PC 探不到，
只能靠设备实播。播放后等 window 秒，server disconnected / error 即失效。

用法:
  python3 tools/verify_skytune.py            # 全查（慢，约 74 条 * 8s）
  python3 tools/verify_skytune.py --quick   # 只查 buffering 的快速版（4s 窗口，误报率高）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get  # noqa: E402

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--apply", action="store_true",
                    help="删除实播失效的 Skytune 台（当前索引，从后往前）")
    args = ap.parse_args()
    wait = 4 if args.quick else 8

    rows = device_rows()
    sky = [r for r in rows if r["skytune"]]
    print("设备 %d 条，Skytune %d 条逐条实播验证（%ds 窗口）..." % (len(rows), len(sky), wait))
    dead = []
    for i, r in enumerate(sky, 1):
        try:
            get("/doApi.cgi?AI=16&CI=%d" % r["index"], timeout=25)
        except Exception as e:
            print("  [%2d/%d] play fail %-24s %s" % (i, len(sky), r["name"][:24], e))
            dead.append(r)
            continue
        time.sleep(wait)
        try:
            p = get("/php/playing.php")
        except Exception:
            p = ""
        m = re.search(r'"chStatus"\s*:\s*"(.*?)"', p)
        st = m.group(1) if m else "(无状态)"
        err = ""
        me = re.search(r'"error"\s*:\s*"(.*?)"', p)
        if me:
            err = me.group(1)
        bad = ("disconnected" in st) or ("error" in st) or ("error" in err and err != "n")
        if bad:
            dead.append(r)
            print("  [%2d/%d] XX %-24s %s %s" % (i, len(sky), r["name"][:24], st, err))
        else:
            print("  [%2d/%d] OK %-24s %s" % (i, len(sky), r["name"][:24], st))
        if args.apply and i % 10 == 0:
            pass
    print("\n实播验证：Skytune %d 条，疑似失效 %d 条" % (len(sky), len(dead)))
    for r in dead:
        print("   -- [%3d] %s" % (r["index"], r["name"]))
    if args.apply and dead:
        ts = time.strftime("%Y%m%d-%H%M%S")
        backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
        with open(backup, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("已备份 -> %s" % backup)
        ok = 0
        for r in sorted(dead, key=lambda x: -x["index"]):
            try:
                get("/delCh.cgi?CI=%d" % r["index"])
                ok += 1
                time.sleep(0.3)
            except Exception as e:
                print("  del fail [%d]: %s" % (r["index"], e))
        print("删除 %d/%d，当前 %d 条" % (ok, len(dead), len(device_rows())))


if __name__ == "__main__":
    main()
