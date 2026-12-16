#!/usr/bin/env bash
# One-time setup: Python venv, npm deps, local config files.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "== Python environment =="
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -c 'import yaml, ib_async; print("python deps ok")'

echo "== Node dependency =="
if command -v npm >/dev/null 2>&1; then
  npm install --silent
  echo "npm deps ok"
else
  echo "npm not found: install Node 22+ or set YAHOO_FINANCE2_MODULE"
fi

echo "== Config =="
[ -f config.yaml ] || cp config.example.yaml config.yaml
[ -f bot/config.yaml ] || cp bot/config.example.yaml bot/config.yaml
[ -f .env ] || cp .env.example .env
echo "created config.yaml, bot/config.yaml and .env (edit them)"

echo "== Tests =="
python3 -m unittest discover -s tests -q

echo "Setup complete. Next: bash scripts/preflight.sh"
