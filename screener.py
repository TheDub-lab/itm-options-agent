"""Turn research signals + option chains into ranked, strict-ITM order candidates."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from quant import contract_metrics


def _signal_score(strategy: str, signal: dict[str, Any]) -> float:
    sentiment, conviction = signal.get("sentiment", "neutral"), int(signal.get("conviction", 2))
    if strategy == "covered_call":
        base = {"bullish": 0.40, "neutral": 1.0, "bearish": 0.90}.get(sentiment, 0.5)
    else:
        base = {"bullish": 1.0, "neutral": 0.80, "bearish": 0.0}.get(sentiment, 0.5)
    return base * (0.70 + 0.06 * conviction)


def _score(metrics: dict[str, Any], contract: dict[str, Any], strategy: str,
           signal: dict[str, Any], spot: float, cfg: dict[str, Any]) -> float:
    w = cfg["scoring"]
    target = float(w.get("yield_target", 0.25)) or 0.25
    yield_score = min(metrics["annualized_extrinsic_yield"] / target, 1.0)

    volume_score = min(float(contract.get("volume") or 0) / 100.0, 1.0)
    oi_score = min(float(contract.get("open_interest") or 0) / 500.0, 1.0)
    spread = metrics["spread_pct"] if metrics["spread_pct"] is not None else 0.25
    spread_quality = 1.0 - min(spread / 0.5, 1.0)
    liquidity_score = (0.6 * volume_score + 0.4 * oi_score) * (0.5 + 0.5 * spread_quality)

    strike = float(contract["strike"])
    depth = ((spot - strike) / spot) if strategy == "covered_call" else ((strike - spot) / spot)
    depth_score = 1.0 - min(max(depth, 0.0) / 0.15, 1.0)
    assignment_score = 1.0 - metrics["assignment_probability"]

    parts = {
        "weight_yield": yield_score,
        "weight_liquidity": liquidity_score,
        "weight_signal": _signal_score(strategy, signal),
        "weight_itm_depth": depth_score,
        "weight_assignment": assignment_score,
    }
    total_weight = sum(float(w.get(k, 0)) for k in parts) or 1.0
    return round(sum(float(w.get(k, 0)) * v for k, v in parts.items()) / total_weight, 4)


def _passes_screen(metrics: dict[str, Any], contract: dict[str, Any],
                   spot: float, strike: float, strategy: str, cfg: dict[str, Any]) -> bool:
    s = cfg["screen"]
    dte = metrics["dte"]
    if not (int(s["min_dte"]) <= dte <= int(s["max_dte"])):
        return False
    if s.get("require_bid", False) and not (contract.get("bid") and float(contract["bid"]) > 0):
        return False
    if metrics["premium_bid"] < float(s["min_bid"]):
        return False
    max_premium = s.get("max_premium")
    if max_premium is not None and metrics["premium_bid"] > float(max_premium):
        return False
    # Never sell below intrinsic value: that is giving away money immediately.
    if metrics["extrinsic"] <= float(s.get("min_extrinsic", 0.0)):
        return False
    if metrics["spread_pct"] is not None and metrics["spread_pct"] > float(s["max_spread_pct"]):
        return False
    if float(contract.get("volume") or 0) < float(s["min_volume"]):
        return False
    if float(contract.get("open_interest") or 0) < float(s["min_open_interest"]):
        return False
    if metrics["annualized_extrinsic_yield"] < float(s["min_annualized_yield"]):
        return False
    if metrics["assignment_probability"] > float(s["max_assignment_probability"]):
        return False

    buffer = float(s.get("itm_buffer_pct", 0.0))
    if strategy == "covered_call":
        if not strike < spot:
            return False
        if strike > spot * (1 - buffer):
            return False
    else:
        if not strike > spot:
            return False
        if strike < spot * (1 + buffer):
            return False
    return True


def _capacity(strategy: str, symbol_cfg: dict[str, Any], strike: float, cfg: dict[str, Any]) -> int:
    cap = max(0, int(cfg["screen"].get("max_contracts", 1)))
    if strategy == "covered_call":
        return min(cap, int(symbol_cfg.get("shares_owned") or 0) // 100)
    power = float(cfg.get("account", {}).get("buying_power", 0))
    per_contract = max(strike * 100, 1)
    return min(cap, int(power // per_contract))


def _rationale(strategy: str, contract: dict[str, Any], metrics: dict[str, Any],
               signal: dict[str, Any], spot: float) -> str:
    strike = float(contract["strike"])
    depth = abs(strike - spot) / spot * 100
    thesis = (signal.get("thesis") or "").strip().rstrip(".")
    view = f"{signal.get('sentiment')} (conviction {signal.get('conviction')})"
    if strategy == "covered_call":
        action = f"Selling a {depth:.1f}% in-the-money call {metrics['dte']}DTE for ${metrics['premium_bid']:.2f} bid"
    else:
        action = f"Selling a {depth:.1f}% in-the-money put {metrics['dte']}DTE for ${metrics['premium_bid']:.2f} bid"
    text = (
        f"Research: {view}. {thesis}. {action}; time-value yield ~{metrics['annualized_extrinsic_yield']*100:.1f}% "
        f"annualized (~{metrics['annualized_yield']*100:.1f}% including intrinsic)."
    )
    return text[:600]


def build_candidates(
    cfg: dict[str, Any],
    chains: dict[str, Any],
    signals: dict[str, dict[str, Any]],
    today: date | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    today = today or date.today()
    candidates: list[dict[str, Any]] = []
    stats: dict[str, Any] = {"by_symbol": {}, "skipped": {}}

    def skip(reason: str) -> None:
        stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1

    chain_by_symbol = {c["symbol"].upper(): c for c in chains.get("chains", [])}
    for err in chains.get("errors", []):
        skip(f"chain error: {err.get('symbol')}")

    for symbol_cfg in cfg.get("watchlist", []):
        symbol = str(symbol_cfg["symbol"]).upper()
        chain = chain_by_symbol.get(symbol)
        symbol_stats: dict[str, Any] = {}
        stats["by_symbol"][symbol] = symbol_stats
        if not chain:
            skip(f"{symbol}: no chain")
            symbol_stats["status"] = "no chain"
            continue
        spot = chain.get("spot")
        if not spot or spot <= 0:
            skip(f"{symbol}: no spot")
            symbol_stats["status"] = "no spot"
            continue

        signal = signals.get(symbol, {})
        symbol_stats["signal"] = signal.get("sentiment")
        symbol_stats["spot"] = spot
        symbol_stats["candidates"] = 0

        for strategy, strategy_cfg in cfg.get("strategies", {}).items():
            if not strategy_cfg.get("enabled", True):
                continue
            allowed = [s.lower() for s in strategy_cfg.get("allowed_sentiments", ["bullish", "neutral", "bearish"])]
            if signal.get("sentiment", "neutral") not in allowed:
                skip(f"{symbol}/{strategy}: sentiment gate")
                symbol_stats[f"{strategy}_gate"] = "blocked by research"
                continue

            option_type = "CALL" if strategy == "covered_call" else "PUT"
            found: list[dict[str, Any]] = []
            for exp in chain.get("expirations", []):
                for contract in exp.get(option_type.lower() + "s", []):
                    strike = float(contract.get("strike") or 0)
                    if strike <= 0:
                        continue
                    basis = symbol_cfg.get("cost_basis") if strategy == "covered_call" else None
                    metrics = contract_metrics(contract, spot, today, cfg["model"], basis=basis)
                    if not _passes_screen(metrics, contract, spot, strike, strategy, cfg):
                        continue
                    contracts = _capacity(strategy, symbol_cfg, strike, cfg)
                    if contracts <= 0:
                        skip(f"{symbol}/{strategy}: no capacity")
                        continue
                    score = _score(metrics, contract, strategy, signal, spot, cfg)
                    ident = re.sub(r"[^A-Za-z0-9-]", "-", f"{symbol}-{strategy}-{contract.get('contract_symbol', '')}")
                    risks = list(signal.get("risks") or [])[:2]
                    risks.append(f"Assignment probability ~{metrics['assignment_probability']*100:.0f}% (delta-based estimate).")
                    risks.append("Quotes are delayed; use a limit order and verify before placing anything.")
                    found.append(
                        {
                            "id": ident,
                            "mode": cfg.get("mode", "signal_only"),
                            "action": "SELL_TO_OPEN",
                            "strategy": strategy,
                            "symbol": symbol,
                            "spot": round(spot, 4),
                            "research": {
                                "sentiment": signal.get("sentiment"),
                                "conviction": signal.get("conviction"),
                                "source": signal.get("source"),
                                "thesis": signal.get("thesis"),
                            },
                            "contract": {
                                "contract_symbol": contract.get("contract_symbol"),
                                "type": option_type,
                                "expiration": contract.get("expiration"),
                                "strike": strike,
                                "bid": contract.get("bid"),
                                "ask": contract.get("ask"),
                            },
                            "contracts": contracts,
                            "order_ticket_template": {
                                "action": "SELL_TO_OPEN",
                                "symbol": contract.get("contract_symbol"),
                                "quantity": contracts,
                                "order_type": "LIMIT",
                                "limit_price": metrics["premium_bid"],
                                "time_in_force": "DAY",
                            },
                            "metrics": metrics,
                            "estimated_credit": round(metrics["premium_bid"] * 100 * contracts, 2),
                            "capital_at_risk": round(metrics["capital_per_contract"] * contracts, 2),
                            "score": score,
                            "rationale": _rationale(strategy, contract, metrics, signal, spot),
                            "risk_notes": risks,
                        }
                    )
            found.sort(key=lambda x: (-x["score"], -x["metrics"]["annualized_yield"]))
            top = found[: int(cfg["screen"].get("top_per_strategy", 3))]
            candidates.extend(top)
            symbol_stats[f"{strategy}_candidates"] = len(top)
            symbol_stats["candidates"] += len(top)

    candidates.sort(key=lambda x: -x["score"])
    stats["total"] = len(candidates)
    return candidates, stats
