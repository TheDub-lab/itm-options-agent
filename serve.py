#!/usr/bin/env python3
"""Start the local read-only trade dashboard: python3 serve.py --port 8000."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn
import yaml

from dashboard.app import app
from dashboard.service import WatchService
from dashboard.store import SnapshotStore

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--interval", type=int, default=60, help="snapshot interval in seconds")
    parser.add_argument("--db", default=str(ROOT / "out" / "dashboard" / "snapshots.db"))
    parser.add_argument("--dry-run", action="store_true", help="use the simulated adapter")
    parser.add_argument("--allow-close", action="store_true", help="enable the Close button (sends real orders)")
    args = parser.parse_args(argv)

    config_path = ROOT / "config.yaml"
    if not config_path.exists():
        config_path = ROOT / "config.example.yaml"
    cfg = yaml.safe_load(config_path.read_text()) or {}
    bot_config = ROOT / "bot" / "config.yaml"
    bot_config = bot_config if bot_config.exists() else ROOT / "bot" / "config.example.yaml"
    cfg["execution"] = (yaml.safe_load(bot_config.read_text()) or {}).get("execution", {})
    if args.dry_run:
        cfg["execution"]["adapter"] = "dryrun"

    store = SnapshotStore(Path(args.db))
    app.state.store = store
    app.state.service = WatchService(cfg, store)
    app.state.interval = max(5, args.interval)
    app.state.allow_close = bool(args.allow_close)

    print(f"Trade monitor: http://{args.host}:{args.port} (refresh every {app.state.interval}s)")
    if app.state.allow_close:
        print("Close button ENABLED: each close still requires a browser confirmation.")
    else:
        print("Read-only mode: use --allow-close to enable the Close button.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
