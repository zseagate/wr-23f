#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测频道流是否可用，并估算码率；输出 validated.jsonl / failed.jsonl。

判定规则（面向 WR-23F / ESP32 固件）：
  ok      : 能在 8 秒内持续吐字节，且容器/编码受支持
  bitrate : 实测 kbps（用于挑选 <=128k 的台）
"""
import json, os, re, socket, ssl, sys, time, urllib.request, urllib.error
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
SUPPORTED_CT = ("audio/", "application/vnd.apple.mpegurl", "application/x-mpegurl", "video/mpegurl")


PLAYLIST_EXT = (".asx", ".pls", ".ram", ".xspf", ".m3u")
STREAM_RE = re.compile(r"https?://[^\s\"'<>\\]+", re.I)


def extract_playlist(text, base):
    """从 asx/pls/m3u/xml 文本里抽出候选真实流地址。"""
    cands = []
    low = text.lower()
    if "<ref" in low or "<asx" in low:
        for m in re.finditer(r"href=[\"']([^\"']+)[\"']", text, re.I):
            cands.append(m.group(1))
    if "file1=" in low or low.startswith("[playlist]"):
        for m in re.finditer(r"file\d*=(.+)", text, re.I):
            cands.append(m.group(1).strip())
    if "#EXTM3U" in text:
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                cands.append(line)
    if not cands:
        for m in STREAM_RE.finditer(text):
            u = m.group(0)
            if re.search(r"\.(html?|php|aspx?|jsp|css|js|png|jpg|ico|xml)(\?|$)", u, re.I):
                continue
            if not re.search(r"\.(mp3|aac|aacp|m3u8|m3u|pls|asx|ts|flv)(\?|$)|icecast|shoutcast|/live|/stream|radio", u, re.I):
                continue
            cands.append(u)
    out = []
    for c in cands[:6]:
        c = c.strip().strip("'\"")
        if not c.lower().startswith("http"):
            c = urljoin(base, c)
        if c not in out:
            out.append(c)
    return out


def probe(url, seconds=8.0):
    """返回 (status, info)"""
    out = {"status": "fail", "ct": "", "kbps": 0, "bytes": 0, "err": "", "kind": ""}
    if ".m3u8" in url.lower():
        return probe_hls(url, out)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*",
                                                  "Range": "bytes=0-262143"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=8) as r:
            out["ct"] = (r.headers.get("Content-Type") or "").split(";")[0].strip()
            out["code"] = r.getcode()
            final = r.geturl()
            head = r.read(4096)
            data = b""
            while time.time() - t0 < seconds:
                chunk = r.read(8192)
                if not chunk:
                    break
                data += chunk
                if len(data) > 1048576:
                    break
        dt = max(time.time() - t0, 0.05)
        out["bytes"] = len(data)
        out["kbps"] = int(len(data) * 8 / dt / 1000)
        out["kind"] = "icecast/shoutcast"
        looks_playlist = url.lower().split("?")[0].endswith(PLAYLIST_EXT)
        text_head = head.decode("utf-8", "replace")
        low_head = text_head.lower()
        is_pl = (looks_playlist or "<asx" in low_head or "<ref href" in low_head
                 or low_head.strip().startswith("[playlist]") or "#extm3u" in low_head)
        if is_pl:
            # 这是播放列表，展开后重探真实流
            cands = extract_playlist((text_head + data.decode("utf-8", "replace")), final)
            out["kind"] = "playlist"
            out["expanded"] = cands
            for c in cands:
                sub = probe(c, seconds=6)
                if sub["status"] == "ok":
                    sub["kind"] = "playlist->" + (sub.get("kind") or "stream")
                    sub["expanded"] = cands
                    return sub
            out["status"] = "playlist-dead"
            out["err"] = "playlist ok, %d inner urls all dead" % len(cands)
            return out
        if out["bytes"] < 8192:
            out["status"] = "silent"
        elif out["ct"] and out["ct"].startswith(("text/", "application/json", "application/xml")):
            out["status"] = "not-audio"
        else:
            out["status"] = "ok"
    except urllib.error.HTTPError as e:
        out["err"] = "HTTP %d" % e.code
        out["code"] = e.code
    except Exception as e:
        out["err"] = type(e).__name__ + ":" + str(e)[:80]
    return out


def probe_hls(url, out):
    try:
        t0 = time.time()
        segs, base, txt = fetch_playlist(url, depth=0)
        out["ct"] = "m3u8"
        if not segs:
            out["status"] = "bad-m3u8"
            out["err"] = "no segment"
            return out
        bw = re.findall(r"BANDWIDTH=(\d+)", txt)
        total = 0
        deadline = t0 + 6
        for seg in segs[:8]:
            if time.time() > deadline:
                break
            surl = seg if seg.startswith("http") else urljoin(base, seg)
            try:
                req2 = urllib.request.Request(surl, headers={"User-Agent": UA})
                with urllib.request.urlopen(req2, timeout=12) as r2:
                    data = r2.read(262144)
                if data[:7] == b"#EXTM3U":
                    continue                     # 仍是子清单，换下一个
                total += len(data)
            except Exception:
                continue
        out["bytes"] = total
        dt = max(time.time() - t0, 0.05)
        out["kind"] = "hls"
        if bw:
            out["kbps"] = int(min(int(bw[0]) // 1000, max(int(bw[0]) // 1000, total * 8 / dt / 1000)))
            out["kbps"] = int(bw[0]) // 1000
            out["bw_src"] = "playlist"
        else:
            out["kbps"] = int(total * 8 / dt / 1000)
        if total > 1024:
            out["status"] = "ok"
        elif out.get("err"):
            out["status"] = "hls-seg-fail"
        else:
            out["status"] = "silent"
    except urllib.error.HTTPError as e:
        out["err"] = "HTTP %d" % e.code
    except Exception as e:
        out["err"] = type(e).__name__ + ":" + str(e)[:80]
    return out


def fetch_playlist(url, depth=0):
    """返回 (媒体分片列表, 实际播放列表 URL, 清单文本)。支持 master -> media 两级清单。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=8) as r:
        txt = r.read(65536).decode("utf-8", "replace")
        final = r.geturl()
    lines = [l.strip() for l in txt.splitlines() if l.strip() and not l.strip().startswith("#")]
    if depth < 2 and lines:
        first = lines[0]
        if first.endswith(".m3u8") or "playlist" in first.lower():
            absu = first if first.startswith("http") else urljoin(final, first)
            try:
                sub_segs, sub_base, sub_txt = fetch_playlist(absu, depth + 1)
                if sub_segs:
                    return sub_segs, sub_base, sub_txt
            except Exception:
                pass
    return lines, final, txt


