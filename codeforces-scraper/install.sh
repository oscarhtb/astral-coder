#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENDOR="$ROOT/vendor"

echo "Installing dependencies into $VENDOR ..."
python3 -m pip install --upgrade --target "$VENDOR" -r "$ROOT/requirements.txt"

chmod +x "$ROOT/cf-problem"
mkdir -p "$HOME/.local/bin"
ln -sf "$ROOT/cf-problem" "$HOME/.local/bin/cf-problem"

echo
echo "Done. Try:"
echo "  $ROOT/cf-problem \"https://codeforces.com/problemset/problem/4/A\""
