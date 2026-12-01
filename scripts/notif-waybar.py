#!/usr/bin/env python3
"""Waybar custom/notification wrapper around swaync-client with D-Bus notification capture."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402
import notif_store  # noqa: E402

PID_FILE = "notif.pid"


class NotifWaybarBridge:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = True
        self.swaync_proc: subprocess.Popen[str] | None = None
        self.last_swaync: dict[str, Any] = {
            "text": "",
            "alt": "none",
            "tooltip": "",
            "class": "none",
        }
        self.kde_live_count = 0

    def _build_tooltip(self) -> str:
        colors = bolt_theme.load_colors()
        history = notif_store.load_history()[:3]
        alt = str(self.last_swaync.get("alt", "none"))
        count_txt = str(self.last_swaync.get("text") or "0").strip() or "0"
        dnd_on = "dnd" in alt

        status = (
            f"<span color='{colors['error']}'><b>󰂛  Do Not Disturb</b></span>"
            if dnd_on
            else f"<span color='{colors['primary']}'><b>󰂚  Notifications ({bolt_theme.pango_escape(count_txt)})</b></span>"
        )
        kde_badge = (
            f"   <span color='{colors['tertiary']}' size='small'>•  󰄜 {self.kde_live_count} Phone</span>"
            if self.kde_live_count > 0
            else ""
        )
        lines = [f"{status}{kde_badge}"]

        if history:
            lines.append(f"<span color='{colors['outline_variant']}'>──────────────────────────────────</span>")
            for item in history:
                app = bolt_theme.pango_escape(item.get("app_name", "App")[:18])
                tstr = bolt_theme.pango_escape(item.get("time_str", ""))
                summary = bolt_theme.pango_escape((item.get("summary") or "")[:36])
                body = bolt_theme.pango_escape((item.get("body") or "").replace("\n", " ")[:48])
                tag = "󰄜 " if item.get("is_kdeconnect") else ""
                lines.append(
                    f"<span color='{colors['primary']}' size='small'><b>{tag}{app}</b></span> "
                    f"<span color='{colors['outline']}' size='x-small'>{tstr}</span>"
                )
                preview = f"{summary}: {body}" if summary and body else (summary or body)
                if preview:
                    lines.append(f"<span color='{colors['on_surface']}' size='small'>{preview}</span>")
        else:
            lines.append(
                f"<span color='{colors['on_surface_variant']}' size='small'>No recent notifications captured</span>"
            )

        lines.append(f"<span color='{colors['outline_variant']}'>──────────────────────────────────</span>")
        lines.append(
            f"<span color='{colors['outline']}' size='x-small'>"
            f"Left: Panel  •  Right: DND  •  Mid: Copy Last\n"
            f"Hover drawer: 󰆏 Copy Last  |  󰍪 Copy &amp; Reply"
            f"</span>"
        )
        return "\n".join(lines)

    def emit(self) -> None:
        with self.lock:
            payload = dict(self.last_swaync)
            payload["tooltip"] = self._build_tooltip()
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def _swaync_reader(self) -> None:
        while self.running:
            try:
                proc = subprocess.Popen(
                    ["swaync-client", "-swb"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
                with self.lock:
                    self.swaync_proc = proc
                assert proc.stdout is not None
                for raw in proc.stdout:
                    if not self.running:
                        break
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        if isinstance(data, dict):
                            with self.lock:
                                self.last_swaync = data
                            self.emit()
                    except json.JSONDecodeError:
                        pass
                proc.wait()
            except FileNotFoundError:
                self.emit()
                time.sleep(5)
            except Exception:
                pass
            if self.running:
                time.sleep(1.5)

    def _refresh_kde_count(self) -> None:
        try:
            state = notif_store.get_kdeconnect_state()
            self.kde_live_count = len(state.get("notifications", []))
        except Exception:
            self.kde_live_count = 0

    def _dbus_monitor_loop(self) -> None:
        loop = GLib.MainLoop()

        # Regular session bus for KDE Connect signals
        try:
            session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

            def on_kde_signal(_conn, _sender, _obj_path, _iface, signal_name, params, _ud=None):
                self._refresh_kde_count()
                if signal_name in ("notificationPosted", "notificationUpdated"):
                    state = notif_store.get_kdeconnect_state()
                    for n in state.get("notifications", []):
                        notif_store.record_notification(
                            n["app_name"],
                            n["title"],
                            n["body"],
                            source="kdeconnect",
                            kde_device_id=n["device_id"],
                            kde_device_name=n["device_name"],
                            kde_notif_id=n["notif_id"],
                            kde_reply_id=n["reply_id"],
                        )
                self.emit()

            session_bus.signal_subscribe(
                "org.kde.kdeconnect",
                "org.kde.kdeconnect.device.notifications",
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                on_kde_signal,
                None,
            )
            self._refresh_kde_count()
        except Exception:
            pass

        # Dedicated BecomeMonitor connection for org.freedesktop.Notifications.Notify
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            mon_conn = Gio.DBusConnection.new_for_address_sync(
                addr,
                Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None,
                None,
            )

            def on_mon_msg(_conn, msg, incoming, _ud=None):
                if incoming and msg.get_message_type() == Gio.DBusMessageType.METHOD_CALL:
                    if (
                        msg.get_interface() == "org.freedesktop.Notifications"
                        and msg.get_member() == "Notify"
                    ):
                        try:
                            body = msg.get_body()
                            app_name, replaces_id, _icon, summary, msg_body, actions, raw_hints, _timeout = (
                                body.unpack()
                            )
                            safe_hints: dict[str, Any] = {}
                            if isinstance(raw_hints, dict):
                                for k, v in raw_hints.items():
                                    if isinstance(v, (str, int, float, bool)):
                                        safe_hints[str(k)] = v
                            notif_store.record_notification(
                                str(app_name),
                                str(summary),
                                str(msg_body),
                                source="dbus",
                                replaces_id=int(replaces_id or 0),
                                actions=[str(a) for a in (actions or [])],
                                hints=safe_hints,
                            )
                            self.emit()
                        except Exception:
                            pass
                # Always swallow monitored messages so Gio never tries to send an error reply
                return None if incoming else msg

            mon_conn.add_filter(on_mon_msg, None)
            mon_conn.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus.Monitoring",
                "BecomeMonitor",
                GLib.Variant(
                    "(asu)",
                    (["type='method_call',interface='org.freedesktop.Notifications',member='Notify'"], 0),
                ),
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
        except Exception:
            pass

        while self.running:
            ctx = loop.get_context()
            ctx.iteration(True)

    def run(self) -> None:
        bolt_theme.write_pid(PID_FILE)

        def on_refresh(_sig, _frame):
            threading.Thread(target=self._refresh_and_emit, daemon=True).start()

        def on_stop(_sig, _frame):
            self.running = False
            with self.lock:
                if self.swaync_proc and self.swaync_proc.poll() is None:
                    self.swaync_proc.terminate()

        signal.signal(signal.SIGUSR1, on_refresh)
        signal.signal(signal.SIGTERM, on_stop)
        signal.signal(signal.SIGINT, on_stop)

        t_swaync = threading.Thread(target=self._swaync_reader, daemon=True)
        t_dbus = threading.Thread(target=self._dbus_monitor_loop, daemon=True)
        t_swaync.start()
        t_dbus.start()

        self.emit()
        try:
            while self.running:
                time.sleep(0.5)
        finally:
            with self.lock:
                if self.swaync_proc and self.swaync_proc.poll() is None:
                    self.swaync_proc.terminate()
            pid_path = bolt_theme.runtime_dir() / PID_FILE
            if pid_path.is_file():
                try:
                    if int(pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                        pid_path.unlink(missing_ok=True)
                except (ValueError, OSError):
                    pass

    def _refresh_and_emit(self) -> None:
        self._refresh_kde_count()
        self.emit()


if __name__ == "__main__":
    NotifWaybarBridge().run()
