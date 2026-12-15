#!/usr/bin/env bash
cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] || { echo "먼저 ./scripts/install_ubuntu.sh 를 실행하세요."; exit 1; }
exec .venv/bin/python -m eve "$@"
