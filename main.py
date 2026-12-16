#!/usr/bin/env python3
"""Signals-only options agent: TradingAgents research -> strict-ITM candidate tickets.

Usage:
  python3 main.py
  python3 main.py --symbols AAPL,MSFT --refresh-research
  python3 main.py --skip-research
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from chain import fetch_chains
from report import DISCLAIMER, write_outputs
from screener import build_candidates
from ta_signal import ResearchError, _neutral_signal, research_symbol

ROOT = Path(__file__).resolve().parent


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE pairs from .env without overriding the real environment."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_config(path: Path) -> dict:
    with path.open() as fh:
        cfg = yaml.safe_load(fh) or {}
    if not cfg.get("watchlist"):
        raise ValueError("config.yaml needs at least one watchlist entry")
    return cfg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "config.yaml"))
    parser.add_argument("--symbols", help="comma-separated override of the watchlist")
    parser.add_argument("--skip-research", action="store_true", help="use neutral fallback signals")
    parser.add_argument("--refresh-research", action="store_true", help="ignore the research cache")
    parser.add_argument("--output", help="override output directory")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    load_env_file(ROOT / ".env")
    cfg = load_config(Path(args.config))
    if args.symbols:
        wanted = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        by_symbol = {str(e["symbol"]).upper(): e for e in cfg["watchlist"]}
        cfg["watchlist"] = [by_symbol.get(s, {"symbol": s}) for s in wanted]
    symbols = [str(e["symbol"]).upper() for e in cfg["watchlist"]]

    if args.skip_research:
        cfg["research"]["enabled"] = False
    warnings: list[str] = []
    signals: dict[str, dict] = {}
    cache_dir = ROOT / ".cache" / "research"

    for symbol in symbols:
        try:
            signals[symbol] = research_symbol(
                symbol, cfg["research"], cache_dir, refresh=args.refresh_research, verbose=args.verbose
            )
        except ResearchError as exc:
            warnings.append(str(exc))
            signals[symbol] = _neutral_signal(symbol, str(exc), cached=False)
            print(f"[warn] {exc}", file=sys.stderr)

    fallback = [s for s in signals.values() if s.get("fallback") or s.get("source") == "fallback"]
    if fallback:
        warnings.append(
            "FALLBACK SIGNALS: no TradingAgents research was available; candidates are rule-only. "
            "The bot will refuse to trade them unless explicitly allowed."
        )
    if cfg.get("screen", {}).get("strict_itm") is False:
        warnings.append("WARNING: strict_itm is disabled in config; non-ITM strikes may appear.")

    chains = fetch_chains(symbols, int(cfg["screen"].get("max_expirations", 8)))
    candidates, stats = build_candidates(cfg, chains, signals)
    stats["warnings"] = warnings

    out_cfg = cfg.get("output", {})
    out_dir = Path(args.output) if args.output else ROOT / str(out_cfg.get("directory", "out"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_dir / stamp

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": cfg.get("mode", "signal_only"),
        "note": "No broker connection. No orders placed.",
        "disclaimer": DISCLAIMER,
        "signals_are_fallback": bool(fallback),
        "signals": signals,
        "chains_as_of": chains.get("as_of"),
        "stats": stats,
        "candidates": candidates,
    }
    files = write_outputs(payload, run_dir)

    latest = out_dir / "latest"
    latest.mkdir(parents=True, exist_ok=True)
    (latest / "candidates.json").write_text(json.dumps(payload, indent=2))
    (latest / "report.md").write_text(Path(files["report"]).read_text())

    print(f"Candidates: {stats.get('total', 0)}")
    print(f"Report:     {files['report']}")
    print(f"JSON:       {files['candidates']}")
    print(f"Latest:     {latest / 'report.md'}")
    for warning in warnings:
        print(f"[warn] {warning}", file=sys.stderr)
    print(DISCLAIMER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
