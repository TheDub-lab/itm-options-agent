#!/usr/bin/env python3
"""Validate API order permission with a what-if order. Nothing is actually placed."""

import sys
from pathlib import Path

import yaml
from ib_async import IB, LimitOrder, Stock

ROOT = Path(__file__).resolve().parents[1]
cfg = yaml.safe_load((ROOT / "bot" / "config.yaml").read_text())["execution"]
ib = IB()
errors: list[tuple[int, str]] = []


def on_error(req_id, code, message, contract):
    errors.append((int(code), str(message)))


ib.errorEvent += on_error
try:
    ib.connect(cfg["host"], int(cfg["paper_port"]), clientId=int(cfg["client_id"]) + 2, timeout=10)
    contract = Stock("AAPL", "SMART", "USD")
    if not ib.qualifyContracts(contract):
        print("CHECK FAILED: could not qualify AAPL")
        sys.exit(1)
    order = LimitOrder("BUY", 1, 1.0)
    order.tif = "DAY"
    order.whatIf = True
    trade = ib.placeOrder(contract, order)
    ib.sleep(2)
    codes = [c for c, _ in errors]
    if 321 in codes:
        print("READ-ONLY API ENABLED - orders are blocked")
        print("In IB Gateway: Configure -> Settings -> API -> Settings -> uncheck Read-Only API -> OK")
        result = 1
    elif trade.orderStatus.status == "Cancelled":
        print("API accepts orders, but the what-if order was rejected for another reason:")
        for code, msg in errors:
            if code not in (2104, 2106, 2158, 322):
                print(f"  {code}: {msg}")
        result = 0
    else:
        print(f"ORDER PERMISSION OK (what-if status: {trade.orderStatus.status})")
        result = 0
    ib.disconnect()
    raise SystemExit(result)
except Exception as exc:  # noqa: BLE001
    print(f"CHECK FAILED: {type(exc).__name__}: {exc}")
    sys.exit(1)
