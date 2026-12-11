#!/usr/bin/env bash
# Create the project virtualenv and install dependencies.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "需要 Python 3.10+，请先安装。" >&2
  exit 1
fi

python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt

# The renderer prefers the Google Chrome already installed on the machine, so
# the bundled Chromium download is only needed as a fallback.
if [ -d "/Applications/Google Chrome.app" ]; then
  echo "检测到 Google Chrome，渲染兜底将直接使用它，无需下载内置浏览器。"
else
  ./.venv/bin/python -m playwright install chromium || \
    echo "提示：内置 Chromium 下载失败，渲染兜底可能不可用。"
fi

echo
echo "安装完成。试试："
echo "  ./rh --help"
echo "  ./rh https://example.com/article"
