"""Broker adapter contract.

A broker adapter is the only piece that knows how to talk to a specific broker.
The bot itself works with any adapter implementing these five methods.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BrokerAdapter(ABC):
    name: str = "base"
    verify_quotes: bool = True

    @abstractmethod
    def connect(self) -> None:
        """Authenticate/open the connection. Raise on failure; never place orders."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the connection. Must be safe to call after a failed connect."""

    @abstractmethod
    def open_positions(self) -> list[dict[str, Any]]:
        """Return [{'contract_symbol': str, 'quantity': float}, ...]."""

    @abstractmethod
    def quote(self, contract_symbol: str, fallback: dict[str, Any] | None = None) -> dict[str, float] | None:
        """Return {'bid': float, 'ask': float} or None when no fresh quote exists."""

    @abstractmethod
    def place_order(self, contract_symbol: str, quantity: int, limit: float, ref: str) -> dict[str, Any]:
        """Submit a SELL-TO-OPEN limit order and return a dict with at least order_id/status/mode."""

    def close_position(self, contract_symbol: str, quantity: float, limit: float | None = None) -> dict[str, Any]:
        """Optional: close an existing position. Implemented only by adapters that allow it."""
        raise NotImplementedError(f"{self.name} does not support closing positions")

    def account_summary(self) -> dict[str, Any]:
        """Optional: {'net_liquidation', 'cash', 'buying_power'} as floats."""
        return {}

    def open_orders(self) -> list[dict[str, Any]]:
        """Optional: current working orders as dicts."""
        return []
