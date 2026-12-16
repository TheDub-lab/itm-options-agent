"""Read-only polling service: snapshots the broker through an adapter."""

from __future__ import annotations

import copy
import re
from datetime import date, datetime, timezone
from typing import Any

from bot.adapters import build_adapter
from dashboard.store import SnapshotStore

OPTION_SYMBOL = re.compile(r"(\d{6})([CP])(\d{8})")


def dte_from_symbol(symbol: str) -> int | None:
    match = OPTION_SYMBOL.search(symbol.replace(" ", ""))
    if not match:
        return None
    raw = "20" + match.group(1)
    try:
        expiry = date(int(raw[:4]), int(raw[4:6]), int(raw[6:]))
    except ValueError:
        return None
    return (expiry - date.today()).days


class WatchService:
    def __init__(self, cfg: dict[str, Any], store: SnapshotStore, adapter: Any | None = None):
        broker_cfg = copy.deepcopy(cfg)
        broker_cfg["execution"]["client_id"] = int(broker_cfg["execution"].get("client_id", 17)) + 10
        self.adapter = adapter or build_adapter(
            broker_cfg["execution"].get("adapter", "ibkr"),
            cfg=broker_cfg, live=False, dry_run=False, verbose=False,
        )
        self.store = store

    def refresh(self) -> dict[str, Any]:
        try:
            self.adapter.connect()
            positions = self.adapter.open_positions()
            orders = self.adapter.open_orders()
            account = self.adapter.account_summary()
            quotes: dict[str, Any] = {}
            for position in positions:
                symbol = str(position.get("contract_symbol", "")).replace(" ", "")
                if OPTION_SYMBOL.search(symbol):
                    quotes[symbol] = self.adapter.quote(symbol)

            for position in positions:
                symbol = str(position.get("contract_symbol", "")).replace(" ", "")
                quote = quotes.get(symbol)
                position["symbol"] = symbol
                position["dte"] = dte_from_symbol(symbol)
                position["unrealized_pnl"] = None
                if quote and quote.get("ask") and position.get("quantity", 0) < 0 and position.get("avg_cost"):
                    # IBKR reports option avgCost in dollars per contract already.
                    credit = abs(float(position["avg_cost"]))
                    cover = float(quote["ask"]) * 100
                    position["unrealized_pnl"] = round(credit - cover, 2)

            payload = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "status": "ok",
                "error": "",
                "account": account,
                "positions": positions,
                "orders": orders,
                "quotes": quotes,
            }
            self.store.save(payload)
            self.store.set_meta("status", "ok")
            self.store.set_meta("last_error", "")
            return payload
        except Exception as exc:  # noqa: BLE001 - surface the error in the UI, keep last good snapshot
            last = self.store.latest() or {
                "ts": datetime.now(timezone.utc).isoformat(),
                "status": "error", "error": str(exc),
                "account": {}, "positions": [], "orders": [], "quotes": {},
            }
            last = dict(last)
            last["status"] = "error"
            last["error"] = str(exc)
            self.store.set_meta("status", "error")
            self.store.set_meta("last_error", str(exc))
            return last
        finally:
            try:
                self.adapter.disconnect()
            except Exception:  # noqa: BLE001
                pass

    def close_position(self, symbol: str, quantity: float) -> dict[str, Any]:
        """Close an existing position. Caller must have already confirmed with the user."""
        result: dict[str, Any]
        try:
            self.adapter.connect()
            result = self.adapter.close_position(symbol, quantity)
            result["status"] = "ok"
            self.store.set_meta("last_close", str(result))
        except Exception as exc:  # noqa: BLE001
            result = {"status": "error", "error": str(exc), "symbol": symbol}
            self.store.set_meta("last_close", str(result))
        finally:
            try:
                self.adapter.disconnect()
            except Exception:  # noqa: BLE001
                pass
        return result
