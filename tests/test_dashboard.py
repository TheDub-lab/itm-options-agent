import tempfile
import unittest
from pathlib import Path

import yaml

from dashboard.service import WatchService, dte_from_symbol
from dashboard.store import SnapshotStore

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config.example.yaml").read_text())
CFG["execution"] = yaml.safe_load((ROOT / "bot" / "config.example.yaml").read_text())["execution"]
CFG["execution"]["adapter"] = "dryrun"


class DashboardTests(unittest.TestCase):
    def test_dte_from_symbol(self):
        self.assertGreater(dte_from_symbol("AAPL270115C00325000"), 0)
        self.assertIsNone(dte_from_symbol("AAPL STOCK"))

    def test_store_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp) / "snap.db")
            store.save({"ts": "t1", "status": "ok", "positions": []})
            store.save({"ts": "t2", "status": "ok", "positions": [{"symbol": "AAPL"}]})
            self.assertEqual(store.latest()["ts"], "t2")
            self.assertEqual(len(store.history()), 2)
            store.set_meta("status", "error")
            self.assertEqual(store.get_meta("status"), "error")

    def test_close_with_dryrun_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp) / "snap.db")
            service = WatchService(CFG, store)
            result = service.close_position("AAPL270115C00325000", -1)
            self.assertEqual(result["status"], "ok")
            self.assertIn("'status': 'ok'", store.get_meta("last_close"))

    def test_service_snapshot_with_dryrun_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SnapshotStore(Path(tmp) / "snap.db")
            service = WatchService(CFG, store)
            snap = service.refresh()
            self.assertEqual(snap["status"], "ok")
            self.assertIn("net_liquidation", snap["account"])
            self.assertEqual(store.latest()["ts"], snap["ts"])


if __name__ == "__main__":
    unittest.main()
