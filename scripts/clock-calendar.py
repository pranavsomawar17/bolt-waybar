#!/usr/bin/env python3
"""Simple Waybar custom/clock with 1-month hover view using live Matugen system colors."""

from __future__ import annotations

import argparse
import calendar
import datetime
import html
import json
import os
import re
import select
import signal
import sys
import tempfile
from pathlib import Path

THEME_ROOT = Path(__file__).resolve().parent.parent
LOCAL_COLORS = THEME_ROOT / "tokens" / "colors.css"
SYSTEM_COLORS = Path.home() / ".config" / "waybar" / "colors.css"
PID_NAME = "bolt-clock.pid"
ALT_FLAG = "bolt-clock.alt"

DEFAULTS = {
    "primary": "#88d1ec",
    "on_primary": "#001f28",
    "on_surface": "#e4e4e7",
    "on_surface_variant": "#a1a1aa",
}

_COLOR_RE = re.compile(
    r"^\s*@define-color\s+([a-zA-Z0-9_-]+)\s+(#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?)\s*;"
)


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    path = Path(base) if base else Path(tempfile.gettempdir()) / f"bolt-waybar-{os.getuid()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_colors() -> tuple[dict[str, str], float]:
    colors = dict(DEFAULTS)
    mtime = 0.0
    for path in (LOCAL_COLORS, SYSTEM_COLORS):
        if not path.is_file():
            continue
        try:
            mtime = max(mtime, path.stat().st_mtime)
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().startswith("/*"):
                    continue
                m = _COLOR_RE.match(line)
                if m:
                    name, val = m.groups()
                    colors[name] = val[:7] if len(val) == 9 else val
        except OSError:
            pass
    return colors, mtime


def render_month_tooltip(today: datetime.date, colors: dict[str, str]) -> str:
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdayscalendar(today.year, today.month)
    month_label = html.escape(today.strftime("%B %Y"))

    lines = [
        f"<span color='{colors['primary']}' size='large'><b>{month_label:^28}</b></span>",
        f"<span color='{colors['on_surface_variant']}'><b> Mo  Tu  We  Th  Fr  Sa  Su </b></span>",
    ]
    for week in weeks:
        row: list[str] = []
        for day in week:
            if day == 0:
                row.append("    ")
            elif day == today.day:
                row.append(
                    f"<span background='{colors['primary']}' color='{colors['on_primary']}'><b> {day:2d} </b></span>"
                )
            else:
                row.append(f"<span color='{colors['on_surface']}'> {day:2d} </span>")
        lines.append("".join(row))
    body = "\n".join(lines)
    return f"<tt>{body}</tt>"


def build_payload(now: datetime.datetime, colors: dict[str, str], alt: bool) -> dict[str, str]:
    text = now.strftime("󰃭 %A, %d %B %Y") if alt else now.strftime("󰥔 %H:%M | %a, %d %b")
    return {
        "text": text,
        "tooltip": render_month_tooltip(now.date(), colors),
    }


def run_daemon() -> None:
    rt = runtime_dir()
    pid_path = rt / PID_NAME
    pid_path.write_text(str(os.getpid()), encoding="utf-8")

    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    os.set_blocking(write_fd, False)
    running = True

    def on_wake(_sig, _frame):
        try:
            os.write(write_fd, b"w")
        except OSError:
            pass

    def on_stop(_sig, _frame):
        nonlocal running
        running = False
        on_wake(None, None)

    signal.signal(signal.SIGUSR1, on_wake)
    signal.signal(signal.SIGTERM, on_stop)
    signal.signal(signal.SIGINT, on_stop)

    last_key: tuple[str, float, bool] | None = None
    try:
        while running:
            now = datetime.datetime.now()
            colors, mtime = load_colors()
            alt = (rt / ALT_FLAG).is_file()
            cur_key = (now.strftime("%Y%m%d%H%M"), mtime, alt)
            if cur_key != last_key:
                last_key = cur_key
                sys.stdout.write(json.dumps(build_payload(now, colors, alt), ensure_ascii=False) + "\n")
                sys.stdout.flush()

            # Check every 2s for minute flip or live Matugen colors.css update; wake immediately on SIGUSR1
            now_after = datetime.datetime.now()
            to_next_min = max(0.5, 60.0 - (now_after.second + now_after.microsecond / 1_000_000.0))
            timeout = min(2.0, to_next_min)
            readable, _, _ = select.select([read_fd], [], [], timeout)
            if readable:
                try:
                    os.read(read_fd, 4096)
                    last_key = None
                except OSError:
                    pass
    finally:
        for fd in (read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass
        if pid_path.is_file():
            try:
                if int(pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                    pid_path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass


def toggle_format() -> None:
    rt = runtime_dir()
    flag = rt / ALT_FLAG
    if flag.is_file():
        flag.unlink(missing_ok=True)
    else:
        flag.write_text("1", encoding="utf-8")
    pid_path = rt / PID_NAME
    if pid_path.is_file():
        try:
            os.kill(int(pid_path.read_text(encoding="utf-8").strip()), signal.SIGUSR1)
        except (ValueError, OSError):
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Bolt Waybar simple 1-month system-colored calendar")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--daemon", action="store_true")
    group.add_argument("--once", action="store_true")
    group.add_argument("--toggle", action="store_true")
    args = parser.parse_args()

    if args.daemon:
        run_daemon()
    elif args.once:
        colors, _ = load_colors()
        alt = (runtime_dir() / ALT_FLAG).is_file()
        print(json.dumps(build_payload(datetime.datetime.now(), colors, alt), ensure_ascii=False))
    elif args.toggle:
        toggle_format()


if __name__ == "__main__":
    main()
