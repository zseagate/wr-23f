#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""播放验证：临时把候选频道写进设备、让设备实际播放、读回状态，然后删掉。

用法:
  python3 tools/verify_play.py --url <URL> --name <名称>      # 测单个地址
  python3 tools/verify_play.py --sample 5                     # 从最终清单随机抽 5 个
"""
import argparse, json, os, random, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post, device_list  # noqa: E402
from verify_play import play, playing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--name")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--plan", default=os.path.join(ROOT, "plans", "final-150.json"))
    args = ap.parse_args()

    tests = []
    if args.url:
        tests = [(args.name or "test", args.url)]
    else:
        data = json.load(open(args.plan, encoding="utf-8"))
        adds = [o for o in data["ops"] if o["op"] == "add"
                and o.get("project") not in ("manual/bbc-simulcast", "manual/cnr-official")]
        random.seed(20261202)
        for o in random.sample(adds, min(args.sample or 5, len(adds))):
            tests.append((o["name"], o["url"]))

    print("当前播放：%s" % playing())
    before_rows = device_list()
    before = len(before_rows)
    before_idx = {r["index"] for r in before_rows}
    added = []
    for name, url in tests:
        try:
            post("/addCh.cgi?EX=0", {"chName": name[:47], "chUrl": url[:255],
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            time.sleep(0.5)
            added.append((name, url))
        except Exception as e:
            print("  add fail %s: %s" % (name, e))
    cur = device_list()
    print("收藏 %d -> %d" % (before, len(cur)))
    # 新增的频道是追加在末尾的，取新增部分的索引（避免和同名旧条目混淆）
    new_idx = {r["index"] for r in cur} - before_idx
    new_rows = [r for r in cur if r["index"] in new_idx]

    results = []
    for r in new_rows:
        res = play(r["index"])
        state = res.get("status", "")
        mark = "PLAY" if "playing" in state else ("CONN" if "connecting" in state else "FAIL")
        print("  [%s] %-26s %-38s %s" % (mark, r["name"][:26], state[:38], r["url"][:56]))
        results.append((r["name"], state, mark))

    for r in sorted(new_rows, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        except Exception as e:
            print("  del fail %s: %s" % (r["name"], e))
    print("清理后收藏 %d 条" % len(device_list()))
    ok = sum(1 for _, _, m in results if m == "PLAY")
    print("实际播放成功 %d / %d" % (ok, len(results)))


if __name__ == "__main__":
    main()
