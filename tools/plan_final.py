#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成设备"最终收藏清单"。

把三件事合成一张表：
  1. 设备现有的可用收藏（保持原样）
  2. 替换方案里的替代源（把 22 条失效收藏换成可用源）
  3. 从 6 个项目的可用列表里补足到 150 条上限

输出：
  plans/final-150.m3u
  plans/final-150.csv
  plans/final-150.json    （含 action 字段：keep / replace / add）

用法:
  python3 tools/plan_final.py               # 生成清单（不碰设备）
  python3 tools/plan_final.py --slots 150   # 目标收藏总数
"""
import argparse, collections, csv, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
PLANS = os.path.join(ROOT, "plans")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import device_list  # noqa: E402

BAD_EXT = (".opus", ".ogg", ".flac", ".wma", ".aiff")
BAD_CT = ("audio/ogg", "audio/flac", "audio/x-wav", "application/ogg")
BAD_NAME = ("测试", "test", "试听", "未知", "null", "undefined", "example", "sample")
CJK = re.compile(r"[\u4e00-\u9fff]")


def trim_name(n, url):
    n = (n or "").strip()
    if not n or n in ("-1", "0"):
        n = url.split("//")[-1].split("/")[0]
    while len(n.encode("utf-8")) > 47:
        n = n[:-1]
    return n


def name_quality(n):
    """0 = 中文台名（最优先），1 = 英文名，2 = 疑似测试/占位名。"""
    low = n.lower()
    if any(b in low for b in BAD_NAME):
        return 2
    if CJK.search(n):
        return 0
    return 1


def fmt_rank(r):
    u = r["url"].lower().split("?")[0]
    if u.endswith(".mp3") or "mpeg" in r.get("ct", ""):
        return 0
    if u.endswith(".aac"):
        return 1
    if u.endswith(".m3u8"):
        return 2
    return 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slots", type=int, default=150)
    args = ap.parse_args()
    os.makedirs(PLANS, exist_ok=True)

    dev = device_list()
    probe = {}
    pp = os.path.join(LISTS, "device-probe.jsonl")
    if os.path.exists(pp):
        for line in open(pp, encoding="utf-8"):
            r = json.loads(line)
            probe[r["index"]] = r

    plan_path = os.path.join(PLANS, "replace-plan.json")
    repl = []
    if os.path.exists(plan_path):
        repl = json.load(open(plan_path, encoding="utf-8")).get("replace", [])
    repl_by_idx = {p["device_index"]: p for p in repl}

    final = []
    seen_url, seen_name = set(), set()
    ops = []
    for d in dev:
        pr = probe.get(d["index"])
        idx = d["index"]
        if idx in repl_by_idx:
            p = repl_by_idx[idx]
            row = {"action": "replace", "old_name": d["name"], "old_url": d["url"],
                   "name": trim_name(p["new_name"], p["new_url"]), "url": p["new_url"],
                   "project": p.get("source_project", ""), "kbps": p.get("kbps", 0),
                   "ct": p.get("ct", ""), "country": "China", "tags": ""}
        elif pr is not None and pr.get("status") != "ok":
            ops.append({"op": "delete", "index": idx, "name": d["name"], "url": d["url"],
                        "why": pr.get("err", "") or pr.get("status", "")})
            continue                      # 无替代的失效台：直接剔除
        else:
            row = {"action": "keep", "old_name": d["name"], "old_url": d["url"],
                   "name": trim_name(d["name"], d["url"]), "url": d["url"],
                   "project": "device", "kbps": pr.get("kbps", 0) if pr else 0,
                   "ct": pr.get("ct", "") if pr else "", "country": "China", "tags": ""}
        # Skytune 收藏的 URL 被固件统一占位（"****** Channel URL is maintained by Skytune"），
        # 98 条共用同一个字符串，只能按名称去重。
        is_skytune = row["url"].startswith("******")
        dup = row["name"] in seen_name or (not is_skytune and row["url"] in seen_url)
        if dup:
            ops.append({"op": "delete", "index": idx, "name": d["name"], "url": d["url"],
                        "why": "重复条目（同名或同 URL）"})
            continue
        seen_url.add(row["url"])
        seen_name.add(row["name"])
        final.append(row)

    kept = len(final)
    need = max(0, args.slots - kept)

    pool = []
    if os.path.exists(os.path.join(LISTS, "validated.jsonl")):
        pool = [json.loads(l) for l in open(os.path.join(LISTS, "validated.jsonl"), encoding="utf-8")]
    pool = [r for r in pool if r.get("probe") == "ok"]

    def is_cn(r):
        """0 = 中国大陆，1 = 港澳台，2 = 其他中文台，3 = 非中文台。"""
        c = str(r.get("country", "")).lower()
        if c in ("cn", "china", "prc", "中国"):
            return 0
        if c in ("hong kong", "taiwan", "macau", "香港", "台湾", "澳门"):
            return 1
        if str(r.get("language", "")).lower().startswith("zh"):
            return 2
        if r.get("project") in ("mygo-cnradio", "tingfm-radio", "kainy-radio"):
            return 0
        return 3

    def br(r):
        k = r.get("kbps") or 0
        if not k:
            k = r.get("bitrate") or 0
        try:
            return int(k)
        except Exception:
            return 0

    cand = []
    for r in pool:
        u = r["url"].lower().split("?")[0]
        if u.endswith(BAD_EXT) or r.get("ct", "").startswith(BAD_CT):
            continue
        if r["url"] in seen_url:
            continue
        n = trim_name(r.get("name"), r["url"])
        if not n or n in seen_name:
            continue
        q = name_quality(n)
        if q == 2:
            continue                      # 测试 / 占位名，直接跳过
        cand.append((is_cn(r), q, fmt_rank(r), br(r) > 128, br(r), n, r, u))
    cand.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4], x[5]))

    added = []
    for _, _, _, _, _, n, r, u in cand:
        if len(added) >= need:
            break
        if r["url"] in seen_url or n in seen_name:
            continue
        seen_url.add(r["url"])
        seen_name.add(n)
        added.append({"action": "add", "old_name": "", "old_url": "",
                      "name": n, "url": r["url"], "project": r.get("project", ""),
                      "kbps": br(r), "ct": r.get("ct", ""),
                      "country": r.get("country", ""), "tags": r.get("tags", "")})
        ops.append({"op": "add", "name": n, "url": r["url"],
                    "project": r.get("project", ""), "kbps": br(r),
                    "ct": r.get("ct", ""), "country": r.get("country", ""),
                    "tags": r.get("tags", "")})
    final += added

    # 替换：删旧 + 加新
    for d in dev:
        if d["index"] in repl_by_idx:
            p = repl_by_idx[d["index"]]
            ops.append({"op": "delete", "index": d["index"], "name": d["name"],
                        "url": d["url"], "why": "失效，改用替代源"})
            ops.append({"op": "add", "name": trim_name(p["new_name"], p["new_url"]),
                        "url": p["new_url"], "project": p.get("source_project", ""),
                        "kbps": p.get("kbps", 0), "ct": p.get("ct", ""),
                        "country": "China", "tags": ""})

    cols = ["action", "name", "url", "project", "kbps", "ct", "country", "tags", "old_name", "old_url"]
    with open(os.path.join(PLANS, "final-150.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in final:
            w.writerow(r)
    with open(os.path.join(PLANS, "final-150.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for r in final:
            f.write("#EXTINF:-1,%s\n%s\n" % (r["name"], r["url"]))
    with open(os.path.join(PLANS, "final-150.json"), "w", encoding="utf-8") as f:
        json.dump({"rows": final, "ops": ops}, f, ensure_ascii=False, indent=2)

    print("设备现有 %d 条 → 最终清单 %d 条（上限 %d）" % (len(dev), len(final), args.slots))
    print("动作分布：", collections.Counter(r["action"] for r in final).most_common())
    print("新增来源：", collections.Counter(r["project"] for r in added).most_common())
    print("操作数：删 %d / 加 %d" % (sum(1 for o in ops if o["op"] == "delete"),
                                    sum(1 for o in ops if o["op"] == "add")))
    print("\n-> plans/final-150.m3u / .csv / .json")


if __name__ == "__main__":
    main()
