#!/usr/bin/env python3
"""Notification storage, text extraction, and KDE Connect D-Bus integration."""

from __future__ import annotations

import datetime
import fcntl
import html
import json
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402

HISTORY_FILE = "notifications.json"
LOCK_FILE = "notifications.lock"
MAX_HISTORY = 50

_TAG_RE = re.compile(
    r"</?(?:b|i|u|s|tt|big|small|sub|sup|span|a|img|br|p|div|font|strong|em)\b[^>]*>",
    re.I,
)
_A_HREF_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", re.I | re.S)
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")
_OTP_CONTEXT_RE = re.compile(
    r"(?:code|otp|pin|passcode|token|verification|verify|2fa|auth(?:entication)?)"
    r"[^\n0-9A-Za-z]{0,20}([0-9]{4,8}|[A-Z0-9]{6,8})\b",
    re.I,
)
_OTP_REVERSE_RE = re.compile(
    r"\b([0-9]{4,8})\b(?=\s+(?:is\s+your|verification|otp|code|pin))",
    re.I,
)
_STANDALONE_NUM_RE = re.compile(r"(?<!\d)(\d{4,8})(?!\d)")


def history_path() -> Path:
    return bolt_theme.runtime_dir() / HISTORY_FILE


def _lock_path() -> Path:
    return bolt_theme.runtime_dir() / LOCK_FILE


def strip_markup(text: str) -> str:
    """Convert Pango/HTML notification text to clean plain text while preserving href URLs."""
    if not text:
        return ""
    cleaned = _BR_RE.sub("\n", text)

    def _replace_link(match: re.Match[str]) -> str:
        href, label = match.group(1), _TAG_RE.sub("", match.group(2)).strip()
        if not label or href in label:
            return href
        return f"{label} ({href})"

    cleaned = _A_HREF_RE.sub(_replace_link, cleaned)
    cleaned = _TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [line.rstrip() for line in cleaned.splitlines()]
    return "\n".join(lines).strip()


def extract_urls(text: str) -> list[str]:
    """Return unique HTTP(S) URLs found in notification text."""
    seen: set[str] = set()
    urls: list[str] = []
    for raw in _URL_RE.findall(text or ""):
        url = raw.rstrip(".,;:!?")
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def extract_codes(text: str) -> list[str]:
    """Extract likely OTP / verification codes without over-matching URLs or years."""
    if not text:
        return []
    scrubbed = _URL_RE.sub(" ", text)
    seen: set[str] = set()
    codes: list[str] = []

    for rx in (_OTP_CONTEXT_RE, _OTP_REVERSE_RE):
        for match in rx.finditer(scrubbed):
            val = match.group(1)
            if val not in seen:
                seen.add(val)
                codes.append(val)

    if not codes:
        for match in _STANDALONE_NUM_RE.finditer(scrubbed):
            val = match.group(1)
            # Skip common 4-digit years when no OTP keyword is present
            if len(val) == 4 and 1900 <= int(val) <= 2099:
                continue
            if len(val) >= 5 and val not in seen:
                seen.add(val)
                codes.append(val)

    return codes[:3]


