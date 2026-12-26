#!/usr/bin/env python3
"""Floating GTK3 Layer-Shell workspace pill with Drag-and-Drop hover switching.

Launched as a Waybar `custom/workspaces-dnd` module so it starts and exits
with Waybar, matches `tokens/workspace.css` styling, and switches Hyprland
workspaces when dragging files or items over a workspace button.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path

import gi

gi.require_version("GtkLayerShell", "0.1")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import GtkLayerShell, Gdk, GLib, Gtk  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
THEME_DIR = SCRIPT_DIR.parent
WS_CONFIG_PATH = THEME_DIR / "modules" / "workspace.jsonc"
THEME_CSS_PATH = THEME_DIR / "tokens" / "workspace.css"
SYSTEM_COLORS_CSS = Path.home() / ".config" / "waybar" / "colors.css"

DND_HOVER_DELAY_MS = 350
PR_SET_PDEATHSIG = 1

INTERESTING_EVENTS = (
    "workspace",
    "focusedmon",
    "createworkspace",
    "destroyworkspace",
    "openwindow",
    "closewindow",
    "movewindow",
    "urgent",
    "activespecial",
    "monitoradded",
    "monitorremoved",
)


def set_parent_death_signal() -> None:
    """Ensure this process exits immediately if Waybar terminates."""
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
    except OSError:
        pass


def replace_existing_instance() -> None:
    """Terminate any previous overlay instance via runtime PID file."""
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/bolt-dnd-{os.getuid()}"
    pid_path = Path(runtime_dir) / "bolt-workspaces-dnd.pid"
    try:
        if pid_path.exists():
            old_pid = int(pid_path.read_text().strip())
            if old_pid != os.getpid():
                os.kill(old_pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    try:
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()))
    except OSError:
        pass


def strip_jsonc(text: str) -> str:
    """Strip // line comments, /* */ block comments, and trailing commas."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    escaped = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif text[i : i + 2] == "//":
            while i < n and text[i] != "\n":
                i += 1
        elif text[i : i + 2] == "/*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(ch)
            i += 1
    cleaned = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def load_workspace_config() -> dict:
    """Load `hyprland/workspaces` options from `modules/workspace.jsonc`."""
    defaults = {
        "persistent_count": 5,
        "show_special": True,
        "all_outputs": True,
        "window_rewrite_default": "󰊠",
        "window_rewrite": {},
        "format_icons": {
            "active": "󰮯",
            "special": "󱁂",
            "default": "󰊠",
            "urgent": "󰧵",
            "empty": "",
        },
        "dnd_hover_ms": DND_HOVER_DELAY_MS,
    }
    try:
        raw = json.loads(strip_jsonc(WS_CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return defaults

    ws_cfg = raw.get("hyprland/workspaces", {})
    dnd_cfg = raw.get("custom/workspaces-dnd", {})

    persistent = ws_cfg.get("persistent-workspaces", {}).get("*", 5)
    if isinstance(persistent, int) and persistent > 0:
        defaults["persistent_count"] = persistent
    if isinstance(ws_cfg.get("show-special"), bool):
        defaults["show_special"] = ws_cfg["show-special"]
    if isinstance(ws_cfg.get("all-outputs"), bool):
        defaults["all_outputs"] = ws_cfg["all-outputs"]
    if isinstance(ws_cfg.get("window-rewrite-default"), str):
        defaults["window_rewrite_default"] = ws_cfg["window-rewrite-default"]
    if isinstance(ws_cfg.get("window-rewrite"), dict):
        defaults["window_rewrite"] = {
            k.lower(): v for k, v in ws_cfg["window-rewrite"].items()
        }
    if isinstance(ws_cfg.get("format-icons"), dict):
        defaults["format_icons"].update(ws_cfg["format-icons"])
    if isinstance(dnd_cfg.get("dnd-hover-ms"), int) and dnd_cfg["dnd-hover-ms"] >= 50:
        defaults["dnd_hover_ms"] = dnd_cfg["dnd-hover-ms"]
    return defaults


def hyprctl_json(cmd: str) -> object:
    """Execute `hyprctl -j <cmd>` and return parsed JSON (or None on error)."""
    try:
        res = subprocess.run(
            ["hyprctl", "-j", cmd],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return json.loads(res.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None


_USE_LUA_DISPATCH: bool | None = None


def normalize_workspace_key(ws_info: object) -> tuple[bool, str]:
    """Return `(is_special, canonical_key)` for a Hyprland workspace JSON object."""
    if not isinstance(ws_info, dict):
        return False, ""

    ws_id = ws_info.get("id")
    ws_type = str(ws_info.get("type") or "").strip().lower()
    ws_addr = str(ws_info.get("address") or "").strip()
    ws_name = str(ws_info.get("name") or "").strip()

    is_special = (
        ws_type == "special"
        or ws_addr.startswith("special:")
        or ws_name.startswith("special:")
        or ws_name == "special"
        or (isinstance(ws_id, int) and ws_id < 0)
    )
    if is_special:
        raw = (
            ws_addr
            if ws_addr.startswith("special:")
            else (ws_name or ws_addr)
        )
        if not raw or raw in ("special", "special:"):
            return True, "special:"
        return True, raw if raw.startswith("special:") else f"special:{raw}"

    if isinstance(ws_id, int) and ws_id > 0:
        return False, str(ws_id)
    if ws_addr.isdigit() and int(ws_addr) > 0:
        return False, ws_addr
    if ws_name.isdigit() and int(ws_name) > 0:
        return False, ws_name
    if ws_name:
        return False, ws_name
    return False, ""


def _build_dispatch_args(ws_key: str, lua_mode: bool) -> list[str]:
    """Build `hyprctl dispatch` argv for either Lua or classic Hyprland."""
    if lua_mode:
        if ws_key.startswith("special:"):
            special_name = ws_key.split(":", 1)[1]
            expr = (
                f'hl.dsp.workspace.toggle_special({json.dumps(special_name)})'
                if special_name
                else "hl.dsp.workspace.toggle_special()"
            )
        elif ws_key.isdigit():
            expr = f"hl.dsp.focus({{ workspace = {int(ws_key)} }})"
        else:
            expr = f"hl.dsp.focus({{ workspace = {json.dumps(ws_key)} }})"
        return ["hyprctl", "dispatch", expr]

    if ws_key.startswith("special:"):
        special_name = ws_key.split(":", 1)[1]
        args = ["hyprctl", "dispatch", "togglespecialworkspace"]
        if special_name:
            args.append(special_name)
        return args
    return ["hyprctl", "dispatch", "workspace", str(ws_key)]


def _run_hyprctl(args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
        if os.environ.get("BOLT_DND_DEBUG") == "1":
            sys.stderr.write(
                f"[workspaces-dnd] {args} -> rc={res.returncode} "
                f"out={res.stdout.strip()!r} err={res.stderr.strip()!r}\n"
            )
            sys.stderr.flush()
        return res
    except (OSError, subprocess.SubprocessError) as exc:
        if os.environ.get("BOLT_DND_DEBUG") == "1":
            sys.stderr.write(f"[workspaces-dnd] {args} failed: {exc}\n")
            sys.stderr.flush()
        return None


def dispatch_workspace(ws_key: str) -> None:
    """Switch Hyprland to the target numbered or special workspace."""
    global _USE_LUA_DISPATCH

    if _USE_LUA_DISPATCH is None:
        res = _run_hyprctl(_build_dispatch_args(ws_key, lua_mode=True))
        if res is not None and res.returncode == 0:
            _USE_LUA_DISPATCH = True
            return
        res_classic = _run_hyprctl(_build_dispatch_args(ws_key, lua_mode=False))
        if res_classic is not None and res_classic.returncode == 0:
            _USE_LUA_DISPATCH = False
        return

    _run_hyprctl(_build_dispatch_args(ws_key, lua_mode=_USE_LUA_DISPATCH))


def match_window_icon(client: dict, rewrite: dict[str, str], default_icon: str) -> str:
    """Match a Hyprland client class/title against `window-rewrite` rules."""
    cls = str(client.get("class") or client.get("initialClass") or "").lower()
    title = str(client.get("title") or client.get("initialTitle") or "").lower()
    for pattern, icon in rewrite.items():
        if pattern in cls or pattern in title:
            return icon
    return default_icon


def build_css_provider() -> Gtk.CssProvider:
    """Load `tokens/workspace.css` plus transparent window & drag hover rules."""
    provider = Gtk.CssProvider()
    parts: list[str] = []
    if SYSTEM_COLORS_CSS.exists():
        try:
            parts.append(SYSTEM_COLORS_CSS.read_text(encoding="utf-8"))
        except OSError:
            pass
    if THEME_CSS_PATH.exists():
        try:
            parts.append(THEME_CSS_PATH.read_text(encoding="utf-8"))
        except OSError:
            pass
    parts.append(
        """
        window.workspaces-dnd-window {
            background-color: transparent;
        }
        #workspaces {
            font-family: "JetBrainsMono Nerd Font";
            min-height: 30px;
        }
        #workspaces button.dnd-hover:not(.active) {
            background-color: #303638;
            color: #88d1ec;
        }
        """
    )
    provider.load_from_data("\n".join(parts).encode("utf-8"))
    return provider


class WorkspacesDndBar:
    """Manages one GtkLayerShell center workspace pill per active GdkMonitor."""

    def __init__(self) -> None:
        self.cfg = load_workspace_config()
        self.urgent_addresses: set[str] = set()
        self.refresh_pending = False
        self.dnd_timer_id: int | None = None
        self.dnd_target_ws: str | None = None
        self.windows: list[tuple[Gtk.Window, Gtk.Box, str]] = []
        self.button_map: dict[tuple[Gtk.Box, str], Gtk.Button] = {}

        provider = build_css_provider()
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        self._create_windows()
        self.refresh_state()

    def _create_windows(self) -> None:
        for win, _, _ in self.windows:
            win.destroy()
        self.windows.clear()
        self.button_map.clear()

        display = Gdk.Display.get_default()
        monitors = hyprctl_json("monitors") or []
        mon_names = [m.get("name", "") for m in monitors if isinstance(m, dict)]

        gdk_count = display.get_n_monitors() if display else 1
        target_count = gdk_count if self.cfg["all_outputs"] else 1

        for idx in range(target_count):
            win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
            win.get_style_context().add_class("workspaces-dnd-window")
            visual = win.get_screen().get_rgba_visual()
            if visual is not None:
                win.set_visual(visual)
            win.set_app_paintable(True)
            win.set_decorated(False)
            win.set_resizable(False)

            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, "bolt-workspaces-dnd")
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
            GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.TOP, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, 6)
            GtkLayerShell.set_exclusive_zone(win, -1)
            GtkLayerShell.set_keyboard_mode(
                win, GtkLayerShell.KeyboardMode.NONE
            )
            if os.environ.get("BOLT_DND_DEBUG") == "1":
                sys.stderr.write(
                    f"[workspaces-dnd] win={idx} supported={GtkLayerShell.is_supported()} "
                    f"is_layer={GtkLayerShell.is_layer_window(win)}\n"
                )
                sys.stderr.flush()

            if display is not None and idx < display.get_n_monitors():
                GtkLayerShell.set_monitor(win, display.get_monitor(idx))

            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            box.set_name("workspaces")
            box.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
            box.connect("scroll-event", self._on_scroll)
            win.add(box)
            win.show_all()

            mon_name = mon_names[idx] if idx < len(mon_names) else ""
            self.windows.append((win, box, mon_name))

    def _on_scroll(self, _widget: Gtk.Widget, event: Gdk.EventScroll) -> bool:
        if event.direction == Gdk.ScrollDirection.UP or (
            event.direction == Gdk.ScrollDirection.SMOOTH and event.delta_y < 0
        ):
            dispatch_workspace("m-1")
        elif event.direction == Gdk.ScrollDirection.DOWN or (
            event.direction == Gdk.ScrollDirection.SMOOTH and event.delta_y > 0
        ):
            dispatch_workspace("m+1")
        return True

    def _cancel_dnd_timer(self) -> None:
        if self.dnd_timer_id is not None:
            GLib.source_remove(self.dnd_timer_id)
            self.dnd_timer_id = None
        self.dnd_target_ws = None

    def _on_drag_motion(
        self,
        widget: Gtk.Button,
        context: Gdk.DragContext,
        _x: int,
        _y: int,
        time: int,
        ws_key: str,
    ) -> bool:
        offered = context.get_actions()
        action = (
            Gdk.DragAction.COPY
            if (offered & Gdk.DragAction.COPY)
            else (offered & (Gdk.DragAction.MOVE | Gdk.DragAction.LINK))
            or Gdk.DragAction.DEFAULT
        )
        Gdk.drag_status(context, action, time)
        ctx = widget.get_style_context()
        if not ctx.has_class("dnd-hover"):
            ctx.add_class("dnd-hover")
        if os.environ.get("BOLT_DND_DEBUG") == "1":
            sys.stderr.write(f"[workspaces-dnd] drag-motion ws={ws_key} offered={offered}\n")
            sys.stderr.flush()

        if self.dnd_target_ws != ws_key:
            self._cancel_dnd_timer()
            self.dnd_target_ws = ws_key
            self.dnd_timer_id = GLib.timeout_add(
                self.cfg["dnd_hover_ms"], self._trigger_dnd_switch, ws_key
            )
        return True

    def _on_drag_leave(
        self, widget: Gtk.Button, _context: Gdk.DragContext, _time: int, ws_key: str
    ) -> None:
        widget.get_style_context().remove_class("dnd-hover")
        if self.dnd_target_ws == ws_key:
            self._cancel_dnd_timer()

    def _on_drag_drop(
        self,
        _widget: Gtk.Button,
        context: Gdk.DragContext,
        _x: int,
        _y: int,
        time: int,
    ) -> bool:
        # Never swallow a dropped file here; just close the drop cleanly.
        Gtk.drag_finish(context, False, False, time)
        self._cancel_dnd_timer()
        return False

    def _trigger_dnd_switch(self, ws_key: str) -> bool:
        self.dnd_timer_id = None
        self.dnd_target_ws = None
        if os.environ.get("BOLT_DND_DEBUG") == "1":
            sys.stderr.write(f"[workspaces-dnd] triggering switch -> {ws_key}\n")
            sys.stderr.flush()
        dispatch_workspace(ws_key)
        return False

    def _make_button(self, ws_key: str) -> Gtk.Button:
        btn = Gtk.Button()
        btn.set_relief(Gtk.ReliefStyle.NONE)
        btn.set_can_focus(False)
        btn.connect("clicked", lambda _b, k=ws_key: dispatch_workspace(k))

        # Accept URI/file, text, and image drops so drag-motion fires for any drag source.
        btn.drag_dest_set(
            0, [], Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK
        )
        btn.drag_dest_add_uri_targets()
        btn.drag_dest_add_text_targets()
        btn.drag_dest_add_image_targets()
        btn.drag_dest_set_track_motion(True)
        btn.connect("drag-motion", self._on_drag_motion, ws_key)
        btn.connect("drag-leave", self._on_drag_leave, ws_key)
        btn.connect("drag-drop", self._on_drag_drop)

        label = Gtk.Label()
        btn.add(label)
        btn.show_all()
        return btn

    def _emit_waybar_spacer(self, approx_chars: int) -> None:
        """Print transparent non-breaking spacer JSON so Waybar reserves center width."""
        alloc_px = max((win.get_allocated_width() for win, _, _ in self.windows), default=0)
        chars_from_px = (alloc_px // 8) + 2 if alloc_px > 0 else 0
        spacer = "\u00a0" * max(28, approx_chars, chars_from_px)
        try:
            sys.stdout.write(json.dumps({"text": spacer}) + "\n")
            sys.stdout.flush()
        except BrokenPipeError:
            Gtk.main_quit()

    def _sync_spacer_after_layout(self) -> bool:
        alloc_px = max((win.get_allocated_width() for win, _, _ in self.windows), default=0)
        if alloc_px > 0:
            self._emit_waybar_spacer((alloc_px // 8) + 2)
        return False

    def refresh_state(self) -> bool:
        """Query Hyprland workspaces + clients and sync all pill buttons."""
        self.refresh_pending = False
        workspaces = hyprctl_json("workspaces") or []
        clients = hyprctl_json("clients") or []
        monitors = hyprctl_json("monitors") or []
        active_ws = hyprctl_json("activeworkspace") or {}

        active_is_special, active_key = normalize_workspace_key(active_ws)
        if active_key:
            # Clear urgent markers for clients on the newly focused workspace.
            for client in clients:
                _, c_key = normalize_workspace_key(client.get("workspace", {}))
                if c_key == active_key:
                    self.urgent_addresses.discard(str(client.get("address", "")))

        special_active: set[str] = set()
        if active_is_special and active_key:
            special_active.add(active_key)

        for mon in monitors:
            if not isinstance(mon, dict):
                continue
            sw = mon.get("specialWorkspace")
            if isinstance(sw, dict) and (sw.get("name") or sw.get("address") or sw.get("type") == "special"):
                _, sw_key = normalize_workspace_key(sw)
                if sw_key:
                    special_active.add(sw_key)

        focused_mon_ws: set[str] = set()
        for mon in monitors:
            if isinstance(mon, dict) and mon.get("focused"):
                is_sp, mon_key = normalize_workspace_key(mon.get("activeWorkspace", {}))
                if not is_sp and mon_key:
                    focused_mon_ws.add(mon_key)
        if active_key and not active_is_special:
            focused_mon_ws.add(active_key)

        ws_clients: dict[str, list[dict]] = {}
        special_keys_set: set[str] = set()
        for client in clients:
            if not isinstance(client, dict):
                continue
            is_sp, key = normalize_workspace_key(client.get("workspace", {}))
            if key:
                ws_clients.setdefault(key, []).append(client)
                if is_sp and self.cfg["show_special"]:
                    special_keys_set.add(key)

        numbered_ids: set[int] = set(range(1, self.cfg["persistent_count"] + 1))
        named_keys: set[str] = set()
        for ws in workspaces:
            is_sp, ws_key = normalize_workspace_key(ws)
            if not ws_key:
                continue
            if is_sp:
                if self.cfg["show_special"]:
                    special_keys_set.add(ws_key)
            elif ws_key.isdigit():
                numbered_ids.add(int(ws_key))
            else:
                named_keys.add(ws_key)

        if self.cfg["show_special"]:
            special_keys_set.update(k for k in special_active if k)

        ordered_keys = (
            [str(i) for i in sorted(numbered_ids)]
            + sorted(named_keys)
            + sorted(special_keys_set)
        )
        icons_cfg = self.cfg["format_icons"]
        rewrite = self.cfg["window_rewrite"]
        default_win_icon = self.cfg["window_rewrite_default"]

        approx_chars = 0
        for _win, box, _mon in self.windows:
            existing = {
                key[1]: btn
                for key, btn in self.button_map.items()
                if key[0] is box
            }
            for old_key in set(existing) - set(ordered_keys):
                btn = self.button_map.pop((box, old_key))
                box.remove(btn)
                btn.destroy()

            char_total = 0
            for pos, ws_key in enumerate(ordered_keys):
                btn = self.button_map.get((box, ws_key))
                if btn is None:
                    btn = self._make_button(ws_key)
                    self.button_map[(box, ws_key)] = btn
                    box.pack_start(btn, False, False, 0)
                if box.get_children().index(btn) != pos:
                    box.reorder_child(btn, pos)

                c_list = ws_clients.get(ws_key, [])
                is_special = ws_key.startswith("special:")
                is_active = (
                    (ws_key in special_active) if is_special else (ws_key in focused_mon_ws)
                )
                is_empty = len(c_list) == 0
                is_urgent = any(
                    str(c.get("address", "")) in self.urgent_addresses for c in c_list
                )

                ctx = btn.get_style_context()
                for cls_name, active in (
                    ("active", is_active),
                    ("special", is_special),
                    ("empty", is_empty),
                    ("occupied", not is_empty),
                    ("urgent", is_urgent),
                ):
                    if active:
                        ctx.add_class(cls_name)
                    else:
                        ctx.remove_class(cls_name)

                if is_special:
                    base_icon = icons_cfg.get("special", "󱁂")
                elif is_urgent:
                    base_icon = icons_cfg.get("urgent", "󰧵")
                elif is_active:
                    base_icon = icons_cfg.get("active", "󰮯")
                elif is_empty:
                    base_icon = icons_cfg.get("empty", "")
                else:
                    base_icon = icons_cfg.get("default", "󰊠")

                win_icons = " ".join(
                    match_window_icon(c, rewrite, default_win_icon) for c in c_list
                )
                text = f"{base_icon} {win_icons}".strip() if win_icons else base_icon
                label = btn.get_child()
                if isinstance(label, Gtk.Label):
                    label.set_text(text)
                char_total += len(text) + 3
            approx_chars = max(approx_chars, char_total)

        self._emit_waybar_spacer(approx_chars)
        GLib.timeout_add(30, self._sync_spacer_after_layout)
        return False

    def schedule_refresh(self) -> None:
        if not self.refresh_pending:
            self.refresh_pending = True
            GLib.timeout_add(25, self.refresh_state)

    def handle_hypr_event(self, line: str) -> None:
        """Process one line from Hyprland's IPC `socket2` stream."""
        if ">>" not in line:
            return
        event, payload = line.split(">>", 1)
        base_event = event[:-2] if event.endswith("v2") else event
        if base_event == "urgent":
            addr = payload.split(",", 1)[0].strip()
            if not addr.startswith("0x"):
                addr = f"0x{addr}"
            self.urgent_addresses.add(addr)
        if base_event in INTERESTING_EVENTS:
            GLib.idle_add(self.schedule_refresh)
            if base_event in ("monitoradded", "monitorremoved"):
                GLib.idle_add(self._recreate_on_monitor_change)

    def _recreate_on_monitor_change(self) -> bool:
        self._create_windows()
        self.refresh_state()
        return False


def listen_hypr_events(bar: WorkspacesDndBar) -> None:
    """Subscribe to Hyprland IPC `socket2` for instant zero-poll updates."""
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    sock_path = Path(runtime_dir) / "hypr" / sig / ".socket2.sock"
    if not sig or not sock_path.exists():
        return

    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(str(sock_path))
            buf = ""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", errors="replace")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    bar.handle_hypr_event(line.strip())
    except OSError:
        pass


def main() -> None:
    set_parent_death_signal()
    replace_existing_instance()

    signal.signal(signal.SIGINT, lambda *_: Gtk.main_quit())
    signal.signal(signal.SIGTERM, lambda *_: Gtk.main_quit())

    Gtk.init(sys.argv)
    bar = WorkspacesDndBar()

    t = threading.Thread(target=listen_hypr_events, args=(bar,), daemon=True)
    t.start()

    Gtk.main()


if __name__ == "__main__":
    main()
