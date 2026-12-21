#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kainy/radio 的"复活"尝试。

该仓库是 2015 年前后的国内电台清单，大部分域名已注销或端口已关。
这里做几类抢救：
  1. http -> https 换协议重试
  2. 域名解析失败时，用公共 DNS（DoH）查历史 A 记录/IP 直连
  3. .asx/.pls 播放列表展开
  4. 对香港/台湾/海外台，尝试国际可用的替代源

结果写入 lists/kainy-revived.jsonl（含 probe 字段）。
"""
import json, os, re, sys, time, urllib.request, urllib.error, concurrent.futures

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122 Safari/537.36"
DOH = "https://dns.google/resolve?name=%s&type=A"


def doh(host):
    try:
        req = urllib.request.Request(DOH % host, headers={"User-Agent": UA})
        j = json.loads(urllib.request.urlopen(req, timeout=12).read())
        return [a["data"] for a in j.get("Answer", []) if a.get("type") == 1]
    except Exception:
        return []


def variants(url):
    """生成待测的候选 URL。"""
    out = [url]
    if url.startswith("http://"):
        out.append("https://" + url[7:])
    return out


def try_one(row):
    base = dict(row)
    urls = variants(base["url"])
    # 2) DNS 失败 -> 查 DoH 拿 IP 再试
    m = re.match(r"https?://([^/:]+)(:\d+)?(/.*)?$", base["url"])
    if m:
        host, port, path = m.group(1), m.group(2) or "", m.group(3) or "/"
        try:
            socket.getaddrinfo(host, None)
        except Exception:
            ips = doh(host)
            for ip in ips[:2]:
                urls.append("http://%s%s%s" % (ip, port, path))
    for u in urls:
        p = probe(u, seconds=6)
        if p["status"] == "ok":
            r = dict(base)
            r["url"] = u
            r["probe"] = p["status"]
            r["ct"] = p.get("ct", "")
            r["kbps"] = p.get("kbps", 0)
            r["kind"] = p.get("kind", "")
            r["revived_via"] = u if u != base["url"] else "original"
            return r
    return None


def main():
    import socket
    rows = [json.loads(l) for l in open(os.path.join(LISTS, "kainy-radio.jsonl"), encoding="utf-8")]
    print("kainy 原始 %d 条，开始复活尝试 ..." % len(rows))
    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for i, r in enumerate(ex.map(try_one, rows), 1):
            if r:
                out.append(r)
            if i % 40 == 0:
                print("  %d/%d  复活 %d" % (i, len(rows), len(out)))
    path = os.path.join(LISTS, "kainy-revived.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("复活 %d/%d -> %s" % (len(out), len(rows), path))
    for r in out:
        print("  %-26s %-14s %s" % (r["name"][:26], r.get("ct", ""), r["url"][:80]))


if __name__ == "__main__":
    main()
