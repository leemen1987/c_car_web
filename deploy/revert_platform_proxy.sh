#!/bin/bash
# 24 小时后自动回退：删除代理 drop-in、停止 relay、重启后端走直连
set -e
rm -f /etc/systemd/system/c-car-web-dev.service.d/proxy.conf
systemctl daemon-reload
systemctl disable --now platform-relay.service || true
systemctl restart c-car-web-dev
echo "[$(date '+%F %T')] 已恢复直连（移除临时代理配置）" >> /tmp/revert_platform_proxy.log
