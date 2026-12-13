#!/usr/bin/env python3
"""SwayNC notification enhancer for link extraction and AI agent controls.

Runs a lightweight session D-Bus monitor + Unix socket service that:
1. Preserves original notification actions/hints (e.g. KDE Connect inline-reply).
2. Extracts HTTP/HTTPS links and injects "Open Link" action buttons in-place.
3. Detects Antigravity and AI agent popups, adding "Accept" / "Reject" controls
   and click-to-focus support via Hyprland + wtype or direct agent hook hints.
"""

from __future__ import annotations

import argparse
import fcntl
import html
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
THEME_ROOT = SCRIPT_DIR.parent
DEFAULT_AGENTS_CONFIG = THEME_ROOT / "swaync" / "agents.json"
USER_AGENTS_CONFIG = Path.home() / ".config" / "swaync" / "agents.json"

INTERNAL_APPS = {"Bolt Copy", "Bolt Agent", "Bolt"}
SKIP_WWW_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".tar",
    ".gz",
    ".zip",
    ".xz",
    ".py",
    ".sh",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".css",
    ".json",
    ".md",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "return_focus_after_action": True,
    "focus_settle_ms": 180,
    "max_links": 2,
    "accept_label": "✓ Accept",
    "reject_label": "✕ Reject",
    "profiles": [
        {
            "name": "antigravity",
            "app_patterns": ["antigravity", "agy"],
            "desktop_patterns": ["antigravity"],
            "fallback_code_patterns": [
                "antigravity",
                "agent",
                "cascade",
                "accept",
                "reject",
                "approval",
                "permission",
                "review",
                "command",
            ],
            "window_classes": ["antigravity-ide", "antigravity", "code"],
            "accept_keys": ["alt", "Return"],
            "reject_keys": ["alt", "shift", "Return"],
        },
        {
            "name": "ide-agents",
            "app_patterns": ["cursor", "windsurf", "cline", "roo", "copilot"],
            "desktop_patterns": ["cursor", "windsurf"],
            "fallback_code_patterns": [],
            "window_classes": ["cursor", "windsurf", "code"],
            "accept_keys": ["alt", "Return"],
            "reject_keys": ["alt", "shift", "Return"],
        },
        {
            "name": "cli-agents",
            "app_patterns": [
                "claude",
                "claude-code",
                "codex",
                "opencode",
                "gemini",
                "gemini-cli",
                "aider",
                "goose",
                "kiro",
                "amp",
                "ai-agent",
            ],
            "desktop_patterns": ["claude", "codex", "opencode", "gemini"],
            "terminal_apps": [
                "kitty",
                "alacritty",
                "foot",
                "wezterm",
                "ghostty",
                "konsole",
                "gnome-terminal",
                "xterm",
            ],
            "terminal_text_patterns": [
                "claude",
                "codex",
                "opencode",
                "gemini",
                "antigravity",
                "aider",
                "approve",
                "approval",
                "accept",
                "reject",
                "allow",
                "permission",
                "run command",
                "waiting for input",
                "waiting for your input",
                "waiting for confirmation",
            ],
            "window_classes": [
                "kitty",
                "alacritty",
                "foot",
                "wezterm",
                "org.wezfurlong.wezterm",
                "ghostty",
                "com.mitchellh.ghostty",
                "konsole",
            ],
            "accept_keys": ["Return"],
            "reject_keys": ["Escape"],
        },
    ],
}

MODIFIER_ALIASES = {
    "control": "ctrl",
    "ctrl": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "super": "win",
    "meta": "win",
    "logo": "logo",
    "win": "win",
    "altgr": "altgr",
    "capslock": "capslock",
}
KEY_ALIASES = {
    "enter": "Return",
    "return": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "space": "space",
    "backspace": "BackSpace",
}

