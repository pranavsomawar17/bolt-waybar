#!/usr/bin/env bash
# Optional SwayNC receive script hook to record notifications into bolt-waybar history.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 - "$SCRIPT_DIR" << 'PY'
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import bolt_theme
import notif_store

notif_store.record_notification(
    os.environ.get("SWAYNC_APP_NAME", ""),
    os.environ.get("SWAYNC_SUMMARY", ""),
    os.environ.get("SWAYNC_BODY", ""),
    source="swaync",
    hints={
        "desktop-entry": os.environ.get("SWAYNC_DESKTOP_ENTRY", ""),
        "category": os.environ.get("SWAYNC_CATEGORY", ""),
    },
)
bolt_theme.signal_daemon("notif.pid", signal.SIGUSR1)
PY
