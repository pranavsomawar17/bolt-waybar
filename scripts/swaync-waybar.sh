#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENHANCER="${SCRIPT_DIR}/swaync-enhancer.py"

if [ -x "${ENHANCER}" ]; then
    "${ENHANCER}" --daemon --replace >/dev/null 2>&1 &
fi

exec swaync-client -swb