_HREF_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*(?:"([^"]+)"|'([^']+)')""", re.I)
_MD_LINK_RE = re.compile(r"""\[[^\]]*\]\((https?://[^\s<>]+)\)""", re.I)
_BARE_URL_RE = re.compile(r"""https?://[^\s<>"'`]+""", re.I)
_WWW_URL_RE = re.compile(
    r"""(?<![/@\w])www\.[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?:/[^\s<>"'`]*)?""",
    re.I,
)
_DECISION_KEY_RE = re.compile(
    r"^(?:bolt:agent-|accept|allow|approve|confirm|reject|deny|decline)\b", re.I
)
_DECISION_LABEL_RE = re.compile(
    r"\b(?:accept|allow|approve|reject|deny|decline)\b", re.I
)
_GENERIC_APPROVAL_RE = re.compile(
    r"\b(?:ai\s+agent|agent\s+needs|command\s+approval|accept\s+(?:or|/)\s+reject|approve\s+command|run\s+command\?)\b",
    re.I,
)
_PERMISSION_PROMPT_RE = re.compile(
    r"\b(?:requesting\s+your\s+permission|needs?\s+permission|command\s+approval|approve\s+(?:this\s+)?command|run\s+command\??|waiting\s+for\s+(?:your\s+)?(?:approval|confirmation|input))\b",
    re.I,
)


def is_permission_prompt(summary: str, body: str) -> bool:
    return bool(_PERMISSION_PROMPT_RE.search(f"{summary or ''}\n{body or ''}"))


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    path = Path(base) if base else Path(tempfile.gettempdir()) / f"bolt-waybar-{os.getuid()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def socket_path() -> Path:
    return runtime_dir() / "bolt-swaync-enhancer.sock"


def pid_path() -> Path:
    return runtime_dir() / "bolt-swaync-enhancer.pid"


def lock_path() -> Path:
    return runtime_dir() / "bolt-swaync-enhancer.lock"


def log_path() -> Path:
    return runtime_dir() / "bolt-swaync-enhancer.log"


def log_event(message: str) -> None:
    lp = log_path()
    try:
        if lp.is_file() and lp.stat().st_size > 65536:
            lp.write_text("", encoding="utf-8")
        ts = time.strftime("%H:%M:%S")
        with lp.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message}\n")
    except OSError:
        pass


def load_config() -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    for path in (DEFAULT_AGENTS_CONFIG, USER_AGENTS_CONFIG):
        if not path.is_file():
            continue
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            for key in (
                "return_focus_after_action",
                "focus_settle_ms",
                "max_links",
                "accept_label",
                "reject_label",
                "profiles",
            ):
                if key in loaded:
                    cfg[key] = loaded[key]
    return cfg


def _clean_candidate_url(raw: str) -> str | None:
    url = html.unescape(raw).strip()
    if not url:
        return None
    while url and url[-1] in ".,;:!?'\"`>":
        url = url[:-1]
    for open_ch, close_ch in (("(", ")"), ("[", "]"), ("{", "}")):
        while url.endswith(close_ch) and url.count(close_ch) > url.count(open_ch):
            url = url[:-1]
            while url and url[-1] in ".,;:!?'\"`>":
                url = url[:-1]
    if url.lower().startswith("www."):
        url = f"https://{url}"
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    if not ("." in host or host == "localhost" or ":" in parsed.netloc):
        return None
    return url


def extract_links(summary: str, body: str, max_links: int = 2) -> list[str]:
    """Extract deduplicated HTTP/HTTPS URLs from notification summary and body."""
    if max_links <= 0:
        return []
    combined = f"{summary or ''}\n{body or ''}"
    unescaped = html.unescape(combined)
    candidates: list[str] = []

    for m in _HREF_RE.finditer(combined):
        candidates.append(m.group(1) or m.group(2) or "")

    for m in _MD_LINK_RE.finditer(unescaped):
        candidates.append(m.group(1))

    for m in _BARE_URL_RE.finditer(unescaped):
        candidates.append(m.group(0))

    for m in _WWW_URL_RE.finditer(unescaped):
        token = m.group(0)
        if "/" not in token:
            host_only = token.rstrip(".,;:!?'\"`>)]}").lower()
            if any(host_only.endswith(ext) for ext in SKIP_WWW_EXTENSIONS):
                continue
        candidates.append(token)

    seen: set[str] = set()
    urls: list[str] = []
    for raw in candidates:
        cleaned = _clean_candidate_url(raw)
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        urls.append(cleaned)
        if len(urls) >= max_links:
            break
    return urls


def format_link_label(url: str, index: int, total: int, same_host: bool) -> str:
    if total == 1:
        return "↗ Open Link"
    if not same_host:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            short = host if len(host) <= 15 else f"{host[:14]}…"
            return f"↗ {short}"
    return f"↗ Link {index + 1}"


