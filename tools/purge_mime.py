#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描设备收藏，找出报「Unsupported MIME type」等硬错误的台并删除。

MIME 错误是确定性故障（固件不支持该容器/编码，重试无意义），与
server disconnected（可能时好时坏）不同，直接删。

用法:
  python3 tools/purge_mime.py            # 演练
  python3 tools/purge_mime.py --apply    # 删 + 重排
"""
import argparse, json, os, re, sys, time, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get  # noqa: E402
import region as RG               # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")
BAD = ("unsupported mime", "unsupported", "not supported")


def device_rows():
    txt = get("/php/favList.php?PG=0")
    total = max(int(x) for x in re.findall(r"total:(\d+)", txt))
    rows = []
    for pg in range((total + 9) // 10 + 1):
        t = get("/php/favList.php?PG=%d" % pg)
        for mm in re.finditer(r'myFavChannelList\.push\(\["(.*?)","(.*?)",(\d)', t):
            rows.append({"index": len(rows), "name": mm.group(1),
                         "url": html.unescape(mm.group(2)), "skytune": mm.group(3) == "1"})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = device_rows()
    print("设备 %d 条，逐条实播查 MIME/硬错误..." % len(rows))
    bad = []
    for i, r in enumerate(rows, 1):
        try:
            get("/doApi.cgi?AI=16&CI=%d" % r["index"], timeout=25)
        except Exception as e:
            print("  [%3d/%d] play fail %-24s %s" % (i, len(rows), r["name"][:24], e))
            continue
        st = ""
        for _ in range(3):
            time.sleep(5)
            try:
                p = get("/php/playing.php")
            except Exception:
                continue
            m = re.search(r'"chStatus"\s*:\s*"(.*?)"', p)
            st = (m.group(1) if m else "")
            if "playing" in st or "buffering" in st:
                break
        if any(b in st.lower() for b in BAD):
            bad.append(r)
            print("  [%3d/%d] XX %-24s %s" % (i, len(rows), r["name"][:24], st), flush=True)
        else:
            print("  [%3d/%d] OK %-24s %s" % (i, len(rows), r["name"][:24], st), flush=True)

    print("\n硬错误 %d / %d" % (len(bad), len(rows)))
    for r in bad:
        print("   -- [%3d] %s" % (r["index"], r["name"]))

    if not args.apply:
        print("\n(演练；加 --apply 删除 + 重排)")
        return

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(LISTS, "device-backup-%s.jsonl" % ts)
    with open(backup, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("\n已备份 -> %s" % backup)
    ok = 0
    for r in sorted(bad, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            ok += 1
            time.sleep(0.3)
        except Exception as e:
            print("  del fail [%d]: %s" % (r["index"], e))
    print("删除 %d/%d" % (ok, len(bad)))

    import importlib
    resort = importlib.import_module("resort")
    cur = device_rows()
    for r in cur:
        r["region"] = RG.classify(r["name"], r["url"])
    survivors = sorted(cur, key=lambda r: (RG.region_key(r["region"]), resort.within_key(r)))
    target = resort.occ([(r["name"], r["url"]) for r in survivors])
    ck = resort.occ([(r["name"], r["url"]) for r in cur])
    moves = 0
    for i, tk in enumerate(target):
        j = ck.index(tk)
        if j == i:
            continue
        try:
            get("/moveCh.cgi?CI=%d&DI=%d&EX=0" % (j, i))
            time.sleep(0.3)
        except Exception as e:
            print("  move fail %d->%d: %s" % (j, i, e))
            break
        ck.insert(i, ck.pop(j))
        moves += 1
    print("重排 %d 次" % moves)
    final = device_rows()
    print("最终 %d 条；一致：%s" %
          (len(final), "是" if resort.occ([(r["name"], r["url"]) for r in final]) == target else "否"))


if __name__ == "__main__":
    main()
