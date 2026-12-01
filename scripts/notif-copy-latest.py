#!/usr/bin/env python3
"""Copy the latest notification text (or extracted code) to the Wayland clipboard."""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402
import notif_store  # noqa: E402


def _toast(title: str, body: str) -> None:
    try:
        subprocess.Popen(
            [
                "notify-send",
                "-a",
                "bolt-waybar",
                "-t",
                "2200",
                "-h",
                "string:x-canonical-private-synchronous:bolt-copy",
                title,
                body,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy latest notification text")
    parser.add_argument("--with-summary", action="store_true", help="Copy summary + body")
    parser.add_argument("--code", action="store_true", help="Copy detected OTP/code if found")
    parser.add_argument("--quiet", action="store_true", help="Do not send toast confirmation")
    args = parser.parse_args()

    text, label = notif_store.get_latest_copyable_text(include_summary=args.with_summary)
    if not text:
        if not args.quiet:
            _toast("No notifications", "Nothing captured yet to copy.")
        return

    if args.code:
        codes = notif_store.extract_codes(text)
        if codes:
            text = codes[0]
            label = f"Code {text}"

    ok, err = bolt_theme.copy_to_clipboard(text)
    bolt_theme.signal_daemon("notif.pid", signal.SIGUSR1)

    if not args.quiet:
        if ok:
            preview = text.replace("\n", " ")[:70]
            _toast("Copied to clipboard", f"{label}\n{preview}" if label not in preview else preview)
        else:
            _toast("Clipboard copy failed", err)


if __name__ == "__main__":
    main()
