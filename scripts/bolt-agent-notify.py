#!/usr/bin/env python3
"""Blocking SwayNC notification prompt for AI agent Accept/Reject hooks.

Can be invoked standalone (`--ask`), as an Antigravity `PreToolUse` hook
(`--hook antigravity`), or as a Claude Code `PreToolUse` hook (`--hook claude`).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_enhancer_module():
    path = SCRIPT_DIR / "swaync-enhancer.py"
    spec = importlib.util.spec_from_file_location("swaync_enhancer", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_enhancer = _load_enhancer_module()
extract_links = _enhancer.extract_links
format_link_label = _enhancer.format_link_label


def is_agent_window_focused(hook_kind: str) -> bool:
    """Return True if the target agent IDE/terminal currently owns Hyprland focus."""
    active = _enhancer._hyprctl_json("activewindow")
    if not isinstance(active, dict):
        return False
    cls = str(active.get("class") or active.get("initialClass") or "").lower()
    if not cls:
        return False
    if hook_kind == "antigravity":
        return "antigravity" in cls or "agy" in cls
    return any(
        term in cls
        for term in ("kitty", "alacritty", "foot", "wezterm", "ghostty", "konsole", "claude")
    )


def format_hook_decision(hook_kind: str, status: str) -> dict[str, Any]:
    """Build strict hook stdout payload for Antigravity or Claude Code."""
    if hook_kind == "antigravity":
        if status == "accept":
            return {"decision": "allow"}
        if status == "reject":
            return {"decision": "deny", "reason": "Rejected via notification"}
        if status == "focused":
            return {"decision": "ask"}
        return {"decision": "ask", "reason": "Notification dismissed or timed out"}

    perm = "allow" if status == "accept" else ("deny" if status == "reject" else "ask")
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": perm,
            "permissionDecisionReason": f"Notification decision: {status}",
        }
    }


def summarize_tool_call(hook_kind: str, payload: dict[str, Any]) -> tuple[str, str]:
    """Format a concise summary & body from Antigravity or Claude hook JSON."""
    if hook_kind == "antigravity":
        tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tool_name = str(tool_call.get("name") or "tool")
        args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
        detail = (
            args.get("CommandLine")
            or args.get("TargetFile")
            or args.get("AbsolutePath")
            or args.get("Path")
            or args.get("Url")
            or args.get("query")
            or ""
        )
        if not detail and args:
            detail = json.dumps(args, ensure_ascii=False)
        cwd = str(payload.get("cwd") or "").strip()
        proj = Path(cwd).name if cwd else ""
        title = f"Antigravity · {tool_name}" + (f" ({proj})" if proj else "")
        body = str(detail).strip() or "Approve agent action?"
        return title[:120], body[:280]

    tool_name = str(payload.get("tool_name") or "tool")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    detail = (
        tool_input.get("command")
        or tool_input.get("file_path")
        or tool_input.get("url")
        or tool_input.get("pattern")
        or ""
    )
    if not detail and tool_input:
        detail = json.dumps(tool_input, ensure_ascii=False)
    cwd = str(payload.get("cwd") or "").strip()
    proj = Path(cwd).name if cwd else ""
    title = f"Claude · {tool_name}" + (f" ({proj})" if proj else "")
    body = str(detail).strip() or "Approve agent action?"
    return title[:120], body[:280]


def prompt_user_via_notification(
    app_name: str,
    title: str,
    body: str,
    accept_label: str = "✓ Accept",
    reject_label: str = "✕ Reject",
    timeout_sec: int = 60,
    urgency: int = 2,
) -> str:
    """Send an interactive notification and block until Accept/Reject/Close/Timeout.

    Returns one of: "accept", "reject", "dismissed", "timeout".
    """
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    links = extract_links(title, body, max_links=2)

    actions = [
        "bolt:agent-accept",
        accept_label,
        "bolt:agent-reject",
        reject_label,
    ]
    link_map: dict[str, str] = {}
    hosts = {(urllib.parse.urlparse(u).hostname or "").lower() for u in links}
    same_host = len(hosts) <= 1
    for i, url in enumerate(links):
        key = f"bolt:open-link:{i}"
        actions.extend([key, format_link_label(url, i, len(links), same_host)])
        link_map[key] = url

    vdict = GLib.VariantDict.new(None)
    vdict.insert_value("urgency", GLib.Variant.new_byte(max(0, min(2, urgency))))
    vdict.insert_value("x-bolt-augmented", GLib.Variant.new_boolean(True))
    if link_map:
        vdict.insert_value("resident", GLib.Variant.new_boolean(True))
    hints = vdict.end()

    nid_holder = {"id": 0}
    result = {"status": "timeout"}

    def _close_notif() -> None:
        if nid_holder["id"] > 0:
            try:
                bus.call_sync(
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications",
                    "CloseNotification",
                    GLib.Variant("(u)", (nid_holder["id"],)),
                    None,
                    Gio.DBusCallFlags.NONE,
                    1000,
                    None,
                )
            except GLib.Error:
                pass

    def _on_action(_c, _s, _p, _i, _sig, params, _u) -> None:
        nid, key = params.unpack()
        if int(nid) != nid_holder["id"]:
            return
        if key in link_map:
            url = link_map[key]
            if url.lower().startswith(("http://", "https://")):
                subprocess.Popen(
                    ["xdg-open", url],
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            return
        if key == "bolt:agent-accept":
            result["status"] = "accept"
            _close_notif()
            GLib.idle_add(loop.quit)
        elif key == "bolt:agent-reject":
            result["status"] = "reject"
            _close_notif()
            GLib.idle_add(loop.quit)

    def _on_closed(_c, _s, _p, _i, _sig, params, _u) -> None:
        nid, _reason = params.unpack()
        if int(nid) == nid_holder["id"] and result["status"] == "timeout":
            result["status"] = "dismissed"
            GLib.idle_add(loop.quit)

    sub_a = bus.signal_subscribe(
        None,
        "org.freedesktop.Notifications",
        "ActionInvoked",
        "/org/freedesktop/Notifications",
        None,
        Gio.DBusSignalFlags.NONE,
        _on_action,
        None,
    )
    sub_c = bus.signal_subscribe(
        None,
        "org.freedesktop.Notifications",
        "NotificationClosed",
        "/org/freedesktop/Notifications",
        None,
        Gio.DBusSignalFlags.NONE,
        _on_closed,
        None,
    )

    try:
        notify_params = GLib.Variant.new_tuple(
            GLib.Variant.new_string(app_name),
            GLib.Variant.new_uint32(0),
            GLib.Variant.new_string(""),
            GLib.Variant.new_string(title),
            GLib.Variant.new_string(body),
            GLib.Variant("as", actions),
            hints,
            GLib.Variant.new_int32(max(0, timeout_sec) * 1000 if timeout_sec > 0 else 0),
        )
        res = bus.call_sync(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            "Notify",
            notify_params,
            GLib.VariantType("(u)"),
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
        nid_holder["id"] = int(res.unpack()[0])

        def _on_timeout() -> bool:
            _close_notif()
            GLib.idle_add(loop.quit)
            return False

        if timeout_sec > 0:
            GLib.timeout_add(timeout_sec * 1000, _on_timeout)
        loop.run()
    finally:
        bus.signal_unsubscribe(sub_a)
        bus.signal_unsubscribe(sub_c)

    return result["status"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive notification prompt for AI agent actions")
    parser.add_argument("--hook", choices=("antigravity", "claude"), help="Run as stdin/stdout agent PreToolUse hook")
    parser.add_argument("--agent", default="Antigravity", help="Notification app name")
    parser.add_argument("--title", default="Agent Action", help="Notification title")
    parser.add_argument("--body", default="", help="Notification body")
    parser.add_argument("--accept-label", default="✓ Accept")
    parser.add_argument("--reject-label", default="✕ Reject")
    parser.add_argument(
        "--only-unfocused",
        action="store_true",
        help="In hook mode, immediately fall back to 'ask' when the agent window is already focused",
    )
    parser.add_argument("--timeout", type=int, default=60, help="Timeout in seconds")
    parser.add_argument("--urgency", type=int, default=2, choices=(0, 1, 2))
    args = parser.parse_args()

    if args.hook:
        try:
            payload = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            payload = {}
        if args.only_unfocused and is_agent_window_focused(args.hook):
            sys.stdout.write(json.dumps(format_hook_decision(args.hook, "focused")) + "\n")
            sys.stdout.flush()
            return
        title, body = summarize_tool_call(args.hook, payload)
        app_name = "Antigravity" if args.hook == "antigravity" else "Claude Code"
        status = prompt_user_via_notification(
            app_name=app_name,
            title=title,
            body=body,
            accept_label=args.accept_label,
            reject_label=args.reject_label,
            timeout_sec=args.timeout,
            urgency=args.urgency,
        )
        out = format_hook_decision(args.hook, status)
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()
        return

    status = prompt_user_via_notification(
        app_name=args.agent,
        title=args.title,
        body=args.body,
        accept_label=args.accept_label,
        reject_label=args.reject_label,
        timeout_sec=args.timeout,
        urgency=args.urgency,
    )
    print(status)
    if status == "accept":
        raise SystemExit(0)
    if status == "reject":
        raise SystemExit(2)
    raise SystemExit(1)


if __name__ == "__main__":
    main()
