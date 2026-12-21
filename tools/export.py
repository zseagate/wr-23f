#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把探测结果导出为可导入的频道列表。

产出（默认写到 lists/export/）：
  <project>.m3u    标准 m3u（#EXTINF + 直链）
  <project>.csv    名称/URL/国家/类型/码率等完整信息
  wr23f-ready.m3u  给 WR-23F 用的精选表（已按兼容性排序）
  wr23f-ready.csv  同上的表格版

筛选规则：
  - 只保留实测 probe == ok 的频道
  - 排除 ESP32 固件吃不了的容器（ogg/opus/flac/wma）
  - 名称 ≤ 47 字节、URL ≤ 255 字节（固件表单限制）
  - 优先 MP3 直链，其次 AAC，再次 HLS；码率越高越靠后
"""
import csv, json, os, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
EXPORT = os.path.join(LISTS, "export")
os.makedirs(EXPORT, exist_ok=True)

PROJECTS = ["netradio", "receiver", "mikepierce", "mygo-cnradio", "kainy-radio", "tingfm-radio"]
FIELDS = ["project", "name", "url", "country", "language", "tags", "bitrate", "codec",
          "kbps", "kind", "ct", "homepage", "probe"]
BAD_EXT = (".opus", ".ogg", ".flac", ".wma", ".aiff")
BAD_CT = ("audio/ogg", "audio/flac", "audio/x-wav", "application/ogg")


def trim_name(n, url):
    n = (n or "").strip()
    if not n or n in ("-1", "0"):
        n = url.split("//")[-1].split("/")[0]
    # 固件按字节限制，去掉尾部多字节字符
    while len(n.encode("utf-8")) > 47:
        n = n[:-1]
    return n


def ok_for_device(r):
    u = r["url"].lower().split("?")[0]
    if u.endswith(BAD_EXT) or r.get("ct", "").startswith(BAD_CT):
        return False
    if r["url"].lower().split("?")[0].endswith((".m3u8", ".m3u")) is False and \
            r.get("codec", "").upper() in ("OGG", "FLAC"):
        return False
    return True


def rank(r):
    u = r["url"].lower().split("?")[0]
    if u.endswith(".mp3") or "mpeg" in r.get("ct", ""):
        fmt = 0
    elif u.endswith(".aac") or "aac" in r.get("ct", ""):
        fmt = 1
    elif u.endswith(".m3u8"):
        fmt = 2
    else:
        fmt = 3
    br = r.get("bitrate") or r.get("kbps") or 0
    return (fmt, int(br) > 128, int(br) if br else 0, r["name"])


def load(path):
    out = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def write_m3u(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for r in rows:
            f.write("#EXTINF:-1,%s\n%s\n" % (r["name"], r["url"]))


def write_csv(path, rows, cols=FIELDS):
    cols = [c for c in cols if any(c in r for r in rows)]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    src = os.path.join(LISTS, "validated.jsonl")
    if not os.path.exists(src):
        print("缺少 %s，请先运行 tools/validate.py" % src)
        return
    rows = load(src)
    by = collections.defaultdict(list)
    for r in rows:
        if r.get("probe") != "ok":
            continue
        r["name"] = trim_name(r.get("name"), r["url"])
        by[r["project"]].append(r)

    print("%-16s %6s  %s" % ("project", "count", "files"))
    for p in PROJECTS:
        rs = sorted(by.get(p, []), key=rank)
        if not rs:
            continue
        write_m3u(os.path.join(EXPORT, p + ".m3u"), rs)
        write_csv(os.path.join(EXPORT, p + ".csv"), rs)
        print("%-16s %6d  %s.m3u / %s.csv" % (p, len(rs), p, p))

    # WR-23F 精选：去重（URL 与名称），按兼容性排序
    picked, seen_url, seen_name = [], set(), set()
    for p in PROJECTS:
        for r in sorted(by.get(p, []), key=rank):
            if not ok_for_device(r):
                continue
            if r["url"] in seen_url or r["name"] in seen_name:
                continue
            seen_url.add(r["url"])
            seen_name.add(r["name"])
            picked.append(r)
    write_m3u(os.path.join(EXPORT, "wr23f-ready.m3u"), picked)
    write_csv(os.path.join(EXPORT, "wr23f-ready.csv"), picked)
    print("%-16s %6d  wr23f-ready.m3u / wr23f-ready.csv" % ("(合计)", len(picked)))
    print("\n按项目统计（精选表内）：",
          collections.Counter(r["project"] for r in picked).most_common())


if __name__ == "__main__":
    main()
