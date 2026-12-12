#!/usr/bin/env bash
# Install the package and dev tools. Idempotent: skips when pyproject.toml hasn't changed.
set -euo pipefail
cd "$(dirname "$0")/.."
stamp=".setup-stamp"
hash=$(sha256sum pyproject.toml | cut -d' ' -f1)
if [[ -f "$stamp" && "$(cat "$stamp")" == "$hash" ]] && python -c 'import balsa_vectorize' 2>/dev/null; then
  exit 0
fi
python -m pip install -q --break-system-packages -e '.[dev]' 2>/dev/null \
  || python -m pip install -q -e '.[dev]'
echo "$hash" > "$stamp"
