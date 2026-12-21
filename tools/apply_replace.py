#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""执行替换方案：把设备上失效的收藏替换成可用源。

流程：
  1. 删除"无替代来源"的死链（从后往前删，避免索引错位）
  2. 把有替代的频道删掉后重新添加（addCh.cgi 不能改 URL）
  3. 每步之间校验收藏总数

用法:
  python3 tools/apply_replace.py            # 演练
  python3 tools/apply_replace.py --apply    # 真正写入
"""
import argparse, os, json, os, re, sys, time, urllib.request, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manual_fixes import NO_ALTERNATIVE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANS = os.path.join(ROOT, "plans")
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


def post(path, data, timeout=8):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(DEVICE + path, data=body,
                                 headers={"User-Agent": UA,
                                          "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def total_count():
    txt = get("/php/favList.php?PG=0")
    return max(int(x) for x in re.findall(r"total:(\d+)", txt))


def country_genre(name, country="China", genre="1;7"):
    """简化为固件认可的中国 + 新闻资讯。"""
    return "2;6;-1", genre


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    plan_path = os.path.join(PLANS, "replace-plan.json")
    plan = json.load(open(plan_path, encoding="utf-8"))
    repl = plan["replace"]
    unres = plan["unresolved"]

    print("当前收藏 %d 条；计划替换 %d 条，删除 %d 条" % (total_count(), len(repl), len(unres)))
    print("\n[删除] 无替代来源：")
    for u in unres:
        print("   [%3d] %-34s %s" % (u["index"], u["name"][:34], u.get("reason", "")))
    print("\n[替换] 失效 -> 可用：")
    for p in repl:
        print("   [%3d] %-24s -> %s" % (p["device_index"], p["old_name"][:24], p["new_url"][:78]))
    if not args.apply:
        print("\n(演练模式；加 --apply 执行)")
        return

    before = total_count()
    # 1) 先删所有要处理的（从后往前）
    kill_idx = sorted([p["device_index"] for p in repl] + [u["index"] for u in unres],
                      reverse=True)
    for i in kill_idx:
        try:
            get("/delCh.cgi?CI=%d" % i)
            time.sleep(0.25)
        except Exception as e:
            print("  del fail %d: %s" % (i, e))
    after_del = total_count()
    print("\n删除完成：%d -> %d" % (before, after_del))

    # 2) 再写入替代源（保持原顺序）
    cc, gc = "2;6;-1", "1;7"
    ok = 0
    for p in sorted(repl, key=lambda x: x["device_index"]):
        try:
            name = p["new_name"]
            while len(name.encode("utf-8")) > 47:
                name = name[:-1]
            post("/addCh.cgi?EX=0", {"chName": name, "chUrl": p["new_url"][:255],
                                     "chCountry": cc, "chGenre": gc})
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  add fail %s: %s" % (p["new_name"], e))
    print("写入替代 %d/%d 条，当前收藏 %d 条" % (ok, len(repl), total_count()))


if __name__ == "__main__":
    main()
