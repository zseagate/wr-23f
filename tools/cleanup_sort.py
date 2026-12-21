#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理设备收藏：删彻底失效台 + BBC 换 https + 按地区排序。

依据 2026-12-02 20:00 探活（8 秒窗口 + 对慢速 HLS 用 20 秒复核）：
  - 13 条公开 URL 实测可用（含 SBS、RTHK 1/2/3/4/5，都是慢启动 HLS）
  - 7 条 BBC（Radio 1/2/3/4/5/6 + London）存的是 stream.live.vc.bbcmedia.co.uk 老地址
    （只剩 World Service），换成官方 a.files.bbci.co.uk https simulcast 即可播
  - 21 条彻底失效：域名注销 / SSL 失败 / 超时 / 404 / 403 地域封锁
  - 98 条 Skytune：URL 被固件占位，无法探测，按名称保留

流程（--apply）：
  1. 备份当前 139 条
  2. 删 21 条失效（从后往前）
  3. BBC 7 条：删旧地址 + 写 https 新地址（保持原名）
  4. 按地区重排（moveCh），组内保持原相对顺序

用法:
  python3 tools/cleanup_sort.py           # 演练
  python3 tools/cleanup_sort.py --apply   # 真删 + 真换 + 真排
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post  # noqa: E402
import region as RG                      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")

BBC_BASE = ("https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/"
            "audio/simulcast/hls/nonuk/")
BBC_FIX = {
    "BBC Radio 1": BBC_BASE + "pc_hd_abr_v2/cf/bbc_radio_one.m3u8",
    "BBC Radio 2": BBC_BASE + "pc_hd_abr_v2/cf/bbc_radio_two.m3u8",
    "BBC Radio 3": BBC_BASE + "pc_hd_abr_v2/cf/bbc_radio_three.m3u8",
    "BBC Radio 4 FM": BBC_BASE + "pc_hd_abr_v2/cf/bbc_radio_fourfm.m3u8",
    "BBC Radio 5 live": BBC_BASE + "pc_hd_abr_v2/cf/bbc_radio_five_live.m3u8",
    "BBC Radio 6 Music": BBC_BASE + "pc_hd_abr_v2/cf/bbc_6music.m3u8",
    "BBC London 94.9": BBC_BASE + "audio_syndication_low_sbr_v1/ak/bbc_london.m3u8",
}
# 实测可用（20 秒窗口复核过）
ALIVE = {"AIR 印度德里广播电台", "KNLS 生命之光广播电台", "CNR1中国之声", "CNR2经济之声",
         "China Radio International 中国国际广播电台", "香港电台第三台", "台北广播电台FM93.1",
         "BBC World Service", "SBS 澳大利亚SBS Radio 1", "香港电台第一台", "香港电台第二台",
         "香港电台第四台", "香港电台第五台"}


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
    args = ap.parse_args()

    rows = device_rows()
    public = [r for r in rows if not r["skytune"]]
    skytune = [r for r in rows if r["skytune"]]
    print("设备当前 %d 条：公开 %d / Skytune %d" % (len(rows), len(public), len(skytune)))

    # 分桶
    dead, bbc, alive = [], [], []
    for r in public:
        n = r["name"]
        if n in BBC_FIX:
            bbc.append(r)
        elif n in ALIVE:
            alive.append(r)
        else:
            dead.append(r)
    print("公开 41 条 -> 活 %d / BBC可救 %d / 失效 %d" % (len(alive), len(bbc), len(dead)))
    if len(public) != len(alive) + len(bbc) + len(dead):
        print("!! 分类对不上，检查 ALIVE/BBC_FIX 集合")
        for r in public:
            if r["name"] not in ALIVE and r["name"] not in BBC_FIX:
                print("   未分类: [%3d] %s" % (r["index"], r["name"]))
        return

    # 地区分类（活 + Skytune + BBC 升级后）
    def cls(r):
        return RG.classify(r["name"], r["url"])
    for r in alive + skytune + bbc:
        r["region"] = cls(r)
    # BBC 升级后 URL 变了，目标清单里要用新 URL
    for r in bbc:
        r["url"] = BBC_FIX[r["name"]]
    # 目标顺序：活 + Skytune + BBC(升级后) 按地区分组，组内保持原相对顺序
    # 组内稳定顺序：先按原 index（活/Skytune 保持原位；BBC 排在其原位附近即可）
    survivors = alive + skytune + bbc
    survivors.sort(key=lambda r: (RG.region_key(r["region"]), r["index"]))

    # 预览
    print("\n=== 将删除 %d 条失效台 ===" % len(dead))
    for r in dead:
        print("   [%3d] %-40s %s" % (r["index"], r["name"][:40], r["url"][:48]))
    print("\n=== 将升级 %d 条 BBC ===" % len(bbc))
    for r in bbc:
        print("   %-18s %s" % (r["name"], BBC_FIX[r["name"]][:60]))
    from collections import Counter
    print("\n=== 按地区分组（清理后共 %d 条）===" % len(survivors))
    for reg in sorted({r["region"] for r in survivors}, key=RG.region_key):
        grp = [r for r in survivors if r["region"] == reg]
        print("[%s] %d 条" % (reg, len(grp)))
        for r in grp:
            tag = " (Skytune)" if r["skytune"] else ""
            fix = " <== BBC升级" if r["name"] in BBC_FIX else ""
            print("   %-4d %-46s%s%s" % (r["index"] + 1, r["name"][:46], tag, fix))

    if not args.apply:
        print("\n(演练模式；加 --apply 执行)")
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
    for r in sorted(dead, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d] %s: %s" % (r["index"], r["name"], e))
    print("删除 %d/%d" % (ok, len(dead)))

    # BBC 升级：删旧 + 写新
    for r in bbc:
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.3)
            post("/addCh.cgi?EX=0", {"chName": r["name"][:47], "chUrl": BBC_FIX[r["name"]][:255],
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            time.sleep(0.3)
            print("  BBC 升级: %s" % r["name"])
        except Exception as e:
            print("  BBC 升级失败 %s: %s" % (r["name"], e))
    # 等列表稳定
    time.sleep(1.0)

    # 重排
    cur = device_rows()
    cur_keys = occ([(r["name"], r["url"]) for r in cur])
    target = occ([(r["name"], r["url"]) for r in survivors])
    if sorted(cur_keys) != sorted(target):
        print("!! 清理后设备与目标不一致，跳过排序")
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
    print("当前收藏 %d 条；顺序与按地区分组一致：%s" %
          (len(final), "是" if occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
