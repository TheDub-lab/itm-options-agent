#!/usr/bin/env bash
# Run the local browser dashboard. Read-only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec .venv/bin/python serve.py "$@"
