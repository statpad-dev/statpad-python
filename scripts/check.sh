#!/usr/bin/env bash
# Everything CI checks: regenerate, lint, type-check, test, build and inspect the wheel.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run --frozen python scripts/generate.py --check
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy
uv run --frozen pyright
uv run --frozen pytest
rm -rf dist
uv build
uv run --frozen python scripts/check_dist.py
