# Local browser trade monitor

A read-only web page that polls your broker through the same adapter registry the bot uses. It never places orders.

## Run

```bash
bash scripts/serve.sh                 # http://127.0.0.1:8000
bash scripts/serve.sh --dry-run       # no broker needed, uses simulator
bash scripts/serve.sh --port 8080 --interval 30
```

Open the URL in a browser. The page refreshes automatically every 30 seconds.

## What it shows

- Status banner: connected, or broker unavailable with the last good snapshot retained
- Net liquidation, cash, buying power, position and order counts
- Positions table with quantity, average cost, days-to-expiry, current bid/ask and estimated unrealized P&L on short options
- Working orders table
- Error status from the last poll

API endpoints: `/api/snapshot`, `/api/history?limit=200`, `/api/status`, and `POST /api/refresh`.

## How it works

`WatchService` uses a **different client ID** from the trading bot, connects, reads positions/orders/account summary, fetches quotes only for option positions, computes P&L, and writes a JSON snapshot into SQLite at `out/dashboard/snapshots.db`. It keeps the last 500 snapshots and retains the last good one when a poll fails.

P&L on a short option is estimated as `credit received - current ask × 100`. It needs a current bid/ask from your broker; without a market-data subscription this shows `-` and NLV remains the reliable number.

## Closing a position

The Close button is **off by default**. Start with:

```bash
bash scripts/serve.sh --allow-close
```

Each click still opens a browser confirmation showing the contract, quantity, estimated P&L, and price side. Only then does the server send a `BUY_TO_CLOSE` order (or `SELL_TO_CLOSE` for a long) at the current ask/bid as a DAY limit. `POST /api/close` also requires `confirm: true` in the body, so a stray request cannot close anything.

Without `--allow-close`, the button is hidden and `/api/close` returns HTTP 403.

## Security

- Binds to `127.0.0.1` by default. Do not expose it to the public internet without authentication and HTTPS.
- No broker credentials are stored by the dashboard; it uses whatever your adapter/environment already provides.
- For multi-user deployment, add authentication, per-user credentials and a real database before exposing it.
