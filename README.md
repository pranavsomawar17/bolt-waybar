# ⚡ Bolt

**A sleek, dark floating-pill bar and smart notification experience for Hyprland and GNOME.**

Designed for crisp readability and zero clutter: `#111113` charcoal pills, animated **Pac-Man workspaces**, an active **app indicator**, system-integrated calendar controls, and notifications that automatically pull out **OTP codes**, **clickable links**, and **expand-on-click summaries**.

![Bolt Bar Preview](waybar.jpg)

---

### Why Bolt?
- **Pac-Man Workspaces & Active App Pill** — Highlights your active workspace with Pac-Man & live app icons, ghost indicators on occupied workspaces, and the focused app name beside the clock.
- **Smart Actionable Notifications** — Extracts **4–8 digit OTPs/passwords** (`Copy <code>`), turns URLs, Markdown & HTML links into **↗ Open** buttons, and keeps long messages compact until clicked.
- **Calendar, Clipboard & DND in One Spot** — Hover/click calendar & notifications on the clock pill, **middle-click** to copy the latest notification, or **right-click** to toggle Do Not Disturb.
- **Built Native for Both Worlds** — Drop-in **ML4W Waybar + SwayNC** setup on Hyprland (auto-themed via Matugen) and a single-bar **GNOME Shell 46–51** extension that transforms your existing panel in place.

<details>
<summary>Full Desktop Preview (Hyprland + Calendar + SwayNC)</summary>

![Full Desktop Preview](full_preview.jpg)

</details>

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
*Requires: `waybar`, `swaync`, `wl-clipboard`, `python3`, `python3-gobject`, `xdg-utils`, and `JetBrainsMono Nerd Font` (`kdeconnect` optional for inline SMS replies).*

### GNOME (GNOME Shell 46–51)
```bash
./bolt-gnome/install.sh
```
Log out and back in on Wayland (`Alt+F2` → `r` on X11), then enable & configure:
```bash
gnome-extensions enable bolt-topbar@pranavsomawar17.github.io
gnome-extensions prefs bolt-topbar@pranavsomawar17.github.io
```
*Requires GNOME Shell 46–51 and `glib-compile-schemas`. Build an extensions.gnome.org zip via `./bolt-gnome/install.sh --pack` — see [Extension Features](bolt-gnome/features.md).*

---

## Quick Controls

| Element | Action |
| --- | --- |
| **App Launcher** | Left-click: App Launcher / Grid · Right-click: Keybindings (Hyprland) / Overview (GNOME) |
| **Clock / Date** | Hover / Click: 1-month Calendar & Notifications (GNOME) · Full date toggle (Hyprland) |
| **Workspaces** | Click or scroll to switch between Pac-Man workspaces |
| **Notifications** | Auto **Copy** OTP buttons, **↗ Open** links, click body to expand · Right-click DND & middle-click copy (Bell on Hyprland / Clock on GNOME) |
| **Power (`⏻`)** | Quick power menu (`Lock`, `Suspend`, `Log Out`, `Restart`, `Power Off`) |

---

## Tech Stack

| Target | Technologies |
| --- | --- |
| **Hyprland Bar & Popups** | Waybar, GTK3 CSS, GTK Layer Shell (`GtkLayerShell`), Hyprland IPC, Matugen |
| **Notifications & Scripts** | SwayNC, Python 3 + PyGObject (`GLib`/`Gio` D-Bus), Bash, `wl-clipboard`, `xdg-utils` |
| **GNOME Extension** | GJS (ES Modules), GNOME Shell 46–51 (`St`, `Clutter`, `Meta`, `Shell`), GTK4 + Libadwaita (`Adw`), GSettings, Symbolic SVGs |

---

## Customization & Credits
- **Hyprland:** Tweak palette in `tokens/colors.css` (live `~/.config/waybar/colors.css` is linked automatically via `install.sh`) or reorder modules in `config.jsonc`.
- **GNOME:** Customize padding, corner roundness, opacity, font/icon sizes, battery readout, and compact thresholds live in `gnome-extensions prefs bolt-topbar@pranavsomawar17.github.io`.
- Based on [Waybar](https://github.com/Alexays/Waybar) (Athena structure) & [SwayNC](https://github.com/ErikReider/SwayNotificationCenter), crafted for Hyprland & GNOME by [Pranav Somawar](https://github.com/pranavsomawar17).
- **License:** [GPL-2.0-or-later](LICENSE)
