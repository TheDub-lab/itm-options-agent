"""IBKR adapter. Paper by default; live needs three separate gates (see bot.py)."""

from __future__ import annotations

from typing import Any

try:
    from base import BrokerAdapter
    from risk import parse_option_symbol
except ImportError:  # imported as bot.ibkr
    from .base import BrokerAdapter
    from .risk import parse_option_symbol


class IBKRAdapter(BrokerAdapter):
    name = "ibkr"
    verify_quotes = True

    def __init__(self, cfg: dict[str, Any], live: bool = False, verbose: bool = False):
        self.cfg = cfg["execution"]
        self.live = live
        self.verbose = verbose
        self.mode = "LIVE" if live else "PAPER"
        self.ib = None

    def connect(self) -> None:
        from ib_async import IB

        port = int(self.cfg["live_port"] if self.live else self.cfg["paper_port"])
        self.ib = IB()
        self.ib.connect(
            self.cfg["host"],
            port,
            clientId=int(self.cfg["client_id"]),
            timeout=float(self.cfg["connect_timeout_seconds"]),
        )
        self.ib.reqMarketDataType(int(self.cfg.get("market_data_type", 3)))
        if self.verbose:
            print(f"[ibkr] connected to {self.mode} account at {self.cfg['host']}:{port}")

    def disconnect(self) -> None:
        if self.ib is not None and self.ib.isConnected():
            self.ib.disconnect()
            self.ib = None

    def _contract(self, symbol: str):
        from ib_async import Option

        parsed = parse_option_symbol(symbol)
        if not parsed:
            raise ValueError(f"bad option symbol: {symbol}")
        expiry = parsed["expiry"]
        if len(expiry) == 6:  # option symbols use YYMMDD; IBKR wants YYYYMMDD
            expiry = "20" + expiry
        contract = Option(
            symbol=parsed["underlying"],
            lastTradeDateOrContractMonth=expiry,
            strike=parsed["strike"],
            right=parsed["right"],
            exchange="SMART",
            currency="USD",
            tradingClass=parsed["underlying"],
        )
        qualified = self.ib.qualifyContracts(contract)
        if not qualified:
            raise ValueError(f"IBKR could not qualify {symbol}")
        return qualified[0]

    def close_position(self, contract_symbol: str, quantity: float, limit: float | None = None) -> dict[str, Any]:
        from ib_async import LimitOrder

        if limit is None:
            quote = self.quote(contract_symbol)
            if not quote:
                raise RuntimeError(f"no current quote for {contract_symbol}; refusing to close")
            limit = quote["ask"] if quantity < 0 else quote["bid"]
        if not limit or limit <= 0:
            raise RuntimeError(f"invalid close limit for {contract_symbol}: {limit}")

        contract = self._contract(contract_symbol)
        action = "BUY" if quantity < 0 else "SELL"
        order = LimitOrder(action, abs(int(quantity)), float(limit))
        order.tif = "DAY"
        order.orderRef = "CLOSE-" + contract_symbol
        trade = self.ib.placeOrder(contract, order)
        self.ib.sleep(1)
        return {
            "order_id": int(trade.order.orderId),
            "status": str(trade.orderStatus.status),
            "mode": self.mode,
            "symbol": contract_symbol,
            "action": action,
            "quantity": abs(int(quantity)),
            "limit": float(limit),
        }

    def account_summary(self) -> dict[str, Any]:
        values = {v.tag: v.value for v in self.ib.accountValues() if v.currency == "USD"}
        def number(tag: str) -> float:
            try:
                return float(values.get(tag, 0))
            except (TypeError, ValueError):
                return 0.0
        return {
            "net_liquidation": number("NetLiquidation"),
            "cash": number("TotalCashValue"),
            "buying_power": number("BuyingPower"),
        }

    def open_orders(self) -> list[dict[str, Any]]:
        self.ib.reqAllOpenOrders()
        self.ib.sleep(1)
        return [
            {
                "order_id": int(t.order.orderId),
                "contract_symbol": getattr(t.contract, "localSymbol", t.contract.symbol),
                "action": str(t.order.action),
                "limit": float(t.order.lmtPrice) if t.order.lmtPrice else None,
                "status": str(t.orderStatus.status),
                "filled": float(t.orderStatus.filled or 0),
            }
            for t in self.ib.trades()
            if str(t.orderStatus.status) not in ("Filled", "Cancelled")
        ]

    def open_positions(self) -> list[dict[str, Any]]:
        return [
            {
                "contract_symbol": p.contract.localSymbol or f"{p.contract.symbol} {p.contract.lastTradeDateOrContractMonth}{p.contract.right}{int(p.contract.strike*1000):08d}",
                "quantity": float(p.position),
                "avg_cost": float(p.avgCost or 0),
            }
            for p in self.ib.positions()
        ]

    def quote(self, contract_symbol: str, fallback: dict[str, Any] | None = None) -> dict[str, float] | None:
        try:
            contract = self._contract(contract_symbol)
            ticker = self.ib.reqMktData(contract, "", snapshot=True, regulatorySnapshot=False)
            self.ib.sleep(1.0)
            bid, ask = float(ticker.bid or 0), float(ticker.ask or 0)
            if bid <= 0:
                return None
            return {"bid": bid, "ask": ask}
        except Exception as exc:  # noqa: BLE001 - report and let risk checks block
            if self.verbose:
                print(f"[ibkr] quote failed for {contract_symbol}: {exc}")
            return None

    def place_order(self, contract_symbol: str, quantity: int, limit: float, ref: str) -> dict[str, Any]:
        from ib_async import LimitOrder

        contract = self._contract(contract_symbol)
        order = LimitOrder("SELL", int(quantity), float(limit))
        order.tif = "DAY"
        order.orderRef = ref[:64]
        trade = self.ib.placeOrder(contract, order)
        self.ib.sleep(0.5)
        return {
            "order_id": int(trade.order.orderId),
            "status": str(trade.orderStatus.status),
            "mode": self.mode,
            "symbol": contract_symbol,
            "quantity": int(quantity),
            "limit": float(limit),
        }
