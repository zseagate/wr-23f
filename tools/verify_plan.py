#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对 plans/final-150.json 里的"替换 + 新增"频道逐个做设备实播验证。

流程（每批 <= 8 条，保证收藏数不超过 150 上限）：
    1. POST /addCh.cgi 写入本批
    2. GET /doApi.cgi?AI=16&CI=<idx> 让设备播放，读 /php/playing.php 看状态
    3. 全部测完再 /delCh.cgi 删掉，恢复原状

状态解读：
    PLAY  -> "Play state: playing"          真的在播
    CONN  -> "Play state: connecting..."     卡在连接（TCP 通但不吐数据）
    FAIL  -> 其它状态 / 报错

用法:
  python3 tools/verify_plan.py                 # 验证全部 replace+add
  python3 tools/verify_plan.py --action add    # 只验证新增
  python3 tools/verify_plan.py --limit 10      # 只测前 10 条
"""
import argparse, os, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post, device_list  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE
BATCH = 8


def playing():
    txt = get("/php/playing.php", timeout=15)
    import re
    n = re.search(r'"name"\s*:\s*"(.*?)"', txt)
    s = re.search(r'"chStatus"\s*:\s*"(.*?)"', txt)
    e = re.search(r'"error"\s*:\s*"(.*?)"', txt)
    return {"name": n.group(1) if n else "", "status": s.group(1) if s else "",
            "error": e.group(1) if e else ""}


def play(index, waits=(3, 6, 10)):
    try:
        get("/doApi.cgi?AI=16&CI=%d" % index, timeout=25)
    except Exception as e:
        return {"status": "请求失败: %s" % str(e)[:50]}
    last = {}
    for w in waits:
        time.sleep(w)
        last = playing()
        if last.get("status") == "Play state: playing":
            break
    return last


def mark(state):
    s = (state or "").lower()
    if "playing" in s and "connect" not in s:
        return "PLAY"
    if "connect" in s or "buffer" in s:
        return "CONN"
    return "FAIL"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--action", action="append", help="replace / add，默认都要")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--plan", default=os.path.join(ROOT, "plans", "final-150.json"))
    args = ap.parse_args()
    acts = set(args.action or ["replace", "add"])

    data = json.load(open(args.plan, encoding="utf-8"))
    rows = [r for r in data["rows"] if r["action"] in acts]
    if args.limit:
        rows = rows[:args.limit]
    print("待验证 %d 条（%s）" % (len(rows), ",".join(sorted(acts))), flush=True)

    results = []
    base = len(device_list())
    print("设备当前收藏 %d 条" % base, flush=True)

    for i in range(0, len(rows), BATCH):
        batch = rows[i:i + BATCH]
        before_idx = {r["index"] for r in device_list()}
        for r in batch:
            try:
                post("/addCh.cgi?EX=0", {"chName": r["name"][:47], "chUrl": r["url"][:255],
                                         "chCountry": "2;6;-1", "chGenre": "1;7"})
                time.sleep(0.4)
            except Exception as e:
                print("  add fail %s: %s" % (r["name"], e), flush=True)
        cur = device_list()
        new_rows = [x for x in cur if x["index"] not in before_idx]
        if len(new_rows) != len(batch):
            print("  !! 本批写入 %d 条，列表只多出 %d 条" % (len(batch), len(new_rows)), flush=True)

        for x in new_rows:
            st = play(x["index"])
            m = mark(st.get("status", ""))
            print("  [%s] %-26s %-38s %s" % (m, x["name"][:26],
                                             st.get("status", "")[:38], x["url"][:54]), flush=True)
            results.append({"action": None, "name": x["name"], "url": x["url"],
                            "mark": m, "status": st.get("status", ""), "error": st.get("error", "")})

        for x in sorted(new_rows, key=lambda y: -y["index"]):
            try:
                get("/delCh.cgi?CI=%d" % x["index"])
                time.sleep(0.25)
            except Exception as e:
                print("  del fail %s: %s" % (x["name"], e), flush=True)
        print("  -- 批次完成，收藏恢复为 %d 条" % len(device_list()), flush=True)

    out = os.path.join(ROOT, "lists", "device-verify-plan.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    from collections import Counter
    c = Counter(r["mark"] for r in results)
    print("\n实测结果：%s" % dict(c), flush=True)
    for r in results:
        if r["mark"] != "PLAY":
            print("  非 PLAY: %-26s %-38s %s" % (r["name"][:26], r["status"][:38], r["url"][:54]))
    print("收藏 %d -> %d" % (base, len(device_list())))
    print("-> %s" % out)


if __name__ == "__main__":
    main()
