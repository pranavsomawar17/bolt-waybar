#!/usr/bin/env python3
"""Interactive GTK4 + Layer-Shell Calendar & Notes Popup for Bolt Waybar."""

from __future__ import annotations

import calendar
import datetime
import os
import signal
import sys
import uuid
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Gtk4LayerShell  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bolt_theme  # noqa: E402

PID_FILE = "calendar_popup.pid"


class BoltCalendarPopup(Adw.Application):
    """Floating dark-pill interactive calendar with month/year navigation and date notes."""

    def __init__(self) -> None:
        super().__init__(
            application_id="dev.bolt.waybar.calendar",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.colors = bolt_theme.load_colors()
        self.today = datetime.date.today()
        self.view_year = self.today.year
        self.view_month = self.today.month
        self.selected_date = self.today
        self.notes = bolt_theme.load_notes()
        self.was_active = False
        self.win: Gtk.Window | None = None

    def do_activate(self) -> None:
        self._apply_css()
        win = Gtk.Window(application=self)
        win.add_css_class("bolt-popup")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_default_size(370, -1)
        self.win = win

        if Gtk4LayerShell.is_supported():
            Gtk4LayerShell.init_for_window(win)
            Gtk4LayerShell.set_namespace(win, "bolt-calendar")
            Gtk4LayerShell.set_layer(win, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.TOP, True)
            Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.LEFT, True)
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.TOP, 8)
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.LEFT, 12)
            Gtk4LayerShell.set_keyboard_mode(win, Gtk4LayerShell.KeyboardMode.ON_DEMAND)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        win.add_controller(key_ctrl)

        win.connect("notify::is-active", self._on_active_changed)
        win.connect("close-request", lambda *_: self._cleanup())

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("bolt-card")
        win.set_child(card)

        # Header: live clock + full date + Today/Close buttons
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_hexpand(True)

        self.clock_lbl = Gtk.Label(xalign=0)
        self.clock_lbl.add_css_class("bolt-clock-big")
        self.date_lbl = Gtk.Label(xalign=0)
        self.date_lbl.add_css_class("bolt-subtitle")
        title_col.append(self.clock_lbl)
        title_col.append(self.date_lbl)
        header.append(title_col)

        today_btn = Gtk.Button(label="Today")
        today_btn.add_css_class("bolt-accent-btn")
        today_btn.set_valign(Gtk.Align.CENTER)
        today_btn.connect("clicked", self._on_today_clicked)
        header.append(today_btn)

        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("bolt-pill-btn")
        close_btn.set_valign(Gtk.Align.CENTER)
        close_btn.connect("clicked", lambda *_: self.quit())
        header.append(close_btn)
        card.append(header)

        # Month / Year navigation bar
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav.add_css_class("bolt-section")

        prev_yr_btn = self._nav_btn("«", "Previous Year", lambda: self._shift_month(-12))
        prev_mo_btn = self._nav_btn("‹", "Previous Month", lambda: self._shift_month(-1))
        self.month_lbl = Gtk.Label()
        self.month_lbl.set_hexpand(True)
        self.month_lbl.add_css_class("bolt-title")
        next_mo_btn = self._nav_btn("›", "Next Month", lambda: self._shift_month(1))
        next_yr_btn = self._nav_btn("»", "Next Year", lambda: self._shift_month(12))

        for w in (prev_yr_btn, prev_mo_btn, self.month_lbl, next_mo_btn, next_yr_btn):
            nav.append(w)
        card.append(nav)

        # Calendar grid container
        grid_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        grid_box.add_css_class("bolt-section")

        self.grid = Gtk.Grid(column_spacing=4, row_spacing=4)
        self.grid.set_halign(Gtk.Align.CENTER)
        grid_box.append(self.grid)
        card.append(grid_box)

        # Selected date details + quick notes section
        notes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        notes_box.add_css_class("bolt-section")

        self.selected_info_lbl = Gtk.Label(xalign=0, wrap=True)
        self.selected_info_lbl.add_css_class("bolt-subtitle")
        notes_box.append(self.selected_info_lbl)

        self.notes_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        notes_box.append(self.notes_list)

        entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.note_entry = Gtk.Entry()
        self.note_entry.set_hexpand(True)
        self.note_entry.add_css_class("bolt-entry")
        self.note_entry.set_placeholder_text("Add reminder or note...")
        self.note_entry.connect("activate", lambda *_: self._add_note())
        entry_row.append(self.note_entry)

        add_btn = Gtk.Button(label="Add")
        add_btn.add_css_class("bolt-accent-btn")
        add_btn.connect("clicked", lambda *_: self._add_note())
        entry_row.append(add_btn)
        notes_box.append(entry_row)
        card.append(notes_box)

        self._tick_clock()
        GLib.timeout_add_seconds(1, self._tick_clock)
        self._rebuild_grid()
        self._rebuild_notes()
        win.present()

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(bolt_theme.popup_gtk_css(self.colors).encode("utf-8"))
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _nav_btn(self, label: str, tooltip: str, cb) -> Gtk.Button:
        btn = Gtk.Button(label=label)
        btn.add_css_class("bolt-pill-btn")
        btn.set_tooltip_text(tooltip)
        btn.connect("clicked", lambda *_: cb())
        return btn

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

    def _tick_clock(self) -> bool:
        now = datetime.datetime.now()
        if now.date() != self.today:
            self.today = now.date()
            self._rebuild_grid()
        self.clock_lbl.set_text(now.strftime("%H:%M:%S"))
        iso_wk = self.today.isocalendar()[1]
        self.date_lbl.set_text(f"{now.strftime('%A, %d %B %Y')}  •  Week {iso_wk:02d}")
        return True

    def _shift_month(self, delta: int) -> None:
        total = (self.view_year * 12 + (self.view_month - 1)) + delta
        self.view_year, self.view_month = divmod(total, 12)[0], divmod(total, 12)[1] + 1
        self._rebuild_grid()

    def _on_today_clicked(self, _btn) -> None:
        self.today = datetime.date.today()
        self.view_year = self.today.year
        self.view_month = self.today.month
        self.selected_date = self.today
        self._rebuild_grid()
        self._rebuild_notes()

    def _on_day_clicked(self, day: datetime.date) -> None:
        self.selected_date = day
        if (day.year, day.month) != (self.view_year, self.view_month):
            self.view_year, self.view_month = day.year, day.month
        self._rebuild_grid()
        self._rebuild_notes()

    def _rebuild_grid(self) -> None:
        while child := self.grid.get_first_child():
            self.grid.remove(child)

        self.month_lbl.set_text(
            datetime.date(self.view_year, self.view_month, 1).strftime("%B %Y")
        )

        wk_hdr = Gtk.Label(label="Wk")
        wk_hdr.add_css_class("bolt-weeknum")
        self.grid.attach(wk_hdr, 0, 0, 1, 1)

        for idx, name in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
            lbl = Gtk.Label(label=name)
            lbl.add_css_class("bolt-weekday")
            if idx >= 5:
                lbl.add_css_class("bolt-weekday-weekend")
            self.grid.attach(lbl, idx + 1, 0, 1, 1)

        cal = calendar.Calendar(firstweekday=0)
        weeks = cal.monthdatescalendar(self.view_year, self.view_month)
        while len(weeks) < 6:
            last_day = weeks[-1][-1]
            weeks.append([last_day + datetime.timedelta(days=i + 1) for i in range(7)])

        for r_idx, week in enumerate(weeks, start=1):
            iso_wk = week[3].isocalendar()[1]
            wk_lbl = Gtk.Label(label=f"{iso_wk:02d}")
            wk_lbl.add_css_class("bolt-weeknum")
            self.grid.attach(wk_lbl, 0, r_idx, 1, 1)

            for c_idx, day in enumerate(week):
                btn = Gtk.Button()
                btn.add_css_class("cal-day")
                if day.month != self.view_month:
                    btn.add_css_class("cal-dim")
                elif c_idx >= 5:
                    btn.add_css_class("cal-weekend")
                if day == self.selected_date and day != self.today:
                    btn.add_css_class("cal-selected")
                if day == self.today:
                    btn.add_css_class("cal-today")

                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                inner.set_halign(Gtk.Align.CENTER)
                inner.set_valign(Gtk.Align.CENTER)
                num_lbl = Gtk.Label(label=str(day.day))
                inner.append(num_lbl)
                if self.notes.get(day.isoformat()):
                    dot = Gtk.Label(label="•")
                    dot.add_css_class("cal-dot")
                    inner.append(dot)
                btn.set_child(inner)
                btn.connect("clicked", lambda _b, d=day: self._on_day_clicked(d))
                self.grid.attach(btn, c_idx + 1, r_idx, 1, 1)

    def _rebuild_notes(self) -> None:
        while child := self.notes_list.get_first_child():
            self.notes_list.remove(child)

        delta = (self.selected_date - self.today).days
        if delta == 0:
            rel = "Today"
        elif delta == 1:
            rel = "Tomorrow"
        elif delta == -1:
            rel = "Yesterday"
        elif delta > 0:
            rel = f"In {delta} days"
        else:
            rel = f"{abs(delta)} days ago"

        doy = self.selected_date.timetuple().tm_yday
        iso_wk = self.selected_date.isocalendar()[1]
        self.selected_info_lbl.set_text(
            f"󰃮 {self.selected_date.strftime('%a, %d %b %Y')}  •  {rel}  •  W{iso_wk:02d}  •  Day {doy}"
        )

        key = self.selected_date.isoformat()
        items = self.notes.get(key, [])
        if not items:
            empty = Gtk.Label(label="No notes for this date.", xalign=0)
            empty.add_css_class("notif-time")
            self.notes_list.append(empty)
            return

        for item in items:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=f"• {item.get('text', '')}", xalign=0, wrap=True)
            lbl.set_selectable(True)
            lbl.set_hexpand(True)
            lbl.add_css_class("notif-body")
            row.append(lbl)

            copy_btn = Gtk.Button(label="󰆏")
            copy_btn.add_css_class("bolt-chip")
            copy_btn.set_tooltip_text("Copy note")
            copy_btn.connect("clicked", lambda _b, t=item.get("text", ""): bolt_theme.copy_to_clipboard(t))
            row.append(copy_btn)

            del_btn = Gtk.Button(label="✕")
            del_btn.add_css_class("bolt-chip")
            del_btn.set_tooltip_text("Delete note")
            del_btn.connect("clicked", lambda _b, nid=item.get("id"): self._delete_note(key, nid))
            row.append(del_btn)
            self.notes_list.append(row)

    def _add_note(self) -> None:
        text = self.note_entry.get_text().strip()
        if not text:
            return
        key = self.selected_date.isoformat()
        self.notes.setdefault(key, []).append(
            {
                "id": uuid.uuid4().hex[:8],
                "text": text,
                "created": datetime.datetime.now().isoformat(timespec="seconds"),
            }
        )
        bolt_theme.save_notes(self.notes)
        self.note_entry.set_text("")
        self._rebuild_grid()
        self._rebuild_notes()
        bolt_theme.signal_daemon("clock.pid", signal.SIGUSR1)

    def _delete_note(self, key: str, nid: str | None) -> None:
        items = self.notes.get(key, [])
        self.notes[key] = [it for it in items if it.get("id") != nid]
        if not self.notes[key]:
            self.notes.pop(key, None)
        bolt_theme.save_notes(self.notes)
        self._rebuild_grid()
        self._rebuild_notes()
        bolt_theme.signal_daemon("clock.pid", signal.SIGUSR1)

    def _cleanup(self) -> bool:
        pid_path = bolt_theme.runtime_dir() / PID_FILE
        if pid_path.is_file():
            try:
                if int(pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                    pid_path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass
        return False


def main() -> None:
    if bolt_theme.toggle_existing_popup(PID_FILE):
        return
    bolt_theme.write_pid(PID_FILE)
    app = BoltCalendarPopup()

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