def _contains_any(haystack: str, patterns: list[str]) -> bool:
    return any(p.lower() in haystack for p in patterns if p)


def match_agent_profile(
    app_name: str,
    desktop_entry: str,
    summary: str,
    body: str,
    hints: dict[str, Any],
    cfg: dict[str, Any],
) -> dict[str, Any] | None:
    """Return matching AI agent profile or None for non-agent notifications."""
    if app_name in INTERNAL_APPS or hints.get("x-bolt-augmented"):
        return None

    app_l = (app_name or "").strip().lower()
    desk_l = (desktop_entry or "").strip().lower()
    text_l = f"{summary or ''}\n{body or ''}".lower()

    if any(
        k in hints
        for k in ("x-bolt-agent", "x-bolt-accept-cmd", "x-bolt-reject-cmd", "x-bolt-reply-fifo")
    ):
        requested = str(hints.get("x-bolt-agent") or "").strip().lower()
        for prof in cfg.get("profiles", []):
            if requested and requested == prof.get("name", "").lower():
                return prof
        return {
            "name": requested or "custom-agent",
            "window_classes": [],
            "accept_keys": ["Return"],
            "reject_keys": ["Escape"],
        }

    for prof in cfg.get("profiles", []):
        app_pats = [p.lower() for p in prof.get("app_patterns", [])]
        desk_pats = [p.lower() for p in prof.get("desktop_patterns", [])]
        if (app_l and any(p in app_l for p in app_pats)) or (
            desk_l and any(p in desk_l for p in desk_pats)
        ):
            return prof

        fallback_pats = [p.lower() for p in prof.get("fallback_code_patterns", [])]
        if fallback_pats and (app_l in ("code", "visual studio code") or desk_l == "code"):
            if _contains_any(text_l, fallback_pats):
                return prof

        term_apps = [p.lower() for p in prof.get("terminal_apps", [])]
        term_text_pats = [p.lower() for p in prof.get("terminal_text_patterns", [])]
        if (app_l in term_apps or desk_l in term_apps) and _contains_any(text_l, term_text_pats):
            return prof

    if _GENERIC_APPROVAL_RE.search(text_l):
        return {
            "name": "generic-agent",
            "window_classes": ["antigravity-ide", "antigravity", "code", "kitty", "alacritty", "foot", "wezterm", "ghostty"],
            "accept_keys": ["Return"],
            "reject_keys": ["Escape"],
        }
    return None


def action_pairs(actions: list[str]) -> list[tuple[str, str]]:
    return [
        (actions[i], actions[i + 1])
        for i in range(0, len(actions) - 1, 2)
    ]


def has_decision_actions(actions: list[str]) -> bool:
    for key, label in action_pairs(actions):
        if _DECISION_KEY_RE.search(key or "") or _DECISION_LABEL_RE.search(label or ""):
            return True
    return False


def has_open_link_action(actions: list[str]) -> bool:
    for key, label in action_pairs(actions):
        if (key or "").startswith("bolt:open-link:") or "open link" in (label or "").lower():
            return True
    return False


