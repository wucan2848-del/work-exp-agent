#!/usr/bin/env bash
# 工作经验积累 Agent — Linux / macOS 一键启动
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/backend"

if [ ! -d .venv ]; then
  echo "创建虚拟环境并安装依赖…"
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

echo ""
echo "启动后浏览器打开: http://127.0.0.1:8000/"
echo "首次使用请到「模型配置」填写您自己的 API Key（费用自理）"
echo ""

.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
