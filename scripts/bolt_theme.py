#!/usr/bin/env python3
"""Shared theme, clipboard, runtime state, and notes helpers for bolt-waybar."""

from __future__ import annotations

import html
import json
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

THEME_ROOT = Path(__file__).resolve().parent.parent
COLORS_CSS = THEME_ROOT / "tokens" / "colors.css"

DEFAULT_COLORS: dict[str, str] = {
    "background": "#0f1416",
    "surface": "#0f1416",
    "surface_container_lowest": "#111113",
    "surface_container_low": "#171c1f",
    "surface_container": "#1b2023",
    "surface_container_high": "#252b2d",
    "surface_container_highest": "#303638",
    "on_surface": "#e4e4e7",
    "on_surface_variant": "#a1a1aa",
    "outline": "#71717a",
    "outline_variant": "#40484c",
    "primary": "#88d1ec",
    "on_primary": "#001f28",
    "primary_container": "#004d61",
    "on_primary_container": "#b8eaff",
    "secondary": "#b3cad4",
    "tertiary": "#c3c3eb",
    "on_tertiary": "#2c2e4d",
    "tertiary_container": "#434465",
    "error": "#ffb4ab",
    "on_error": "#690005",
}

_COLOR_DEF_RE = re.compile(
    r"^\s*@define-color\s+([a-zA-Z0-9_-]+)\s+(#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?)\s*;"
)


def load_colors() -> dict[str, str]:
    """Read Matugen @define-color tokens from tokens/colors.css with safe defaults."""
    colors = dict(DEFAULT_COLORS)
    if not COLORS_CSS.is_file():
        return colors
    try:
        for line in COLORS_CSS.read_text(encoding="utf-8", errors="ignore").splitlines():
            # Ignore commented lines in tokens/colors.css
            stripped = line.strip()
            if stripped.startswith("/*"):
                continue
            match = _COLOR_DEF_RE.match(line)
            if match:
                name, value = match.groups()
                colors[name] = value[:7] if len(value) == 9 else value
    except OSError:
        pass
    return colors


