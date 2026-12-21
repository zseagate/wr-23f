#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把频道写入 WR-23F 设备的收藏列表。

用到固件自身的接口（与网页"添加频道"同一路径）：
  POST addCh.cgi?EX=0   chName / chUrl / chCountry / chGenre
  GET  delCh.cgi?CI=<收藏索引>

用法:
  python3 tools/import_to_wr23f.py --list lists/validated.jsonl --apply
  python3 tools/import_to_wr23f.py --list ... --max 20 --dry-run
"""
import argparse, os, json, os, re, sys, time, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE
UA = "Mozilla/5.0"


def get(path, timeout=8):
    req = urllib.request.Request(DEVICE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def post(path, data, timeout=8):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(DEVICE + path, data=body,
                                 headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def load_cg():
    """从 get_CG.php 解析国家/类型下拉框取值。"""
    txt = get("/php/get_CG.php")
    countries, genres = {}, {}
    mc = re.search(r"mCountryList\s*=\s*\[(.*?)\]\s*;", txt, re.S)
    if mc:
        for mm in re.finditer(r"\[(\d+),(\d+),(-?\d+),(-?\d+),'([^']*)'\]", mc.group(1)):
            countries[mm.group(5)] = "%s;%s;%s" % (mm.group(2), mm.group(3), mm.group(4))
    mg = re.search(r"mGenreList\s*=\s*\[(.*?)\]\s*;", txt, re.S)
    if mg:
        for mm in re.finditer(r"\[(\d+),(-?\d+),'([^']*)'\]", mg.group(1)):
            genres[mm.group(3).strip()] = "%s;%s" % (mm.group(1), mm.group(2))
    return countries, genres


CN_COUNTRY = {"China": "2;6;-1"}
GENRE_MAP = [("新闻", "1;7"), ("资讯", "1;7"), ("交通", "1;11"), ("音乐", "2;-1"),
             ("爵士", "1;4"), ("古典", "1;4"), ("体育", "1;9"), ("教育", "1;5"),
             ("宗教", "1;8"), ("娱乐", "1;6"), ("儿童", "1;2"), ("财经", "1;80")]


def pick_country(name, countries):
    if name in countries:
        return countries[name]
    for k, v in CN_COUNTRY.items():
        if k.lower() == str(name).lower():
            return v
    return "2;6;-1"          # 默认：中国


def pick_genre(tags, genres):
    t = (tags or "").lower()
    for key, val in GENRE_MAP:
        if key.lower() in t:
            return val
    for k, v in genres.items():
        if k and k in (tags or ""):
            return v
    return "1;7"


def device_list():
    """读取设备当前收藏（名称, url, 索引）。"""
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r"myFavChannelList\.push\(\[\"(.*?)\",\"(.*?)\",(\d)", t):
            idx = len(rows)
            rows.append({"index": idx, "name": mm.group(1),
                         "url": mm.group(2).replace("&", "&"), "skytune": mm.group(3) == "1"})
    return rows


BAD_EXT = (".opus", ".ogg", ".flac", ".wma", ".aiff")
BAD_CT = ("audio/ogg", "audio/flac", "audio/x-wav", "application/ogg")


def device_safe(r, allow_ogg=False):
    """ESP32 固件只稳吃 MP3 / AAC / HLS；排除 ogg/opus/flac 等。"""
    u = r["url"].lower().split("?")[0]
    if not allow_ogg and (u.endswith(BAD_EXT) or r.get("ct", "").startswith(BAD_CT)):
        return False
    if r.get("ct") == "audio/ogg":
        return False
    return True


def clean_name(n, url):
    n = re.sub(r"^\s*-?\d+\s*$", "", (n or "").strip())
    if not n or n in ("-1", "0"):
        n = re.sub(r"^https?://", "", url).split("/")[0]
    # 固件按字节限制（47 字节），按字符切会超
    while len(n.encode("utf-8")) > 47:
        n = n[:-1]
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", default=os.path.join(ROOT, "lists/validated.jsonl"))
    ap.add_argument("--max", type=int, default=0, help="最多导入多少个，0=不限")
    ap.add_argument("--max-kbps", type=int, default=128)
    ap.add_argument("--apply", action="store_true", help="真正写入设备（默认只演练）")
    ap.add_argument("--allow-ogg", action="store_true")
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(args.list, encoding="utf-8") if l.strip()]
    rows = [r for r in rows if r.get("probe") == "ok"]
    rows = [r for r in rows if not r.get("kbps") or r["kbps"] <= args.max_kbps]
    rows = [r for r in rows if device_safe(r, args.allow_ogg)]
    for r in rows:
        r["name"] = clean_name(r.get("name"), r["url"])
    # 优先 MP3（兼容性最好），其次 AAC/HLS；同组内码率从高到低
    def rank(r):
        u = r["url"].lower().split("?")[0]
        mp3 = 0 if (u.endswith(".mp3") or "mpeg" in r.get("ct", "")) else 1
        return (mp3, -int(r.get("kbps") or 0), r["name"])
    rows.sort(key=rank)

    cur = device_list()
    have = {r["url"] for r in cur}
    cur_names = {r["name"] for r in cur}
    todo = []
    for r in rows:
        if r["url"] in have:
            continue
        if r["name"] in cur_names:
            continue
        todo.append(r)
        cur_names.add(r["name"])
    if args.max:
        todo = todo[:args.max]

    print("设备现有收藏 %d 条；候选 %d 条（可导入 %d 条）" % (len(cur), len(rows), len(todo)))
    countries, genres = load_cg()
    for i, r in enumerate(todo[:200]):
        cc = pick_country(r.get("country"), countries)
        gc = pick_genre(r.get("tags"), genres)
        print("  [%3d] %-44s %-22s %s" % (i + 1, r["name"][:44], r.get("country", "")[:22], r["url"][:70]))
    if not args.apply:
        print("\n(演练模式，未写入设备；加 --apply 执行)")
        return
    ok = 0
    for r in todo:
        try:
            post("/addCh.cgi?EX=0", {"chName": r["name"], "chUrl": r["url"],
                                     "chCountry": pick_country(r.get("country"), countries),
                                     "chGenre": pick_genre(r.get("tags"), genres)})
            ok += 1
            time.sleep(0.25)
        except Exception as e:
            print("  add failed %s: %s" % (r["name"], e))
    print("已写入 %d 条" % ok)


if __name__ == "__main__":
    main()
