# ITM Options Agent

Research-driven, strictly in-the-money option selling for **covered calls** and **cash-secured puts**. TradingAgents produces a directional view; this tool turns it into screened candidates and, optionally, **IBKR paper orders**.

> **Separation of concerns:** TradingAgents does research. This tool does screening and order construction. The bot does execution. No component places a real order unless you explicitly unlock live trading.

## What it does

1. **Research** — runs the TradingAgents CLI headlessly for each symbol and parses a structured signal (sentiment, conviction, thesis, risks).
2. **Gate** — the view decides which strategy is eligible (covered calls on neutral/bearish, puts on bullish/neutral by default).
3. **Chain** — fetches delayed option chains via `yahoo-finance2`.
4. **Screen** — keeps only strictly ITM strikes with a real bid, adequate extrinsic value, spread, volume, open interest, DTE and time-value yield.
5. **Rank & report** — writes a Markdown report and JSON order-ticket templates.
6. **Trade** — the bot watches `out/latest/candidates.json` and submits gated `SELL_TO_OPEN` limit orders to IBKR paper.

`Time yield` annualizes only extrinsic (time) value; `Total yield` includes intrinsic value, which is really part of the stock sale/purchase price.

## Quick start (technical users)

Requires Python 3.11+, Node 22+, an IBKR account with a **paper** account, and TWS or IB Gateway running in paper mode.

```bash
git clone <your-repo-url> itm-options-agent
cd itm-options-agent
bash scripts/setup.sh
# edit .env with TRADINGAGENTS_MODEL_API_KEY
# edit config.yaml and bot/config.yaml
bash scripts/preflight.sh
python3 main.py --refresh-research
bash scripts/trade_once.sh --refresh --dry-run   # simulated orders
bash scripts/trade_once.sh --refresh --confirm   # IBKR PAPER orders (explicit go-ahead)
```

Full setup: [`docs/INSTALL.md`](docs/INSTALL.md) · IBKR details: [`docs/IBKR_SETUP.md`](docs/IBKR_SETUP.md) · design: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · all settings: [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) · other brokers: [`docs/BROKER_ADAPTERS.md`](docs/BROKER_ADAPTERS.md) · browser dashboard: [`docs/DASHBOARD.md`](docs/DASHBOARD.md).

## Browser dashboard

```bash
bash scripts/serve.sh                 # http://127.0.0.1:8000 (read-only)
bash scripts/serve.sh --dry-run       # works without a broker
bash scripts/serve.sh --allow-close   # enables the Close button
```

A page showing positions, orders, account values and estimated option P&L, with SQLite snapshots and automatic refresh. It uses the same broker adapters as the bot. Read-only by default; the Close button requires `--allow-close` plus a browser confirmation for every order.

## Safety

- Research must come from TradingAgents: if the API key is missing, signals are labeled `fallback` and the bot refuses to trade them unless `--allow-fallback` is passed. `.env` is loaded automatically.
- Paper by default. **Sending any real broker order requires `--confirm`** (or `--confirm` via `trade_once.sh`); without it the bot refuses. `trade_once.sh` defaults to dry-run.
- Live needs three further gates: `allow_live: true`, `--live`, and `IBKR_LIVE_CONFIRM=I_UNDERSTAND`.
- `bot/KILL_SWITCH` file halts all trading immediately.
- 30-minute signal freshness limit; stale signals are never traded.
- One contract per order, one order per symbol per day, 5 orders/day, $300k capital/day, 10 open positions, 15% max spread.
- Fresh IBKR bid must sit inside a collar of the candidate limit; no quote means no order.
- Duplicate candidate IDs are remembered; dry-run and real runs use separate state files.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Disclaimer

Delayed quotes, estimates and research — not investment advice. In-the-money short options have a high chance of assignment. Verify every quote with your broker before trading. The authors are not responsible for losses. See [LICENSE](LICENSE).
