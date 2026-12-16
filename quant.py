"""Small pricing helpers — standard library only (no numpy/scipy needed)."""

from __future__ import annotations

import math
from datetime import date
from typing import Any


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def black_scholes_delta(
    spot: float,
    strike: float,
    years: float,
    sigma: float,
    rate: float,
    dividend: float = 0.0,
    option_type: str = "CALL",
) -> float:
    if spot <= 0 or strike <= 0 or years <= 0 or sigma <= 0:
        # Expiries almost upon us: use intrinsic-style delta for deep ITM/OTM.
        if option_type == "CALL":
            return 1.0 if spot > strike else 0.0
        return -1.0 if spot < strike else 0.0
    d1 = (
        math.log(spot / strike)
        + (rate - dividend + 0.5 * sigma * sigma) * years
    ) / (sigma * math.sqrt(years))
    if option_type == "CALL":
        return norm_cdf(d1)
    return norm_cdf(d1) - 1.0


def contract_metrics(
    contract: dict[str, Any],
    spot: float,
    today: date,
    model_cfg: dict[str, Any],
    basis: float | None = None,
) -> dict[str, Any]:
    """Compute screening metrics for one short option contract."""
    kind = str(contract.get("type", "")).upper()
    strike = float(contract.get("strike") or 0)
    bid = contract.get("bid")
    ask = contract.get("ask")
    last = contract.get("last_price")
    premium = float(bid) if bid is not None and bid > 0 else 0.0
    if premium <= 0 and last is not None and last > 0:
        premium = float(last) * 0.95  # conservative stand-in when there is no bid
    bid_ask = (float(ask) - float(bid)) if (bid is not None and ask is not None) else None
    mid = (float(bid) + float(ask)) / 2 if (bid is not None and ask is not None) else None
    spread_pct = (bid_ask / mid) if (mid and mid > 0 and bid_ask is not None) else None

    expiry = date.fromisoformat(contract["expiration"][:10])
    dte = (expiry - today).days
    years = max(dte, 1) / 365.0
    iv = contract.get("implied_volatility")
    # Yahoo sometimes returns ~1e-5 IV; treat implausible values as missing.
    sigma = float(iv) if iv and float(iv) >= 0.01 else float(model_cfg.get("fallback_iv", 0.30))
    rate = float(model_cfg.get("risk_free_rate", 0.04))
    dividend = float(model_cfg.get("dividend_yield", 0.0))

    delta = black_scholes_delta(spot, strike, years, sigma, rate, dividend, kind)
    assignment_probability = delta if kind == "CALL" else -delta
    assignment_probability = min(1.0, max(0.0, assignment_probability))

    if kind == "CALL":
        intrinsic = max(0.0, spot - strike)
        capital = (basis or spot) * 100
        break_even = (basis or spot) - premium
    else:
        intrinsic = max(0.0, strike - spot)
        capital = strike * 100
        break_even = strike - premium

    extrinsic = premium - intrinsic
    # premium is per share; capital is per 100-share contract.
    annualized = (premium * 100.0 / capital * 365.0 / dte) if (capital > 0 and dte > 0) else 0.0
    # Intrinsic value is just part of the stock sale/purchase price, not income.
    extrinsic_annualized = (
        max(extrinsic, 0.0) * 100.0 / capital * 365.0 / dte if (capital > 0 and dte > 0) else 0.0
    )

    return {
        "dte": dte,
        "premium_bid": round(premium, 4),
        "premium_mid": round(mid, 4) if mid else None,
        "spread_pct": round(spread_pct, 4) if spread_pct is not None else None,
        "intrinsic": round(intrinsic, 4),
        "extrinsic": round(extrinsic, 4),
        "break_even": round(break_even, 4),
        "annualized_yield": round(annualized, 5),
        "annualized_extrinsic_yield": round(extrinsic_annualized, 5),
        "assignment_probability": round(assignment_probability, 4),
        "capital_per_contract": round(capital, 2),
        "delta": round(delta, 4),
        "implied_volatility": round(sigma, 4),
    }
