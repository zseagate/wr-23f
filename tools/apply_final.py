#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""执行"最终收藏清单"：按 plans/final-150.json 的 ops 改设备收藏。

流程：
  1. 先把所有要删的收藏从后往前删掉（避免索引错位）
  2. 再按清单顺序把新增/替代的频道写回去
  3. 每步校验收藏总数，最后打印前后对比

用法:
  python3 tools/apply_final.py            # 演练：只打印将要执行的操作
  python3 tools/apply_final.py --apply    # 真正写入（会先自动备份）
"""
import argparse, os, json, os, re, sys, time, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANS = os.path.join(ROOT, "plans")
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


def device_rows():
    """读取设备全部收藏（名称 / URL / 索引）。"""
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r"myFavChannelList\.push\(\[\"(.*?)\",\"(.*?)\",(\d)", t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": mm.group(2), "skytune": mm.group(3) == "1"})
    return rows


def key_of(name, url):
    """Skytune 收藏的 URL 被固件占位，只能用名字区分。"""
    if url.startswith("******"):
        return ("n", name)
    return ("u", url)


def reorder(target_rows):
    """用 moveCh.cgi 把设备收藏顺序调整成和最终清单一致。

    返回 (是否成功, 实际顺序与目标是否一致)。
    """
    target = [key_of(r["name"], r["url"]) for r in target_rows]
    if len(set(target)) != len(target):
        print("  目标清单里有重复项，跳过排序")
        return False, False
    cur = device_rows()
    cur_keys = [key_of(r["name"], r["url"]) for r in cur]
    if sorted(cur_keys) != sorted(target):
        only_dev = [k for k in cur_keys if k not in target]
        only_tar = [k for k in target if k not in cur_keys]
        print("  设备与清单内容不一致，跳过排序")
        if only_dev:
            print("    设备多出：%s" % only_dev[:5])
        if only_tar:
            print("    清单多出：%s" % only_tar[:5])
        return False, False
    moves = 0
    for i, tk in enumerate(target):
        j = cur_keys.index(tk)
        if j == i:
            continue
        try:
            get("/moveCh.cgi?CI=%d&DI=%d&EX=0" % (j, i))
            time.sleep(0.25)
        except Exception as e:
            print("  move fail %s -> %s: %s" % (j, i, e))
            return False, False
        cur_keys.insert(i, cur_keys.pop(j))
        moves += 1
    print("  排序完成，共移动 %d 次" % moves)
    after = [key_of(r["name"], r["url"]) for r in device_rows()]
    return True, after == target


def country_genre(country):
    """国家 / 类型取值必须来自 get_CG.php 的下拉项。"""
    return "2;6;-1", "1;7"        # 中国 / 新闻资讯


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--order", action="store_true",
                    help="写完后用 moveCh.cgi 把收藏顺序调成和 final-150 一致")
    args = ap.parse_args()

    data = json.load(open(os.path.join(PLANS, "final-150.json"), encoding="utf-8"))
    ops = data["ops"]
    dels = [o for o in ops if o["op"] == "delete"]
    adds = [o for o in ops if o["op"] == "add"]

    before = total_count()
    print("当前收藏 %d 条；计划删 %d 条、加 %d 条 -> 目标 %d 条" %
          (before, len(dels), len(adds), before - len(dels) + len(adds)))
    print("\n[删除]")
    for o in dels:
        print("   [%3d] %-34s %s" % (o["index"], o["name"][:34], o.get("why", "")[:44]))
    print("\n[新增 / 替换]")
    for o in adds:
        print("   %-34s %-14s %s" % (o["name"][:34], o.get("project", ""), o["url"][:70]))
    if not args.apply:
        print("\n(演练模式；加 --apply 执行)")
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    # 备份当前收藏
    rows = []
    total = before
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r"myFavChannelList\.push\(\[\"(.*?)\",\"(.*?)\",(\d)", t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": mm.group(2), "skytune": mm.group(3) == "1"})
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 %d 条 -> %s" % (len(rows), backup))

    ok_del = 0
    for o in sorted(dels, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % o["index"])
            ok_del += 1
            time.sleep(0.25)
        except Exception as e:
            print("  del fail %s: %s" % (o["name"], e))
    print("删除 %d/%d，收藏 %d -> %d" % (ok_del, len(dels), before, total_count()))

    ok_add = 0
    for o in adds:
        name = o["name"]
        while len(name.encode("utf-8")) > 47:
            name = name[:-1]
        try:
            cc, gc = country_genre(o.get("country"))
            post("/addCh.cgi?EX=0", {"chName": name, "chUrl": o["url"][:255],
                                     "chCountry": cc, "chGenre": gc})
            ok_add += 1
            time.sleep(0.3)
        except Exception as e:
            print("  add fail %s: %s" % (o["name"], e))
    print("新增 %d/%d，收藏现在 %d 条" % (ok_add, len(adds), total_count()))
    if args.order:
        print("\n[排序]")
        ok, same = reorder(data["rows"])
        print("  排序%s" % ("成功，顺序与 final-150 一致" if same else
                              ("完成但顺序不一致" if ok else "未执行")))
    print("\n-> %s" % os.path.join(PLANS, "final-150.m3u"))


if __name__ == "__main__":
    main()
