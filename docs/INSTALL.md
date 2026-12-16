# Installation

## Prerequisites

- Python 3.11+ (`python3 -m venv` must work)
- Node 22+ and npm
- An IBKR account with a **paper** account enabled (see `IBKR_SETUP.md`)
- TWS or IB Gateway installed and running in paper mode

## Steps

```bash
git clone <your-repo-url> itm-options-agent
cd itm-options-agent
bash scripts/setup.sh
```

`setup.sh` creates `.venv`, installs Python and npm dependencies, copies `config.example.yaml` to `config.yaml`, `bot/config.example.yaml` to `bot/config.yaml`, and `.env.example` to `.env`.

## Configure

1. `.env` — set `TRADINGAGENTS_MODEL_API_KEY` for the TradingAgents CLI. `main.py` loads `.env` automatically. Without a key, runs fall back to neutral "fallback" signals, and **the bot refuses to trade them** unless you pass `--allow-fallback`. That prevents rule-only trades from being mistaken for research-driven ones.
2. `config.yaml` — watchlist, shares owned, cost basis, buying power, screen filters, weights.
3. `bot/config.yaml` — IBKR host/port/client ID, limits, quote collar.

TradingAgents CLI is auto-detected as `tradingagents` on `PATH`, then `~/Projects/TradingAgents/dist/cli/main.js`. Set `research.cli_cmd` explicitly if yours lives elsewhere.

## Verify

```bash
bash scripts/preflight.sh
.venv/bin/python scripts/check_account.py
.venv/bin/python scripts/check_order_permission.py
.venv/bin/python bot/bot.py --once --dry-run
```

`check_order_permission.py` submits a **what-if** order only; nothing executes. It should report `ORDER PERMISSION OK`.

## Run

```bash
python3 main.py --refresh-research        # fresh research + candidates
bash scripts/trade_once.sh --refresh --dry-run
bash scripts/trade_once.sh --refresh --confirm   # IBKR PAPER orders, explicit go-ahead required
```

## Updating

```bash
git pull
.venv/bin/pip install -r requirements.txt
npm install
python3 -m unittest discover -s tests -q
```
