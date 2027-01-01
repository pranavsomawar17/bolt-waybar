<div align="center">

<br />

<img src="assets/pac-bolt-pill.png" alt="Bolt — Floating Pill Bar for Hyprland & GNOME" width="380" />

<p><strong>A sleek, dark floating-pill bar and smart notification experience for Hyprland and GNOME.</strong></p>

<p>
  <a href="https://github.com/pranavsomawar17/bolt-waybar/releases">
    <img src="https://img.shields.io/badge/Hyprland-Waybar%20%2B%20SwayNC-88d1ec?style=for-the-badge&labelColor=111113&logo=wayland&logoColor=88d1ec" alt="Hyprland Waybar + SwayNC" />
  </a>
  <a href="bolt-gnome/">
    <img src="https://img.shields.io/badge/GNOME%20Shell-46%E2%80%9351-c3c3eb?style=for-the-badge&labelColor=111113&logo=gnome&logoColor=c3c3eb" alt="GNOME Shell 46–51" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-GPL--2.0%2B-a6e3a1?style=for-the-badge&labelColor=111113" alt="License GPL-2.0-or-later" />
  </a>
</p>

<p>
  <a href="#downloads"><strong>Download</strong></a> ·
  <a href="#highlights">Features</a> ·
  <a href="#install">Install</a> ·
  <a href="#quick-controls">Controls</a> ·
  <a href="#customization">Customization</a> ·
  <a href="bolt-gnome/features.md">GNOME Details</a>
</p>

<br />

<img src="waybar.jpg" alt="Bolt Bar Preview" width="100%" />

</div>

<details>
<summary><strong>Full Desktop Preview</strong> (Hyprland + Calendar + SwayNC)</summary>
<br />
<img src="full_preview.jpg" alt="Full Desktop Preview" width="100%" />
</details>

---

## Downloads

| Platform | Target | Download |
| --- | --- | --- |
| **Hyprland** | Waybar + SwayNC theme & scripts | [**Download ZIP (main)**](https://github.com/pranavsomawar17/bolt-waybar/archive/refs/heads/main.zip) · [Browse files](https://github.com/pranavsomawar17/bolt-waybar/tree/main) · [Releases](https://github.com/pranavsomawar17/bolt-waybar/releases) |
| **GNOME** | Bolt Top Bar (`bolt-topbar@pranavsomawar17.github.io`, Shell 46–51) | [**Download ZIP (main)**](https://github.com/pranavsomawar17/bolt-waybar/archive/refs/heads/main.zip) · [Extension source (`bolt-gnome/`)](bolt-gnome/) · [Releases](https://github.com/pranavsomawar17/bolt-waybar/releases) |

> **Tip:** To generate a clean `extensions.gnome.org`-ready bundle locally (`bolt-topbar@pranavsomawar17.github.io.shell-extension.zip`), run `./bolt-gnome/install.sh --pack`.

---

## Highlights

| | Feature | Details |
| :-: | --- | --- |
| <img src="assets/pac-bolt-icon.png" width="22" align="absmiddle" alt="" /> | **Pac-Bolt Workspaces & Active App** | Floating `#111113` charcoal pills with the Pac-Bolt emblem & live app icons on the active workspace, ghost indicators on occupied workspaces, and the focused app beside the clock. |
| 🖱️ | **Drag-File Workspace Switching** | Hold a dragged file over any workspace indicator to switch workspaces automatically without dropping it — supported on both **Hyprland** and **GNOME**. |
| 🧩 | **Native Single-Bar Compatibility** | Restyles GNOME's existing `Main.panel` in place (no duplicate bar) and works cleanly alongside panel-hiding extensions such as **Hide Top Bar**. |
| 🔐 | **Smart Actionable Notifications** | Extracts **4–8 digit OTPs & temporary passwords** (`Copy <code>`), turns URLs / Markdown / HTML links into **↗ Open** buttons, and compacts long messages until clicked. |
| 📅 | **Calendar, Clipboard & DND** | Hover/click calendar & notifications on the clock pill, **middle-click** to copy the latest notification, or **right-click** to toggle Do Not Disturb. |

---

## Install

```bash
git clone https://github.com/pranavsomawar17/bolt-waybar.git ~/Projects/bolt-waybar
cd ~/Projects/bolt-waybar
```

### Hyprland (Waybar + SwayNC)
```bash
./install.sh --with-swaync
```
Then press **`SUPER + CTRL + T`** to pick **Bolt** in the ML4W switcher (or reload with **`SUPER + SHIFT + B`**).

> *Requires: `waybar`, `swaync`, `wl-clipboard`, `python3`, `python3-gobject`, `xdg-utils`, and `JetBrainsMono Nerd Font` (`kdeconnect` optional for inline SMS replies).*

### GNOME (Shell 46–51)
```bash
./bolt-gnome/install.sh
```
Log out and back in on Wayland (`Alt+F2` → `r` on X11), then enable and customize:
```bash
gnome-extensions enable bolt-topbar@pranavsomawar17.github.io
gnome-extensions prefs bolt-topbar@pranavsomawar17.github.io
```

> *Requires: GNOME Shell 46–51 and `glib-compile-schemas`. Build an extensions.gnome.org zip via `./bolt-gnome/install.sh --pack` — see [Extension Features](bolt-gnome/features.md).*

---

## Quick Controls

| Element | Action |
| --- | --- |
| **App Launcher** | Left-click: App Launcher / Grid · Right-click: Keybindings (Hyprland) / Overview (GNOME) |
| **Clock / Date** | Hover / Click: 1-month Calendar & Notifications (GNOME) · Full date toggle (Hyprland) |
| **Workspaces** | Click or scroll to switch · **Drag a file & hover** over a workspace to shift to it |
| **Notifications** | Auto **Copy** OTP buttons · **↗ Open** links · Click body to expand · Right-click DND & middle-click copy (Bell on Hyprland / Clock on GNOME) |
| **Power (`⏻`)** | Quick power menu (`Lock`, `Suspend`, `Log Out`, `Restart`, `Power Off`) |

---

## Customization

- **Hyprland:** Tweak the palette in [`tokens/colors.css`](tokens/colors.css) (`~/.config/waybar/colors.css` is linked automatically via `install.sh`) or reorder modules in [`config.jsonc`](config.jsonc).
- **GNOME:** Live-tune bar height, padding, corner roundness, opacity, accent color, font/icon sizes, battery readout, drag-hover switching, and notification compaction in `gnome-extensions prefs bolt-topbar@pranavsomawar17.github.io`.

---

## Tech Stack

| Target | Technologies |
| --- | --- |
| **Hyprland Bar & Popups** | Waybar, GTK3 CSS, GTK Layer Shell (`GtkLayerShell`), Hyprland IPC, Matugen |
| **Notifications & Scripts** | SwayNC, Python 3 + PyGObject (`GLib`/`Gio` D-Bus), Bash, `wl-clipboard`, `xdg-utils` |
| **GNOME Extension** | GJS (ES Modules), GNOME Shell 46–51 (`St`, `Clutter`, `Meta`, `Shell`), GTK4 + Libadwaita (`Adw`), GSettings, Symbolic SVGs |

---

<div align="center">

Based on [Waybar](https://github.com/Alexays/Waybar) (Athena structure) & [SwayNC](https://github.com/ErikReider/SwayNotificationCenter), crafted for Hyprland & GNOME by [Pranav Somawar](https://github.com/pranavsomawar17).

**License:** [GPL-2.0-or-later](LICENSE)

</div>
