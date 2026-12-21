#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探活 receiver + tingfm 去重后的中国大陆候选台。"""
import json, os, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
SRC = os.path.join(LISTS, "cn-candidates.jsonl")
OUT = os.path.join(LISTS, "cn-candidates-probe.jsonl")


def main():
    rows = [json.loads(l) for l in open(SRC, encoding="utf-8") if l.strip()]
    print("探活 %d 条，24 并发..." % len(rows), flush=True)
    t0 = time.time()
    res = []
    with ThreadPoolExecutor(max_workers=24) as ex:
        for i, (r, p) in enumerate(zip(rows, ex.map(lambda x: probe(x["url"], seconds=12), rows)), 1):
            row = dict(r)
            row.update({"status": p["status"], "kbps": p["kbps"], "kind": p["kind"],
                        "err": p.get("err", "")})
            res.append(row)
            if i % 100 == 0:
                ok = sum(1 for x in res if x["status"] == "ok")
                print("  %d/%d  ok=%d (%.0fs)" % (i, len(rows), ok, time.time() - t0), flush=True)
    # silent 的加倍复测一次（慢启动 HLS）
    retry = [r for r in res if r["status"] in ("silent", "buffering")]
    print("silent/buffering %d 条，30s 复测..." % len(retry), flush=True)
    for r in retry:
        p = probe(r["url"], seconds=30)
        r["status"] = p["status"]
        r["kbps"] = p["kbps"]
        r["err"] = p.get("err", "")
    ok = [r for r in res if r["status"] == "ok"]
    dead = [r for r in res if r["status"] != "ok"]
    print("\n完成 %.0fs：活 %d / 死 %d" % (time.time() - t0, len(ok), len(dead)))
    print("状态分布:", Counter(r["status"] for r in res).most_common())
    with open(OUT, "w", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("-> %s" % OUT)


if __name__ == "__main__":
    main()
