#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest -q
terraform -chdir=infra fmt -check
terraform -chdir=infra init -backend=false -lockfile=readonly
terraform -chdir=infra validate
terraform -chdir=infra test
uv run --locked python check_stack.py
