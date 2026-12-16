"""Human-readable Markdown report and machine-readable JSON output."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DISCLAIMER = (
    "SIGNALS ONLY — no order was sent and no broker was contacted. Prices are delayed. "
    "Verify every quote, strike, expiration and contract multiplier with your broker before "
    "trading. Covered calls require 100 shares per contract; cash-secured puts require the "
    "full strike amount in cash. Options can lose money; assignment is possible at any time."
)


def render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# In-the-money options candidates")
    lines.append("")
    lines.append(f"Generated: {payload['generated_at']}  ")
    lines.append(f"Mode: **{payload['mode']}**  ")
    lines.append(f"Candidates: {payload['stats'].get('total', 0)}")
    lines.append("")
    lines.append(f"> {DISCLAIMER}")
    lines.append("")

    lines.append("## Research signals")
    lines.append("")
    lines.append("| Symbol | View | Conviction | Source | Thesis |")
    lines.append("|---|---|---:|---|---|")
    for symbol, signal in payload.get("signals", {}).items():
        thesis = str(signal.get("thesis", "")).replace("|", "\\|")[:140]
        lines.append(
            f"| {symbol} | {signal.get('sentiment')} | {signal.get('conviction')} | "
            f"{signal.get('source')} | {thesis} |"
        )
    lines.append("")

    candidates = payload.get("candidates", [])
    if not candidates:
        lines.append("No candidates passed the screen. Widening the filters or adding capital/shares may help.")
        lines.append("")
    else:
        lines.append("## Ranked candidates")
        lines.append("")
        lines.append(
            "| # | Strategy | Symbol | Expiry | Type | Strike | Bid | DTE | Time yield | Total yield | Assign ~ | # | Score |"
        )
        lines.append("|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for i, c in enumerate(candidates, 1):
            m, k = c["metrics"], c["contract"]
            lines.append(
                f"| {i} | {c['strategy']} | {c['symbol']} | {k['expiration']} | {k['type']} | "
                f"{k['strike']:.2f} | ${m['premium_bid']:.2f} | {m['dte']} | "
                f"{m['annualized_extrinsic_yield']*100:.1f}% | {m['annualized_yield']*100:.1f}% | "
                f"{m['assignment_probability']*100:.0f}% | {c['contracts']} | {c['score']:.2f} |"
            )
        lines.append("")
        lines.append("## Order tickets (review only — nothing was sent)")
        lines.append("")
        for i, c in enumerate(candidates, 1):
            m, k, t = c["metrics"], c["contract"], c["order_ticket_template"]
            lines.append(f"### {i}. {c['symbol']} {c['strategy']} — {k['contract_symbol']}")
            lines.append("")
            lines.append(
                f"- **Action:** {t['action']} {t['quantity']} contract(s) "
                f"{k['type']} {k['strike']:.2f} exp {k['expiration']}"
            )
            lines.append(f"- **Order type:** {t['order_type']} @ ${t['limit_price']:.2f} {t['time_in_force']}")
            lines.append(f"- **Estimated credit:** ${c['estimated_credit']:.2f}  ")
            lines.append(
                f"- **Break-even:** ${m['break_even']:.2f}  "
                f"**Capital at risk:** ${c['capital_at_risk']:.2f}  "
                f"**Time-value yield:** {m['annualized_extrinsic_yield']*100:.1f}%  "
                f"**Total-credit yield:** {m['annualized_yield']*100:.1f}%"
            )
            lines.append(f"- **Why:** {c['rationale']}")
            for risk in c["risk_notes"]:
                lines.append(f"- **Risk:** {risk}")
            lines.append("")

    lines.append("## Method")
    lines.append("")
    lines.append(
        "TradingAgents researches each symbol and returns a directional view; that view gates "
        "which income strategy is considered. Option chains come from Yahoo Finance (delayed) "
        "via the same `yahoo-finance2` library TradingAgents uses. Only strictly in-the-money "
        "strikes are kept: call strike < spot for covered calls, put strike > spot for cash-"
        "secured puts, with a small intrinsic buffer. Contracts are filtered by DTE, bid, "
        "bid/ask spread, volume, open interest, annualized yield and an estimated assignment "
        "probability, then ranked by time-value yield, liquidity, research alignment, ITM depth "
        "and assignment risk. `Time yield` annualizes only extrinsic (time) value; `Total yield` "
        "includes intrinsic value, which is really part of the stock sale/purchase price. "
        "Assignment probability uses a Black-Scholes delta estimate."
    )
    lines.append("")
    lines.append(DISCLAIMER)
    lines.append("")
    return "\n".join(lines)


def write_outputs(payload: dict[str, Any], directory: Path) -> dict[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    candidates_path = directory / "candidates.json"
    report_path = directory / "report.md"
    full_path = directory / "run.json"
    candidates_path.write_text(json.dumps(payload, indent=2))
    report_path.write_text(render_markdown(payload))
    full_path.write_text(json.dumps(payload, indent=2))
    return {"candidates": str(candidates_path), "report": str(report_path)}
