#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 receiver.jsonl 抽取优先验证子集：MP3/AAC、码率<=128k、中文地区优先。"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
ASIA = {"China", "Hong Kong", "Taiwan", "Singapore", "Malaysia", "Macau", "Japan", "Korea"}

rows = [json.loads(l) for l in open(os.path.join(LISTS, "receiver.jsonl"), encoding="utf-8")]
out = []
for r in rows:
    if r["codec"].upper() not in ("MP3", "AAC", "AAC+"):
        continue
    if r["bitrate"] and r["bitrate"] > 128:
        continue
    if r["url"].lower().split("?")[0].endswith((".ogg", ".opus", ".flac", ".aac", ".m4a")):
        continue
    r["_prio"] = 0 if r["country"] in ASIA else (1 if r["country"] in ("USA", "UK", "Germany") else 2)
    out.append(r)
out.sort(key=lambda x: (x["_prio"], x["country"], x["name"]))
out = out[:6000]
for r in out:
    r.pop("_prio", None)
with open(os.path.join(LISTS, "receiver-subset.jsonl"), "w", encoding="utf-8") as f:
    for r in out:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("subset:", len(out))
