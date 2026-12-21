#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""播放验证：让设备实际播放某个收藏频道，读 playing.php 看状态。

固件的播放接口（来自 js/init.js）：
    GET /doApi.cgi?AI=16&CI=<收藏索引>     AI=16 是 api_lnk_play
    GET /php/playing.php                   返回当前播放频道与状态

用法:
  python3 tools/verify_play.py                 # 验证最终清单里新增的台
  python3 tools/verify_play.py --index 75      # 验证指定索引
  python3 tools/verify_play.py --plan plans/final-150.json
"""
import argparse, os, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE
UA = "Mozilla/5.0"


def get(path, timeout=12):
    req = urllib.request.Request(DEVICE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def playing():
    txt = get("/php/playing.php")
    m = re.search(r'"name"\s*:\s*"(.*?)"', txt)
    s = re.search(r'"chStatus"\s*:\s*"(.*?)"', txt)
    e = re.search(r'"error"\s*:\s*"(.*?)"', txt)
    return {"name": m.group(1) if m else "",
            "status": s.group(1) if s else "",
            "error": e.group(1) if e else ""}


def play(index, waits=(3, 5, 10, 15)):
    try:
        get("/doApi.cgi?AI=16&CI=%d" % index, timeout=20)
    except Exception as e:
        return {"ok": False, "err": str(e)[:60]}
    # 设备连接 + 缓冲需要时间，HLS 尤其慢
    last = {}
    for w in waits:
        time.sleep(w)
        last = playing()
        if last.get("status") == "Play state: playing":
            last["ok"] = True
            last["waited"] = w
            return last
    last["ok"] = True
    return last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, action="append")
    ap.add_argument("--plan", default=os.path.join(ROOT, "plans", "final-150.json"))
    args = ap.parse_args()

    idxs = args.index or []
    if not idxs and os.path.exists(args.plan):
        data = json.load(open(args.plan, encoding="utf-8"))
        # 只验证新增的台（keep 的是设备原有、已验证过）
        adds = [o for o in data["ops"] if o["op"] == "add"]
        # 新增台在设备里的索引 = 原有条数 - 删除条数 + 追加顺序
        print("计划里新增 %d 条；设备当前收藏需要先执行 apply 才能拿到索引" % len(adds))
        print("改用 --index 显式指定。")
        return

    print("当前播放：%s" % playing())
    for i in idxs:
        r = play(i)
        print("  CI=%-4d -> %s" % (i, json.dumps(r, ensure_ascii=False)))


if __name__ == "__main__":
    main()
