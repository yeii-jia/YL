#!/usr/bin/env bash
# EchoWay 一路同声 · macOS / Linux 一键启动
# 做什么：找到 Python 3.10–3.12（推荐 3.12）→ 首次自动创建 .venv 并安装 requirements.txt → 启动 app.py → 尝试打开浏览器。
# 用法：
#   ./start.sh                      # 默认端口 8000
#   ./start.sh --port 8000 --no-browser
#   ./start.sh --no-venv            # 复用当前已装好依赖的 Python（最快）
#   ./start.sh --reinstall          # 强制重装依赖 / 重建环境
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
NO_VENV=0
REINSTALL=0
NO_BROWSER=0
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="${2:?--port 需要端口号}"; shift 2 ;;
    --no-venv) NO_VENV=1; shift ;;
    --reinstall) REINSTALL=1; shift ;;
    --no-browser) NO_BROWSER=1; shift ;;
    -h|--help) echo "用法: ./start.sh [--port 8000] [--no-venv] [--reinstall] [--no-browser]"; exit 0 ;;
    *) echo "未知参数: $1（--help 查看用法）" >&2; exit 2 ;;
  esac
done

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "× 未找到 $PY。请先安装 Python 3.10–3.12（推荐 3.12；macOS：brew install python@3.12；Ubuntu/Debian：sudo apt install python3 python3-venv）" >&2
  exit 1
fi
if ! "$PY" -c 'import sys; raise SystemExit(0 if (3, 10) <= sys.version_info < (3, 13) else 1)'; then
  echo "× 需要 Python 3.10–3.12（推荐 3.12；3.13+ 当前缺少 rapidocr-onnxruntime 兼容 wheel；当前：$("$PY" --version 2>&1)）" >&2
  exit 1
fi
echo "==> Python：$(command -v "$PY")（$("$PY" --version 2>&1)）"

req="requirements.txt"
[ -f "$req" ] || { echo "× 未找到 requirements.txt，请在仓库根目录运行本脚本。" >&2; exit 1; }

if [ "$NO_VENV" = "1" ]; then
  run_py="$PY"
  echo "==> 跳过虚拟环境（--no-venv），使用当前 Python"
else
  venv=".venv"
  if [ "$REINSTALL" = "1" ] && [ -d "$venv" ]; then rm -rf "$venv"; fi
  if [ ! -x "$venv/bin/python" ]; then
    echo "==> 创建虚拟环境 .venv（仅首次，约 10 秒）"
    "$PY" -m venv "$venv" || { echo "× 创建虚拟环境失败（Ubuntu/Debian 可能需要：sudo apt install python3-venv）" >&2; exit 1; }
  fi
  run_py="$venv/bin/python"
  marker="$venv/.echoway-deps"
  want="$(sha256sum "$req" 2>/dev/null | awk '{print $1}' || true)"
  if [ -z "$want" ]; then want="$(shasum -a 256 "$req" | awk '{print $1}')"; fi
  have="$(cat "$marker" 2>/dev/null || true)"
  if [ "$REINSTALL" = "1" ] || [ ! -f "$marker" ] || [ "$want" != "$have" ]; then
    echo "==> 安装依赖（首次约 5–10 分钟，视网速；依赖未变化时以后会跳过）"
    PIP_DISABLE_PIP_VERSION_CHECK=1 "$run_py" -m pip install -r "$req" || {
      echo "× 依赖安装失败。检查网络后重试；国内网络可换源：" >&2
      echo "  $run_py -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple" >&2
      exit 1
    }
    echo "$want" > "$marker"
    echo "==> 依赖安装完成"
  else
    echo "==> 依赖已安装（requirements.txt 未变化），跳过安装"
  fi
fi

export PORT
url="http://127.0.0.1:${PORT}"
echo "==> 启动 EchoWay：$url （Ctrl+C 停止）"
if [ "$NO_BROWSER" != "1" ]; then
  (
    for _ in $(seq 1 160); do
      if curl -fsS --max-time 2 "$url/api/health" >/dev/null 2>&1; then
        if command -v open >/dev/null 2>&1; then open "$url" >/dev/null 2>&1 || true
        elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$url" >/dev/null 2>&1 || true
        fi
        break
      fi
      sleep 0.75
    done
  ) &
fi
exec "$run_py" app.py
