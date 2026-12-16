import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from bot.adapters import REGISTRY, build_adapter
from bot.bot import run_cycle
from bot.dryrun import DryRunAdapter
from bot.base import BrokerAdapter
from bot.risk import parse_option_symbol, position_check, quote_check, signal_age_minutes, static_checks
from bot.store import Store

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "bot" / "config.yaml").read_text())


def candidate():
    return {
        "id": "AAPL-covered_call-AAPL261218C00340000",
        "symbol": "AAPL",
        "action": "SELL_TO_OPEN",
        "contract": {
            "contract_symbol": "AAPL261218C00340000",
            "type": "CALL",
            "expiration": (datetime.now(timezone.utc) + timedelta(days=14)).strftime("%Y-%m-%d"),
            "strike": 340.0,
            "bid": 9.1,
            "ask": 9.3,
        },
        "order_ticket_template": {"order_type": "LIMIT", "limit_price": 9.1, "quantity": 2},
        "metrics": {"spread_pct": 0.02},
        "contracts": 2,
        "capital_at_risk": 32000.0,
    }


class RiskTests(unittest.TestCase):
    def test_parse_option_symbol(self):
        parsed = parse_option_symbol("AAPL261218C00340000")
        self.assertEqual(parsed, {"underlying": "AAPL", "expiry": "261218", "right": "C", "strike": 340.0})
        self.assertIsNone(parse_option_symbol("not-an-option"))

    def test_signal_age(self):
        fresh = {"generated_at": datetime.now(timezone.utc).isoformat()}
        self.assertLess(signal_age_minutes(fresh), 1)
        old = {"generated_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()}
        self.assertGreater(signal_age_minutes(old), 100)

    def test_quote_collar(self):
        c = candidate()
        self.assertTrue(quote_check(c, {"bid": 9.05}, CFG)[0])
        self.assertFalse(quote_check(c, {"bid": 10.5}, CFG)[0])
        self.assertFalse(quote_check(c, None, CFG)[0])

    def test_static_checks_and_caps(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "state.json", Path(tmp) / "KILL_SWITCH")
            ok, reason, n = static_checks(candidate(), {}, CFG, store, "2026-12-08")
            self.assertTrue(ok, reason)
            self.assertEqual(n, 1)  # conservative cap of one contract
            store.mark("2026-12-08|AAPL-covered_call-AAPL261218C00340000", "placed", "ok", {"symbol": "AAPL"})
            store.record_order(100.0)
            ok, reason, _ = static_checks(candidate(), {}, CFG, store, "2026-12-08")
            self.assertFalse(ok)
            self.assertIn("per-symbol", reason)

    def test_position_check(self):
        c = candidate()
        self.assertTrue(position_check(c, [], CFG)[0])
        self.assertFalse(position_check(c, [{"contract_symbol": c["contract"]["contract_symbol"]}], CFG)[0])

    def test_fallback_signals_block_trading(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidates.json"
            path.write_text(json.dumps({
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "signals_are_fallback": True,
                "candidates": [],
            }))
            cfg = {**CFG, "inputs": {"candidates_file": str(path), "max_signal_age_minutes": 30}}
            store = Store(Path(tmp) / "state.json", Path(tmp) / "KILL_SWITCH")
            result = run_cycle(cfg, store, DryRunAdapter(Path(tmp) / "ledger.json"), verbose=False)
            self.assertIn("halted", result)
            self.assertIn("FALLBACK", result["halted"])

    def test_adapter_registry(self):
        self.assertIn("ibkr", REGISTRY)
        self.assertIn("dryrun", REGISTRY)
        adapter = build_adapter("ibkr", cfg=CFG, dry_run=True)
        self.assertIsInstance(adapter, BrokerAdapter)
        self.assertEqual(adapter.name, "dryrun")
        with self.assertRaises(ValueError):
            build_adapter("unknown-broker", cfg=CFG)


if __name__ == "__main__":
    unittest.main()
