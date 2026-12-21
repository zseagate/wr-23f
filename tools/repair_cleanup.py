#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复 cleanup_sort 的索引 bug 留下的中间态，并完成按地区重排。

背景：cleanup_sort 用"原始索引"删 BBC 老条目，但删 21 条后索引前移，
delCh 删错成 7 个 Skytune 台（无法程序还原），BBC 变成旧+新各一份。
本脚本：
  1. 删掉 7 条 BBC 老地址（stream.live.vc ...，保留 World Service）
  2. 按地区给剩余 111 条分组，用 moveCh 重排
  3. 报告 7 个无法还原的 Skytune 台名字

用法:
  python3 tools/repair_cleanup.py            # 演练
  python3 tools/repair_cleanup.py --apply    # 执行（先备份）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")

# 7 条误删的 Skytune（来自备份，无法程序还原）
LOST = ["国立教育电台 (NER)", "台湾中央台", "江苏广播网 - 故事广播",
        "佳音电台（老歌曲旧时情）", "法国广播中文台", "VOA 2",
        "古典音乐 Classical Baroque"]
# 老 BBC 地址前缀（要删；World Service 不删）
OLD_BBC = ["https://stream.live.vc.bbcmedia.co.uk/bbc_radio_",
           "https://stream.live.vc.bbcmedia.co.uk/bbc_6music",
           "https://stream.live.vc.bbcmedia.co.uk/bbc_london"]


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
    print("当前 %d 条" % len(rows))
    old_bbc = [r for r in rows if any(r["url"].startswith(p) for p in OLD_BBC)
               and "world_service" not in r["url"]]
    print("待删 BBC 老地址 %d 条：" % len(old_bbc))
    for r in old_bbc:
        print("   [%3d] %-20s %s" % (r["index"], r["name"], r["url"][:70]))
    # 当前设备里还有没有这 7 个（应该没有）
    cur_names = {r["name"] for r in rows}
    still = [n for n in LOST if n in cur_names]
    print("\n误删的 7 个 Skytune 台当前是否还在设备上：%s" % ("部分在！" if still else "不在（无法程序还原）"))
    for n in still:
        print("   ", n)

    if not args.apply:
        print("\n(演练；加 --apply 执行)")
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    for r in sorted(old_bbc, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d]: %s" % (r["index"], e))
    print("删除后 %d 条" % len(device_rows()))

    if args.no_sort:
        return

    # 按地区重排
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
