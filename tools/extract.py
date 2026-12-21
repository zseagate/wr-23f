#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 6 个 GitHub 项目抽取网络电台频道，统一为 JSONL。

schema: {"project","name","url","country","language","tags","bitrate","codec","homepage"}
"""
import json, os, re, sqlite3, sys, time, hashlib, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = os.path.join(ROOT, "repos")
OUT = os.path.join(ROOT, "lists")
os.makedirs(OUT, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"


def http_get(url, headers=None, timeout=25):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace"), r.geturl(), r.status, dict(r.headers)


def rec(project, name, url, country="", language="", tags="", bitrate=0, codec="", homepage=""):
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    url = str(url or "").strip()
    if not name or not url.lower().startswith(("http://", "https://")):
        return None
    if len(url) > 255:
        return None
    if len(name) > 47:
        name = name[:47]
    return {"project": project, "name": name, "url": url, "country": country,
            "language": language, "tags": tags, "bitrate": int(bitrate or 0),
            "codec": codec, "homepage": homepage}


def dump(project, rows):
    path = os.path.join(OUT, project + ".jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("%-12s %6d  -> %s" % (project, len(rows), path))
    return len(rows)


def netradio():
    src = open(os.path.join(REPOS, "NetRadio-main/Services/FallbackStations.cs"), encoding="utf-8").read()
    rows = []
    for m in re.finditer(r"Name\s*=\s*\"(.*?)\".*?StreamUrl\s*=\s*\"(https?://[^\"]+)\"", src, re.S):
        rows.append(rec("netradio", m.group(1), m.group(2), tags="fallback"))
    if not rows:
        for u in re.findall(r"\"(https?://[^\"]+)\"", src):
            rows.append(rec("netradio", u.rsplit("/", 1)[-1], u, tags="fallback"))
    return dump("netradio", rows)


def receiver():
    db = os.path.join(REPOS, "receiver-master/data/receiver/receiver.db")
    con = sqlite3.connect(db)
    rows = []
    q = "select name,country,languages_raw,tags_raw,streams_raw,homepage from stations"
    for name, country, langs, tags, streams, home in con.execute(q):
        for line in (streams or "").split(";"):
            parts = line.strip().split("|")
            if not parts or not parts[0].strip():
                continue
            br = parts[2] if len(parts) > 2 else "0"
            codec = parts[3] if len(parts) > 3 else ""
            r = rec("receiver", name, parts[0].strip(), country=country or "", language=langs or "",
                    tags=tags or "", bitrate=br, codec=codec, homepage=home or "")
            if r:
                rows.append(r)
    con.close()
    return dump("receiver", rows)


def mikepierce():
    d = os.path.join(REPOS, "internet-radio-streams-main")
    rows = []
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".m3u"):
            continue
        path = os.path.join(d, fn)
        if os.path.isdir(path):
            continue
        cur = None
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line.startswith("#EXTINF:"):
                cur = line.split(":", 1)[1].split(",", 1)[0].strip()
            elif line and not line.startswith("#"):
                r = rec("mikepierce", cur or fn[:-4], line, tags=fn[:-4])
                if r:
                    rows.append(r)
                cur = None
    return dump("mikepierce", rows)

SIGN_KEY = "f0fc4c668392f9f9a447e48584c214ee"
CNR_BASE = "https://ytmsout.radio.cn"
CNR_API = {"provinces": "/web/appProvince/list/all",
           "categories": "/web/appCategory/list/all",
           "stations": "/web/appBroadcast/list"}


def cnr_api(path, params=None, retries=3):
    data = dict(params or {})
    keys = sorted(data)
    query = "&".join("%s=%s" % (k, data[k]) for k in keys)
    stamp = int(time.time() * 1000)
    text = (query + "&" if query else "") + "timestamp=%d&key=%s" % (stamp, SIGN_KEY)
    sign = hashlib.md5(text.encode()).hexdigest().upper()
    url = CNR_BASE + path
    if keys:
        url += "?" + "&".join("%s=%s" % (k, urllib.parse.quote(str(data[k]))) for k in keys)
    h = {"Content-Type": "application/json", "equipmentId": "0000", "platformCode": "WEB",
         "timestamp": str(stamp), "sign": sign, "Referer": "https://www.radio.cn/",
         "User-Agent": "Mozilla/5.0 (compatible; MyGoMusic/1.0)"}
    for i in range(retries):
        try:
            body, _, _, _ = http_get(url, h, timeout=20)
            j = json.loads(body)
            if j.get("code") == 0:
                return j
        except Exception as e:
            if i == retries - 1:
                print("  api fail %s: %s" % (path, e))
            time.sleep(1.5 * (i + 1))
    return {}


def mygo():
    rows = []
    provs = cnr_api(CNR_API["provinces"]).get("data") or []
    cats = cnr_api(CNR_API["categories"]).get("data") or []
    seen = set()
    scopes = [("0", "全国")]
    for c in cats:
        scopes.append((str(c.get("id")), c.get("name", "")))
    for p in provs:
        scopes.append((str(p.get("provinceCode")), p.get("provinceName", "")))
    for code, label in scopes:
        j = cnr_api(CNR_API["stations"], {"categoryId": "0", "provinceCode": code})
        for st in (j.get("data") or []):
            cid = str(st.get("contentId") or st.get("id") or "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            name = st.get("title") or st.get("name") or ""
            for key in ("mp3PlayUrlLow", "playUrlLow", "mp3PlayUrlHigh", "playUrlMulti", "playUrl"):
                url = st.get(key)
                if not url:
                    continue
                r = rec("mygo-cnradio", name, url, country="CN", language="zh", tags=label,
                        codec="HLS" if ".m3u8" in url else "")
                if r:
                    r["contentId"] = cid
                    r["playKey"] = key
                    rows.append(r)
                break
        time.sleep(0.25)
    return dump("mygo-cnradio", rows)


def kainy():
    txt = open(os.path.join(REPOS, "kainy_radioinfo.js"), encoding="utf-8").read()
    m = re.search(r"var radio_info\s*=\s*new Array\((.*)\);?\s*$", txt, re.S)
    body = m.group(1) if m else txt
    rows = []
    pat = r"\[\s*\"([^\"]*)\"\s*,\s*\"([^\"]*)\"\s*,\s*\"([^\"]*)\"\s*,\s*\"([^\"]*)\"\s*,\s*\"?([^\",]*)\"?\s*,\s*(\d+)\s*\]"
    for mm in re.finditer(pat, body):
        name, res, logo, desc, cat, bg = mm.groups()
        if not res:
            continue
        url = res if res.startswith("http") else "http://" + res
        r = rec("kainy-radio", name, url, country="CN", tags=cat or "", homepage=desc)
        if r:
            rows.append(r)
    return dump("kainy-radio", rows)


def tingfm():
    dj = json.load(open(os.path.join(REPOS, "tingfm_data.json"), encoding="utf-8"))
    fm = dj.get("fmdata", {})
    items = []
    for area, regs in fm.items():
        for reg, stations in regs.items():
            for title, meta in stations.items():
                sid = str(meta.get("id", ""))
                if sid:
                    items.append((area, reg, title, sid))
    rows = []
    for area, reg, title, sid in items:
        try:
            body, _, _, _ = http_get("https://tingfm.net/wp-json/query/wndt_streams?post_id=%s&in_web=true" % sid, timeout=15)
            j = json.loads(body)
            streams = ((j.get("data") or {}).get("streams")) or []
            for s in streams:
                r = rec("tingfm-radio", title, s.get("url"), country="CN",
                        tags=area + "/" + reg, codec=(s.get("type") or "").upper())
                if r:
                    r["tingfmId"] = sid
                    rows.append(r)
                break
        except Exception as e:
            print("  tingfm id=%s fail: %s" % (sid, e))
    return dump("tingfm-radio", rows)


if __name__ == "__main__":
    which = sys.argv[1:] or ["netradio", "receiver", "mikepierce", "mygo", "kainy", "tingfm"]
    fns = {"netradio": netradio, "receiver": receiver, "mikepierce": mikepierce,
           "mygo": mygo, "kainy": kainy, "tingfm": tingfm}
    for k in which:
        try:
            fns[k]()
        except Exception as e:
            print("%-12s FAILED: %s" % (k, e))
