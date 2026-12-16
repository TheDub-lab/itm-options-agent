"""Conservative pre-trade checks. Every rejection is returned with a reason."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

try:
    from store import Store
except ImportError:  # imported as bot.risk from tests
    from .store import Store

OPTION_SYMBOL = re.compile(r"^([A-Z]{1,5})\s*(\d{6})([CP])(\d{8})$")


def parse_option_symbol(symbol: str) -> dict[str, Any] | None:
    match = OPTION_SYMBOL.match((symbol or "").strip().upper())
    if not match:
        return None
    underlying, expiry, right, strike = match.groups()
    return {
        "underlying": underlying,
        "expiry": expiry,
        "right": right,
        "strike": int(strike) / 1000.0,
    }


def signal_age_minutes(payload: dict[str, Any], now: datetime | None = None) -> float | None:
    raw = payload.get("generated_at")
    if not raw:
        return None
    try:
        when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return (now - when).total_seconds() / 60.0


def static_checks(
    candidate: dict[str, Any],
    payload: dict[str, Any],
    cfg: dict[str, Any],
    store: Store,
    today: str,
) -> tuple[bool, str, int]:
    """Checks that need no broker or market data. Returns (ok, reason, contracts)."""
    limits = cfg["limits"]
    ticket = candidate.get("order_ticket_template") or {}
    contract = candidate.get("contract") or {}
    metrics = candidate.get("metrics") or {}

    if candidate.get("action") != "SELL_TO_OPEN":
        return False, "action is not SELL_TO_OPEN", 0
    if ticket.get("order_type") != "LIMIT":
        return False, "ticket is not a LIMIT order", 0
    limit = float(ticket.get("limit_price") or 0)
    if limit <= 0:
        return False, "no positive limit price", 0
    if contract.get("type") not in ("CALL", "PUT"):
        return False, "unsupported option type", 0
    parsed = parse_option_symbol(str(contract.get("contract_symbol") or ""))
    if not parsed:
        return False, "cannot parse option symbol", 0
    if abs(parsed["strike"] - float(contract.get("strike") or 0)) > 0.001:
        return False, "strike mismatch between symbol and payload", 0

    spread = metrics.get("spread_pct")
    if spread is not None and float(spread) > float(limits["max_spread_pct"]):
        return False, f"spread {spread:.1%} above cap", 0
    expiry = str(contract.get("expiration") or "")[:10]
    if expiry and expiry < date.today().isoformat():
        return False, "contract already expired", 0

    contracts = min(int(candidate.get("contracts") or 0), int(limits["max_contracts_per_order"]))
    if contracts <= 0:
        return False, "no contracts to place", 0

    capital = float(candidate.get("capital_at_risk") or 0)
    if capital <= 0:
        return False, "no capital figure", 0
    daily = store.daily(today)
    if int(daily.get("orders", 0)) >= int(limits["max_orders_per_day"]):
        return False, "daily order cap reached", 0
    if float(daily.get("capital", 0)) + capital > float(limits["max_capital_per_day"]):
        return False, "daily capital cap reached", 0

    per_symbol = 0
    for key, entry in store.data.get("processed", {}).items():
        if key.startswith(today + "|") and entry.get("symbol") == candidate.get("symbol") and entry.get("status") == "placed":
            per_symbol += 1
    if per_symbol >= int(limits["max_orders_per_symbol_per_day"]):
        return False, "per-symbol daily cap reached", 0

    return True, "ok", contracts


def quote_check(candidate: dict[str, Any], quote: dict[str, float] | None, cfg: dict[str, Any]) -> tuple[bool, str]:
    """Guard against acting on a stale or far-off price from the research run."""
    if not quote or float(quote.get("bid") or 0) <= 0:
        return False, "no current bid available from broker"
    limit = float(candidate["order_ticket_template"]["limit_price"])
    bid = float(quote["bid"])
    collar = cfg["quote_collar"]
    lower = limit * (1.0 - float(collar["max_below_limit_pct"]))
    upper = limit * (1.0 + float(collar["max_above_limit_pct"]))
    if bid < lower:
        return False, f"current bid ${bid:.2f} below collar (${lower:.2f})"
    if bid > upper:
        return False, f"current bid ${bid:.2f} far above limit ${limit:.2f} (stale candidate)"
    return True, "ok"


def position_check(candidate: dict[str, Any], open_positions: list[dict[str, Any]], cfg: dict[str, Any]) -> tuple[bool, str]:
    symbols = {str(p.get("contract_symbol") or p.get("symbol") or "").upper() for p in open_positions}
    wanted = str(candidate["contract"]["contract_symbol"]).upper()
    if wanted in symbols:
        return False, "already have an open position in this contract"
    if len(open_positions) >= int(cfg["limits"]["max_open_positions"]):
        return False, "max open positions reached"
    return True, "ok"
