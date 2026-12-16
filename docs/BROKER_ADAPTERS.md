# Adding a broker

The bot is broker-agnostic by design. Everything broker-specific lives in one adapter that implements `bot.base.BrokerAdapter`. The trading loop, risk gates, dedupe and reporting do not change.

## The contract

Implement these five methods:

```python
from bot.base import BrokerAdapter

class MyBrokerAdapter(BrokerAdapter):
    name = "mybroker"
    verify_quotes = True   # False only for simulators

    def connect(self): ...
    def disconnect(self): ...
    def open_positions(self) -> list[dict]: ...
    def quote(self, contract_symbol, fallback=None) -> dict | None: ...
    def place_order(self, contract_symbol, quantity, limit, ref) -> dict: ...
```

Required shapes:

- `open_positions()` → `[{"contract_symbol": "AAPL270115C00325000", "quantity": -1.0}, ...]`
- `quote()` → `{"bid": 12.30, "ask": 12.45}` or `None` when no fresh quote exists. Returning `None` blocks the trade — never guess.
- `place_order()` → `{"order_id": ..., "status": ..., "mode": "PAPER"}` plus any extra fields you want recorded.

## Register it

Add one line to `bot/adapters.py`:

```python
REGISTRY["mybroker"] = lambda cfg, live, verbose: MyBrokerAdapter(cfg, live=live, verbose=verbose)
```

Then set `execution.adapter: mybroker` in `bot/config.yaml`. `--dry-run` still overrides to the simulator.

## Existing adapters

| Name | Purpose |
|---|---|
| `ibkr` | Interactive Brokers via `ib_async`; paper-first, live behind three gates |
| `dryrun` | Simulated fills in `bot/dryrun_ledger.json`; no broker needed |

## Notes

- Put broker credentials in environment variables or a secrets manager, never in config.yaml.
- Keep `verify_quotes = True` for real brokers: the collar rejects stale prices.
- Add tests that mock the broker client; `tests/test_bot.py` shows the registry pattern.
- Broker-specific option-symbol formats should be translated inside the adapter; the rest of the bot uses the normalized `SYMBOL YYMMDDC/P Strike` form.
