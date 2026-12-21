#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端验证：把候选频道写进设备，确认出现在列表并能播放，然后删掉。

用法:
  python3 tools/verify_write.py                      # 用默认测试台
  python3 tools/verify_write.py --url <URL> --name <名称>
"""
import argparse, os, os, re, sys, time, urllib.request, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post, device_list  # noqa: E402

DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE

TESTS = [
    ("测试-听FM福州", "https://lhttp.qtfm.cn/live/5025/64k.mp3"),
    ("测试-云听安庆", "http://ytcastmp3.radio.cn/59/stream_11327.mp3?type=1&key=e18d8509c"),
]


def total_count():
    txt = get("/php/favList.php?PG=0")
    return max(int(x) for x in re.findall(r"total:(\d+)", txt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--name")
    args = ap.parse_args()
    tests = [(args.name, args.url)] if args.url else TESTS

    before = total_count()
    print("写入前收藏 %d 条" % before)
    added = []
    for name, url in tests:
        try:
            post("/addCh.cgi?EX=0", {"chName": name[:47], "chUrl": url[:255],
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            time.sleep(0.5)
            added.append((name, url))
            print("  已添加 %s" % name)
        except Exception as e:
            print("  add fail %s: %s" % (name, e))
    after = total_count()
    print("写入后收藏 %d 条（+%d）" % (after, after - before))

    cur = device_list()
    idxs = []
    for name, url in added:
        hit = [r for r in cur if r["name"] == name]
        print("  列表查找 %-16s -> %s" % (name, ("索引 %d" % hit[0]["index"]) if hit else "未找到"))
        if hit:
            idxs.append(hit[0]["index"])

    # 让设备实际拉一次流，看 playing.php 的状态
    for i in idxs:
        try:
            t = get("/php/playing.php?CI=%d" % i, timeout=15)
            m = re.search(r"(正在连接|连接服务器|播放|缓冲|\d{2,4}\s*kbps)", t)
            print("  playing.php[CI=%d] 片段: %s" % (i, (m.group(0) if m else "无状态字")))
        except Exception as e:
            print("  playing.php[CI=%d] 异常: %s" % (i, e))

    # 清理
    for i in sorted(idxs, reverse=True):
        try:
            get("/delCh.cgi?CI=%d" % i)
            time.sleep(0.3)
        except Exception as e:
            print("  del fail %d: %s" % (i, e))
    print("清理后收藏 %d 条" % total_count())


if __name__ == "__main__":
    main()
