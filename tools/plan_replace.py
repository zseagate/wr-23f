#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为 WR-23F 上失效的收藏生成替换方案（不直接写设备，先出清单）。

思路：
  1. 读取设备现有收藏，探测每个公开 URL；
  2. 失效的台按"同地区/同系列"在 6 个项目的可用列表里找替代；
  3. 输出替换表 + 新增建议表，供人工确认后写入。

用法:
  python3 tools/plan_replace.py            # 生成 plans/replace-plan.json + 文本摘要
"""
import json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import probe  # noqa: E402
from manual_fixes import MANUAL_REPLACEMENTS, NO_ALTERNATIVE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
PLANS = os.path.join(ROOT, "plans")
DEVICE = os.environ.get("WR23F_DEVICE_IP")
if not DEVICE:
    raise SystemExit('请先设置设备 IP：export WR23F_DEVICE_IP=<设备局域网IP>，'
                     '例如 export WR23F_DEVICE_IP=192.168.x.x')
DEVICE = "http://" + DEVICE
UA = "Mozilla/5.0"

# 设备上失效台 -> 替代规则（按名称关键词）
REPLACE_RULES = [
    # (设备台名关键词, 替代台名关键词, 替代来源项目)
    ("BBC Radio 1", "BBC Radio 1", "receiver"),
    ("BBC Radio 2", "BBC Radio 2", "receiver"),
    ("BBC Radio 3", "BBC Radio Three", "receiver"),
    ("BBC Radio 4", "BBC Radio 4", "receiver"),
    ("BBC Radio 5", "BBC Radio 5", "receiver"),
    ("BBC Radio 6", "BBC 6", "receiver"),
    ("BBC London", "BBC Radio London", "receiver"),
    ("CNR3音乐之声", "音乐之声", "mygo-cnradio"),
    ("CNR4经典音乐广播", "经典音乐广播", "mygo-cnradio"),
    ("CNR5台海之声", "台海之声", "mygo-cnradio"),
    ("CNR6神州之声", "神州之声", "mygo-cnradio"),
    ("CNR7大湾区之声", "大湾区之声", "mygo-cnradio"),
    ("CNR9文艺之声", "文艺之声", "mygo-cnradio"),
    ("CNR10老年之声", "老年之声", "mygo-cnradio"),
    ("CNR11藏语广播", "藏语广播", "mygo-cnradio"),
    # CNR12 阅读之声在云听/听FM 里都没有（30652/40652 不存在），只能删除
    ("CNR13维语广播", "维吾尔语广播", "mygo-cnradio"),
    ("CNR16中国乡村之声", "中国乡村之声", "mygo-cnradio"),
    ("CNR17哈萨克语广播", "哈萨克语广播", "mygo-cnradio"),
    ("香港电台第一台", "RTHK Radio 1", "receiver"),
    ("香港电台第二台", "RTHK Radio 2", "receiver"),
    ("香港电台第三台", "RTHK radio 3", "receiver"),
    ("香港电台第四台", "RTHK Radio 4", "receiver"),
    ("香港电台第五台", "RTHK Radio 5", "receiver"),
    ("香港电台第六台", "RTHK Radio 6", "receiver"),
]


def get(path, timeout=8):
    req = urllib.request.Request(DEVICE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def device_list():
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r"myFavChannelList\.push\(\[\"(.*?)\",\"(.*?)\",(\d)", t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": mm.group(2), "skytune": mm.group(3) == "1"})
    return rows


def main():
    os.makedirs(PLANS, exist_ok=True)
    dev = device_list()
    probe_path = os.path.join(LISTS, "device-probe.jsonl")
    if os.path.exists(probe_path):
        state = {}
        for line in open(probe_path, encoding="utf-8"):
            r = json.loads(line)
            state[r["index"]] = r
        dead = [r for r in dev if r["index"] in state and state[r["index"]]["status"] != "ok"]
    else:
        cand = [r for r in dev if not r["skytune"] and r["url"].startswith("http")]
        with ThreadPoolExecutor(max_workers=8) as ex:
            for r, p in zip(cand, ex.map(lambda x: probe(x["url"], seconds=8), cand)):
                state[r["index"]] = dict(r, **p)
        dead = [r for r in cand if state[r["index"]]["status"] != "ok"]

    pool = [json.loads(l) for l in open(os.path.join(LISTS, "validated.jsonl"), encoding="utf-8")]
    pool = [r for r in pool if r.get("probe") == "ok"]
    by_proj = {}
    for r in pool:
        by_proj.setdefault(r["project"], []).append(r)

    plan, unresolved = [], []
    for d in dead:
        hit = None
        # 1) 自动匹配（名称关键词）
        for dkw, ckw, proj in REPLACE_RULES:
            if dkw in d["name"]:
                for c in by_proj.get(proj, []):
                    if ckw.lower() in c["name"].lower():
                        hit = (c, proj)
                        break
            if hit:
                break
        # 2) 手工修补表
        if not hit:
            for dkw, (cname, curl, src) in MANUAL_REPLACEMENTS.items():
                if dkw in d["name"]:
                    hit = ({"name": cname, "url": curl}, src)
                    break
        if hit:
            c, proj = hit
            url = c["url"]
            # BBC 官方 simulcast 的 http 版在设备上连不上（一直"connecting to server"），
            # https 版实测能播，统一升级协议。
            if url.startswith("http://a.files.bbci.co.uk/"):
                url = "https://" + url[len("http://"):]
            plan.append({"device_index": d["index"], "old_name": d["name"], "old_url": d["url"],
                         "new_name": d["name"], "new_url": url,
                         "source_project": proj, "source_name": c["name"],
                         "kbps": c.get("kbps", 0), "ct": c.get("ct", "")})
        elif any(d["name"] in x or x in d["name"] for x in NO_ALTERNATIVE):
            unresolved.append(dict(d, reason="确认无替代来源（源站停播/DNS注销），建议删除"))
        else:
            unresolved.append(dict(d, reason="未匹配到替代源"))

    out = os.path.join(PLANS, "replace-plan.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"generated": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "device_total": len(dev), "dead_count": len(dead),
                   "replace": plan, "unresolved": unresolved}, f,
                  ensure_ascii=False, indent=2)
    print("设备 %d 条，失效 %d 条，可替换 %d 条，无解 %d 条\n" %
          (len(dev), len(dead), len(plan), len(unresolved)))
    for p in plan:
        print("  [%3d] %-22s -> %-28s (%s)" %
              (p["device_index"], p["old_name"][:22], p["source_name"][:28], p["source_project"]))
    if unresolved:
        print("\n  无替代来源：")
        for d in unresolved:
            print("    [%3d] %-34s %s" % (d["index"], d["name"][:34], d.get("reason", "")))
    print("\n-> %s" % out)


if __name__ == "__main__":
    main()
