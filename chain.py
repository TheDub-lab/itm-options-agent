"""Option-chain fetcher: Python wrapper around tools/chain_fetch.mjs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
FETCHER = ROOT / "tools" / "chain_fetch.mjs"


def fetch_chains(symbols: list[str], max_expirations: int = 8, timeout: int = 180) -> dict[str, Any]:
    request = json.dumps({"symbols": symbols, "max_expirations": max_expirations})
    proc = subprocess.run(
        ["node", str(FETCHER)],
        input=request,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"chain_fetch.mjs failed: {proc.stderr.strip()}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError(f"chain_fetch.mjs returned invalid JSON: {proc.stdout[:200]}") from exc
