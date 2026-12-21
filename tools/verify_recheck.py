#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对 2.8 节里没实播成功的 5 条做复验，并审计设备上是否残留测试台。

复验对象（BBC 官方 simulcast 的 http 版在设备上连不上，已统一升级为 https）：
    BBC Radio 1 / BBC Radio 2 / BBC London 94.9   -> https 版
    BBC Radio 6 Music / 湖北经济广播              -> 延长观察窗口（最多 65 秒）

审计：上一轮 verify_plan.py 的第一批"写 8 条只看到 7 条"，SBS Radio 1 可能
被写进设备但没出现在列表里、因而没被删掉。本脚本会比对
lists/device-backup-*.jsonl 里的原始 139 条，找出多出来的残留并删掉。

用法:
    python3 tools/verify_recheck.py              # 只做复验
    python3 tools/verify_recheck.py --audit      # 只做残留审计（不删）
    python3 tools/verify_recheck.py --audit --apply   # 审计并删除残留
"""
import argparse, glob, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_to_wr23f import get, post, device_list  # noqa: E402
from verify_play import play, playing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LISTS = os.path.join(ROOT, "lists")

BBC = "https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/audio/simulcast/hls/nonuk/"
RECHECK = [
    ("BBC Radio 1", BBC + "pc_hd_abr_v2/cf/bbc_radio_one.m3u8", (4, 8, 15)),
    ("BBC Radio 2", BBC + "pc_hd_abr_v2/cf/bbc_radio_two.m3u8", (4, 8, 15)),
    ("BBC London 94.9", BBC + "audio_syndication_low_sbr_v1/ak/bbc_london.m3u8", (4, 8, 15)),
    ("BBC Radio 6 Music", BBC + "pc_hd_abr_v2/cf/bbc_6music.m3u8", (5, 10, 20, 30)),
    ("湖北经济广播", "https://lhttp.qtfm.cn/live/1295/64k.mp3", (5, 10, 20, 30)),
]


def latest_backup():
    fs = sorted(glob.glob(os.path.join(LISTS, "device-backup-*.jsonl")))
    if not fs:
        return None, None
    rows = [json.loads(l) for l in open(fs[-1], encoding="utf-8") if l.strip()]
    return fs[-1], rows


def audit(apply=False):
    path, backup = latest_backup()
    if not backup:
        print("找不到备份文件，跳过审计")
        return
    cur = device_list()
    print("备份 %s：%d 条；设备当前：%d 条" % (os.path.basename(path), len(backup), len(cur)))
    old = {(r["name"], r["url"]) for r in backup}
    old_names = {r["name"] for r in backup}
    strays = []
    for r in cur:
        if (r["name"], r["url"]) in old:
            continue
        # 同名但 URL 变了也视为可疑（测试台写的是同样的名字+新 URL）
        strays.append(r)
    if not strays:
        print("没有残留测试台，收藏表干净")
        return
    print("发现 %d 条与原始备份不一致的条目：" % len(strays))
    for r in strays:
        print("  [%3d] %-26s %s" % (r["index"], r["name"][:26], r["url"][:70]))
    if not apply:
        print("（加 --apply 才会删除）")
        return
    for r in sorted(strays, key=lambda x: -x["index"]):
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.4)
            print("  已删除 [%d] %s" % (r["index"], r["name"]))
        except Exception as e:
            print("  删除失败 [%d]: %s" % (r["index"], e))
    print("清理后收藏 %d 条" % len(device_list()))


def recheck():
    print("当前播放：%s" % playing())
    before_rows = device_list()
    before = {r["index"] for r in before_rows}
    print("收藏 %d 条" % len(before_rows))
    out = []
    for name, url, waits in RECHECK:
        try:
            post("/addCh.cgi?EX=0", {"chName": name[:47], "chUrl": url[:255],
                                     "chCountry": "2;6;-1", "chGenre": "1;7"})
            time.sleep(1.0)
        except Exception as e:
            print("  add fail %s: %s" % (name, e))
            continue
        cur = device_list()
        new_rows = [x for x in cur if x["index"] not in before]
        if not new_rows:
            # 列表还没刷新出来，下一次再取
            time.sleep(1.5)
            cur = device_list()
            new_rows = [x for x in cur if x["index"] not in before]
        if not new_rows:
            print("  [?] %-22s 写入后列表没出现，跳过" % name)
            continue
        r = new_rows[-1]
        st = play(r["index"], waits=waits)
        state = st.get("status", "")
        mark = "PLAY" if "playing" in state else ("CONN" if "connecting" in state else
                                                 ("BUF" if "buffer" in state else "FAIL"))
        print("  [%s] %-22s waited=%-4s %s" % (mark, name, st.get("waited", "-"), state), flush=True)
        out.append({"name": name, "url": url, "mark": mark, "status": state,
                    "waited": st.get("waited", 0)})
        try:
            get("/delCh.cgi?CI=%d" % r["index"])
            time.sleep(0.5)
        except Exception as e:
            print("  del fail %s: %s" % (name, e))
    with open(os.path.join(LISTS, "device-recheck.jsonl"), "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("收藏恢复为 %d 条" % len(device_list()))
    print("-> lists/device-recheck.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--wait", type=int, default=0, help="设备不可达时等待的秒数")
    args = ap.parse_args()
    if args.wait:
        for _ in range(args.wait):
            try:
                device_list()
                break
            except Exception:
                time.sleep(2)
    if args.audit:
        audit(apply=args.apply)
    else:
        recheck()


if __name__ == "__main__":
    main()
