# IBKR setup for paper trading

The bot needs a local IBKR API endpoint. There is no API key to request: authentication is your IBKR username/password entered into TWS or IB Gateway.

## 1. Paper account

Log in to the Client Portal, click the head-and-shoulders icon → **Settings** → **Paper Trading Account** under Account Configuration. Create a paper username/password and enable **Share real-time market data with paper trading account**. A funded live account is required; IBKR usually provisions the paper account within one business day.

Official guide: https://www.interactivebrokers.com/support/faq/content/open-paper-trading-account-37128282

## 2. Install TWS or IB Gateway

- IB Gateway: https://www.interactivebrokers.com/en/trading/ibgateway-latest.php
- TWS: https://www.interactivebrokers.com/docs/tws-api/doc/download-tws

IB Gateway is lighter; TWS has a full trading UI. Both require a GUI login and are designed to restart daily.

## 3. Enable the API

- **TWS:** File/Edit → Global Configuration → API → Settings.
- **IB Gateway:** Configure → Settings → API → Settings.

Then:

- Check **Enable ActiveX and Socket Clients** (automatic in Gateway).
- **Uncheck Read-Only API** — otherwise no API orders are accepted.
- Socket port: **4002** for Gateway paper, **7497** for TWS paper. Match `execution.paper_port` in `bot/config.yaml`.
- Allow connections from localhost only.

After a restart, re-check the read-only flag with:

```bash
.venv/bin/python scripts/check_order_permission.py
```

It should print `ORDER PERMISSION OK`. It submits a what-if order only.

## 4. Start and verify

```bash
IB_GATEWAY_PATH=/path/to/ibgateway bash scripts/start_gateway.sh
bash scripts/preflight.sh
.venv/bin/python scripts/check_account.py
```

`preflight.sh` should report the API port listening. `check_account.py` prints the masked account id, NLV, cash, buying power, positions and open orders.

## Notes

- Live-data subscriptions are separate from paper accounts. Without them, delayed quotes may be limited and the quote collar will block orders rather than guess.
- Covered-call sizing uses `watchlist[].shares_owned` in config, not a live share query. Keep it in sync.
- Emergency stop: `touch bot/KILL_SWITCH`.
