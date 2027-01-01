<p align="center">
  <img src="../assets/pac-bolt-pill.png" alt="Bolt Top Bar" width="320" />
</p>

<h1 align="center">Bolt Top Bar</h1>

<p align="center">
  A GNOME Shell extension (<strong>GNOME Shell 46–51</strong>) that transforms GNOME's existing top bar in-place into Bolt's Waybar floating dark pill layout and enhances notifications — without spawning a second bar.
</p>

See [features.md](./features.md) for the complete feature checklist.

## What It Does

1. **Waybar-Style Floating Pill Top Bar (`Main.panel`)**
   - **Transparent pill bar with live customization** — Sliders for bar height, outer/inner padding, pill spacing, corner roundness (`0–28 px`), bar/pill opacity, font/icon size, and accent color picker (`#88d1ec` default).
   - **Left:**
     - App Launcher pill (`view-app-grid-symbolic`: left-click Apps Grid, right-click Overview)
     - Clock & Calendar pill (`HH:MM | Day, DD Mon` format, left-click Calendar & Notifications, middle-click Copy latest notification, right-click Toggle Do Not Disturb)
     - Active App pill (shows the active application icon and name beside the clock, falling back to `Desktop` when empty; configurable for App name, App + Title, or Window title)
   - **Center:**
     - Pac-Man & Ghosts Workspace capsule highlighting the active workspace in Bolt cyan (`#88d1ec`) with Pac-Man + running app icons, lavender ghost icons on occupied workspaces, clickable/scroll/drag-hover workspace switching, and right-click Overview toggle.
   - **Right:**
     - Unified GNOME Quick Settings pill combining system indicators cleanly (`Volume`, `Network`, `Bluetooth`, `Night Light`, `Power Profile`, and green numeric `Battery %` instead of a battery icon).
     - Coral-pink (`#f38ba8`) Power Menu pill (left-click Lock/Suspend/Log Out/Restart/Power Off menu, right-click Power Off prompt).
     - No duplicate message island on the right—notifications stay integrated cleanly inside the left Clock / Calendar popover.

2. **Smart Notifications (`Main.messageTray`)**
   - **OTP / Password Copy**: Adds a one-click `Copy <code>` button when a notification contains a 4–8 digit verification code or temporary password.
   - **Open Link**: Extracts HTTP/HTTPS links (plain URLs, Markdown links, `<a href="...">`, and `www.` links) into clickable `↗ Open ...` buttons.
   - **Compact Long Messages + Click-to-Expand**: Shortens long messages (`> 140` characters or `> 2` lines by default; both adjustable in Preferences) to a compact preview. Clicking the notification expands the full text in place; clicking again collapses it.

## Install / Reload

```bash
cd bolt-gnome
chmod +x install.sh
./install.sh
```

Note: If you already enabled an older version in an active GNOME session, re-run `./install.sh` (which compiles schemas and cleans up the legacy UUID) and reload GNOME Shell (log out/in on Wayland, or `Alt+F2` -> `r` on X11) so the updated `extension.js`, `stylesheet.css`, and `prefs.js` take effect:

```bash
gnome-extensions enable bolt-topbar@pranavsomawar17.github.io
gnome-extensions prefs bolt-topbar@pranavsomawar17.github.io
```

To build a clean `.shell-extension.zip` bundle for **extensions.gnome.org**:

```bash
./install.sh --pack
```

To uninstall:

```bash
./install.sh --uninstall
```