def check(row):
    p = probe(row["url"])
    row = dict(row)
    row.update({"probe": p["status"], "ct": p["ct"], "kbps": p["kbps"],
                "kind": p["kind"], "err": p["err"]})
    return row


def main(files, workers=24, limit=None, append=False):
    groups = []
    for fn in files:
        path = fn if os.path.sep in fn else os.path.join(LISTS, fn + ".jsonl")
        if not path.endswith(".jsonl"):
            path += ".jsonl"
        rows = []
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        if limit:
            rows = rows[:limit]
        groups.append((os.path.basename(path)[:-6], rows))
    total = sum(len(r) for _, r in groups)
    print("probing %d urls with %d workers ..." % (total, workers))
    allres = []
    for name, rows in groups:
        if not rows:
            continue
        t0 = time.time()
        res = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for i, r in enumerate(ex.map(check, rows), 1):
                res.append(r)
        ok = [r for r in res if r["probe"] == "ok"]
        bad = [r for r in res if r["probe"] != "ok"]
        with open(os.path.join(LISTS, "validated-%s.jsonl" % name), "w", encoding="utf-8") as f:
            for r in ok:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(os.path.join(LISTS, "failed-%s.jsonl" % name), "w", encoding="utf-8") as f:
            for r in bad:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("%-18s ok=%-5d fail=%-5d (%.0fs)" % (name, len(ok), len(bad), time.time() - t0))
        allres += res
    mode = "a" if append else "w"
    with open(os.path.join(LISTS, "validated.jsonl"), mode, encoding="utf-8") as f:
        for r in allres:
            if r["probe"] == "ok":
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    from collections import Counter
    print(Counter(r["probe"] for r in allres).most_common())


if __name__ == "__main__":
    argv = sys.argv[1:]
    append = False
    if "--append" in argv:
        argv.remove("--append")
        append = True
    main(argv or ["netradio", "receiver", "mikepierce", "mygo-cnradio", "kainy-radio", "tingfm-radio"],
         append=append)
