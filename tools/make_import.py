#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为每个项目生成"可直接导入 WR-23F"的频道文件。

输出目录 lists/import/<序号>-<项目>/
  channels.m3u   标准 m3u（给支持 m3u 导入的播放器）
  channels.csv   名称/URL 表格（人工核对用）
  add-to-wr23f.sh  一键写入设备的 shell 脚本（逐条 POST addCh.cgi）

筛选：实测可用 + 固件支持（MP3/AAC/HLS）+ 名称/URL 长度合规 + 去重。
"""
import json, os, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
OUT = os.path.join(LISTS, "import")
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE

PROJECTS = [
    (1, "netradio", "OPEN96/NetRadio"),
    (2, "receiver", "meehow/receiver"),
    (3, "mikepierce", "mikepierce/internet-radio-streams"),
    (4, "mygo-cnradio", "andy8401/mygo-music-cnradio"),
    (5, "kainy-radio", "kainy/radio"),
    (6, "tingfm-radio", "EchoMusic-org/tingfm-radio"),
]
BAD_EXT = (".opus", ".ogg", ".flac", ".wma", ".aiff")
BAD_CT = ("audio/ogg", "audio/flac", "audio/x-wav", "application/ogg")


def trim_name(n, url):
    n = (n or "").strip()
    if not n or n in ("-1", "0"):
        n = url.split("//")[-1].split("/")[0]
    while len(n.encode("utf-8")) > 47:
        n = n[:-1]
    return n


def fmt_rank(r):
    u = r["url"].lower().split("?")[0]
    if u.endswith(".mp3") or "mpeg" in r.get("ct", ""):
        return 0
    if u.endswith(".aac"):
        return 1
    if u.endswith(".m3u8"):
        return 2
    return 3


SH_TEMPLATE = r'''#!/bin/sh
# 逐条把本目录 channels.m3u 写入 WR-23F (@DEVICE@)
#
# 用法:
#   sh add-to-wr23f.sh              # 尽可能写满到 150 条上限
#   sh add-to-wr23f.sh 20           # 本次最多写 20 条
#   sh add-to-wr23f.sh 20 100       # 从第 101 条开始，最多写 20 条
#   DRY_RUN=1 sh add-to-wr23f.sh 20  # 只打印要写什么，不真的写
#
# 设备收藏上限 150 条；脚本先读设备现有条数，自动扣掉剩余额度。
DEVICE="@DEVICE@"
M3U="$(dirname "$0")/channels.m3u"
MAX=${1:-999}
SKIP=${2:-0}
LIMIT=150

cur=$(curl -s --max-time 8 "$DEVICE/php/favList.php?PG=0" \
      | grep -o 'total:[0-9]*' | head -1 | cut -d: -f2)
[ -z "$cur" ] && cur=0
room=$((LIMIT - cur))
if [ "$room" -le 0 ]; then
  echo "设备收藏已满（$cur/$LIMIT），先删几条再写"
  exit 1
fi
[ "$MAX" -gt "$room" ] && MAX=$room
echo "设备现有 $cur 条，本次最多写 $MAX 条（上限 $LIMIT）"

i=0
n=0
while IFS= read -r line; do
  url=""
  case "$line" in
    "#EXTINF:"*) name="${line#*,}" ;;
    http://*|https://*) url="$line" ;;
    *) continue ;;
  esac
  [ -z "$url" ] && continue
  n=$((n+1))
  [ "$n" -le "$SKIP" ] && continue
  i=$((i+1))
  if [ -n "$DRY_RUN" ]; then
    echo "[dry] $name -> $url"
  else
    curl -s -o /dev/null --max-time 10 -X POST "$DEVICE/addCh.cgi?EX=0" \
      --data-urlencode "chName=$name" \
      --data-urlencode "chUrl=$url" \
      --data-urlencode "chCountry=2;6;-1" \
      --data-urlencode "chGenre=1;7"
    sleep 0.3
  fi
  [ "$i" -ge "$MAX" ] && break
done < "$M3U"
echo "已提交 $i 条"
'''


def main():
    os.makedirs(OUT, exist_ok=True)
    validated = {}
    for line in open(os.path.join(LISTS, "validated.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        if r.get("probe") == "ok":
            validated.setdefault(r["project"], []).append(r)

    # tingfm / kainy 单独文件（未合并进 validated.jsonl 时也读得到）
    for p in ("tingfm-radio", "kainy-radio"):
        fp = os.path.join(LISTS, p + ".jsonl")
        if os.path.exists(fp) and p not in validated:
            extra = []
            for line in open(fp, encoding="utf-8"):
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("probe") == "ok":      # 只收已实测通过的
                    extra.append(r)
            if extra:
                validated[p] = extra

    print("%-4s %-16s %8s  %s" % ("#", "project", "count", "dir"))
    for idx, proj, repo in PROJECTS:
        rows = validated.get(proj, [])
        keep, su, sn = [], set(), set()
        for r in rows:
            u = r["url"].lower().split("?")[0]
            if u.endswith(BAD_EXT) or r.get("ct", "").startswith(BAD_CT):
                continue
            n = trim_name(r.get("name"), r["url"])
            if not n or n in sn or r["url"] in su:
                continue
            su.add(r["url"])
            sn.add(n)
            r["name"] = n
            keep.append(r)
        keep.sort(key=lambda r: (fmt_rank(r), int(r.get("bitrate") or r.get("kbps") or 0), r["name"]))

        d = os.path.join(OUT, "%d-%s" % (idx, proj))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "channels.m3u"), "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for r in keep:
                f.write("#EXTINF:-1,%s\n%s\n" % (r["name"], r["url"]))
        import csv
        cols = ["name", "url", "country", "language", "tags", "bitrate", "codec", "kbps", "ct", "homepage"]
        with open(os.path.join(d, "channels.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in keep:
                w.writerow(r)
        # 设备写入脚本
        sh = os.path.join(d, "add-to-wr23f.sh")
        with open(sh, "w", encoding="utf-8") as f:
            f.write(SH_TEMPLATE.replace("@DEVICE@", DEVICE))
        os.chmod(sh, 0o755)
        print("%-4d %-16s %8d  %s" % (idx, proj, len(keep), d))


if __name__ == "__main__":
    main()
