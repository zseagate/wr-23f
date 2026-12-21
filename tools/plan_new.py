#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成"新增到 WR-23F"的候选频道清单（不写入设备）。

在 6 个项目的可用列表里，挑出设备上还没有、且最适合 ESP32 固件的频道：
  - 实测可用（probe == ok）
  - 排除 ogg/opus/flac 等固件不支持的容器
  - 码率尽量 <= 128 kbps（设备到局域网的实测吞吐只有约 200 kbps）
  - 名称去重、URL 去重
  - 中文台优先（按来源项目的 tags/country 判断）

用法:
  python3 tools/plan_new.py              # 输出 plans/new-channels.{m3u,csv,json}
  python3 tools/plan_new.py --count 30   # 只取前 30 条
"""
import argparse, collections, csv, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
PLANS = os.path.join(ROOT, "plans")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import device_list  # noqa: E402

BAD_EXT = (".opus", ".ogg", ".flac", ".wma", ".aiff")
BAD_CT = ("audio/ogg", "audio/flac", "audio/x-wav", "application/ogg")


def trim_name(n, url):
    n = (n or "").strip()
    if not n or n in ("-1", "0"):
        n = url.split("//")[-1].split("/")[0]
    while len(n.encode("utf-8")) > 47:
        n = n[:-1]
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--max-kbps", type=int, default=128)
    args = ap.parse_args()
    os.makedirs(PLANS, exist_ok=True)

    dev = device_list()
    have_url = {r["url"] for r in dev}
    have_name = {r["name"] for r in dev}
    print("设备现有 %d 条收藏" % len(dev))

    pool = [json.loads(l) for l in open(os.path.join(LISTS, "validated.jsonl"), encoding="utf-8")]
    pool = [r for r in pool if r.get("probe") == "ok"]

    cand, seen_url, seen_name = [], set(), set()
    for r in pool:
        u = r["url"].lower().split("?")[0]
        if u.endswith(BAD_EXT) or r.get("ct", "").startswith(BAD_CT):
            continue
        if r["url"] in have_url or r["url"] in seen_url:
            continue
        n = trim_name(r.get("name"), r["url"])
        if not n or n in have_name or n in seen_name:
            continue
        seen_url.add(r["url"])
        seen_name.add(n)
        br = r.get("bitrate") or r.get("kbps") or 0
        r["name"] = n
        r["_br"] = int(br)
        cand.append(r)

    # 中文台优先 -> 低码率 -> MP3 优先
    def is_cn(r):
        if r.get("country") in ("China", "CN", "Hong Kong", "Taiwan", "Macau"):
            return 0
        if r.get("language", "").lower().startswith("zh"):
            return 0
        if r.get("project") in ("mygo-cnradio", "kainy-radio", "tingfm-radio"):
            return 0
        return 1

    def fmt(r):
        u = r["url"].lower().split("?")[0]
        return 0 if u.endswith(".mp3") else (1 if u.endswith(".aac") else 2)

    cand.sort(key=lambda r: (is_cn(r), fmt(r), r["_br"] if r["_br"] else 999, r["name"]))
    if args.max_kbps:
        low = [r for r in cand if 0 < r["_br"] <= args.max_kbps]
        rest = [r for r in cand if not (0 < r["_br"] <= args.max_kbps)]
        cand = low + rest
    if args.count:
        cand = cand[:args.count]

    for r in cand:
        r.pop("_br", None)
    json_path = os.path.join(PLANS, "new-channels.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(cand, f, ensure_ascii=False, indent=2)
    with open(os.path.join(PLANS, "new-channels.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for r in cand:
            f.write("#EXTINF:-1,%s\n%s\n" % (r["name"], r["url"]))
    cols = ["name", "url", "project", "country", "language", "tags", "bitrate", "codec", "kbps", "ct"]
    with open(os.path.join(PLANS, "new-channels.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in cand:
            w.writerow(r)

    print("候选 %d 条，来源分布：%s" % (len(cand), collections.Counter(r["project"] for r in cand).most_common()))
    for r in cand[:25]:
        print("  %-42s %-14s %-5s %-12s %s" %
              (r["name"][:42], r["project"], r.get("bitrate", 0), r.get("ct", "")[:12], r["url"][:66]))
    print("\n-> %s" % json_path)


if __name__ == "__main__":
    main()
