#!/usr/bin/env python3
"""SwayNC notification enhancer for link extraction and compact/expand messages.

Monitors org.freedesktop.Notifications.Notify via D-Bus BecomeMonitor and upgrades
notifications in-place (preserving original actions/hints such as inline-reply):
1. Extracts HTTP/HTTPS links and injects "↗ Open Link" action buttons.
2. Compacts overly long notification bodies to a concise preview; clicking the
   notification toggles between compact and full expanded text.
3. Preserves OTP/password copy support even when a code sits past the preview cutoff.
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

INTERNAL_APPS = {"Bolt Copy", "Bolt"}
COMPACT_MAX_CHARS = 140
COMPACT_MAX_LINES = 2
MAX_LINKS = 2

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

_BR_RE = re.compile(r"<br\s*/?>", re.I)
_TAG_RE = re.compile(
    r"</?(?:b|i|u|s|tt|big|small|sub|sup|span|a|img|p|div|font|strong|em)\b[^>]*>",
    re.I,
)
_HREF_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*(?:"([^"]+)"|'([^']+)')""", re.I)
_MD_LINK_RE = re.compile(r"""\[[^\]]*\]\((https?://[^\s<>]+)\)""", re.I)
_BARE_URL_RE = re.compile(r"""https?://[^\s<>"'`]+""", re.I)
_WWW_URL_RE = re.compile(
    r"""(?<![/@\w])www\.[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?:/[^\s<>"'`]*)?""",
    re.I,
)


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


def clean_body_text(raw: str) -> str:
    """Strip notification HTML tags and normalize excessive whitespace."""
    text = _BR_RE.sub("\n", raw or "")
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    lines = [line.rstrip() for line in text.splitlines()]
    collapsed = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return collapsed.strip()


def extract_otp_code(text: str) -> str:
    """Extract a 4-8 digit OTP/verification code while ignoring URLs and phone numbers."""
    scrubbed = re.sub(r"https?://\S+", " ", text or "")
    scrubbed = re.sub(r"(?<!\w)\+\d[\d\s\-().]{6,18}\d(?!\d)", " ", scrubbed)
    scrubbed = re.sub(r"\(\d{3}\)\s*\d{3}[\s-]?\d{4}\b", " ", scrubbed)
    scrubbed = re.sub(r"\b(?:\d[\s-]?){10,15}\b", " ", scrubbed)

    for pat in (
        r"(?:otp|code|pin|passcode|password|token|verify|verification|2fa|auth(?:entication)?)\b[^0-9\n]{0,24}([0-9]{4,8})\b",
        r"\b([0-9]{4,8})\b(?=\s+(?:is\s+your|is\s+the|verification|otp|code|pin))",
    ):
        for m in re.finditer(pat, scrubbed, flags=re.I):
            val = m.group(1)
            if len(val) == 4 and 1900 <= int(val) <= 2099:
                continue
            return val

    candidates = []
    for m in re.finditer(r"(?<!\d)(\d{4,8})(?!\d)", scrubbed):
        val = m.group(1)
        if len(val) == 4 and 1900 <= int(val) <= 2099:
            continue
        candidates.append(val)
    return candidates[-1] if candidates else ""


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


def extract_links(summary: str, body: str, max_links: int = MAX_LINKS) -> list[str]:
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


def make_compact_body(
    raw_body: str,
    max_chars: int = COMPACT_MAX_CHARS,
    max_lines: int = COMPACT_MAX_LINES,
) -> tuple[str, str] | None:
    """Return (compact_body, full_body) if body exceeds thresholds, else None."""
    cleaned = clean_body_text(raw_body)
    if not cleaned:
        return None
    non_empty_lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if len(cleaned) <= max_chars and len(non_empty_lines) <= max_lines:
        return None

    preview = "\n".join(non_empty_lines[:max_lines])
    if len(preview) > max_chars:
        cut = preview[:max_chars]
        ws_idx = max(cut.rfind(" "), cut.rfind("\n"))
        if ws_idx >= max_chars // 2:
            cut = cut[:ws_idx]
        preview = cut
    preview = preview.rstrip(" \t\n.,;:-")
    if not preview:
        preview = cleaned[:max_chars].rstrip()
    return f"{preview}… (Click to expand)", raw_body


def action_pairs(actions: list[str]) -> list[tuple[str, str]]:
    return [(actions[i], actions[i + 1]) for i in range(0, len(actions) - 1, 2)]