def _read_history_unlocked() -> list[dict[str, Any]]:
    path = history_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def load_history() -> list[dict[str, Any]]:
    """Thread/process-safe read of notification history (newest first)."""
    lock_p = _lock_path()
    lock_p.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_p, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        try:
            return _read_history_unlocked()
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def record_notification(
    app_name: str,
    summary: str,
    body: str,
    *,
    source: str = "dbus",
    replaces_id: int = 0,
    actions: list[str] | None = None,
    hints: dict[str, Any] | None = None,
    kde_device_id: str = "",
    kde_device_name: str = "",
    kde_notif_id: str = "",
    kde_reply_id: str = "",
) -> dict[str, Any] | None:
    """Append or update a notification in history, ignoring internal bolt-waybar notices."""
    app_clean = strip_markup(app_name)
    sum_clean = strip_markup(summary)
    body_clean = strip_markup(body)
    hints = hints or {}

    if app_clean == "bolt-waybar" or hints.get("x-bolt-internal"):
        return None
    if not sum_clean and not body_clean:
        return None

    now = datetime.datetime.now()
    ts = now.timestamp()
    actions = actions or []
    placeholder = str(
        hints.get("x-kde-reply-placeholder-text")
        or hints.get("inline-reply-placeholder")
        or ""
    )
    is_kde = bool(
        kde_device_id
        or kde_reply_id
        or "kdeconnect" in app_clean.lower()
        or "kde connect" in app_clean.lower()
        or str(hints.get("desktop-entry", "")).lower().startswith("org.kde.kdeconnect")
        or placeholder
    )

    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "timestamp": ts,
        "time_str": now.strftime("%H:%M"),
        "app_name": app_clean or "Notification",
        "summary": sum_clean,
        "body": body_clean,
        "source": source,
        "replaces_id": int(replaces_id or 0),
        "is_kdeconnect": is_kde,
        "has_inline_reply": "inline-reply" in actions or bool(kde_reply_id) or bool(placeholder),
        "reply_placeholder": placeholder,
        "kde_device_id": kde_device_id,
        "kde_device_name": kde_device_name,
        "kde_notif_id": kde_notif_id,
        "kde_reply_id": kde_reply_id,
    }

    lock_p = _lock_path()
    lock_p.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_p, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            items = _read_history_unlocked()
            # Deduplicate identical recent entries (e.g. D-Bus monitor + SwayNC hook)
            filtered: list[dict[str, Any]] = []
            for old in items:
                same_kde_id = kde_notif_id and old.get("kde_notif_id") == kde_notif_id
                same_replace = replaces_id and old.get("replaces_id") == replaces_id and old.get("app_name") == entry["app_name"]
                near_dup = (
                    abs(ts - float(old.get("timestamp", 0))) < 2.5
                    and old.get("summary") == sum_clean
                    and old.get("body") == body_clean
                )
                if same_kde_id or same_replace or near_dup:
                    if old.get("kde_reply_id") and not entry["kde_reply_id"]:
                        entry["kde_reply_id"] = old["kde_reply_id"]
                        entry["kde_device_id"] = old.get("kde_device_id", "")
                        entry["kde_device_name"] = old.get("kde_device_name", "")
                        entry["kde_notif_id"] = old.get("kde_notif_id", "")
                    continue
                filtered.append(old)
            filtered.insert(0, entry)
            bolt_theme.atomic_write_json(history_path(), filtered[:MAX_HISTORY])
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
    return entry


def clear_history() -> None:
    """Clear stored notification history."""
    lock_p = _lock_path()
    lock_p.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_p, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            bolt_theme.atomic_write_json(history_path(), [])
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def _dbus_call(
    bus: Gio.DBusConnection,
    dest: str,
    path: str,
    iface: str,
    method: str,
    params: GLib.Variant | None = None,
    timeout_ms: int = 2000,
    no_auto_start: bool = False,
) -> Any:
    flags = Gio.DBusCallFlags.NO_AUTO_START if no_auto_start else Gio.DBusCallFlags.NONE
    res = bus.call_sync(dest, path, iface, method, params, None, flags, timeout_ms, None)
    return res.unpack() if res else None


def get_kdeconnect_state() -> dict[str, Any]:
    """Query live reachable KDE Connect devices and their active notifications via D-Bus."""
    state: dict[str, Any] = {
        "available": False,
        "devices": [],
        "notifications": [],
        "error": "",
    }
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        has_owner = _dbus_call(
            bus,
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "NameHasOwner",
            GLib.Variant("(s)", ("org.kde.kdeconnect",)),
        )[0]
        if not has_owner:
            state["error"] = "kdeconnectd is not running"
            return state
        reachable_ids = _dbus_call(
            bus,
            "org.kde.kdeconnect",
            "/modules/kdeconnect",
            "org.kde.kdeconnect.daemon",
            "devices",
            GLib.Variant("(bb)", (True, True)),
            no_auto_start=True,
        )[0]
        state["available"] = True
    except Exception as exc:
        state["error"] = str(exc)
        return state

    for dev_id in reachable_ids:
        dev_name = dev_id
        try:
            dev_name = _dbus_call(
                bus,
                "org.kde.kdeconnect",
                f"/modules/kdeconnect/devices/{dev_id}",
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.kde.kdeconnect.device", "name")),
            )[0]
        except Exception:
            pass
        state["devices"].append({"id": dev_id, "name": str(dev_name)})

        notif_base = f"/modules/kdeconnect/devices/{dev_id}/notifications"
        notif_ids: list[str] = []
        try:
            notif_ids = list(
                _dbus_call(
                    bus,
                    "org.kde.kdeconnect",
                    notif_base,
                    "org.kde.kdeconnect.device.notifications",
                    "activeNotifications",
                )[0]
            )
        except Exception:
            pass

        # Fallback: discover child D-Bus nodes if activeNotifications list differs from object paths
        child_nodes: list[str] = []
        try:
            intro_xml = _dbus_call(
                bus,
                "org.kde.kdeconnect",
                notif_base,
                "org.freedesktop.DBus.Introspectable",
                "Introspect",
            )[0]
            root = ET.fromstring(intro_xml)
            child_nodes = [
                n.attrib["name"] for n in root.findall("node") if n.attrib.get("name")
            ]
        except Exception:
            pass

        seen_paths: set[str] = set()
        candidates = notif_ids + [c for c in child_nodes if c not in notif_ids]
        for nid in candidates:
            obj_path = f"{notif_base}/{nid}"
            if obj_path in seen_paths:
                continue
            try:
                props = _dbus_call(
                    bus,
                    "org.kde.kdeconnect",
                    obj_path,
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    GLib.Variant("(s)", ("org.kde.kdeconnect.device.notifications.notification",)),
                )[0]
            except Exception:
                continue
            seen_paths.add(obj_path)
            if props.get("silent"):
                continue

            app_name = strip_markup(str(props.get("appName") or "Phone"))
            title = strip_markup(str(props.get("title") or ""))
            text = strip_markup(str(props.get("text") or ""))
            ticker = strip_markup(str(props.get("ticker") or ""))
            if not text and ticker:
                text = ticker

            state["notifications"].append(
                {
                    "device_id": dev_id,
                    "device_name": str(dev_name),
                    "notif_id": nid,
                    "object_path": obj_path,
                    "internal_id": str(props.get("internalId") or nid),
                    "app_name": app_name,
                    "title": title or app_name,
                    "body": text,
                    "reply_id": str(props.get("replyId") or ""),
                    "dismissable": bool(props.get("dismissable", True)),
                    "group_name": str(props.get("groupName") or ""),
                }
            )

    return state


