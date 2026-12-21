#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把设备收藏按「地区 + 组内有序」重排（修复地区内部乱序）。

地区块顺序：中国大陆 -> 港澳台 -> 亚洲其它 -> 欧洲 -> 美洲 -> 大洋洲 -> 其它。
组内排序：中国大陆按 (央视CCTV, 央广/CNR/CRI, 地方台) 再按名称；
          其它地区按名称。

用法:
  python3 tools/resort.py            # 演练
  python3 tools/resort.py --apply    # 执行（先备份）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get  # noqa: E402
import region as RG               # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")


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
    """名称 -> 拼音字符串（供排序）；没装 pypinyin 时退回原串。"""
    try:
        from pypinyin import lazy_pinyin
        return "".join(lazy_pinyin(s)).lower()
    except Exception:
        return s.lower()


def within_key(r):
    """组内排序键：大陆按 (类别, 频道号/拼音)，其它按拼音。"""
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
    args = ap.parse_args()

    cur = device_rows()
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]),
                                           within_key(r)))
    print("当前 %d 条；重排后组内有序。" % len(cur))
    from collections import Counter
    print("分组：%s" % Counter(r["region"] for r in survivors).most_common())
    for i, r in enumerate(survivors):
        print("  %4d %-9s %-40s" % (i, r["region"], r["name"][:40]))

    if not args.apply:
        print("\n(演练；加 --apply 执行)")
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in cur:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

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
    print("当前 %d 条；顺序与目标一致：%s" %
          (len(final), "是" if occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
