#!/bin/bash
set -eu
cd "$(dirname "$0")"
trap 'echo "실행 실패 · 위의 오류를 확인해 주세요."; read -r -p "Enter로 닫기" _' ERR
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
  echo 'Python 3.11 이상이 필요합니다. https://www.python.org/downloads/'
  exit 1
fi
if ! command -v npm >/dev/null; then
  echo 'Node.js와 npm을 먼저 설치하세요. https://nodejs.org/'
  exit 1
fi
test -x web/.venv/bin/python || python3 -m venv web/.venv
if ! cmp -s web/requirements.txt web/.venv/installed.txt; then
  web/.venv/bin/python -m pip install -r web/requirements.txt
  cp web/requirements.txt web/.venv/installed.txt
fi
if ! cmp -s web/package.json web/node_modules/installed.json; then
  npm install --prefix web --no-package-lock --no-audit --no-fund --ignore-scripts
  cp web/package.json web/node_modules/installed.json
fi
exec web/.venv/bin/python -m web.server
