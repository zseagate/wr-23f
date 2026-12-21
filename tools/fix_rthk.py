#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把香港电台 RTHK 1–5 统一换到 akamaized.net 稳定源。

背景：设备存的是 rthkaudioX-lh.akamaihd.net 旧地址，时好时坏（20s 窗口有时 silent，
被探活误判删除 RTHK2/4）。receiver 库里有 akamaized.net 新源，PC 探测更稳。

动作：
  - 删旧 RTHK1/3/5（akamaihd，当前索引）
  - 写 RTHK1/2/3/4/5（akamaized，统一命名「香港电台第X台」）
  - 按地区+拼音重排

用法:
  python3 tools/fix_rthk.py            # 演练
  python3 tools/fix_rthk.py --apply    # 执行（先备份）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")

RTHK = {
    1: "https://rthkradio1-live.akamaized.net/hls/live/2035313/radio1/index_64_a.m3u8",
    2: "https://rthkradio2-live.akamaized.net/hls/live/2040078/radio2/index_64_a.m3u8",
    3: "https://rthkradio3-live.akamaized.net/hls/live/2040079/radio3/index_64_a.m3u8",
    4: "https://rthkradio4-live.akamaized.net/hls/live/2040080/radio4/master.m3u8",
    5: "https://rthkradio5-live.akamaized.net/hls/live/2040081/radio5/index_64_a.m3u8",
}
NUM_CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五"}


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-sort", action="store_true")
    args = ap.parse_args()

    rows = device_rows()
    old = [r for r in rows if "akamaihd" in r["url"] and "radio" in r["url"]]
    print("设备当前 %d 条；待删旧 RTHK(akamaihd) %d 条" % (len(rows), len(old)))
    for r in old:
        print("   [%3d] %-18s %s" % (r["index"], r["name"][:18], r["url"][:60]))

    if not args.apply:
        print("\n(演练；加 --apply：删 %d + 写 5 + 重排)" % len(old))
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    for r in sorted(old, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d]: %s" % (r["index"], e))
    print("删除后 %d 条" % len(device_rows()))

    for num, url in RTHK.items():
        name = "香港电台第%s台" % NUM_CN[num]
        try:
            post("/addCh.cgi?EX=0", {"chName": name[:47], "chUrl": url,
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            time.sleep(0.3)
        except Exception as e:
            print("  add fail %s: %s" % (name, e))
    time.sleep(1.0)
    print("写入后 %d 条" % len(device_rows()))

    if args.no_sort:
        return
    cur = device_rows()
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
