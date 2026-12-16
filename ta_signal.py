"""TradingAgents research adapter.

Runs the installed TradingAgents CLI in headless mode (`-p ... --json`), extracts the
final answer from the JSONL stream, and turns the free-form research into a compact,
structured signal the options screener can act on.

The CLI only researches; it never places trades.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Optional convenience fallbacks; both can be overridden in config.yaml.
DEFAULT_CLI_CHECKOUT = Path.home() / "Projects" / "TradingAgents" / "dist" / "cli" / "main.js"
OPENCODE_AUTH = Path.home() / ".local" / "share" / "opencode" / "auth.json"

VALID_SENTIMENTS = ("bullish", "neutral", "bearish")

QUESTION_TEMPLATE = """Research {symbol} for a short-term (roughly 2-8 week) decision on selling
covered calls and cash-secured puts. Look at the recent price trend, realized/implied
volatility, valuation, upcoming earnings or other catalysts, and the main downside risks.
Then give a directional view. Do NOT recommend specific option contracts or strikes.

Return ONLY one fenced JSON block, with exactly these keys:
{{
  "sentiment": "bullish" | "neutral" | "bearish",
  "conviction": 1-5,
  "thesis": "one sentence",
  "catalysts": ["short item", ...],
  "risks": ["short item", ...],
  "fair_value": number or null
}}
No text before or after the JSON block."""


class ResearchError(RuntimeError):
    """Raised when the CLI cannot produce a usable answer."""


def _resolve_api_key(source: str) -> tuple[str | None, str]:
    """Return (key, source_label). Never logs or returns the key to reports."""
    if source == "none":
        return None, "none"
    env_key = os.environ.get("TRADINGAGENTS_MODEL_API_KEY")
    if env_key and source in ("auto", "env"):
        return env_key, "environment"
    if source == "env":
        return None, "missing (TRADINGAGENTS_MODEL_API_KEY unset)"
    if source in ("auto", "opencode_auth"):
        try:
            data = json.loads(OPENCODE_AUTH.read_text())
            key = data.get("opencode", {}).get("key")
            if key:
                return key, "OpenCode local auth"
        except (OSError, ValueError, AttributeError):
            pass
    return None, "missing (set TRADINGAGENTS_MODEL_API_KEY)"


def resolve_cli(configured: str | None) -> list[str]:
    if configured:
        return shlex.split(configured)
    found = shutil.which("tradingagents")
    if found:
        return [found]
    if DEFAULT_CLI_CHECKOUT.exists():
        return ["node", str(DEFAULT_CLI_CHECKOUT)]
    raise ResearchError("TradingAgents CLI not found; set research.cli_cmd")


def _extract_json(text: str) -> dict[str, Any] | None:
    blocks = re.findall(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    candidates = list(blocks)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate.strip())
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict):
            return value
    return None


def _keyword_fallback(text: str) -> dict[str, Any]:
    low = text.lower()
    bull = sum(low.count(w) for w in ("bullish", "upside", "undervalued", "growth", "rally", "buy"))
    bear = sum(low.count(w) for w in ("bearish", "downside", "overvalued", "decline", "risk", "sell"))
    if bull > bear + 1:
        sentiment = "bullish"
    elif bear > bull + 1:
        sentiment = "bearish"
    else:
        sentiment = "neutral"
    return {
        "sentiment": sentiment,
        "conviction": 2,
        "thesis": "Fallback keyword classification of research text (structured JSON not found).",
        "catalysts": [],
        "risks": [],
        "fair_value": None,
        "fallback": True,
    }


def parse_signal(answer: str) -> dict[str, Any]:
    parsed = _extract_json(answer) or _keyword_fallback(answer)
    sentiment = str(parsed.get("sentiment", "neutral")).lower().strip()
    if sentiment not in VALID_SENTIMENTS:
        sentiment = "neutral"
    try:
        conviction = int(parsed.get("conviction", 2))
    except (TypeError, ValueError):
        conviction = 2
    conviction = max(1, min(5, conviction))
    return {
        "sentiment": sentiment,
        "conviction": conviction,
        "thesis": str(parsed.get("thesis", ""))[:400],
        "catalysts": [str(x) for x in (parsed.get("catalysts") or [])][:5],
        "risks": [str(x) for x in (parsed.get("risks") or [])][:5],
        "fair_value": parsed.get("fair_value"),
        "fallback": bool(parsed.get("fallback", False)),
    }


def research_symbol(
    symbol: str,
    research_cfg: dict[str, Any],
    cache_dir: Path,
    *,
    refresh: bool = False,
    verbose: bool = False,
) -> dict[str, Any]:
    """Research one symbol. Returns a signal dict with provenance."""
    question = QUESTION_TEMPLATE.format(symbol=symbol)
    digest = hashlib.sha256(question.encode()).hexdigest()[:12]
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{symbol.upper()}-{digest}.json"
    ttl = float(research_cfg.get("cache_ttl_hours", 12)) * 3600

    if not refresh and cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text())
            if time.time() - cached.get("fetched_at", 0) < ttl:
                cached["cache_hit"] = True
                return cached
        except (OSError, ValueError):
            pass

    if not research_cfg.get("enabled", True):
        return _neutral_signal(symbol, "research disabled", cached=False)

    key, key_source = _resolve_api_key(str(research_cfg.get("api_key_source", "auto")))
    cmd = resolve_cli(research_cfg.get("cli_cmd")) + [
        "-p",
        question,
        "--json",
        "--limit",
        f"question.time={research_cfg.get('question_time_limit', '6m')}",
        "--limit",
        f"question.steps={research_cfg.get('question_steps_limit', 12)}",
    ]
    env = os.environ.copy()
    if key:
        env["TRADINGAGENTS_MODEL_API_KEY"] = key
    if verbose:
        print(f"[research] {symbol}: running TradingAgents (key from {key_source})", flush=True)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            env=env,
            timeout=float(research_cfg.get("timeout_seconds", 300)),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ResearchError(f"TradingAgents failed for {symbol}: {exc}") from exc

    answer, sources, failure = "", [], None
    for line in proc.stdout.splitlines():
        try:
            envelope = json.loads(line)
        except ValueError:
            continue
        event = envelope.get("event", {})
        kind = event.get("type")
        if kind == "turn.completed":
            answer = event.get("answer", "") or ""
            sources = event.get("sources", []) or []
        elif kind == "turn.failed":
            failure = event.get("error", {})
        elif kind == "agent.failed" and failure is None:
            failure = event.get("error", {})

    if not answer and failure:
        detail = failure.get("message", failure) if isinstance(failure, dict) else failure
        raise ResearchError(f"TradingAgents error for {symbol}: {detail}")
    if not answer:
        raise ResearchError(f"TradingAgents returned no answer for {symbol} (exit {proc.returncode})")

    signal = parse_signal(answer)
    signal.update(
        {
            "symbol": symbol,
            "source": "TradingAgents CLI",
            "model_source": key_source,
            "fetched_at": time.time(),
            "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
            "raw_answer": answer[:6000],
            "sources": sources,
            "cache_hit": False,
            "exit_code": proc.returncode,
        }
    )
    cache_file.write_text(json.dumps(signal, indent=2))
    return signal


def _neutral_signal(symbol: str, reason: str, cached: bool = True) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "sentiment": "neutral",
        "conviction": 1,
        "thesis": f"No TradingAgents research available ({reason}); using neutral bias.",
        "catalysts": [],
        "risks": ["Research unavailable; treat this signal as low confidence."],
        "fair_value": None,
        "fallback": True,
        "source": "fallback",
        "model_source": "none",
        "fetched_at": time.time(),
        "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
        "raw_answer": "",
        "sources": [],
        "cache_hit": cached,
        "exit_code": None,
    }
