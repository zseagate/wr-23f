#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把失效的 CCTV Skytune 台替换成可用的央视音频伴音源。

背景：设备上 14 个「央视CCTV-*」是 Skytune 云托管台，播放报 403（server disconnected）。
来源库里找到 CCTV 各频道音频伴音 `https://piccpndali.v.myalicdn.com/audio/cctvNN_2.m3u8`，
PC 探测 14/14 OK，设备实播 CCTV1 / CCTV17 均 PLAY。

做法：删旧（当前索引，从后往前）+ 写新（真实 URL，名称改干净），再按地区重排。

用法:
  python3 tools/fix_cctv.py            # 演练
  python3 tools/fix_cctv.py --apply    # 执行（先备份）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
BASE = "https://piccpndali.v.myalicdn.com/audio/cctv%d_2.m3u8"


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


def parse_num(name):
    m = re.search(r"CCTV[- ]*(\d+)", name)
    return int(m.group(1)) if m else None


def new_name(name, num):
    """央视CCTV-1 综合 -> CCTV-1 综合 ; 央视CCTV 7 -> CCTV-7"""
    m = re.search(r"CCTV[- ]*\d+\s*(.*)$", name)
    suffix = (m.group(1) if m else "").strip()
    return ("CCTV-%d %s" % (num, suffix)).strip() if suffix else ("CCTV-%d" % num)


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
    cctv = []
    for r in rows:
        if "CCTV" in r["name"] or "央视" in r["name"]:
            num = parse_num(r["name"])
            if num and 1 <= num <= 20:
                cctv.append((r, num))
    print("设备当前 %d 条，CCTV 待替换 %d 条" % (len(rows), len(cctv)))
    for r, num in cctv:
        print("   [%3d] %-26s -> %-20s %s" % (r["index"], r["name"],
                                              new_name(r["name"], num), BASE % num))

    if not args.apply:
        print("\n(演练；加 --apply 执行：删 %d + 写 %d + 重排)" % (len(cctv), len(cctv)))
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    # 删旧（当前索引，从后往前）
    for r, num in sorted(cctv, key=lambda x: -x[0]["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d] %s: %s" % (r["index"], r["name"], e))
    print("删除后 %d 条" % len(device_rows()))

    # 写新
    for r, num in cctv:
        try:
            post("/addCh.cgi?EX=0", {"chName": new_name(r["name"], num)[:47],
                                     "chUrl": BASE % num, "chCountry": "2;6;-1",
                                     "chGenre": "1;7"})
            time.sleep(0.3)
        except Exception as e:
            print("  add fail %s: %s" % (r["name"], e))
    time.sleep(1.0)
    print("写入后 %d 条" % len(device_rows()))

    if args.no_sort:
        return

    cur = device_rows()
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]), r["index"]))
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
    print("当前 %d 条；顺序与按地区一致：%s" %
          (len(final), "是" if occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
