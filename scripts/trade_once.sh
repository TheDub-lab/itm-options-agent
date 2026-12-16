#!/usr/bin/env bash
# Usage: trade_once.sh [--refresh] [--dry-run | --confirm]
# Real broker orders require --confirm. Without it this script only simulates.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

REFRESH=0
DRY=0
CONFIRM=0
for arg in "$@"; do
  case "$arg" in
    --refresh) REFRESH=1 ;;
    --dry-run) DRY=1 ;;
    --confirm) CONFIRM=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
if [ "$DRY" -eq 1 ] && [ "$CONFIRM" -eq 1 ]; then
  echo "choose either --dry-run or --confirm" >&2
  exit 2
fi
if [ "$DRY" -eq 0 ] && [ "$CONFIRM" -eq 0 ]; then
  echo "No go-ahead given: running in DRY-RUN mode. Use --confirm to send real paper orders."
  DRY=1
fi

if [ "$REFRESH" -eq 1 ]; then
  python3 main.py --refresh-research
else
  python3 main.py --skip-research
fi

bash scripts/preflight.sh

if [ "$DRY" -eq 1 ]; then
  .venv/bin/python bot/bot.py --once --dry-run
else
  .venv/bin/python bot/bot.py --once --confirm
fi
