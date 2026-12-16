"""Dry-run adapter: no broker, no orders. Used for tests and gateway-less validation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from base import BrokerAdapter
except ImportError:  # imported as bot.dryrun
    from .base import BrokerAdapter


class DryRunAdapter(BrokerAdapter):
    name = "dryrun"
    verify_quotes = False

    def __init__(self, cfg: dict[str, Any] | None = None, ledger: Path | None = None, verbose: bool = False):
        self.ledger = Path(ledger) if ledger else Path(__file__).resolve().parent / "dryrun_ledger.json"
        self.verbose = verbose
        self.fills: list[dict[str, Any]] = []

    def connect(self) -> None:
        if self.verbose:
            print("[dryrun] no broker connection")

    def disconnect(self) -> None:
        pass

    def open_positions(self) -> list[dict[str, Any]]:
        return []

    def close_position(self, contract_symbol: str, quantity: float, limit: float | None = None) -> dict[str, Any]:
        entry = {
            "ref": "CLOSE-" + contract_symbol,
            "symbol": contract_symbol,
            "quantity": abs(int(quantity)),
            "limit": float(limit or 0),
            "mode": "DRY_RUN",
            "status": "SIMULATED",
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.fills.append(entry)
        return entry

    def account_summary(self) -> dict[str, float]:
        return {"net_liquidation": 1_000_000.0, "cash": 1_000_000.0, "buying_power": 4_000_000.0}

    def open_orders(self) -> list[dict[str, Any]]:
        return list(self.fills)

    def quote(self, contract_symbol: str, fallback: dict[str, Any] | None = None) -> dict[str, float] | None:
        fallback = fallback or {}
        bid = float(fallback.get("premium_bid") or 0)
        return {"bid": bid, "ask": float(fallback.get("premium_mid") or bid)} if bid > 0 else None

    def place_order(self, contract_symbol: str, quantity: int, limit: float, ref: str) -> dict[str, Any]:
        entry = {
            "ref": ref,
            "symbol": contract_symbol,
            "quantity": int(quantity),
            "limit": float(limit),
            "mode": "DRY_RUN",
            "status": "SIMULATED",
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.fills.append(entry)
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        existing = []
        if self.ledger.exists():
            try:
                existing = json.loads(self.ledger.read_text())
            except (OSError, ValueError):
                existing = []
        existing.append(entry)
        self.ledger.write_text(json.dumps(existing, indent=2))
        return entry
