#!/usr/bin/env bash
# Usage: trade_once.sh [--refresh] [--dry-run]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

REFRESH=0
DRY=0
for arg in "$@"; do
  case "$arg" in
    --refresh) REFRESH=1 ;;
    --dry-run) DRY=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ "$REFRESH" -eq 1 ]; then
  python3 main.py --refresh-research
else
  python3 main.py --skip-research
fi

bash scripts/preflight.sh

if [ "$DRY" -eq 1 ]; then
  .venv/bin/python bot/bot.py --once --dry-run
else
  .venv/bin/python bot/bot.py --once
fi
