#!/usr/bin/env python3
"""Read-only check of the IBKR paper account behind the API socket. Places no orders."""

import sys
from pathlib import Path

import yaml
from ib_async import IB

ROOT = Path(__file__).resolve().parents[1]
cfg = yaml.safe_load((ROOT / "bot" / "config.yaml").read_text())["execution"]
ib = IB()
try:
    ib.connect(cfg["host"], int(cfg["paper_port"]), clientId=int(cfg["client_id"]) + 1, timeout=10)
except Exception as exc:  # noqa: BLE001
    print(f"CONNECT FAILED: {type(exc).__name__}: {exc}")
    sys.exit(1)

print("CONNECTED")
accounts = [str(a) for a in ib.managedAccounts()]
print("accounts:", ["*" * max(0, len(a) - 4) + a[-4:] for a in accounts])
values: dict[str, str] = {}
for v in ib.accountValues():
    if not accounts or v.account == accounts[0]:
        values[v.tag] = v.value
for tag in ("NetLiquidation", "TotalCashValue", "BuyingPower"):
    if tag in values:
        print(f"{tag}: {values[tag]}")
print("positions:", len(ib.positions()))
print("open orders:", len(ib.openOrders()))
ib.disconnect()
