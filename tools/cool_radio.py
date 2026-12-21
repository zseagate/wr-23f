#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析 COOL Radio 公开订阅，生成 WR-23F 候选并探活。

订阅: https://cooltv.top/radio_public.json （需浏览器 UA + Referer，否则 403）
说明:
  - stream_url 用 ; 分隔多线路；以 / 开头的是 cooltv.top 中转（/api/stream、/proxy、/tv/...）
  - 中转线路需要 UA+Referer，设备无法携带 -> 403，只保留非 cooltv.top 的直链
  - 按 country=中国 取台，排除设备已有同名台，按「直链 MP3 优先」选线路
  - 自适应探活复用 validate.probe（HLS 慢启动台加倍重试）

用法:
  python3 tools/cool_radio.py                 # 解析 + 探活（缓存结果）
  python3 tools/cool_radio.py --refresh       # 重新下载订阅
  python3 tools/cool_radio.py --region 中国   # 其他 country
"""
import argparse, json, os, re, sys, time, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe as vprobe     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
CACHE = "/tmp/opencode/cool_radio.json"
URL = "https://cooltv.top/radio_public.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"


def download(path=CACHE):
    req = urllib.request.Request(URL, headers={"User-Agent": UA, "Referer": "https://cooltv.top/"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)
    return path


def load_cool(path=CACHE):
    if not os.path.exists(path):
        download(path)
    return json.load(open(path, encoding="utf-8"))


def expand_lines(x):
    out = []
    for u in (x.get("stream_url") or "").split(";"):
        u = u.strip()
        if not u:
            continue
        if u.startswith("/"):
            u = "https://cooltv.top" + u
        out.append(u)
    return out


def is_cooltv(u):
    return "cooltv.top" in u


def pick_direct(x):
    """选一条设备可用的直链：MP3 直链 > 非 cooltv 的 m3u8/其他。"""
    ls = [u for u in expand_lines(x) if u.startswith("http") and not is_cooltv(u)]
    if not ls:
        return None, []
    def rank(u):
        l = u.lower()
        if ".mp3" in l or "64k" in l:
            return 0
        if ".m3u8" in l:
            return 1
        return 2
    ls.sort(key=rank)
    return ls[0], ls


def device_names():
    p = os.path.join(LISTS, "device-current.json")
    if not os.path.exists(p):
        return set()
    return {r["name"] for r in json.load(open(p, encoding="utf-8"))}


def base_seconds(name, url, default=15):
    u = url.lower()
    if any(h in u for h in ("bbci.co.uk", "myalicdn.com", "akamaized.net", "akamaihd.net")) \
            or any(k in name for k in ("BBC", "CCTV", "香港电台", "RTHK", "SBS")):
        return max(default, 30)
    return default


def probe_one(item, cap=60):
    name, url = item["name"], item["url"]
    w = base_seconds(name, url)
    p = vprobe(url, seconds=w)
    tries = 0
    while p.get("status") in ("silent", "buffering") and w < cap and tries < 3:
        tries += 1
        w = min(w * 2, cap)
        time.sleep(0.5)
        p = vprobe(url, seconds=w)
    p["window"] = w
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--region", default="中国", help="country 字段，默认 中国")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if args.refresh or not os.path.exists(CACHE):
        download()
    d = load_cool()
    print("COOL Radio update=%s total=%s" % (d.get("update_time"), d.get("total")))
    data = d["data"]
    dev = device_names()
    items = []
    seen = set()
    skipped_wrap = 0
    skipped_dev = 0
    for x in data:
        if x.get("country") != args.region:
            continue
        if x["name"] in dev:
            skipped_dev += 1
            continue
        url, allu = pick_direct(x)
        if not url:
            skipped_wrap += 1
            continue
        key = (x["name"], url)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "name": x["name"], "url": url, "all_direct": allu,
            "location": x.get("location") or "", "category": x.get("category") or "",
            "hq": x.get("hq"), "sid": x.get("sid"), "source": "cool_radio",
        })
    if args.limit:
        items = items[:args.limit]
    print("region=%s 候选 %d（跳过设备同名 %d，仅 cooltv 中转 %d）"
          % (args.region, len(items), skipped_dev, skipped_wrap))

    t0 = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for it, p in zip(items, ex.map(probe_one, items)):
            row = dict(it)
            row.update({k: p.get(k) for k in ("status", "ct", "kbps", "kind", "err", "bytes", "window", "expanded")})
            results.append(row)
    alive = [r for r in results if r["status"] == "ok"]
    print("探活完成 %.1f 分钟：%d / %d 存活" % ((time.time() - t0) / 60, len(alive), len(results)))
    print("存活分类：", Counter(r["kind"] for r in alive).most_common())
    print("存活地区：", Counter(r["location"] for r in alive).most_common(20))
    print("存活类别：", Counter(r["category"] for r in alive).most_common(15))

    out = os.path.join(LISTS, "cool-%s-probed.jsonl" % ("cn" if args.region == "中国" else args.region))
    with open(out, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("结果 ->", out)
    print("\n存活直链 MP3（前 40）：")
    for r in [r for r in alive if r["kind"] != "hls"][:40]:
        print("  %-26s %-6s %-6s %5skbps %s" % (r["name"][:26], r["location"], r["category"][:6],
                                                 r.get("kbps") or 0, r["url"][:70]))


if __name__ == "__main__":
    main()