def runtime_dir() -> Path:
    """Return per-user runtime directory for bolt-waybar transient state."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    root = Path(base) if base else Path(tempfile.gettempdir())
    path = root / f"bolt-waybar-{os.getuid()}" if not base else root / "bolt-waybar"
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    """Return persistent user data directory for bolt-waybar notes."""
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    path = root / "bolt-waybar"
    path.mkdir(parents=True, exist_ok=True)
    return path


def notes_file() -> Path:
    """Path to saved calendar notes JSON."""
    return data_dir() / "notes.json"


def load_notes() -> dict[str, list[dict[str, str]]]:
    """Load saved date notes keyed by YYYY-MM-DD."""
    path = notes_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_notes(notes: dict[str, list[dict[str, str]]]) -> None:
    """Atomically save date notes."""
    atomic_write_json(notes_file(), notes)


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically via temp file in same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def pango_escape(text: str) -> str:
    """Escape text for Pango markup labels."""
    return html.escape(text, quote=False)


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    """Copy text to Wayland clipboard via wl-copy so it outlives short-lived popups."""
    if not text:
        return False, "Nothing to copy"
    try:
        proc = subprocess.Popen(
            ["wl-copy"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        _, stderr = proc.communicate(input=text.encode("utf-8"), timeout=2.0)
        if proc.returncode == 0:
            return True, "Copied to clipboard"
        err = stderr.decode("utf-8", errors="ignore").strip()
        return False, err or f"wl-copy exited {proc.returncode}"
    except FileNotFoundError:
        return False, "wl-copy is not installed"
    except subprocess.TimeoutExpired:
        # wl-copy forks to stay resident serving Wayland clipboard requests
        return True, "Copied to clipboard"
    except OSError as exc:
        return False, str(exc)


def signal_daemon(pid_name: str, sig: int = signal.SIGUSR1) -> bool:
    """Send signal to a bolt-waybar background daemon if running."""
    pid_path = runtime_dir() / pid_name
    if not pid_path.is_file():
        return False
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
        os.kill(pid, sig)
        return True
    except (ValueError, OSError):
        return False


def toggle_existing_popup(pid_name: str) -> bool:
    """If popup PID exists and is alive, terminate it and return True (toggled off)."""
    pid_path = runtime_dir() / pid_name
    if not pid_path.is_file():
        return False
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
        if pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
            return True
    except (ValueError, ProcessLookupError):
        pid_path.unlink(missing_ok=True)
    except OSError:
        pass
    return False


def write_pid(pid_name: str) -> Path:
    """Write current process PID to runtime_dir()."""
    pid_path = runtime_dir() / pid_name
    pid_path.write_text(str(os.getpid()), encoding="utf-8")
    return pid_path


def popup_gtk_css(colors: dict[str, str]) -> str:
    """Return GTK4 CSS styled to match Bolt's dark-pill & Matugen palette."""
    return f"""
    window.bolt-popup {{
        background: transparent;
    }}
    .bolt-card {{
        background-color: #111113;
        color: {colors['on_surface']};
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 18px;
        padding: 16px;
        box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55);
    }}
    .bolt-title {{
        font-family: "JetBrainsMono Nerd Font", sans-serif;
        font-size: 16px;
        font-weight: 800;
        color: {colors['primary']};
    }}
    .bolt-clock-big {{
        font-family: "JetBrainsMono Nerd Font", monospace;
        font-size: 22px;
        font-weight: 800;
        color: #ffffff;
    }}
    .bolt-subtitle {{
        font-family: "JetBrainsMono Nerd Font", sans-serif;
        font-size: 12px;
        color: {colors['on_surface_variant']};
    }}
    .bolt-pill-btn {{
        background-color: #1b1b1f;
        color: {colors['on_surface']};
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 10px;
        padding: 5px 10px;
        font-family: "JetBrainsMono Nerd Font", sans-serif;
        font-size: 12px;
        font-weight: 600;
        min-height: 24px;
    }}
    .bolt-pill-btn:hover {{
        background-color: #27272d;
        border-color: {colors['primary']};
    }}
    .bolt-accent-btn {{
        background-color: {colors['primary']};
        color: {colors['on_primary']};
        border: none;
        border-radius: 10px;
        padding: 5px 12px;
        font-family: "JetBrainsMono Nerd Font", sans-serif;
        font-size: 12px;
        font-weight: 800;
        min-height: 24px;
    }}
    .bolt-accent-btn:hover {{
        opacity: 0.9;
    }}
    .bolt-weekday {{
        font-family: "JetBrainsMono Nerd Font", monospace;
        font-size: 11px;
        font-weight: 700;
        color: {colors['on_surface_variant']};
        padding: 4px 0;
    }}
    .bolt-weekday-weekend {{
        color: {colors['tertiary']};
    }}
    .bolt-weeknum {{
        font-family: "JetBrainsMono Nerd Font", monospace;
        font-size: 11px;
        color: {colors['outline']};
        padding: 4px 6px 4px 2px;
    }}
    button.cal-day {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 4px 2px;
        min-width: 36px;
        min-height: 34px;
        font-family: "JetBrainsMono Nerd Font", monospace;
        font-size: 12px;
        color: {colors['on_surface']};
    }}
    button.cal-day:hover {{
        background-color: #232329;
        border-color: rgba(255, 255, 255, 0.14);
    }}
    button.cal-day.cal-dim {{
        color: #52525b;
    }}
    button.cal-day.cal-weekend {{
        color: {colors['tertiary']};
    }}
    button.cal-day.cal-selected {{
        background-color: {colors['primary_container']};
        color: {colors['on_primary_container']};
        border: 1px solid {colors['primary']};
        font-weight: 700;
    }}
    button.cal-day.cal-today {{
        background-color: {colors['primary']};
        color: {colors['on_primary']};
        font-weight: 800;
    }}
    button.cal-day.cal-today:hover {{
        background-color: {colors['primary']};
        opacity: 0.92;
    }}
    .cal-dot {{
        font-size: 8px;
        color: {colors['primary']};
        margin-top: -4px;
    }}
    button.cal-day.cal-today .cal-dot {{
        color: {colors['on_primary']};
    }}
    .bolt-section {{
        background-color: #17171b;
        border: 1px solid rgba(255, 255, 255, 0.07);
        border-radius: 14px;
        padding: 10px 12px;
    }}
    .bolt-entry {{
        background-color: #111113;
        color: {colors['on_surface']};
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 10px;
        padding: 6px 10px;
        font-family: "JetBrainsMono Nerd Font", sans-serif;
        font-size: 12px;
    }}
    .bolt-entry:focus {{
        border-color: {colors['primary']};
    }}
    .notif-card {{
        background-color: #17171b;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 10px 12px;
    }}
    .notif-card-kde {{
        border-color: rgba(136, 209, 236, 0.28);
    }}
    .notif-app-badge {{
        background-color: rgba(136, 209, 236, 0.15);
        color: {colors['primary']};
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    .notif-kde-badge {{
        background-color: rgba(195, 195, 235, 0.16);
        color: {colors['tertiary']};
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    .notif-summary {{
        font-size: 13px;
        font-weight: 800;
        color: #ffffff;
    }}
    .notif-body {{
        font-size: 12px;
        color: {colors['on_surface']};
    }}
    .notif-time {{
        font-size: 11px;
        color: {colors['outline']};
    }}
    .bolt-chip {{
        background-color: #202026;
        color: {colors['on_surface']};
        border: 1px solid rgba(255, 255, 255, 0.09);
        border-radius: 8px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 600;
        min-height: 22px;
    }}
    .bolt-chip:hover {{
        border-color: {colors['primary']};
        background-color: #282830;
    }}
    .bolt-chip-code {{
        background-color: rgba(136, 209, 236, 0.18);
        color: {colors['primary']};
        border-color: rgba(136, 209, 236, 0.35);
    }}
    .bolt-status-ok {{
        color: #a6e3a1;
        font-size: 11px;
        font-weight: 700;
    }}
    """
