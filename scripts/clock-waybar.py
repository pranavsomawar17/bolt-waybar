#!/usr/bin/env python3
"""Waybar custom/clock daemon & controller with rich Matugen-styled calendar tooltip."""

from __future__ import annotations

import argparse
import calendar
import datetime
import json
import os
import select
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402

PID_FILE = "clock.pid"
STATE_FILE = "clock_state.json"


def _state_path() -> Path:
    return bolt_theme.runtime_dir() / STATE_FILE


def load_state() -> dict:
    default = {"offset": 0, "mode": "month", "fmt24": True}
    path = _state_path()
    if not path.is_file():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "offset": int(data.get("offset", 0)),
                "mode": data.get("mode", "month") if data.get("mode") in ("month", "quarter") else "month",
                "fmt24": bool(data.get("fmt24", True)),
            }
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return default


def save_state(state: dict) -> None:
    bolt_theme.atomic_write_json(_state_path(), state)


def shift_ym(year: int, month: int, offset: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + offset
    new_year, new_month_idx = divmod(total, 12)
    return new_year, new_month_idx + 1


def build_year_progress_bar(now: datetime.datetime, colors: dict[str, str], width: int = 28) -> str:
    year = now.year
    days_in_year = 366 if calendar.isleap(year) else 365
    doy = now.timetuple().tm_yday
    pct = min(100, round(doy * 100 / days_in_year))
    filled = max(1, round(width * doy / days_in_year))
    empty = max(0, width - filled)
    bar_done = "━" * filled
    bar_rest = "─" * empty
    return (
        f"<span color='{colors['primary']}'>{bar_done}</span>"
        f"<span color='{colors['outline_variant']}'>{bar_rest}</span>"
        f"  <span color='{colors['on_surface_variant']}' size='small'>{pct}%</span>"
    )


def render_single_month(
    year: int,
    month: int,
    offset: int,
    today: datetime.date,
    notes: dict[str, list],
    colors: dict[str, str],
) -> tuple[str, int]:
    """Render a crisp 33-char-wide monospace month grid with week numbers and overflow days."""
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(year, month)
    while len(weeks) < 6:
        last_day = weeks[-1][-1]
        weeks.append([last_day + datetime.timedelta(days=i + 1) for i in range(7)])

    month_name = datetime.date(year, month, 1).strftime("%B %Y")
    if offset == 0:
        title_text = f"‹  {month_name}  ›"
    else:
        sign = "+" if offset > 0 else ""
        title_text = f"‹ {month_name} ({sign}{offset}m) ›"
    title_line = f"<span color='{colors['primary']}'><b>{bolt_theme.pango_escape(f'{title_text:^33}')}</b></span>"

    wk_head = (
        f"<span color='{colors['outline']}'> Wk │</span>"
        f"<span color='{colors['on_surface_variant']}'><b> Mo  Tu  We  Th  Fr </b></span>"
        f"<span color='{colors['tertiary']}'><b> Sa  Su </b></span>"
    )
    divider = f"<span color='{colors['outline_variant']}'>────┼────────────────────────────</span>"

    rows = [title_line, "", wk_head, divider]
    month_notes_count = 0

    for week in weeks:
        iso_wk = week[3].isocalendar()[1]
        cells = [
            f"<span color='{colors['outline']}'> {iso_wk:02d} </span>"
            f"<span color='{colors['outline_variant']}'>│</span>"
        ]
        for idx, day in enumerate(week):
            key = day.isoformat()
            has_note = bool(notes.get(key))
            if day.month == month and has_note:
                month_notes_count += len(notes[key])
            cell_str = f" {day.day:2d} "

            if day == today:
                cells.append(
                    f"<span background='{colors['primary']}' color='{colors['on_primary']}'><b>{cell_str}</b></span>"
                )
            elif day.month != month:
                cells.append(f"<span color='#52525b'>{cell_str}</span>")
            elif has_note:
                cells.append(
                    f"<span color='{colors['primary']}'><b><u> {day.day:2d}</u></b> </span>"
                )
            elif idx >= 5:
                cells.append(f"<span color='{colors['tertiary']}'>{cell_str}</span>")
            else:
                cells.append(f"<span color='{colors['on_surface']}'>{cell_str}</span>")
        rows.append("".join(cells))

    return "\n".join(rows), month_notes_count


def render_quarter_months(
    year: int,
    month: int,
    today: datetime.date,
    notes: dict[str, list],
    colors: dict[str, str],
) -> tuple[str, int]:
    """Render prev / selected / next month side-by-side cleanly."""
    cal = calendar.Calendar(firstweekday=0)
    targets = [shift_ym(year, month, d) for d in (-1, 0, 1)]
    grids: list[list[str]] = []
    titles: list[str] = []
    headers: list[str] = []
    notes_count = 0

    for idx_m, (y, m) in enumerate(targets):
        m_title = datetime.date(y, m, 1).strftime("%b %Y")
        color = colors["primary"] if idx_m == 1 else colors["on_surface"]
        titles.append(f"<span color='{color}'><b>{bolt_theme.pango_escape(f'{m_title:^21}')}</b></span>")
        headers.append(
            f"<span color='{colors['on_surface_variant']}'><b> Mo Tu We Th Fr</b></span>"
            f"<span color='{colors['tertiary']}'><b> Sa Su</b></span>"
        )
        weeks = cal.monthdatescalendar(y, m)
        while len(weeks) < 6:
            last_day = weeks[-1][-1]
            weeks.append([last_day + datetime.timedelta(days=i + 1) for i in range(7)])

        m_rows: list[str] = []
        for week in weeks:
            cells: list[str] = []
            for idx_d, day in enumerate(week):
                has_note = bool(notes.get(day.isoformat()))
                if day.month == m and has_note:
                    notes_count += len(notes[day.isoformat()])
                d_str = f"{day.day:2d}"
                if day == today:
                    cells.append(
                        f" <span background='{colors['primary']}' color='{colors['on_primary']}'><b>{d_str}</b></span>"
                    )
                elif day.month != m:
                    cells.append("   ")
                elif has_note:
                    cells.append(f" <span color='{colors['primary']}'><b><u>{d_str}</u></b></span>")
                elif idx_d >= 5:
                    cells.append(f" <span color='{colors['tertiary']}'>{d_str}</span>")
                else:
                    cells.append(f" <span color='{colors['on_surface']}'>{d_str}</span>")
            m_rows.append("".join(cells))
        grids.append(m_rows)

    sep = f"  <span color='{colors['outline_variant']}'>│</span>  "
    divider = sep.join([f"<span color='{colors['outline_variant']}'>{'─' * 21}</span>"] * 3)
    lines = [sep.join(titles), sep.join(headers), divider]
    for r in range(6):
        lines.append(sep.join(grids[c][r] for c in range(3)))
    return "\n".join(lines), notes_count


def build_payload(now: datetime.datetime, state: dict, colors: dict[str, str]) -> dict:
    fmt = "%H:%M | %a, %d %b" if state["fmt24"] else "%I:%M %p | %a, %d %b"
    bar_text = f"󰥔 {now.strftime(fmt)}"

    today = now.date()
    offset = state["offset"]
    mode = state["mode"]
    target_year, target_month = shift_ym(today.year, today.month, offset)
    notes = bolt_theme.load_notes()

    doy = now.timetuple().tm_yday
    days_in_year = 366 if calendar.isleap(now.year) else 365
    iso_week = today.isocalendar()[1]
    time_line = now.strftime("%H:%M") if state["fmt24"] else now.strftime("%I:%M %p")
    full_date = bolt_theme.pango_escape(now.strftime("%A, %d %B %Y"))

    header = (
        f"<span color='{colors['primary']}' size='large'><b>󰃭  {full_date}</b></span>\n"
        f"<span color='{colors['on_surface_variant']}' size='small'>"
        f"󰥔 {bolt_theme.pango_escape(time_line)}   •   Week {iso_week:02d}   •   Day {doy}/{days_in_year}"
        f"</span>\n"
        f"{build_year_progress_bar(now, colors, width=27 if mode == 'month' else 58)}"
    )

    if mode == "quarter":
        grid, notes_count = render_quarter_months(target_year, target_month, today, notes, colors)
    else:
        grid, notes_count = render_single_month(target_year, target_month, offset, today, notes, colors)

    status_bits = []
    if notes_count:
        plural = "note" if notes_count == 1 else "notes"
        status_bits.append(f"<span color='{colors['primary']}'>● {notes_count} {plural}</span>")
    if offset != 0:
        status_bits.append(f"<span color='{colors['tertiary']}'>Mid-click: Jump to Today</span>")

    status_line = f"\n{'   •   '.join(status_bits)}" if status_bits else ""
    mode_label = "1-Month" if mode == "quarter" else "3-Month"
    footer = (
        f"{status_line}\n"
        f"<span color='{colors['outline']}' size='x-small'>"
        f"󰍽 Click: Interactive   •   Scroll: Month   •   Right: {mode_label}"
        f"</span>"
    )

    tooltip = f"{header}\n\n<tt>{grid}</tt>{footer}"
    return {
        "text": bar_text,
        "tooltip": tooltip,
        "class": "offset" if offset != 0 else "current",
    }


def run_daemon() -> None:
    bolt_theme.write_pid(PID_FILE)
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    os.set_blocking(write_fd, False)

    running = True

    def on_wake(_signum, _frame):
        try:
            os.write(write_fd, b"w")
        except OSError:
            pass

    def on_stop(_signum, _frame):
        nonlocal running
        running = False
        try:
            os.write(write_fd, b"q")
        except OSError:
            pass

    signal.signal(signal.SIGUSR1, on_wake)
    signal.signal(signal.SIGTERM, on_stop)
    signal.signal(signal.SIGINT, on_stop)

    try:
        while running:
            now = datetime.datetime.now()
            state = load_state()
            colors = bolt_theme.load_colors()
            payload = build_payload(now, state, colors)
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
            sys.stdout.flush()

            # Sleep until exact next minute boundary unless woken immediately by SIGUSR1
            now_after = datetime.datetime.now()
            sleep_secs = max(0.5, 60.0 - (now_after.second + now_after.microsecond / 1_000_000.0))
            readable, _, _ = select.select([read_fd], [], [], sleep_secs)
            if readable:
                try:
                    os.read(read_fd, 4096)
                except OSError:
                    pass
    finally:
        for fd in (read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass
        pid_path = bolt_theme.runtime_dir() / PID_FILE
        if pid_path.is_file():
            try:
                if int(pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                    pid_path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass


def handle_cmd(cmd: str) -> None:
    state = load_state()
    if cmd == "next":
        state["offset"] += 1
    elif cmd == "prev":
        state["offset"] -= 1
    elif cmd == "toggle-mode":
        state["mode"] = "quarter" if state["mode"] == "month" else "month"
    elif cmd == "reset":
        if state["offset"] == 0:
            state["fmt24"] = not state["fmt24"]
        else:
            state["offset"] = 0
    elif cmd == "toggle-24h":
        state["fmt24"] = not state["fmt24"]
    save_state(state)
    bolt_theme.signal_daemon(PID_FILE, signal.SIGUSR1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Bolt Waybar clock & rich calendar tooltip")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--daemon", action="store_true", help="Run continuous Waybar output loop")
    group.add_argument("--once", action="store_true", help="Print single JSON frame and exit")
    group.add_argument(
        "--cmd",
        choices=["next", "prev", "toggle-mode", "reset", "toggle-24h"],
        help="Update clock/calendar state and signal running daemon",
    )
    args = parser.parse_args()

    if args.daemon:
        run_daemon()
    elif args.once:
        payload = build_payload(datetime.datetime.now(), load_state(), bolt_theme.load_colors())
        print(json.dumps(payload, ensure_ascii=False))
    elif args.cmd:
        handle_cmd(args.cmd)


if __name__ == "__main__":
    main()
