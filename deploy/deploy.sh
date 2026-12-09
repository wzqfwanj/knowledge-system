#!/usr/bin/env bash
# 本地执行：构建前端 + 同步后端/静态产物到 aliyun + 重启服务
# 前置：ssh aliyun 可用；已跑过 deploy/setup-server.sh；Caddy 路由已加
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> build frontend (Vue 3 + Vite)"
(cd frontend && npm install --no-audit --no-fund && npm run build)

echo "==> upload backend"
ssh aliyun 'mkdir -p /opt/knowledge/dist'
scp app.py db.py ai.py requirements.txt aliyun:/opt/knowledge/
if [ -f .env ]; then
  scp .env aliyun:/opt/knowledge/.env
  ssh aliyun 'chmod 600 /opt/knowledge/.env'
else
  echo "warn: 本地没有 .env，服务器沿用已有的 /opt/knowledge/.env"
fi

echo "==> upload frontend dist"
ssh aliyun 'rm -rf /opt/knowledge/dist && mkdir -p /opt/knowledge/dist'
scp -r frontend/dist/* aliyun:/opt/knowledge/dist/

echo "==> restart service"
ssh aliyun 'systemctl restart knowledge && sleep 1 && systemctl is-active knowledge'
echo "deployed: https://wkeeli.cn/know/"
