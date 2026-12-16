#!/usr/bin/env bash
# Launch IB Gateway. Override the location with IB_GATEWAY_PATH=/path/to/ibgateway.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PORT="$(.venv/bin/python -c 'import yaml; print(yaml.safe_load(open("bot/config.yaml"))["execution"]["paper_port"])')"
if ss -ltn 2>/dev/null | grep -qE ":${PORT}\b"; then
  echo "IBKR API port ${PORT} is already listening"
  exit 0
fi

GW="${IB_GATEWAY_PATH:-}"
if [ -z "$GW" ]; then
  for candidate in "$HOME/ibgateway/ibgateway" /opt/ibgateway/ibgateway "$HOME/Jts/ibgateway"; do
    if [ -x "$candidate" ]; then GW="$candidate"; break; fi
  done
fi
if [ -z "$GW" ] || [ ! -x "$GW" ]; then
  echo "IB Gateway not found. Install it from https://www.interactivebrokers.com/en/trading/ibgateway-latest.php" >&2
  echo "Then set IB_GATEWAY_PATH=/path/to/ibgateway" >&2
  exit 1
fi

export DISPLAY="${DISPLAY:-:0}"
mkdir -p out
nohup "$GW" > out/ibgateway.log 2>&1 &
echo "IB Gateway launched from $GW (log: out/ibgateway.log)."
echo "Log in to PAPER, then run scripts/preflight.sh."
