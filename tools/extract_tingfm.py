#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取 tingfm-radio 的实时流地址。

直连 https://tingfm.net/wp-json/query/wndt_streams 会被按 IP 封禁
（返回 "Too Many Requests. Blocked By IP"），因此这里走 r.jina.ai 代理，
源站看到的是代理的出口 IP。代理响应带 Markdown 包裹，需要剥掉前缀。
"""
import json, os, re, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = os.path.join(ROOT, "repos")
OUT = os.path.join(ROOT, "lists")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
DIRECT = "https://tingfm.net/wp-json/query/wndt_streams?post_id=%s&in_web=true"
PROXY = "https://r.jina.ai/" + DIRECT

PREFIX_RE = re.compile(r"^.*?Markdown Content:\s*", re.S)


def clean(text):
    m = PREFIX_RE.match(text)
    if m:
        text = text[m.end():]
    return text.strip()


def fetch(sid):
    for attempt in range(3):
        try:
            req = urllib.request.Request(PROXY % sid, headers={"User-Agent": UA,
                                                             "Accept": "text/plain"})
            with urllib.request.urlopen(req, timeout=40) as r:
                body = clean(r.read().decode("utf-8", "replace"))
            j = json.loads(body)
            data = j.get("data") or {}
            streams = data.get("streams") or []
            for s in streams:
                u = s.get("url")
                if u:
                    return {"id": sid, "url": u, "type": s.get("type") or "",
                            "prio": s.get("priority") or 0, "exp": data.get("exp")}, False
            return {"id": sid, "url": "", "type": "", "err": "no streams"}, False
        except Exception as e:
            if attempt == 2:
                return {"id": sid, "url": "", "type": "",
                        "err": "%s:%s" % (type(e).__name__, str(e)[:60])}, False
            time.sleep(2 + attempt * 3)
    return {"id": sid, "url": "", "type": "", "err": "retry"}, False


def main():
    dj = json.load(open(os.path.join(REPOS, "tingfm_data.json"), encoding="utf-8"))
    fm = dj.get("fmdata", {})
    items = []
    for area, regs in fm.items():
        for reg, stations in regs.items():
            for title, meta in stations.items():
                sid = str(meta.get("id", ""))
                if sid:
                    items.append((area, reg, title, sid))
    print("data.json 台数 %d" % len(items))

    rows = []
    t0 = time.time()
    fails = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, pair in enumerate(ex.map(lambda x: fetch(x[3]), items), 1):
            res, _ = pair
            it = items[i - 1]
            area, reg, title, sid = it
            if res.get("url"):
                rows.append({
                    "project": "tingfm-radio", "name": title[:47], "url": res["url"][:255],
                    "country": "CN", "language": "zh", "tags": area + "/" + reg,
                    "bitrate": 0, "codec": (res.get("type") or "").upper(),
                    "homepage": "https://tingfm.net/radio/%s" % sid,
                    "tingfmId": sid,
                    "m3u8": res["url"].lower().split("?")[0].endswith(".m3u8")})
            else:
                fails += 1
            if i % 100 == 0:
                print("  %d/%d (%.0fs) ok=%d fail=%d" % (i, len(items), time.time() - t0, len(rows), fails))
    out = os.path.join(OUT, "tingfm-radio.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("tingfm-radio: %d/%d -> %s" % (len(rows), len(items), out))


if __name__ == "__main__":
    main()
