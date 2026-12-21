#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复设备失效台：删 12 条确认死 Skytune + AIR 404 换 AIR1 源 + 重排。

失效名单（15 秒实播复核 server disconnected）:
  CNR8民族之声 / 烟台故事广播 / RTI 台湾之音 / RTI 台湾中央广播电台 /
  台湾 NER / 香港 DRHK / FM983雅加达中文电台 / Radio Arabella Wien /
  Fox News Talk - WFSX / VOA 1 / VOA China / 民谣音乐台
AIR 印度德里广播电台: HTTP 404（PC 确认）-> 换 AIR1 全国台（73kbps 实测活）

用法:
  python3 tools/fix_dead.py            # 演练
  python3 tools/fix_dead.py --apply    # 执行（先备份）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")

DEAD = ["CNR8民族之声", "烟台故事广播", "RTI 台湾之音", "RTI 台湾中央广播电台",
        "台湾  NER", "香港 DRHK", "FM983雅加达中文电台", "Radio Arabella Wien",
        "Fox News Talk - WFSX", "VOA 1", "VOA China", "民谣音乐台"]
AIR_NEW = ("AIR1 印度全印电台", "https://maestro.emfcdn.com/stream_for/air1/airable/aac")


def pinyin(s):
    try:
        from pypinyin import lazy_pinyin
        return "".join(lazy_pinyin(s)).lower()
    except Exception:
        return s.lower()


def within_key(r):
    n = r["name"]
    region = RG.classify(r["name"], r["url"])
    if region == "中国大陆":
        m = re.match(r"CCTV[- ]*(\d+)", n)
        if m:
            return (0, int(m.group(1)), pinyin(n))
        m = re.match(r"CNR(\d+)", n)
        if m:
            return (1, int(m.group(1)), pinyin(n))
        if re.match(r"(CRI|央广|China Radio)", n):
            return (2, 0, pinyin(n))
        return (3, 0, pinyin(n))
    return (0, 0, pinyin(n))


def occ(keys):
    seen, out = {}, []
    for k in keys:
        seen[k] = seen.get(k, 0) + 1
        out.append((k[0], k[1], seen[k]))
    return out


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
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = device_rows()
    print("设备当前 %d 条" % len(rows))

    to_del = [r for r in rows if r["name"] in DEAD and r["skytune"]]
    air = [r for r in rows if r["name"] == "AIR 印度德里广播电台"]
    sh = [r for r in rows if "上海故事广播" in r["name"]]
    print("待删死台 %d 条:" % len(to_del))
    for r in to_del:
        print("   -- [%3d] %s" % (r["index"], r["name"]))
    print("AIR 404 -> 换 AIR1: %s" % (air[0]["index"] if air else "缺失!"))
    print("上海故事广播: %s" % (", ".join("%s(skytune=%s)" % (r["name"], r["skytune"]) for r in sh) or "无"))

    if not args.apply:
        print("\n(演练；加 --apply：删 %d + AIR 换源 -> %d 条 + 重排)"
              % (len(to_del), len(rows) - len(to_del)))
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    # 删死台（当前索引，从后往前）
    for r in sorted(to_del, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d] %s: %s" % (r["index"], r["name"], e))

    # AIR 换源（先删后写）
    if air:
        for r in air:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        post("/addCh.cgi?EX=0", {"chName": AIR_NEW[0], "chUrl": AIR_NEW[1],
                                 "chCountry": "2;6;-1", "chGenre": "1;7"})
        time.sleep(0.5)

    # 上海故事广播：若 Skytune 版仍存且用户报不能播 -> 删（云台无法程序重加）
    for r in sh:
        if r["skytune"]:
            print("  删上海故事广播(Skytune, 无法程序重加): %s" % r["name"])
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)

    cur = device_rows()
    print("删除/换源后 %d 条" % len(cur))

    # 重排
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]), within_key(r)))
    target = occ([(r["name"], r["url"]) for r in survivors])
    cur_keys = occ([(r["name"], r["url"]) for r in cur])
    if sorted(cur_keys) != sorted(target):
        print("!! 不一致，跳过排序")
        return
    moves = 0
    for i, tk in enumerate(target):
        j = cur_keys.index(tk)
        if j == i:
            continue
        try:
            get("/moveCh.cgi?CI=%d&DI=%d&EX=0" % (j, i))
            time.sleep(0.3)
        except Exception as e:
            print("  move fail %d->%d: %s" % (j, i, e))
            break
        cur_keys.insert(i, cur_keys.pop(j))
        moves += 1
    print("重排完成，移动 %d 次" % moves)
    final = device_rows()
    print("当前 %d 条；顺序一致：%s" %
          (len(final), "是" if occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
