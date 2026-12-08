#!/usr/bin/env bash
# Install Camoufox fingerprint browser (free, open source) on Ubuntu 22.04+.
# Usage: bash fingerprint-browser/install-camoufox.sh
# Requires: Python 3.12, ~3GB free disk. Sets TMPDIR/XDG_CACHE_HOME under the
# project dir because /tmp is often a small tmpfs.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$ROOT/fingerprint-browser"
export TMPDIR="$BASE/tmp"
export XDG_CACHE_HOME="$BASE/cache"
mkdir -p "$BASE/tmp" "$BASE/cache"

python3 -m venv "$BASE/venv" 2>/dev/null || true
"$BASE/venv/bin/pip" install -U "camoufox[geoip]"
"$BASE/venv/bin/camoufox" fetch
"$BASE/venv/bin/camoufox" version || true
echo "OK. Test with: python3 $BASE/test_launch.py"