def send_kdeconnect_reply(
    device_id: str,
    reply_id: str,
    message: str,
    object_path: str = "",
) -> tuple[bool, str]:
    """Send a reply to a KDE Connect notification via D-Bus."""
    msg = message.strip()
    if not msg:
        return False, "Reply cannot be empty"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        if reply_id:
            _dbus_call(
                bus,
                "org.kde.kdeconnect",
                f"/modules/kdeconnect/devices/{device_id}/notifications",
                "org.kde.kdeconnect.device.notifications",
                "sendReply",
                GLib.Variant("(ss)", (reply_id, msg)),
                timeout_ms=4000,
            )
            return True, "Reply sent"
        if object_path:
            _dbus_call(
                bus,
                "org.kde.kdeconnect",
                object_path,
                "org.kde.kdeconnect.device.notifications.notification",
                "sendReply",
                GLib.Variant("(s)", (msg,)),
                timeout_ms=4000,
            )
            return True, "Reply sent"
        return False, "No reply ID for this notification"
    except Exception as exc:
        return False, str(exc)


def dismiss_kdeconnect_notification(object_path: str) -> tuple[bool, str]:
    """Dismiss an active KDE Connect notification."""
    if not object_path:
        return False, "Missing notification object path"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        _dbus_call(
            bus,
            "org.kde.kdeconnect",
            object_path,
            "org.kde.kdeconnect.device.notifications.notification",
            "dismiss",
            None,
            timeout_ms=2500,
        )
        return True, "Dismissed"
    except Exception as exc:
        return False, str(exc)


def send_clipboard_to_kdeconnect() -> tuple[bool, str]:
    """Push current desktop clipboard to connected KDE Connect devices."""
    try:
        res = subprocess.run(
            ["kdeconnect-cli", "-a", "--id-only"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        ids = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        if not ids:
            return False, "No reachable KDE Connect devices"
        for dev_id in ids:
            subprocess.run(
                ["kdeconnect-cli", "-d", dev_id, "--send-clipboard"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        return True, f"Clipboard sent to {len(ids)} device(s)"
    except Exception as exc:
        return False, str(exc)


def get_latest_copyable_text(include_summary: bool = False) -> tuple[str, str]:
    """Return (text_to_copy, label_for_toast) from history or live KDE Connect."""
    history = load_history()
    if history:
        latest = history[0]
        summary = latest.get("summary", "").strip()
        body = latest.get("body", "").strip()
        app = latest.get("app_name", "Notification")
        if include_summary and summary and body:
            return f"{summary}\n{body}", f"{app}: {summary}"
        text = body or summary
        return text, f"{app}: {summary or text[:40]}"

    kde = get_kdeconnect_state()
    if kde["notifications"]:
        n = kde["notifications"][0]
        summary = n.get("title", "").strip()
        body = n.get("body", "").strip()
        app = n.get("app_name", "KDE Connect")
        if include_summary and summary and body:
            return f"{summary}\n{body}", f"{app}: {summary}"
        text = body or summary
        return text, f"{app}: {summary or text[:40]}"

    return "", ""
