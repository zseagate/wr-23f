# WR-23F 网络收音机收藏工坊

为 WR-23F 网络收音机（ESP32 / Skytune 固件，收藏上限 150 条）整理、探活、排序、
写入网络电台频道的工具链。从 GitHub 公开仓库与 COOL Radio 公开订阅抽取候选，
实测探活后按「地区 + 拼音」排序，一键写入设备收藏，并定期清扫失效 / 不稳定台。

设备当前 **150 条（满）**，按地区块 + 组内拼音排好：大陆 95 → 港澳台 22 → 欧洲 19 →
其它 6 → 美洲 4 → 亚洲其它 3 → 大洋洲 1。全过程排查记录见 [排查报告.md](排查报告.md)。

## 硬件：WR-23F 网络收音机

| 项 | 说明 |
|---|---|
| 平台 | Espressif ESP32 方案的网络收音机 |
| 固件 | Skytune（Web 服务器 `ec-web-httpd 0.1`，HTTP 端口 80） |
| 管理方式 | 浏览器打开设备 Web 页面；脚本走与网页相同的 CGI 接口 |
| 容量 | 150 条（名称 ≤ 47 字节、URL ≤ 255 字节、国家/类型必须取自 `/php/get_CG.php` 下拉项） |

实测固件行为，脚本都按这些行为写的：

- **单连接 httpd**：设备同一时刻只处理一个 HTTP 请求，并发会 `Empty reply`；写/删/移动之间要 `sleep 0.3`。
- **天籁云托管台**：URL 是占位符 `****** Channel URL is maintained by Skytune`，真实流由云端解析。播放时 `connecting to server`（云端解析中）→ `buffering` → `playing`；云端源下线就卡 connecting，最终 `server disconnected`。这类台电脑端探不到，只能上设备逐条播；误删后无法按名字程序重加。
- **慢启动**：HLS 台（央视、香港电台等）起播要 15–60 秒，探活窗口按台自适应。
- **硬错误**：`Unsupported MIME type` 是固件不支持该容器/编码，重试无意义，直接换源。
- **网络**：设备到局域网实测吞吐约 200 kbps，选 ≤ 128 kbps 的流；httpd 偶发卡死（ping 通但 HTTP 无响应），断电重启即可。

收藏组织：地区块（中国大陆 → 港澳台 → 亚洲其它 → 欧洲 → 美洲 → 大洋洲 → 中东 → 非洲 → 其它）+ 组内拼音（`pypinyin`），大陆组内 CCTV/CNR/CRI 优先。

## 快速开始

```bash
# 设备 IP 不入库，运行前设置一次
export WR23F_DEVICE_IP=<设备局域网IP>

# 设备侧操作（全部默认演练，加 --apply 才真正写设备，且先自动备份）
python3 tools/fill_cool.py               # 演练：plans/cool-fill.json 的 45 条精选
python3 tools/fill_cool.py --apply       # 写入 + 重排 + 校验
python3 tools/purge_unstable.py --apply  # 稳定性清扫（任一次 disconnected 即删）
python3 tools/purge_mime.py --apply       # MIME 硬错误清扫
python3 tools/verify_skytune.py          # 天籁云台逐条设备实播验证
```

## 工具一览

```
数据采集
  tools/extract.py          从 6 个 GitHub 仓库抽取频道 -> lists/<project>.jsonl
  tools/extract_tingfm.py   听FM 实时流地址抓取（第一版，直连+退避）
  tools/extract_tingfm2.py  听FM 抓取增强版（断点续传 + 429 retryAfter + 全局限速）
  tools/revive_kainy.py     尝试"复活" kainy/radio 的老地址
  tools/cool_radio.py       解析 COOL Radio 公开订阅 -> 直链候选 -> 自适应探活

探活与排序
  tools/validate.py         实测探测每个流（可达性/码率/格式）-> lists/validated.jsonl
  tools/dedupe_probe.py     去重 + 重新探活（按台自适应窗口：慢启动台 30s 起步，silent 加倍重试封顶 60s）
  tools/probe_cn.py         探活 receiver+tingfm 去重后的中国大陆候选台（24 并发）
  tools/region.py           按地区给收藏台分类（URL 查来源库 + 名称/关键词 + 精确表）
  tools/resort.py           按「地区 + 组内拼音」重排收藏（需 pypinyin）
  tools/test_move.py        验证固件 moveCh.cgi 的排序语义

设备操作
  tools/import_to_wr23f.py  把频道写入设备收藏（addCh.cgi；设备 IP 从 WR23F_DEVICE_IP 读）
  tools/fill_43.py          把 plans/fill-43.json 的 43 条精选写入设备并重排（一键）
  tools/fill_cool.py        把 plans/cool-fill.json 的 COOL Radio 精选写入设备并重排（一键）
  tools/prune_device.py     探测并清理设备上已失效的收藏（释放 150 槽位）
  tools/plan_replace.py     为失效收藏找替代源 -> plans/replace-plan.json
  tools/apply_replace.py    执行替换方案（删旧 + 写新，默认演练）
  tools/plan_final.py       生成最终 150 条清单 -> plans/final-150.*
  tools/apply_final.py      执行最终清单（默认演练，先备份；--order 可再排顺序）
  tools/verify_play.py      让设备播放某条收藏并读回状态
  tools/verify_play_add.py  临时写入 -> 实播 -> 删除（单条或抽样）
  tools/verify_plan.py      对最终清单逐条做设备实播验证（会写后删）
  tools/verify_recheck.py   复验没播成的台 + 审计设备上是否残留测试台
  tools/watch_device.sh     后台等设备恢复在线，自动审计 + 复验

历史修复
  tools/region_sort.py      探活 -> 删失效 -> 按地区排序（演练/--apply）
  tools/cleanup_sort.py     删 21 条失效 + BBC 7 条升级 https + 按地区排序
  tools/repair_cleanup.py   修复 cleanup_sort 的索引 bug 中间态 + 完成重排
  tools/fix_cctv.py         把失效的 CCTV 天籁台换成央视音频伴音源（真实 URL）
  tools/fix_rthk.py         把香港电台 RTHK 1–5 换到 akamaized.net 稳定源
  tools/verify_skytune.py   天籁台实播验证（PC 探不到，只能设备逐条播）
  tools/purge_unstable.py   稳定性清扫：每条播最多 3 次，任何一次 disconnected 即删（删后重排）
  tools/purge_mime.py       扫描报「Unsupported MIME type」等硬错误的台并删除（不重试）
  tools/subset.py           从 receiver 的大库里挑优先验证子集
  tools/export.py           JSONL -> m3u / csv
  tools/make_import.py      生成每个项目独立的可导入文件 -> lists/import/<序号>-<项目>/
```

