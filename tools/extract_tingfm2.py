#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取 tingfm-radio 的实时流地址（带断点续传 / 多轮重试的增强版）。

背景：
  直连 https://tingfm.net/wp-json/query/wndt_streams 会被按 IP 封禁
  （"Too Many Requests. Blocked By IP"），必须走 r.jina.ai 代理，
  源站看到的是代理出口 IP。代理响应带 Markdown 包裹，需要剥掉前缀。

用法:
  python3 tools/extract_tingfm2.py              # 补齐缺失的 ID（并发 4）
  python3 tools/extract_tingfm2.py --workers 2  # 更保守，降低被限流概率
  python3 tools/extract_tingfm2.py --retry 6    # 单个 ID 最多重试次数

结果增量写入 lists/tingfm-radio.jsonl，每条含 probe 字段的先验标记。
"""
import argparse, json, os, re, sys, threading, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = os.path.join(ROOT, "repos")
OUT = os.path.join(ROOT, "lists")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
DIRECT = "https://tingfm.net/wp-json/query/wndt_streams?post_id=%s&in_web=true"
PROXY = "https://r.jina.ai/" + DIRECT
PREFIX_RE = re.compile(r"^.*?Markdown Content:\s*", re.S)
OUT_FILE = os.path.join(OUT, "tingfm-radio.jsonl")

# 全局最小请求间隔（秒）——r.jina.ai 免费档按 IP 限流，429 会带 retryAfter
MIN_INTERVAL = 2.0
_rate_lock = threading.Lock()
_last_req = [0.0]


def throttle():
    with _rate_lock:
        now = time.time()
        wait = _last_req[0] + MIN_INTERVAL - now
        if wait > 0:
            time.sleep(wait)
            now = time.time()
        _last_req[0] = now


def clean(text):
    m = PREFIX_RE.match(text)
    if m:
        text = text[m.end():]
    return text.strip()


def fetch(sid, retry=6):
    last = ""
    for attempt in range(retry):
        throttle()
        try:
            req = urllib.request.Request(PROXY % sid, headers={"User-Agent": UA,
                                                             "Accept": "text/plain",
                                                             "X-Return-Format": "text"})
            with urllib.request.urlopen(req, timeout=50) as r:
                body = clean(r.read().decode("utf-8", "replace"))
            j = json.loads(body)
            data = j.get("data") or {}
            streams = data.get("streams") or []
            for s in streams:
                u = s.get("url")
                if u:
                    return {"id": sid, "url": u, "type": s.get("type") or "",
                            "prio": s.get("priority") or 0, "exp": data.get("exp")}, ""
            return {"id": sid, "url": "", "type": ""}, "no-streams"
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            if e.code == 429:
                try:
                    wait = float(json.loads(body).get("retryAfter", 3))
                except Exception:
                    wait = 3
                last = "429-rate-limit"
                time.sleep(min(max(wait, 1), 15))
                continue
            last = "HTTP %d" % e.code
        except Exception as e:
            last = "%s:%s" % (type(e).__name__, str(e)[:70])
            if attempt < retry - 1:
                time.sleep(2 + attempt * 3)
    return {"id": sid, "url": "", "type": ""}, last


def load_done():
    done = {}
    if os.path.exists(OUT_FILE):
        for line in open(OUT_FILE, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("tingfmId"):
                done[r["tingfmId"]] = r
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--retry", type=int, default=6)
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args()
    global MIN_INTERVAL
    MIN_INTERVAL = args.interval

    dj = json.load(open(os.path.join(REPOS, "tingfm_data.json"), encoding="utf-8"))
    fm = dj.get("fmdata", {})
    items = []
    for area, regs in fm.items():
        for reg, stations in regs.items():
            for title, meta in stations.items():
                sid = str(meta.get("id", ""))
                if sid:
                    items.append((area, reg, title, sid))
    done = load_done()
    todo = [it for it in items if it[3] not in done]
    print("data.json 台数 %d，已有 %d，需抓 %d" % (len(items), len(done), len(todo)))
    if not todo:
        print("已全部完成。")
        return

    t0 = time.time()
    fails = {}
    with open(OUT_FILE, "a", encoding="utf-8") as f:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            results = list(ex.map(lambda x: fetch(x[3], args.retry), todo))
        for (area, reg, title, sid), (res, err) in zip(todo, results):
            if res.get("url"):
                row = {"project": "tingfm-radio", "name": title[:47], "url": res["url"][:255],
                       "country": "CN", "language": "zh", "tags": area + "/" + reg,
                       "bitrate": 0, "codec": (res.get("type") or "").upper(),
                       "homepage": "https://tingfm.net/radio/%s" % sid,
                       "tingfmId": sid,
                       "m3u8": res["url"].lower().split("?")[0].endswith(".m3u8")}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                done[sid] = row
            else:
                fails[sid] = err
    print("本轮成功 %d，失败 %d，累计 %d/%d，用时 %.0fs" %
          (len(todo) - len(fails), len(fails), len(done), len(items), time.time() - t0))
    if fails:
        print("失败原因分布：")
        cnt = {}
        for e in fails.values():
            k = e.split(":")[0] if e else "empty"
            cnt[k] = cnt.get(k, 0) + 1
        for k, v in sorted(cnt.items(), key=lambda x: -x[1]):
            print("   %-22s %d" % (k, v))
        with open(os.path.join(OUT, "tingfm-failed.json"), "w", encoding="utf-8") as f:
            json.dump(fails, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