def build_augmented_actions(
    orig_actions: list[str],
    links: list[str],
    agent_profile: dict[str, Any] | None,
    has_target_window: bool,
    cfg: dict[str, Any],
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Build augmented flat DBus actions list and action execution metadata."""
    new_actions = list(orig_actions)
    meta: dict[str, dict[str, Any]] = {}
    existing_keys = {k for k, _ in action_pairs(orig_actions)}

    if agent_profile is not None:
        if "default" not in existing_keys and has_target_window:
            new_actions.extend(["default", "Focus"])
            meta["default"] = {"kind": "focus", "profile": agent_profile}

        if not has_decision_actions(orig_actions):
            accept_label = str(cfg.get("accept_label") or "✓ Accept")
            reject_label = str(cfg.get("reject_label") or "✕ Reject")
            new_actions.extend(
                [
                    "bolt:agent-accept",
                    accept_label,
                    "bolt:agent-reject",
                    reject_label,
                ]
            )
            meta["bolt:agent-accept"] = {"kind": "agent", "decision": "accept", "profile": agent_profile}
            meta["bolt:agent-reject"] = {"kind": "agent", "decision": "reject", "profile": agent_profile}

    if links and not has_open_link_action(orig_actions):
        hosts = {(urllib.parse.urlparse(u).hostname or "").lower() for u in links}
        same_host = len(hosts) <= 1
        for idx, url in enumerate(links):
            key = f"bolt:open-link:{idx}"
            label = format_link_label(url, idx, len(links), same_host)
            new_actions.extend([key, label])
            meta[key] = {"kind": "link", "url": url}

    return new_actions, meta


def build_wtype_args(keys: list[str]) -> list[str]:
    mods: list[str] = []
    key_names: list[str] = []
    for raw in keys:
        low = str(raw).strip().lower()
        if low in MODIFIER_ALIASES:
            mods.append(MODIFIER_ALIASES[low])
        else:
            key_names.append(KEY_ALIASES.get(low, str(raw).strip()))
    args = ["wtype"]
    for mod in mods:
        args.extend(["-M", mod])
    for key in key_names:
        args.extend(["-k", key])
    for mod in reversed(mods):
        args.extend(["-m", mod])
    return args


def _hyprctl_json(cmd: str) -> Any:
    try:
        res = subprocess.run(
            ["hyprctl", "-j", cmd],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None


def find_target_window(
    profile: dict[str, Any],
    summary: str,
    body: str,
    hints: dict[str, Any],
) -> dict[str, Any] | None:
    clients = _hyprctl_json("clients")
    if not isinstance(clients, list):
        return None

    explicit = str(hints.get("x-bolt-window") or "").strip().lower()
    if explicit:
        for client in clients:
            addr = str(client.get("address") or "").lower()
            cls = str(client.get("class") or "").lower()
            title = str(client.get("title") or "").lower()
            if explicit == addr or explicit in cls or explicit in title:
                return client

    classes = [c.lower() for c in profile.get("window_classes", []) if c]
    if not classes:
        return None

    text_l = f"{summary or ''}\n{body or ''}".lower()
    best: tuple[int, int, int, dict[str, Any]] | None = None

    for client in clients:
        cls = str(client.get("class") or client.get("initialClass") or "").lower()
        if not any(pat in cls for pat in classes):
            continue
        title = str(client.get("title") or "").lower()
        title_tokens = [tok for tok in re.split(r"[\s\-–—:/|]+", title) if len(tok) >= 4]
        title_hits = sum(1 for tok in title_tokens if tok in text_l and tok not in ("antigravity", "code", "kitty"))
        cls_rank = next((i for i, pat in enumerate(classes) if pat in cls), len(classes))
        focus_id = int(client.get("focusHistoryID", 9999))
        candidate = (title_hits, -cls_rank, -focus_id, client)
        if best is None or candidate[:3] > best[:3]:
            best = candidate

    return best[3] if best else None


def _close_control_center_if_visible(bus: Gio.DBusConnection) -> None:
    try:
        vis = bus.call_sync(
            "org.erikreider.swaync.cc",
            "/org/erikreider/swaync/cc",
            "org.erikreider.swaync.cc",
            "GetVisibility",
            None,
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NO_AUTO_START,
            500,
            None,
        ).unpack()[0]
        if vis:
            bus.call_sync(
                "org.erikreider.swaync.cc",
                "/org/erikreider/swaync/cc",
                "org.erikreider.swaync.cc",
                "SetVisibility",
                GLib.Variant("(b)", (False,)),
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                500,
                None,
            )
    except GLib.Error:
        pass


_USE_LUA_DISPATCH: bool | None = None


def _run_focus_dispatch(address: str, lua_mode: bool) -> bool:
    if lua_mode:
        target = address if address.startswith("address:") else f"address:{address}"
        args = ["hyprctl", "dispatch", f"hl.dsp.focus({{ window = {json.dumps(target)} }})"]
    else:
        target = address if address.startswith("address:") else f"address:{address}"
        args = ["hyprctl", "dispatch", "focuswindow", target]
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        combined = f"{res.stdout}\n{res.stderr}".lower()
        return res.returncode == 0 and "error:" not in combined
    except (OSError, subprocess.SubprocessError):
        return False


def _focus_window(address: str) -> bool:
    global _USE_LUA_DISPATCH
    if not address:
        return False

    if _USE_LUA_DISPATCH is None:
        if _run_focus_dispatch(address, lua_mode=True):
            _USE_LUA_DISPATCH = True
        elif _run_focus_dispatch(address, lua_mode=False):
            _USE_LUA_DISPATCH = False
        else:
            return False
    elif not _run_focus_dispatch(address, lua_mode=_USE_LUA_DISPATCH):
        return False

    deadline = time.monotonic() + 0.45
    while time.monotonic() < deadline:
        active = _hyprctl_json("activewindow")
        if isinstance(active, dict) and str(active.get("address") or "").lower() == address.lower():
            return True
        time.sleep(0.025)
    return False


def _send_fifo_reply(fifo_path: str, decision: str) -> bool:
    if not fifo_path:
        return False
    try:
        fd = os.open(fifo_path, os.O_WRONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        os.write(fd, f"{decision}\n".encode("utf-8"))
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def _variant_to_python(val: Any) -> Any:
    if isinstance(val, GLib.Variant):
        return val.unpack()
    return val


class NotificationEnhancerDaemon:
    """Monitors Notify calls, upgrades notifications in-place, and runs actions."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self.ctl_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.mon_bus = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None,
            None,
        )
        self.pending_notifies: deque[dict[str, Any]] = deque(maxlen=120)
        self._pending_lock = threading.Lock()
        self.active_notifications: dict[int, dict[str, Any]] = {}
        self.recently_augmented: dict[int, tuple[tuple[str, str, str], float]] = {}
        self.sock_server: socket.socket | None = None
        self.monitoring_active = False
        self.running = True

    def start(self) -> None:
        self._start_monitor()
        self._subscribe_signals()
        self._start_socket_server()

    def _start_monitor(self) -> None:
        self.mon_bus.add_filter(self._on_monitor_message)
        self.mon_bus.call_sync(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus.Monitoring",
            "BecomeMonitor",
            GLib.Variant("(asu)", (["interface='org.freedesktop.Notifications'"], 0)),
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
        self.monitoring_active = True

    def _subscribe_signals(self) -> None:
        self.ctl_bus.signal_subscribe(
            None,
            "org.freedesktop.Notifications",
            "ActionInvoked",
            "/org/freedesktop/Notifications",
            None,
            Gio.DBusSignalFlags.NONE,
            self._on_action_invoked,
            None,
        )
        self.ctl_bus.signal_subscribe(
            None,
            "org.freedesktop.Notifications",
            "NotificationClosed",
            "/org/freedesktop/Notifications",
            None,
            Gio.DBusSignalFlags.NONE,
            self._on_notification_closed,
            None,
        )

    def _on_monitor_message(
        self, _conn: Gio.DBusConnection, msg: Gio.DBusMessage, incoming: bool
    ) -> Gio.DBusMessage | None:
        if not incoming:
            return msg
        if (
            msg.get_message_type() == Gio.DBusMessageType.METHOD_CALL
            and msg.get_interface() == "org.freedesktop.Notifications"
            and msg.get_member() == "Notify"
        ):
            body_var = msg.get_body()
            if body_var is not None and body_var.n_children() >= 8:
                unpacked = body_var.unpack()
                app_name = str(unpacked[0] or "")
                replaces_id = int(unpacked[1] or 0)
                app_icon = str(unpacked[2] or "")
                summary = str(unpacked[3] or "")
                body = str(unpacked[4] or "")
                actions = [str(a) for a in (unpacked[5] or [])]
                hints_py = {str(k): _variant_to_python(v) for k, v in (unpacked[6] or {}).items()}
                hints_var = body_var.get_child_value(6)
                expire_timeout = int(unpacked[7])

                if not hints_py.get("x-bolt-augmented") and app_name not in INTERNAL_APPS:
                    with self._pending_lock:
                        self.pending_notifies.append(
                            {
                                "ts": time.monotonic(),
                                "app_name": app_name,
                                "replaces_id": replaces_id,
                                "app_icon": app_icon,
                                "summary": summary,
                                "body": body,
                                "actions": actions,
                                "hints_py": hints_py,
                                "hints_var": hints_var,
                                "expire_timeout": expire_timeout,
                            }
                        )
        # Consume monitored traffic so GDBus never emits UnknownMethod onto a monitor bus.
        if self.monitoring_active:
            return None
        return msg

    def _start_socket_server(self) -> None:
        sp = socket_path()
        sp.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(sp))
        os.chmod(sp, 0o600)
        srv.listen(32)
        srv.settimeout(0.5)
        self.sock_server = srv
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self) -> None:
        assert self.sock_server is not None
        while self.running:
            try:
                conn, _ = self.sock_server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(1.0)
                chunks: list[bytes] = []
                while True:
                    data = conn.recv(8192)
                    if not data:
                        break
                    chunks.append(data)
                raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
                if raw:
                    event = json.loads(raw)
                    if isinstance(event, dict):
                        GLib.idle_add(self._handle_receive_event, event, 0)
            except (OSError, ValueError):
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _pop_matching_notify(self, event: dict[str, Any]) -> dict[str, Any] | None:
        now = time.monotonic()
        app = str(event.get("app_name") or "")
        summary = str(event.get("summary") or "")
        body = str(event.get("body") or "")

        with self._pending_lock:
            while self.pending_notifies and (now - self.pending_notifies[0]["ts"]) > 10.0:
                self.pending_notifies.popleft()

            for idx in range(len(self.pending_notifies) - 1, -1, -1):
                item = self.pending_notifies[idx]
                if item["app_name"] == app and item["summary"] == summary and item["body"] == body:
                    del self.pending_notifies[idx]
                    return item

            for idx in range(len(self.pending_notifies) - 1, -1, -1):
                item = self.pending_notifies[idx]
                if item["summary"] == summary and item["body"] == body:
                    del self.pending_notifies[idx]
                    return item
        return None

    def _handle_receive_event(self, event: dict[str, Any], attempt: int) -> bool:
        try:
            nid = int(event.get("id") or 0)
        except (TypeError, ValueError):
            return False
        if nid <= 0:
            return False

        app_name = str(event.get("app_name") or "")
        desktop_entry = str(event.get("desktop_entry") or "")
        summary = str(event.get("summary") or "")
        body = str(event.get("body") or "")
        env_hints = event.get("hints") if isinstance(event.get("hints"), dict) else {}

        if app_name in INTERNAL_APPS:
            return False
        if str(env_hints.get("x-bolt-augmented", "")).lower() in ("1", "true"):
            return False

        now = time.monotonic()
        sig = (app_name, summary, body)
        prev = self.recently_augmented.get(nid)
        if prev and prev[0] == sig and (now - prev[1]) < 5.0:
            return False

        matched = self._pop_matching_notify(event)
        if matched is None and attempt < 2:
            GLib.timeout_add(25, self._handle_receive_event, event, attempt + 1)
            return False

        self.cfg = load_config()
        if matched is not None:
            orig_actions = matched["actions"]
            hints_py = matched["hints_py"]
            hints_var = matched["hints_var"]
            app_icon = matched["app_icon"]
            expire_timeout = matched["expire_timeout"]
            desktop_entry = desktop_entry or str(hints_py.get("desktop-entry") or "")
        else:
            # Cold-start fallback if daemon launched after notification arrived.
            if "kdeconnect" in app_name.lower() or "kde connect" in app_name.lower():
                return False
            orig_actions = []
            hints_py = dict(env_hints)
            hints_var = self._build_fallback_hints(event, env_hints)
            app_icon = str(env_hints.get("image-path") or "")
            expire_timeout = -1

        links = extract_links(summary, body, max_links=int(self.cfg.get("max_links", 2)))
        agent_profile = match_agent_profile(
            app_name, desktop_entry, summary, body, hints_py, self.cfg
        )
        target_win = (
            find_target_window(agent_profile, summary, body, hints_py)
            if agent_profile is not None
            else None
        )
        new_actions, action_meta = build_augmented_actions(
            orig_actions,
            links,
            agent_profile,
            target_win is not None,
            self.cfg,
        )

        if not action_meta:
            return False

        self.active_notifications[nid] = {
            "app_name": app_name,
            "summary": summary,
            "body": body,
            "hints": hints_py,
            "actions": action_meta,
        }
        self.recently_augmented[nid] = (sig, time.monotonic())
        if len(self.recently_augmented) > 200:
            cutoff = time.monotonic() - 30.0
            self.recently_augmented = {
                k: v for k, v in self.recently_augmented.items() if v[1] >= cutoff
            }

        vdict = GLib.VariantDict.new(hints_var)
        vdict.insert_value("x-bolt-augmented", GLib.Variant.new_boolean(True))
        new_hints = vdict.end()

        try:
            params = GLib.Variant.new_tuple(
                GLib.Variant.new_string(app_name),
                GLib.Variant.new_uint32(nid),
                GLib.Variant.new_string(app_icon),
                GLib.Variant.new_string(summary),
                GLib.Variant.new_string(body),
                GLib.Variant("as", new_actions),
                new_hints,
                GLib.Variant.new_int32(expire_timeout),
            )
            self.ctl_bus.call_sync(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "Notify",
                params,
                GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            )
        except Exception as exc:
            log_event(f"Notify replace failed for nid={nid}: {exc}")
        return False

    def _build_fallback_hints(
        self, event: dict[str, Any], env_hints: dict[str, Any]
    ) -> GLib.Variant:
        vdict = GLib.VariantDict.new(None)
        urg_map = {"low": 0, "normal": 1, "critical": 2}
        urg = urg_map.get(str(event.get("urgency") or "").lower(), 1)
        vdict.insert_value("urgency", GLib.Variant.new_byte(urg))
        desk = str(event.get("desktop_entry") or "")
        if desk:
            vdict.insert_value("desktop-entry", GLib.Variant.new_string(desk))
        for key in ("image-path", "x-bolt-agent", "x-bolt-accept-cmd", "x-bolt-reject-cmd", "x-bolt-reply-fifo", "x-bolt-window"):
            val = env_hints.get(key)
            if val:
                vdict.insert_value(key, GLib.Variant.new_string(str(val)))
        return vdict.end()

    def _on_action_invoked(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
        _user_data: Any,
    ) -> None:
        nid, action_key = params.unpack()
        entry = self.active_notifications.get(int(nid))
        if not entry:
            return
        spec = entry["actions"].get(str(action_key))
        if not spec:
            return

        kind = spec.get("kind")
        if kind == "link":
            url = str(spec.get("url") or "")
            if url.lower().startswith(("http://", "https://")):
                _close_control_center_if_visible(self.ctl_bus)
                subprocess.Popen(
                    ["xdg-open", url],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return

        if kind in ("agent", "focus"):
            threading.Thread(
                target=self._execute_agent_action,
                args=(entry, spec),
                daemon=True,
            ).start()

    def _execute_agent_action(self, entry: dict[str, Any], spec: dict[str, Any]) -> None:
        kind = spec.get("kind")
        decision = str(spec.get("decision") or "")
        profile = spec.get("profile") or {}
        hints = entry.get("hints") or {}
        summary = str(entry.get("summary") or "")
        body = str(entry.get("body") or "")
        log_event(
            f"Action invoked kind={kind} decision={decision} profile={profile.get('name')} app={entry.get('app_name')}"
        )

        if kind == "agent":
            fifo = str(hints.get("x-bolt-reply-fifo") or "")
            if fifo and _send_fifo_reply(fifo, decision):
                log_event(f"Sent FIFO reply {decision} -> {fifo}")
                return

            cmd_key = "x-bolt-accept-cmd" if decision == "accept" else "x-bolt-reject-cmd"
            custom_cmd = str(hints.get(cmd_key) or "").strip()
            if custom_cmd:
                subprocess.Popen(
                    ["/bin/sh", "-c", custom_cmd],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                log_event(f"Executed custom {cmd_key}")
                return

        target = find_target_window(profile, summary, body, hints)
        if target is None:
            log_event(f"No matching Hyprland window found for profile={profile.get('name')}")
            return

        target_addr = str(target.get("address") or "")
        active = _hyprctl_json("activewindow")
        prev_addr = str(active.get("address") or "") if isinstance(active, dict) else ""

        _close_control_center_if_visible(self.ctl_bus)
        focused = _focus_window(target_addr)
        log_event(f"Focus target={target_addr} ({target.get('class')}) ok={focused}")

        if kind == "focus":
            return

        # Antigravity's native notify-send permission alerts have no global keybinding to submit
        # webview "Allow/Run" prompts; focus the IDE conversation without bouncing away.
        if profile.get("name") == "antigravity" and is_permission_prompt(summary, body):
            log_event("Native Antigravity permission prompt: focused IDE without Alt+Enter bounce")
            return

        keys = (
            profile.get("accept_keys", ["Return"])
            if decision == "accept"
            else profile.get("reject_keys", ["Escape"])
        )
        settle_s = max(0.05, float(self.cfg.get("focus_settle_ms", 180)) / 1000.0)
        time.sleep(settle_s)
        wtype_args = build_wtype_args([str(k) for k in keys])
        res = subprocess.run(
            wtype_args,
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        log_event(f"Ran {wtype_args} rc={res.returncode} err={res.stderr.strip()!r}")

        if (
            bool(self.cfg.get("return_focus_after_action", True))
            and prev_addr
            and prev_addr.lower() != target_addr.lower()
        ):
            time.sleep(0.15)
            _focus_window(prev_addr)

    def _on_notification_closed(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
        _user_data: Any,
    ) -> None:
        nid, _reason = params.unpack()
        nid_int = int(nid)

        def _cleanup() -> bool:
            self.active_notifications.pop(nid_int, None)
            return False

        GLib.timeout_add(2000, _cleanup)

    def shutdown(self) -> None:
        self.running = False
        if self.sock_server is not None:
            try:
                self.sock_server.close()
            except OSError:
                pass
        socket_path().unlink(missing_ok=True)


def _acquire_daemon_lock(replace: bool) -> Any | None:
    lp = lock_path()
    pp = pid_path()
    if replace and pp.is_file():
        try:
            old_pid = int(pp.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid():
                os.kill(old_pid, signal.SIGTERM)
                for _ in range(20):
                    try:
                        os.kill(old_pid, 0)
                        time.sleep(0.05)
                    except OSError:
                        break
        except (OSError, ValueError):
            pass

    lock_fd = open(lp, "a+", encoding="utf-8")
    try:
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_fd.close()
        return None
    pp.write_text(str(os.getpid()), encoding="utf-8")
    return lock_fd


def run_daemon(replace: bool = False) -> None:
    lock_fd = _acquire_daemon_lock(replace=replace)
    if lock_fd is None:
        return

    loop = GLib.MainLoop()
    daemon = NotificationEnhancerDaemon()

    def _stop(_sig: int, _frame: Any) -> None:
        daemon.shutdown()
        GLib.idle_add(loop.quit)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    try:
        daemon.start()
        loop.run()
    finally:
        daemon.shutdown()
        try:
            if pid_path().is_file() and int(pid_path().read_text().strip()) == os.getpid():
                pid_path().unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        lock_fd.close()


def _send_socket_event(payload: dict[str, Any]) -> bool:
    sp = socket_path()
    if not sp.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(0.8)
            client.connect(str(sp))
            client.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        return True
    except OSError:
        return False


def handle_emit() -> None:
    """Send current SwayNC receive hook env vars to the running daemon."""
    app_name = os.environ.get("SWAYNC_APP_NAME", "")
    if app_name in INTERNAL_APPS:
        return

    hints: dict[str, str] = {}
    for k, v in os.environ.items():
        if k.startswith("SWAYNC_HINT_"):
            hint_key = k[len("SWAYNC_HINT_") :].lower().replace("_", "-")
            hints[hint_key] = v

    if str(hints.get("x-bolt-augmented", "")).lower() in ("1", "true"):
        return

    payload = {
        "id": os.environ.get("SWAYNC_ID", ""),
        "app_name": app_name,
        "desktop_entry": os.environ.get("SWAYNC_DESKTOP_ENTRY", ""),
        "summary": os.environ.get("SWAYNC_SUMMARY", ""),
        "body": os.environ.get("SWAYNC_BODY", ""),
        "urgency": os.environ.get("SWAYNC_URGENCY", "Normal"),
        "replaces_id": os.environ.get("SWAYNC_REPLACES_ID", ""),
        "hints": hints,
    }

    if _send_socket_event(payload):
        return

    # Auto-start daemon if SwayNC received a notification before Waybar started it.
    subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--daemon"],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(15):
        time.sleep(0.04)
        if _send_socket_event(payload):
            break


def main() -> None:
    parser = argparse.ArgumentParser(description="Bolt SwayNC notification enhancer")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--daemon", action="store_true", help="Run background enhancer daemon")
    group.add_argument("--emit", action="store_true", help="Forward SWAYNC_* env to daemon")
    group.add_argument(
        "--extract-links",
        action="store_true",
        help="Extract links from stdin text (one per line)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace any already-running daemon instance (used with --daemon)",
    )
    args = parser.parse_args()

    if args.daemon:
        run_daemon(replace=args.replace)
    elif args.emit:
        handle_emit()
    elif args.extract_links:
        raw = sys.stdin.read()
        for url in extract_links("", raw, max_links=5):
            print(url)


if __name__ == "__main__":
    main()