## 数据来源

| # | 项目 | 数据来源 | 频道数 | 实测可用 |
|---|---|---|---|---|
| 1 | OPEN96/NetRadio | `Services/FallbackStations.cs` 内置兜底台 | 18 | 13 |
| 2 | meehow/receiver | `data/receiver/receiver.db` (SQLite, 38,920 台) | 40,957 条流 | 5,457 |
| 3 | mikepierce/internet-radio-streams | 根目录 `*.m3u` | 248 | 183 |
| 4 | andy8401/mygo-music-cnradio | 云听 `ytmsout.radio.cn` 签名接口 | 974 | 863 |
| 5 | kainy/radio | `radioinfo.js` | 189 | **0**（数据已完全过期） |
| 6 | EchoMusic-org/tingfm-radio | `data.json` + 听FM 实时流接口 | 1,497 | 943 |

另有 **COOL Radio 公开订阅**（`https://cooltv.top/radio_public.json`，需浏览器 UA +
`Referer: https://cooltv.top/` 否则 403；中国条目 1369，直链存活 451，
见 `tools/cool_radio.py`）。订阅里大量 `/api/stream`、`/proxy`、`/tv` 中转线路
必须带 Referer，设备不可用，只能取非 cooltv.top 的直链。

`lists/import/<序号>-<项目>/` 下每个项目目录都有 `channels.m3u`（任意播放器）、
`channels.csv`（人工核对）、`add-to-wr23f.sh`（一键写入设备）；固件没有 m3u 导入
功能（`/php/import.php`、`/php/favImport.php` 均 404），落库靠 `addCh.cgi`。

## 设备接口

固件的 Web 页面本身就是用这几个 CGI 写收藏的，脚本走同样的路径，不需要解密导出的 `.txt`：

| 动作 | 请求 |
|---|---|
| 添加 | `POST /addCh.cgi?EX=0` 表单 `chName` / `chUrl` / `chCountry` / `chGenre` |
| 删除 | `GET /delCh.cgi?CI=<收藏索引>` |
| 读取 | `GET /php/favList.php?PG=<页码>` |
| 播放 | `GET /doApi.cgi?AI=16&CI=<收藏索引>`（AI=16 即 `api_lnk_play`）|
| 播放状态 | `GET /php/playing.php` → `{"chStatus":"Play state: playing"}` |

## 注意

- **删除/移动要用"当前"索引**：`delCh.cgi?CI=` 用的是读表时的索引，删若干条后索引会前移。
  先删一批再按旧索引删另一批会删错（2026-12-02 晚因此误删 7 个天籁台，
  已用 `tools/repair_cleanup.py` 修复并重排）。
- **BBC 台地址**：`stream.live.vc.bbcmedia.co.uk` 只剩 World Service 还活；
  其余 BBC 必须用官方 `https://a.files.bbci.co.uk/ms6/live/3441A116-.../simulcast/hls/nonuk/.../bbc_*.m3u8`，
  `cleanup_sort.py` 已自动升级，实测设备 PLAY。
- **云听（项目 4）与听FM（项目 6）的流地址带 `key`/`time` 签名，会过期**；
  重新跑 `tools/extract.py mygo` 或 `tools/extract_tingfm2.py` 即可拿到新地址。
- 听FM 的源站 `tingfm.net` 按 IP 限流，必须经 `r.jina.ai` 代理；
  代理本身也有每 IP 限流（429 + `retryAfter`），`extract_tingfm2.py` 会退避并全局限速，**不要并发跑**。
- 设备到局域网的实测吞吐只有约 200 kbps，建议选 ≤ 128 kbps 的流。
  云听 / 听FM 给的 `ytcast*.radio.cn` 是 HLS（码率 2–6 Mbps），
  优先用 `ytcastmp3.radio.cn` 的 MP3 直链（项目 4 已提供）。
- 项目 4、6 的 HLS 源依赖 ESP32 固件的 HLS 支持，实测可播放；若出现断流，
  优先换项目 2/3 中的 MP3 直连流。

---

GitHub 镜像：<https://github.com/zseagate/wr-23f>
