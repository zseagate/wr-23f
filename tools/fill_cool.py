#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 plans/cool-fill.json 的 COOL Radio 精选台写入设备并重排。

来源：COOL Radio 公开订阅（/tmp/opencode/cool_radio.json，2026-12-21 版），
只取非 cooltv.top 中转的直链（中转需 Referer，设备不可用），PC 自适应探活全 ok。
设备现有 105 条 -> 写入 45 条 -> 150 条（上限），再按「地区+拼音」重排。

用法:
  python3 tools/fill_cool.py            # 演练
  python3 tools/fill_cool.py --apply    # 执行（先备份，写入，重排，校验）
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
PLAN = os.path.join(ROOT, "plans", "cool-fill.json")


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

    fills = json.load(open(PLAN, encoding="utf-8"))["fills"]
    print("待写入 %d 条（来源 COOL Radio）" % len(fills))

    # 设备可达性
    try:
        cur = device_rows()
        src = "设备实时"
    except Exception as e:
        if args.apply:
            print("!! 设备不可达：%s" % e)
            sys.exit(1)
        bak = os.path.join(LISTS, "device-backup-20261202-221625.jsonl")
        cur = []
        for i, l in enumerate(open(bak, encoding="utf-8")):
            if l.strip():
                r = json.loads(l)
                cur.append({"index": i, "name": r["name"], "url": r["url"],
                            "skytune": r["skytune"]})
        src = "备份(设备离线，演练用)"

    print("%s 当前 %d 条" % (src, len(cur)))
    for f in fills:
        print("   + %-32s %4skbps %s" % (f["name"][:32], f.get("kbps", 0),
                                         f["url"][:52]))

    if len(cur) + len(fills) > 150:
        print("!! 超上限：%d + %d > 150" % (len(cur), len(fills)))
        sys.exit(1)
    # 名称/URL 长度检查
    for f in fills:
        if len(f["name"].encode("utf-8")) > 47:
            print("!! 名称超 47 字节：%s" % f["name"]); sys.exit(1)
        if len(f["url"].encode("utf-8")) > 255:
            print("!! URL 超 255 字节：%s" % f["url"]); sys.exit(1)

    if not args.apply:
        print("\n(演练；加 --apply 执行：写 %d 条 -> %d 条 + 重排)" %
              (len(fills), len(cur) + len(fills)))
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in cur:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)

    ok = 0
    for f in fills:
        try:
            post("/addCh.cgi?EX=0", {"chName": f["name"][:47], "chUrl": f["url"],
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  add fail %s: %s" % (f["name"], e))
    print("写入 %d/%d" % (ok, len(fills)))
    time.sleep(1.0)

    cur = device_rows()
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]), within_key(r)))
    target = occ([(r["name"], r["url"]) for r in survivors])
    cur_keys = occ([(r["name"], r["url"]) for r in cur])
    if sorted(cur_keys) != sorted(target):
        print("!! 不一致，跳过排序")
        sys.exit(1)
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
    okk = occ([(r["name"], r["url"]) for r in final]) == target
    print("当前 %d 条；顺序与目标一致：%s" % (len(final), "是" if okk else "否"))


if __name__ == "__main__":
    main()
