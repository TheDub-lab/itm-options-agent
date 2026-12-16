#!/usr/bin/env bash
# Checks everything before any paper order is sent. Places no orders.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "== tests =="
python3 -m unittest discover -s tests -q
echo "tests ok"

echo "== python env =="
.venv/bin/python -c 'import ib_async, yaml; print("ib_async", ib_async.__version__, "and PyYAML available")'

echo "== signals =="
python3 - <<'PY'
import json
from datetime import datetime, timezone
p = json.load(open("out/latest/candidates.json"))
age = (datetime.now(timezone.utc) - datetime.fromisoformat(p["generated_at"].replace("Z", "+00:00"))).total_seconds() / 60
prices = [c["metrics"]["premium_bid"] for c in p["candidates"]]
print(f"generated {p['generated_at']} ({age:.1f} min old)")
print(f"candidates {len(p['candidates'])}, max bid ${max(prices) if prices else 0:.2f}")
if age > 30:
    print("STALE: rerun main.py before trading")
elif not prices:
    print("NO CANDIDATES")
elif max(prices) > 20:
    print("PRICE CAP BREACHED")
else:
    print("signals ok")
PY

echo "== IBKR gateway =="
PORT="$(.venv/bin/python -c 'import yaml; print(yaml.safe_load(open("bot/config.yaml"))["execution"]["paper_port"])')"
if ss -ltn 2>/dev/null | grep -qE ":${PORT}\b"; then
  echo "IBKR API port ${PORT} is listening"
else
  echo "NO IBKR API PORT ${PORT} - start IB Gateway in PAPER mode and log in"
fi

echo "== kill switch =="
if [ -f bot/KILL_SWITCH ]; then
  echo "KILL SWITCH ACTIVE - bot will not trade"
else
  echo "kill switch clear"
fi

echo "== state =="
.venv/bin/python bot/bot.py --status
