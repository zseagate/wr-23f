#!/bin/sh
# 等设备恢复在线，然后先审计残留、再做 5 条复验。
# 用法: sh tools/watch_device.sh
LOG=/tmp/opencode/device-resume.log
: > "$LOG"
while true; do
  if ping -c1 -W1 192.168.9.106 >/dev/null 2>&1; then
    echo "$(date +%H:%M:%S) device UP, 等待 20 秒让 Web 服务稳定" >> "$LOG"
    sleep 20
    echo "---- 审计收藏表（只读） ----" >> "$LOG"
    python3 tools/verify_recheck.py --audit >> "$LOG" 2>&1
    echo "---- 清理残留 ----" >> "$LOG"
    python3 tools/verify_recheck.py --audit --apply >> "$LOG" 2>&1
    echo "---- 5 条复验 ----" >> "$LOG"
    python3 tools/verify_recheck.py >> "$LOG" 2>&1
    echo "$(date +%H:%M:%S) 全部完成" >> "$LOG"
    exit 0
  fi
  sleep 10
done