def has_open_link_action(actions: list[str]) -> bool:
    for key, label in action_pairs(actions):
        if (key or "").startswith("bolt:open-link:") or "open link" in (label or "").lower():
            return True
    return False


def build_augmented_actions(
    orig_actions: list[str],
    links: list[str],
    needs_compact: bool,
    hidden_otp_code: str = "",
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Build augmented flat DBus actions list preserving all sender actions."""
    new_actions = list(orig_actions)
    meta: dict[str, dict[str, Any]] = {}
    existing_keys = {k for k, _ in action_pairs(orig_actions)}

    if needs_compact:
        if "default" not in existing_keys:
            new_actions.extend(["default", "Expand"])
            meta["default"] = {"kind": "toggle-expand"}
        elif "bolt:toggle-expand" not in existing_keys:
            new_actions.extend(["bolt:toggle-expand", "▾ Expand"])
            meta["bolt:toggle-expand"] = {"kind": "toggle-expand"}

    if hidden_otp_code and "bolt:copy-code" not in existing_keys:
        new_actions.extend(["bolt:copy-code", f"Copy {hidden_otp_code}"])
        meta["bolt:copy-code"] = {"kind": "copy-code", "code": hidden_otp_code}

    if links and not has_open_link_action(orig_actions):
        hosts = {(urllib.parse.urlparse(u).hostname or "").lower() for u in links}
        same_host = len(hosts) <= 1
        for idx, url in enumerate(links):
            key = f"bolt:open-link:{idx}"
            label = format_link_label(url, idx, len(links), same_host)
            new_actions.extend([key, label])
            meta[key] = {"kind": "link", "url": url}

    return new_actions, meta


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


def _variant_to_python(val: Any) -> Any:
    if isinstance(val, GLib.Variant):
        return val.unpack()
    return val


class NotificationEnhancerDaemon:
    """Monitors Notify calls, adds Open Link and compact/expand toggles in-place."""

    def __init__(self) -> None:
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
        self.self_emitted: dict[int, tuple[tuple[str, str, str], float]] = {}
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

    def _mark_self_emitted(self, nid: int, app_name: str, summary: str, body: str) -> None:
        now = time.monotonic()
        self.self_emitted[nid] = ((app_name, summary, body), now)
        if len(self.self_emitted) > 200:
            cutoff = now - 30.0
            self.self_emitted = {k: v for k, v in self.self_emitted.items() if v[1] >= cutoff}

    def _send_replace(
        self,
        nid: int,
        app_name: str,
        app_icon: str,
        summary: str,
        body: str,
        actions: list[str],
        hints_var: GLib.Variant,
        expire_timeout: int,
        resident: bool,
    ) -> None:
        self._mark_self_emitted(nid, app_name, summary, body)
        vdict = GLib.VariantDict.new(hints_var)
        vdict.insert_value("x-bolt-augmented", GLib.Variant.new_boolean(True))
        if resident:
            vdict.insert_value("resident", GLib.Variant.new_boolean(True))
        new_hints = vdict.end()

        try:
            params = GLib.Variant.new_tuple(
                GLib.Variant.new_string(app_name),
                GLib.Variant.new_uint32(nid),
                GLib.Variant.new_string(app_icon),
                GLib.Variant.new_string(summary),
                GLib.Variant.new_string(body),
                GLib.Variant("as", actions),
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

    def _handle_receive_event(self, event: dict[str, Any], attempt: int) -> bool:
        try:
            nid = int(event.get("id") or 0)
        except (TypeError, ValueError):
            return False
        if nid <= 0:
            return False

        app_name = str(event.get("app_name") or "")
        summary = str(event.get("summary") or "")
        body = str(event.get("body") or "")
        env_hints = event.get("hints") if isinstance(event.get("hints"), dict) else {}

        if app_name in INTERNAL_APPS:
            return False
        if str(env_hints.get("x-bolt-augmented", "")).lower() in ("1", "true"):
            return False

        now = time.monotonic()
        sig = (app_name, summary, body)
        prev = self.self_emitted.get(nid)
        if prev and prev[0] == sig and (now - prev[1]) < 5.0:
            return False

        matched = self._pop_matching_notify(event)
        if matched is None and attempt < 2:
            GLib.timeout_add(25, self._handle_receive_event, event, attempt + 1)
            return False

        if matched is not None:
            orig_actions = matched["actions"]
            hints_py = matched["hints_py"]
            hints_var = matched["hints_var"]
            app_icon = matched["app_icon"]
            summary = matched["summary"]
            body = matched["body"]
            expire_timeout = matched["expire_timeout"]
        else:
            if "kdeconnect" in app_name.lower() or "kde connect" in app_name.lower():
                return False
            orig_actions = []
            hints_py = dict(env_hints)
            hints_var = self._build_fallback_hints(event, env_hints)
            app_icon = str(env_hints.get("image-path") or "")
            expire_timeout = -1

        links = extract_links(summary, body, max_links=MAX_LINKS)
        compacted = make_compact_body(body)
        needs_compact = compacted is not None
        display_body = compacted[0] if compacted is not None else body
        full_body = compacted[1] if compacted is not None else body

        hidden_otp = ""
        if needs_compact:
            code = extract_otp_code(clean_body_text(full_body))
            if code and code not in display_body:
                hidden_otp = code

        new_actions, action_meta = build_augmented_actions(
            orig_actions, links, needs_compact, hidden_otp_code=hidden_otp
        )
        if not action_meta:
            return False

        orig_resident = bool(hints_py.get("resident", False))
        need_resident = orig_resident or needs_compact

        self.active_notifications[nid] = {
            "app_name": app_name,
            "app_icon": app_icon,
            "summary": summary,
            "compact_body": display_body,
            "full_body": full_body,
            "expanded": False,
            "orig_actions": orig_actions,
            "display_actions": new_actions,
            "hints_var": hints_var,
            "expire_timeout": expire_timeout,
            "orig_resident": orig_resident,
            "added_resident": need_resident and not orig_resident,
            "actions": action_meta,
        }

        self._send_replace(
            nid=nid,
            app_name=app_name,
            app_icon=app_icon,
            summary=summary,
            body=display_body,
            actions=new_actions,
            hints_var=hints_var,
            expire_timeout=expire_timeout,
            resident=need_resident,
        )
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
        img = env_hints.get("image-path")
        if img:
            vdict.insert_value("image-path", GLib.Variant.new_string(str(img)))
        return vdict.end()

    def _close_notification(self, nid: int) -> None:
        try:
            self.ctl_bus.call_sync(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "CloseNotification",
                GLib.Variant("(u)", (nid,)),
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
        except GLib.Error:
            pass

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
        nid_int = int(nid)
        entry = self.active_notifications.get(nid_int)
        if not entry:
            return
        spec = entry["actions"].get(str(action_key))
        if not spec:
            return

        kind = spec.get("kind")
        if kind == "toggle-expand":
            entry["expanded"] = not entry["expanded"]
            expanded = entry["expanded"]
            body_text = entry["full_body"] if expanded else entry["compact_body"]
            actions = list(entry["display_actions"])
            for i in range(0, len(actions) - 1, 2):
                if actions[i] == "bolt:toggle-expand":
                    actions[i + 1] = "▴ Collapse" if expanded else "▾ Expand"
            entry["display_actions"] = actions
            timeout_ms = 0 if expanded else entry["expire_timeout"]
            self._send_replace(
                nid=nid_int,
                app_name=entry["app_name"],
                app_icon=entry["app_icon"],
                summary=entry["summary"],
                body=body_text,
                actions=actions,
                hints_var=entry["hints_var"],
                expire_timeout=timeout_ms,
                resident=True,
            )
            return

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
                if entry.get("added_resident") and not entry.get("orig_resident"):
                    self._close_notification(nid_int)
            return

        if kind == "copy-code":
            code = str(spec.get("code") or "")
            if code:
                subprocess.run(["wl-copy"], input=code, text=True, check=False)
                subprocess.Popen(
                    [
                        "notify-send",
                        "-a",
                        "Bolt Copy",
                        "-t",
                        "1800",
                        "-h",
                        "string:x-canonical-private-synchronous:bolt-copy",
                        "Copied code",
                        code,
                    ],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if entry.get("added_resident") and not entry.get("orig_resident"):
                    self._close_notification(nid_int)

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
    group.add_argument("--extract-links", action="store_true", help="Extract links from stdin")
    group.add_argument("--extract-otp", action="store_true", help="Extract OTP/code from stdin")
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
    elif args.extract_otp:
        print(extract_otp_code(sys.stdin.read()), end="")


if __name__ == "__main__":
    main()
