#!/usr/bin/env python3
"""Trading bot: reads the signals agent's candidates.json and places gated IBKR paper orders.

    python3 bot/bot.py --status
    python3 bot/bot.py --once --dry-run
    python3 bot/bot.py --once
    python3 bot/bot.py --loop

Live trading requires ALL of: execution.allow_live=true in config.yaml, `--live`,
and IBKR_LIVE_CONFIRM=I_UNDERSTAND in the environment. No orders are sent by default
unless IBKR paper TWS/Gateway is running on port 7497.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    from dryrun import DryRunAdapter
    from risk import position_check, quote_check, signal_age_minutes, static_checks
    from store import Store
except ImportError:  # imported as a package from tests
    from .dryrun import DryRunAdapter
    from .risk import position_check, quote_check, signal_age_minutes, static_checks
    from .store import Store

ROOT = Path(__file__).resolve().parent


def load_config(path: Path) -> dict[str, Any]:
    with path.open() as fh:
        return yaml.safe_load(fh) or {}


def build_adapter(cfg: dict[str, Any], live: bool, dry_run: bool, verbose: bool):
    try:
        from adapters import build_adapter as make_adapter
    except ImportError:  # imported as bot.bot
        from .adapters import build_adapter as make_adapter

    return make_adapter(
        cfg["execution"].get("adapter", "ibkr"),
        cfg=cfg,
        live=live,
        dry_run=dry_run,
        verbose=verbose,
    )


def run_cycle(cfg: dict[str, Any], store: Store, adapter, verbose: bool, force: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"placed": [], "blocked": [], "skipped": 0}
    if store.kill_switch_active():
        result["halted"] = f"kill switch file present: {ROOT / cfg['limits']['kill_switch_file']}"
        return result

    path = (ROOT / cfg["inputs"]["candidates_file"]).resolve()
    if not path.exists():
        result["halted"] = f"no candidates file at {path}"
        return result
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        result["halted"] = f"cannot read candidates file: {exc}"
        return result

    if payload.get("signals_are_fallback") and not cfg["execution"].get("allow_fallback_signals", False):
        result["halted"] = (
            "signals are FALLBACK (TradingAgents research unavailable). "
            "Rerun main.py --refresh-research with a configured API key, "
            "or pass --allow-fallback if you accept rule-only trades."
        )
        return result

    generated_at = str(payload.get("generated_at") or "")
    if not force and generated_at and generated_at == store.last_generated_at:
        result["skipped"] = len(payload.get("candidates", []))
        return result

    age = signal_age_minutes(payload)
    max_age = float(cfg["inputs"]["max_signal_age_minutes"])
    if age is None or age > max_age:
        result["halted"] = f"stale signal ({age:.1f} min old, max {max_age:.0f}); no orders"
        if generated_at:
            store.set_last_generated_at(generated_at)
        return result

    today = date.today().isoformat()
    try:
        adapter.connect()
    except Exception as exc:  # noqa: BLE001 - a gateway outage must never lead to a blind order
        result["halted"] = f"broker connection failed ({type(exc).__name__}): {exc}"
        return result
    try:
        open_positions = adapter.open_positions()
        for candidate in payload.get("candidates", []):
            key = f"{today}|{candidate.get('id')}"
            if store.seen(key):
                result["skipped"] += 1
                continue
            symbol = candidate.get("symbol")
            ok, reason, contracts = static_checks(candidate, payload, cfg, store, today)
            if not ok:
                store.mark(key, "blocked", reason, {"symbol": symbol})
                result["blocked"].append({"symbol": symbol, "reason": reason})
                continue
            if adapter.verify_quotes:
                quote = adapter.quote(candidate["contract"]["contract_symbol"], candidate.get("metrics"))
                ok, reason = quote_check(candidate, quote, cfg)
                if not ok:
                    store.mark(key, "blocked", reason, {"symbol": symbol})
                    result["blocked"].append({"symbol": symbol, "reason": reason})
                    continue
            ok, reason = position_check(candidate, open_positions, cfg)
            if not ok:
                store.mark(key, "blocked", reason, {"symbol": symbol})
                result["blocked"].append({"symbol": symbol, "reason": reason})
                continue

            ticket = candidate["order_ticket_template"]
            order = adapter.place_order(
                candidate["contract"]["contract_symbol"],
                contracts,
                float(ticket["limit_price"]),
                ref=str(candidate.get("id", ""))[:64],
            )
            capital = float(candidate.get("capital_at_risk") or 0) * contracts
            store.mark(
                key,
                "placed",
                "ok",
                {"symbol": symbol, "capital": capital, "order": order, "mode": order.get("mode")},
            )
            store.record_order(capital)
            open_positions.append({"contract_symbol": candidate["contract"]["contract_symbol"]})
            result["placed"].append({"symbol": symbol, "id": candidate.get("id"), "order": order})
            print(f"[placed] {order.get('mode')} {symbol} {candidate['contract']['contract_symbol']} "
                  f"x{contracts} @ ${ticket['limit_price']:.2f}", flush=True)
    finally:
        store.set_last_generated_at(generated_at)
        store.save()
        adapter.disconnect()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "config.yaml"))
    parser.add_argument("--once", action="store_true", help="process the current candidates file once")
    parser.add_argument("--loop", action="store_true", help="poll continuously")
    parser.add_argument("--status", action="store_true", help="show state only; place nothing")
    parser.add_argument("--dry-run", action="store_true", help="use the simulated adapter")
    parser.add_argument("--confirm", action="store_true", help="explicit go-ahead to send real broker orders")
    parser.add_argument("--allow-fallback", action="store_true", help="allow candidates made without TradingAgents research")
    parser.add_argument("--force", action="store_true", help="reprocess the current generated_at")
    parser.add_argument("--live", action="store_true", help="use the live IBKR account (heavily gated)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    cfg = load_config(Path(args.config))
    if args.allow_fallback:
        cfg.setdefault("execution", {})["allow_fallback_signals"] = True
    if args.live:
        if not cfg["execution"].get("allow_live"):
            print("REFUSED: set execution.allow_live=true in bot/config.yaml first", file=sys.stderr)
            return 2
        if os.environ.get("IBKR_LIVE_CONFIRM") != "I_UNDERSTAND":
            print("REFUSED: set IBKR_LIVE_CONFIRM=I_UNDERSTAND", file=sys.stderr)
            return 2
        if args.dry_run or cfg["execution"].get("adapter") == "dryrun":
            print("REFUSED: --live cannot be combined with the dryrun adapter", file=sys.stderr)
            return 2

    simulated = args.dry_run or cfg["execution"].get("adapter") == "dryrun"
    state_name = "state.dryrun.json" if simulated else "state.json"
    store = Store(ROOT / state_name, ROOT / str(cfg["limits"]["kill_switch_file"]))

    if args.status:
        print(json.dumps(store.summary(), indent=2))
        return 0

    adapter = build_adapter(cfg, live=args.live, dry_run=args.dry_run, verbose=args.verbose)
    if adapter.name != "dryrun" and not args.confirm:
        print("REFUSED: real orders require --confirm. Use --dry-run to simulate.", file=sys.stderr)
        return 2
    print(f"Bot mode: {getattr(adapter, 'mode', 'DRY_RUN')} | adapter: {adapter.name} | "
          f"candidates: {(ROOT / cfg['inputs']['candidates_file']).resolve()}")

    if args.loop:
        interval = float(cfg["inputs"]["poll_seconds"])
        while True:
            try:
                result = run_cycle(cfg, store, adapter, args.verbose, force=args.force)
                if result.get("halted"):
                    print(f"[halt] {result['halted']}")
                else:
                    print(f"[cycle] placed={len(result['placed'])} blocked={len(result['blocked'])} "
                          f"skipped={result['skipped']}")
                for item in result["blocked"]:
                    print(f"[blocked] {item['symbol']}: {item['reason']}")
            except Exception as exc:  # noqa: BLE001 - keep the loop alive, never place blindly
                print(f"[error] {type(exc).__name__}: {exc}", file=sys.stderr)
            time.sleep(interval)
        return 0

    result = run_cycle(cfg, store, adapter, args.verbose, force=args.force)
    if result.get("halted"):
        print(f"[halt] {result['halted']}")
    else:
        print(f"[done] placed={len(result['placed'])} blocked={len(result['blocked'])} "
              f"skipped={result['skipped']}")
    for item in result["blocked"]:
        print(f"[blocked] {item['symbol']}: {item['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
