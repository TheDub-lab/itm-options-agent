"""Adapter registry. Add a broker by implementing bot.base.BrokerAdapter and registering it here."""

from __future__ import annotations

from typing import Any, Callable

try:
    from dryrun import DryRunAdapter
    from ibkr import IBKRAdapter
except ImportError:  # imported as bot.adapters
    from .dryrun import DryRunAdapter
    from .ibkr import IBKRAdapter

# name -> factory(cfg, live, verbose) -> BrokerAdapter
REGISTRY: dict[str, Callable[..., Any]] = {
    "ibkr": lambda cfg, live, verbose: IBKRAdapter(cfg, live=live, verbose=verbose),
    "dryrun": lambda cfg, verbose: DryRunAdapter(cfg, verbose=verbose),
}


def build_adapter(name: str, *, cfg: dict[str, Any], live: bool = False, dry_run: bool = False, verbose: bool = False):
    key = "dryrun" if dry_run else name
    if key not in REGISTRY:
        raise ValueError(
            f"Unknown broker adapter '{key}'. Available: {', '.join(sorted(REGISTRY))}. "
            "See docs/BROKER_ADAPTERS.md to add one."
        )
    factory = REGISTRY[key]
    if key == "dryrun":
        return factory(cfg, verbose=verbose)
    return factory(cfg, live=live, verbose=verbose)
