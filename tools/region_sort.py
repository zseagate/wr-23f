#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对设备当前收藏做：探活 -> 删失效 -> 按地区排序。

流程：
  1. 读设备全部收藏（含国家/类型三元组）
  2. 对带公开 URL 的收藏逐一探测（复用 validate.probe），标出失效
  3. 用 region.classify 给每条打地区标签
  4. 排序：按地区分组 -> 组内保持原相对顺序
  5. 演练打印；--apply 时先备份，再删失效（从后往前），再 moveCh 重排

用法:
  python3 tools/region_sort.py                 # 演练
  python3 tools/region_sort.py --apply         # 真删 + 真排序
  python3 tools/region_sort.py --no-probe      # 跳过探测，用现有 lists/device-probe.jsonl
"""
import argparse, json, os, re, sys, time, html
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe                     # noqa: E402
from import_to_wr23f import get, post           # noqa: E402
import region as RG                             # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
PLANS = os.path.join(ROOT, "plans")


def device_rows():
    """读设备全部收藏：name, url, skytune, country(三元组), genre(二元组)。"""
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(
                r'myFavChannelList\.push\(\["(.*?)","(.*?)",(\d),'
                r'\[\[(-?\d+),(-?\d+),(-?\d+)\],\[(-?\d+),(-?\d+)\]\]\]', t):
            rows.append({
                "index": len(rows),
                "name": mm.group(1),
                "url": html.unescape(mm.group(2)),
                "skytune": mm.group(3) == "1",
                "continent": int(mm.group(4)),
                "country": int(mm.group(5)),
                "state": int(mm.group(6)),
                "gclass": int(mm.group(7)),
                "genre": int(mm.group(8)),
            })
    return rows


def load_probe():
    """读上一次探测结果 {index: status}。"""
    fp = os.path.join(LISTS, "device-probe.jsonl")
    if not os.path.exists(fp):
        return {}
    out = {}
    for line in open(fp, encoding="utf-8"):
        r = json.loads(line)
        out[r["index"]] = r
    return out


def probe_public(rows, seconds):
    cand = [r for r in rows if not r["skytune"] and r["url"].startswith("http")]
    print("带公开 URL 的收藏 %d 条，开始探测 ..." % len(cand))
    res = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for r, p in zip(cand, ex.map(lambda x: probe(x["url"], seconds=seconds), cand)):
            res[r["index"]] = p
    with open(os.path.join(LISTS, "device-probe.jsonl"), "w", encoding="utf-8") as f:
        for r in cand:
            row = dict(r)
            row.update(res[r["index"]])
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--seconds", type=int, default=8)
    ap.add_argument("--no-probe", action="store_true")
    args = ap.parse_args()

    rows = device_rows()
    print("设备当前收藏 %d 条" % len(rows))

    # 探活
    if args.no_probe:
        res = load_probe()
        print("使用现有探测结果 lists/device-probe.jsonl（%d 条）" % len(res))
    else:
        res = probe_public(rows, args.seconds)
    dead = {r["index"] for r in rows
            if not r["skytune"] and r["url"].startswith("http")
            and res.get(r["index"], {}).get("status") != "ok"}

    # 地区分类
    for r in rows:
        r["region"] = RG.classify(r["name"], r["url"])
    # 分组 + 组内稳定排序
    alive = [r for r in rows if r["index"] not in dead]
    alive.sort(key=lambda r: (RG.region_key(r["region"]), r["index"]))

    # 汇总
    from collections import Counter
    print("\n可用 %d 条 / 失效 %d 条 / 无法探测(Skytune) %d 条" %
          (sum(1 for r in rows if r["index"] not in dead and not r["skytune"]),
           len(dead), sum(1 for r in rows if r["skytune"])))
    print("\n按地区分组（删掉失效后共 %d 条）：" % len(alive))
    for reg, grp in [(k, list(g)) for k, g in
                     ((kk, [x for x in alive if x["region"] == kk])
                      for kk in sorted({x["region"] for x in alive},
                                       key=RG.region_key))]:
        print("\n[%s] %d 条" % (reg, len(grp)))
        for r in grp:
            flag = "" if not r["skytune"] else " (Skytune)"
            mark = "" if r["index"] not in dead else "  <-- 失效"
            print("   %-4d %-44s%s%s" % (r["index"] + 1, r["name"][:44], flag, mark))

    if not args.apply:
        print("\n(演练模式；加 --apply 执行：删 %d 条 + 按地区重排 %d 条)" %
              (len(dead), len(alive)))
        return

    # 备份
    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 %d 条 -> %s" % (len(rows), backup))

    # 删失效（从后往前）
    ok = 0
    for idx in sorted(dead, reverse=True):
        try:
            get("/delCh.cgi?CI=%d" % idx)
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d]: %s" % (idx, e))
    print("删除 %d/%d" % (ok, len(dead)))

    # 重排：把存活台按 alive 顺序摆放
    cur = device_rows()
    cur_keys = [(r["name"], r["url"]) for r in cur]
    target = [(r["name"], r["url"]) for r in alive]
    if sorted(cur_keys) != sorted(target):
        print("!! 删除后设备与目标不一致，跳过排序")
        return
    # 按 (name,url,occurrence) 唯一化
    def occ(keys):
        seen = {}
        out = []
        for k in keys:
            seen[k] = seen.get(k, 0) + 1
            out.append((k[0], k[1], seen[k]))
        return out
    cur_keys = occ(cur_keys)
    target = occ(target)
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
    # 验证
    final = device_rows()
    print("当前收藏 %d 条" % len(final))
    order_ok = occ([(r["name"], r["url"]) for r in final]) == target
    print("顺序与按地区分组一致：%s" % ("是" if order_ok else "否"))


if __name__ == "__main__":
    main()
