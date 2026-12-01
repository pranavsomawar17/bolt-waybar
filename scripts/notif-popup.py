#!/usr/bin/env python3
"""Interactive GTK4 + Layer-Shell Notification Copy & KDE Connect Reply Popup."""

from __future__ import annotations

import datetime
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Gtk4LayerShell  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402
import notif_store  # noqa: E402

PID_FILE = "notif_popup.pid"


class BoltNotifPopup(Adw.Application):
    """Floating dark-pill notification copy & KDE Connect reply window."""

    def __init__(self) -> None:
        super().__init__(
            application_id="dev.bolt.waybar.notifications",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.colors = bolt_theme.load_colors()
        self.was_active = False
        self.kde_state: dict[str, Any] = {"available": False, "devices": [], "notifications": []}
        self.history: list[dict[str, Any]] = []
        self.filter_text = ""
        self.last_hist_mtime: float = -1.0
        self.win: Gtk.Window | None = None

    def do_activate(self) -> None:
        self._apply_css()
        win = Gtk.Window(application=self)
        win.add_css_class("bolt-popup")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_default_size(450, 560)
        self.win = win

        if Gtk4LayerShell.is_supported():
            Gtk4LayerShell.init_for_window(win)
            Gtk4LayerShell.set_namespace(win, "bolt-notifications")
            Gtk4LayerShell.set_layer(win, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.TOP, True)
            Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.RIGHT, True)
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.TOP, 8)
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.RIGHT, 12)
            Gtk4LayerShell.set_keyboard_mode(win, Gtk4LayerShell.KeyboardMode.ON_DEMAND)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        win.add_controller(key_ctrl)
        win.connect("notify::is-active", self._on_active_changed)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("bolt-card")
        win.set_child(card)

        # Header bar
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        title = Gtk.Label(label="󰂚  Copy & Reply Center", xalign=0)
        title.add_css_class("bolt-title")
        self.subtitle_lbl = Gtk.Label(label="Loading KDE Connect & history...", xalign=0)
        self.subtitle_lbl.add_css_class("bolt-subtitle")
        title_box.append(title)
        title_box.append(self.subtitle_lbl)
        header.append(title_box)

        self.send_clip_btn = Gtk.Button(label="󰀲 Clip→Phone")
        self.send_clip_btn.add_css_class("bolt-pill-btn")
        self.send_clip_btn.set_tooltip_text("Send current clipboard to connected KDE Connect device")
        self.send_clip_btn.connect("clicked", self._on_send_clipboard)
        self.send_clip_btn.set_visible(False)
        header.append(self.send_clip_btn)

        refresh_btn = Gtk.Button(label="󰑐")
        refresh_btn.add_css_class("bolt-pill-btn")
        refresh_btn.set_tooltip_text("Refresh")
        refresh_btn.connect("clicked", lambda *_: self._reload_async())
        header.append(refresh_btn)

        clear_btn = Gtk.Button(label="󰃢")
        clear_btn.add_css_class("bolt-pill-btn")
        clear_btn.set_tooltip_text("Clear local history")
        clear_btn.connect("clicked", self._on_clear_history)
        header.append(clear_btn)

        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("bolt-pill-btn")
        close_btn.connect("clicked", lambda *_: self.quit())
        header.append(close_btn)
        card.append(header)

        # Search bar
        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("bolt-entry")
        self.search_entry.set_placeholder_text("Filter by app, sender, text, or OTP...")
        self.search_entry.connect("changed", self._on_search_changed)
        card.append(self.search_entry)

        # Scrollable notification list
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)
        scrolled.set_min_content_height(380)
        scrolled.set_max_content_height(560)

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        scrolled.set_child(self.list_box)
        card.append(scrolled)

        self._reload_async()
        GLib.timeout_add_seconds(2, self._check_history_changed)
        win.present()

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(bolt_theme.popup_gtk_css(self.colors).encode("utf-8"))
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _on_key_pressed(self, _ctrl, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.quit()
            return True
        return False

    def _on_active_changed(self, win: Gtk.Window, _param) -> None:
        if win.is_active():
            self.was_active = True
        elif self.was_active:
            self.quit()

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        self.filter_text = entry.get_text().strip().lower()
        self._render_lists()

    def _on_clear_history(self, _btn) -> None:
        notif_store.clear_history()
        bolt_theme.signal_daemon("notif.pid", signal.SIGUSR1)
        self._reload_async()

    def _on_send_clipboard(self, btn: Gtk.Button) -> None:
        btn.set_sensitive(False)

        def worker():
            ok, msg = notif_store.send_clipboard_to_kdeconnect()

            def done():
                if btn.get_parent():
                    btn.set_sensitive(True)
                    orig = "󰀲 Clip→Phone"
                    btn.set_label("✓ Sent!" if ok else "Failed")
                    btn.set_tooltip_text(msg)
                    GLib.timeout_add(
                        1500,
                        lambda: (btn.set_label(orig), False)[1] if btn.get_parent() else False,
                    )
                return False

            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    def _check_history_changed(self) -> bool:
        hp = notif_store.history_path()
        try:
            mtime = hp.stat().st_mtime if hp.is_file() else 0.0
        except OSError:
            mtime = 0.0
        if self.last_hist_mtime >= 0 and mtime != self.last_hist_mtime:
            self._reload_async()
        self.last_hist_mtime = mtime
        return True

    def _reload_async(self) -> None:
        def worker():
            kde = notif_store.get_kdeconnect_state()
            hist = notif_store.load_history()
            GLib.idle_add(self._on_data_loaded, kde, hist)

        threading.Thread(target=worker, daemon=True).start()

    def _on_data_loaded(self, kde: dict[str, Any], hist: list[dict[str, Any]]) -> bool:
        self.kde_state = kde
        self.history = hist
        devs = kde.get("devices", [])
        self.send_clip_btn.set_visible(bool(devs))
        if devs:
            dev_names = ", ".join(d["name"] for d in devs)
            self.subtitle_lbl.set_text(
                f"󰄜 {dev_names}  •  {len(kde.get('notifications', []))} live  •  {len(hist)} recent"
            )
        elif kde.get("available"):
            self.subtitle_lbl.set_text(f"KDE Connect: no reachable devices  •  {len(hist)} recent")
        else:
            self.subtitle_lbl.set_text(f"KDE Connect offline  •  {len(hist)} recent")
        self._render_lists()
        return False

    def _matches_filter(self, *fields: str) -> bool:
        if not self.filter_text:
            return True
        hay = " ".join(fields).lower()
        return self.filter_text in hay

    def _copy_with_feedback(self, btn: Gtk.Button, text: str, orig_label: str) -> None:
        ok, _ = bolt_theme.copy_to_clipboard(text)
        btn.set_label("✓ Copied!" if ok else "Copy err")
        GLib.timeout_add(
            1400,
            lambda: (btn.set_label(orig_label), False)[1] if btn.get_parent() else False,
        )

    def _build_copy_chips(self, summary: str, body: str, extra_widgets: list[Gtk.Widget] | None = None) -> Gtk.FlowBox:
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(4)
        flow.set_column_spacing(6)
        flow.set_max_children_per_line(5)

        primary_text = body.strip() or summary.strip()
        if primary_text:
            b_copy = Gtk.Button(label="󰆏 Copy")
            b_copy.add_css_class("bolt-chip")
            b_copy.connect(
                "clicked",
                lambda b, t=primary_text: self._copy_with_feedback(b, t, "󰆏 Copy"),
            )
            flow.append(b_copy)

        if summary.strip() and body.strip():
            full_text = f"{summary.strip()}\n{body.strip()}"
            b_all = Gtk.Button(label="󰆒 Copy All")
            b_all.add_css_class("bolt-chip")
            b_all.connect(
                "clicked",
                lambda b, t=full_text: self._copy_with_feedback(b, t, "󰆒 Copy All"),
            )
            flow.append(b_all)

        combined = f"{summary}\n{body}"
        for code in notif_store.extract_codes(combined):
            lbl = f"󰌋 {code}"
            b_code = Gtk.Button(label=lbl)
            b_code.add_css_class("bolt-chip")
            b_code.add_css_class("bolt-chip-code")
            b_code.set_tooltip_text(f"Copy code {code}")
            b_code.connect("clicked", lambda b, t=code, l=lbl: self._copy_with_feedback(b, t, l))
            flow.append(b_code)

        for idx, url in enumerate(notif_store.extract_urls(combined)[:2], start=1):
            lbl = "󰌹 Copy Link" if idx == 1 else f"󰌹 Link {idx}"
            b_url = Gtk.Button(label=lbl)
            b_url.add_css_class("bolt-chip")
            b_url.set_tooltip_text(url)
            b_url.connect("clicked", lambda b, t=url, l=lbl: self._copy_with_feedback(b, t, l))
            flow.append(b_url)

        for widget in extra_widgets or []:
            flow.append(widget)
        return flow

    def _build_kde_card(self, n: dict[str, Any]) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("notif-card")
        card.add_css_class("notif-card-kde")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        app_badge = Gtk.Label(label=n["app_name"])
        app_badge.add_css_class("notif-app-badge")
        dev_badge = Gtk.Label(label=f"󰄜 {n['device_name']}")
        dev_badge.add_css_class("notif-kde-badge")
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top.append(app_badge)
        top.append(dev_badge)
        top.append(spacer)
        if n.get("reply_id"):
            reply_badge = Gtk.Label(label="󰍪 Replyable")
            reply_badge.add_css_class("notif-app-badge")
            top.append(reply_badge)
        card.append(top)

        if n["title"]:
            sum_lbl = Gtk.Label(label=n["title"], xalign=0, wrap=True)
            sum_lbl.set_selectable(True)
            sum_lbl.add_css_class("notif-summary")
            card.append(sum_lbl)

        if n["body"]:
            body_lbl = Gtk.Label(label=n["body"], xalign=0, wrap=True)
            body_lbl.set_selectable(True)
            body_lbl.add_css_class("notif-body")
            card.append(body_lbl)

        extra: list[Gtk.Widget] = []
        if n.get("dismissable"):
            dis_btn = Gtk.Button(label="✕ Dismiss")
            dis_btn.add_css_class("bolt-chip")
            dis_btn.connect("clicked", lambda _b, p=n["object_path"]: self._dismiss_kde(p))
            extra.append(dis_btn)

        card.append(self._build_copy_chips(n["title"], n["body"], extra))

        if n.get("reply_id"):
            reply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            entry = Gtk.Entry()
            entry.set_hexpand(True)
            entry.add_css_class("bolt-entry")
            entry.set_placeholder_text(f"Reply to {n['title'] or n['app_name']}...")

            status_lbl = Gtk.Label(xalign=0)
            status_lbl.add_css_class("bolt-status-ok")
            status_lbl.set_visible(False)

            send_btn = Gtk.Button(label="Send")
            send_btn.add_css_class("bolt-accent-btn")

            def do_send(_w=None):
                msg = entry.get_text().strip()
                if not msg:
                    return
                entry.set_sensitive(False)
                send_btn.set_sensitive(False)

                def worker():
                    ok, info = notif_store.send_kdeconnect_reply(
                        n["device_id"], n["reply_id"], msg, n.get("object_path", "")
                    )

                    def done():
                        if entry.get_parent():
                            entry.set_sensitive(True)
                            send_btn.set_sensitive(True)
                            if ok:
                                entry.set_text("")
                                status_lbl.set_text("✓ Sent to phone")
                            else:
                                status_lbl.set_text(f"Error: {info}")
                            status_lbl.set_visible(True)
                            GLib.timeout_add(
                                2200,
                                lambda: (status_lbl.set_visible(False), False)[1]
                                if status_lbl.get_parent()
                                else False,
                            )
                        return False

                    GLib.idle_add(done)

                threading.Thread(target=worker, daemon=True).start()

            entry.connect("activate", do_send)
            send_btn.connect("clicked", do_send)
            reply_row.append(entry)
            reply_row.append(send_btn)
            card.append(reply_row)
            card.append(status_lbl)

        return card

    def _build_history_card(self, item: dict[str, Any]) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("notif-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        app_badge = Gtk.Label(label=item.get("app_name", "Notification"))
        app_badge.add_css_class("notif-app-badge")
        top.append(app_badge)

        if item.get("is_kdeconnect"):
            kde_badge = Gtk.Label(label="󰄜 Phone")
            kde_badge.add_css_class("notif-kde-badge")
            top.append(kde_badge)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top.append(spacer)

        tstr = item.get("time_str") or ""
        if not tstr and item.get("timestamp"):
            tstr = datetime.datetime.fromtimestamp(item["timestamp"]).strftime("%H:%M")
        time_lbl = Gtk.Label(label=tstr)
        time_lbl.add_css_class("notif-time")
        top.append(time_lbl)
        card.append(top)

        summary = item.get("summary", "")
        body = item.get("body", "")
        if summary:
            sum_lbl = Gtk.Label(label=summary, xalign=0, wrap=True)
            sum_lbl.set_selectable(True)
            sum_lbl.add_css_class("notif-summary")
            card.append(sum_lbl)

        if body:
            body_lbl = Gtk.Label(label=body, xalign=0, wrap=True)
            body_lbl.set_selectable(True)
            body_lbl.add_css_class("notif-body")
            card.append(body_lbl)

        card.append(self._build_copy_chips(summary, body))
        return card

    def _dismiss_kde(self, object_path: str) -> None:
        def worker():
            notif_store.dismiss_kdeconnect_notification(object_path)
            GLib.idle_add(self._reload_async)

        threading.Thread(target=worker, daemon=True).start()

    def _render_lists(self) -> None:
        while child := self.list_box.get_first_child():
            self.list_box.remove(child)

        kde_notifs = [
            n
            for n in self.kde_state.get("notifications", [])
            if self._matches_filter(n["app_name"], n["device_name"], n["title"], n["body"])
        ]
        live_kde_keys = {(n["app_name"], n["title"], n["body"]) for n in kde_notifs}

        if kde_notifs:
            sec_lbl = Gtk.Label(label="📱  KDE Connect (Live — Copy & Reply)", xalign=0)
            sec_lbl.add_css_class("bolt-subtitle")
            self.list_box.append(sec_lbl)
            for n in kde_notifs:
                self.list_box.append(self._build_kde_card(n))

        hist_items = [
            h
            for h in self.history
            if (h.get("app_name", ""), h.get("summary", ""), h.get("body", "")) not in live_kde_keys
            and self._matches_filter(h.get("app_name", ""), h.get("summary", ""), h.get("body", ""))
        ]

        sec2_lbl = Gtk.Label(label="󰂚  Recent Notifications (Selectable & Copyable)", xalign=0)
        sec2_lbl.add_css_class("bolt-subtitle")
        self.list_box.append(sec2_lbl)

        if hist_items:
            for item in hist_items:
                self.list_box.append(self._build_history_card(item))
        elif not kde_notifs:
            empty = Gtk.Label(
                label="No notifications captured yet.\nIncoming desktop & KDE Connect notifications appear here automatically.",
                xalign=0,
                wrap=True,
            )
            empty.add_css_class("notif-time")
            self.list_box.append(empty)


def main() -> None:
    if bolt_theme.toggle_existing_popup(PID_FILE):
        return
    bolt_theme.write_pid(PID_FILE)
    app = BoltNotifPopup()

    def on_term(_sig, _frame):
        GLib.idle_add(app.quit)

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    try:
        app.run(None)
    finally:
        pid_path = bolt_theme.runtime_dir() / PID_FILE
        if pid_path.is_file():
            try:
                if int(pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                    pid_path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    main()
