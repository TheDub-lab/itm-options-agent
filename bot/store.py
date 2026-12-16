"""Tiny JSON state store: dedupe, daily caps, kill switch, last processed run."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Any


class Store:
    def __init__(self, path: Path, kill_switch: Path):
        self.path = path
        self.kill_switch = kill_switch
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text())
            except (OSError, ValueError):
                pass
        return {"processed": {}, "daily": {}, "last_generated_at": None}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                json.dump(self.data, fh, indent=2)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def kill_switch_active(self) -> bool:
        return self.kill_switch.exists()

    @property
    def last_generated_at(self) -> str | None:
        return self.data.get("last_generated_at")

    def set_last_generated_at(self, value: str) -> None:
        self.data["last_generated_at"] = value

    def seen(self, key: str) -> bool:
        return key in self.data.get("processed", {})

    def is_placed(self, key: str) -> bool:
        return self.data.get("processed", {}).get(key, {}).get("status") == "placed"

    def mark(self, key: str, status: str, reason: str, extra: dict[str, Any] | None = None) -> None:
        entry: dict[str, Any] = {"status": status, "reason": reason}
        if extra:
            entry.update(extra)
        self.data.setdefault("processed", {})[key] = entry

    def daily(self, day: str | None = None) -> dict[str, Any]:
        day = day or date.today().isoformat()
        return self.data.setdefault("daily", {}).setdefault(day, {"orders": 0, "capital": 0.0})

    def record_order(self, capital: float) -> None:
        stats = self.daily()
        stats["orders"] = int(stats.get("orders", 0)) + 1
        stats["capital"] = float(stats.get("capital", 0.0)) + float(capital)

    def summary(self) -> dict[str, Any]:
        processed = self.data.get("processed", {})
        placed = sum(1 for v in processed.values() if v.get("status") == "placed")
        blocked = len(processed) - placed
        return {
            "state_file": str(self.path),
            "last_generated_at": self.last_generated_at,
            "placed_total": placed,
            "blocked_total": blocked,
            "today": self.daily(),
            "kill_switch": self.kill_switch_active(),
        }
