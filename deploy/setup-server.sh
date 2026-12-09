#!/usr/bin/env bash
# 一次性初始化 aliyun 上的运行环境（目录 / venv / systemd）
# 前置：ssh aliyun 可用，且已按 README 把 Caddy 路由加好
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> create dirs"
ssh aliyun 'mkdir -p /opt/knowledge/data/uploads /opt/knowledge/dist'

echo "==> upload requirements"
scp requirements.txt aliyun:/opt/knowledge/

echo "==> create venv and install deps"
ssh aliyun 'python3 -m venv /opt/knowledge/.venv \
  && /opt/knowledge/.venv/bin/pip install -U pip \
  && /opt/knowledge/.venv/bin/pip install -r /opt/knowledge/requirements.txt'

echo "==> install systemd unit"
scp deploy/knowledge.service aliyun:/etc/systemd/system/knowledge.service
ssh aliyun 'systemctl daemon-reload && systemctl enable knowledge'

echo "done. 接着确认 /opt/knowledge/.env 已上传（deploy.sh 会传），再 bash deploy/deploy.sh"
