#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手工验证过的替代源（自动匹配失败时使用）。

每条都经过 tools/validate.py 的 probe() 实测（2026-12-02）。
key = 设备上失效频道名，value = 替代频道（名称 / URL / 来源）。
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MANUAL_REPLACEMENTS = {
    # BBC：stream.live.vc.bbcmedia.co.uk 的 /bbc_radio_* 全部 302 到首页，
    # 只有 bbc_world_service 可用；改用 BBC 官方 simulcast HLS。
    "BBC Radio 3": ("BBC Radio 3", "https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/audio/simulcast/hls/nonuk/pc_hd_abr_v2/cf/bbc_radio_three.m3u8", "manual/bbc-simulcast"),
    "BBC Radio 4": ("BBC Radio 4", "https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/audio/simulcast/hls/nonuk/pc_hd_abr_v2/cf/bbc_radio_fourfm.m3u8", "manual/bbc-simulcast"),
    "BBC Radio 5": ("BBC Radio 5 Live", "https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/audio/simulcast/hls/nonuk/pc_hd_abr_v2/cf/bbc_radio_five_live.m3u8", "manual/bbc-simulcast"),
    "BBC Radio 6": ("BBC Radio 6 Music", "https://a.files.bbci.co.uk/ms6/live/3441A116-B12E-4D2F-ACA8-C1984642FA4B/audio/simulcast/hls/nonuk/pc_hd_abr_v2/cf/bbc_6music.m3u8", "manual/bbc-simulcast"),
    # 香港电台第六台：akamai 旧路径 404，改用 rthkradiocnrhk 直播 HLS
    "香港电台第六台": ("香港电台第六台", "https://rthkradiocnrhk-live.akamaized.net/hls/live/2046111/radiocnrhk/master.m3u8", "manual/rthk"),
    # SBS：旧 playlist.m3u8 首版解析器误判，修正后可用
    "SBS 澳大利亚SBS Radio 1": ("SBS Radio 1", "https://sbs-hls.streamguys1.com/hls/sbs1/playlist.m3u8", "manual/sbs"),
    "SBS 澳大利亚SBS Radio 2": ("SBS Radio 2", "https://sbs-hls.streamguys1.com/hls/sbs2/playlist.m3u8", "manual/sbs"),
    # CNR12 阅读之声：cnr.cn 官方 ngcdn012 同样 403（地域封锁），云听/听FM 列表里
    # 都没有对应频道（30652 / 40652 均不存在），satellitepull 也没有 ylgb 码，
    # 确认无替代 -> 见 NO_ALTERNATIVE。
    # CNR13 维语广播：改用云听同名频道"维吾尔语广播"(30651)，见 plan_replace.py 的规则。
}

# 这些台确认无替代来源（源站已停播 / DNS 注销 / 地域封锁），建议直接删除
NO_ALTERNATIVE = [
    "Radio Pakistan 巴基斯坦广播电台",
    "俄罗斯卫星广播电台",
    "RTI 中央广播电台",
    "1557互动音乐网",
    "VOV 越南之声",
    "良友电台·第一台",
    "桃竹98.7",
    "自由亚洲(备份)",
    "CNR12阅读之声",
]
