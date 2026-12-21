#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证固件的 moveCh.cgi 排序语义（以及是否可用）。

做法：写入 3 条带明显序号的测试台 -> 把第一条移到末尾 / 中间 -> 读回列表看顺序
-> 删掉测试台恢复原状。

用法:
    python3 tools/test_move.py
"""
import os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post, device_list  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TESTS = [("__mvA", "http://example.com/mv-a.mp3"),
         ("__mvB", "http://example.com/mv-b.mp3"),
         ("__mvC", "http://example.com/mv-c.mp3")]


def names(rows, tail):
    return [r["name"] for r in rows[-tail:]]


def main():
    before = device_list()
    print("收藏 %d 条" % len(before))
    base_idx = {r["index"] for r in before}
    for n, u in TESTS:
        post("/addCh.cgi?EX=0", {"chName": n, "chUrl": u,
                                 "chCountry": "2;6;-1", "chGenre": "1;7"})
        time.sleep(0.5)
    cur = device_list()
    new_rows = [r for r in cur if r["index"] not in base_idx]
    print("写入后新增 %d 条：%s" % (len(new_rows), names(new_rows, 6)))
    if len(new_rows) < 3:
        print("写入不全，无法测排序")
        return
    # 3 条测试台的索引（连续追加在末尾）
    idx = sorted(r["index"] for r in new_rows)
    print("测试台索引：%s" % idx)

    # 把第一条移到第三条的位置
    src, dst = idx[0], idx[2]
    print("移动 CI=%d -> DI=%d" % (src, dst))
    try:
        get("/moveCh.cgi?CI=%d&DI=%d&EX=0" % (src, dst))
        time.sleep(1.0)
    except Exception as e:
        print("  move 失败：%s" % e)
    after = device_list()
    print("移动后末尾：%s" % names(after, 6))

    # 清理
    for r in sorted(new_rows, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.4)
        except Exception as e:
            print("  del fail %s: %s" % (r["name"], e))
    final = device_list()
    print("清理后收藏 %d 条" % len(final))
    print("残留测试台：%s" % [r["name"] for r in final if r["name"].startswith("__mv")])


if __name__ == "__main__":
    main()
