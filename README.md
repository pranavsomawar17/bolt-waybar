# Bolt Waybar Theme (ML4W Hyprland)

A clean, dark-pill Waybar theme customized for **ML4W Hyprland**, featuring a Matugen-aware interactive calendar, notification copy & KDE Connect reply tools, Pac-Man workspace indicators, SwayNC integration, an expandable hardware drawer, a dedicated power menu button, and native ML4W theme switcher support.

![Waybar Preview](waybar.jpg)

### Full Desktop Preview
![Full Desktop Preview](full_preview.jpg)

---

## Features
- **Rich Hover Calendar & Interactive GTK4 Popup (`custom/clock`):**
  - **Hover Card:** Styled dark-pill calendar tooltip with full date/week/year-progress header, aligned ISO week numbers, dimmed overflow days, weekend accenting, highlighted today badge, and Matugen color sync.
  - **Hover Controls:** Scroll wheel shifts months (`+1/-1`), Right-click toggles **1-Month / 3-Month** view, Middle-click jumps back to today (or toggles 24h/12h).
  - **Left-Click Interactive Popup:** Opens a floating GTK4 Layer-Shell calendar with clickable date selection, month/year navigation, and local per-date reminders/notes (dates with notes are underlined in the tooltip and dotted in the popup).
- **Notification Copy & KDE Connect Reply (`group/notifications` + `swaync/`):**
  - **Copy Any Notification:** Passively captures incoming desktop & KDE Connect notifications over D-Bus so you can hover-expand the notification pill for **1-click Copy Latest** (`󰆏`) or **Copy Detected OTP/Code** (right-click), or open the **Copy & Reply Center** (`󰍪`) with selectable text, **Copy / Copy All**, and auto-extracted **OTP codes & URLs**.
  - **KDE Connect Direct Reply:** Lists active phone notifications from `kdeconnectd` over D-Bus with an inline **Reply** bar (even after the toast popup disappears) and **Clip → Phone** sync.
  - **Optional SwayNC Bundle (`swaync/`):** Ready-to-use `config.json` and `style.css` enabling native `"notification-inline-replies": true`, `"notification-2fa-action": true`, and styled inline-reply inputs inside SwayNC popups and Control Center.
- **Native ML4W Theme Switcher Support:** Structured with `config` and `default/` variant folder so it appears automatically in `SUPER + CTRL + T`.
- **Pac-Man Workspaces:** Custom workspace indicators (`workspace.jsonc` & `workspace.css`) with smooth active transitions.
- **Expandable Hardware Drawer:** Compact group for CPU, RAM, and disk usage (`modules/ml4w-glass.jsonc`).
- **Dedicated Power Button:** One-click ML4W power menu (`⏻`) styled in a matching dark pill (`power.jsonc`).
- **Matugen-Ready Colors:** Modular CSS tokens under `tokens/` (`colors.css`) read by both Waybar CSS and Python scripts.

---

## Directory Structure

```text
bolt-waybar/
├── config                           # Entry config (for ML4W launch.sh)
├── config.jsonc                     # Entry point, loads all modules
├── config.sh                        # Theme metadata
├── install.sh                       # Links theme & optionally installs SwayNC config
├── style.css                        # Main stylesheet
├── waybar.jpg                       # Waybar banner screenshot
├── full_preview.jpg                 # Full desktop screenshot
├── default/                         # ML4W theme switcher variant folder
│   ├── config.sh                    # Theme display name ("Bolt")
│   └── style.css                    # Imports ../style.css
├── modules/                         # Waybar module configs
│   ├── clock.jsonc                  # Combined clock + rich hover/popup calendar
│   ├── tray-notif.jsonc             # Tray + SwayNC + Copy/Reply drawer
│   └── ...
├── scripts/                         # Interactive calendar & notification helpers
│   ├── bolt_theme.py                # Shared colors, notes, and clipboard helpers
│   ├── clock-waybar.py              # Waybar custom/clock daemon & tooltip renderer
│   ├── calendar-popup.py            # GTK4 Layer-Shell interactive calendar & notes
│   ├── notif_store.py               # Notification history, OTP/URL & KDE Connect D-Bus
│   ├── notif-waybar.py              # Waybar swaync-client bridge + D-Bus monitor
│   ├── notif-copy-latest.py         # Quick clipboard copy for latest notification/code
│   ├── notif-popup.py               # GTK4 Layer-Shell Copy & KDE Connect Reply popup
│   └── notif-hook.sh                # Optional SwayNC receive script hook
├── swaync/                          # Optional SwayNC config enabling inline replies
│   ├── config.json
│   └── style.css
└── tokens/                          # CSS variables & component styles
    ├── colors.css                   # Theme color palette
    ├── batt-clock.css
    ├── slider.css
    ├── state.css
    ├── widget.css
    └── workspace.css
```

---

## Dependencies

| Package | Purpose |
| --- | --- |
| [Waybar](https://github.com/Alexays/Waybar) | Status bar |
| [SwayNC](https://github.com/ErikReider/SwayNotificationCenter) | Notification center |
| `python3`, `python3-gobject`, `gtk4`, `libadwaita`, `gtk4-layer-shell` | Hover calendar daemon & interactive GTK4 popups |
| `wl-clipboard` (`wl-copy`) | Persistent Wayland clipboard copying |
| [KDE Connect](https://kdeconnect.kde.org/) | Phone notifications & inline replies |
| [nm-applet](https://wiki.archlinux.org/title/NetworkManager) | Network manager tray applet |
| [blueman](https://wiki.archlinux.org/title/Blueman) | Bluetooth manager |
| [PipeWire](https://wiki.archlinux.org/title/PipeWire) / [PulseAudio](https://wiki.archlinux.org/title/PulseAudio) | Audio controls |
| JetBrainsMono Nerd Font | Icons and glyphs |

---

## Installation

1. **Link or clone into `~/.config/waybar/themes/bolt`:**
   ```bash
   ./install.sh
   ```
   Or include the SwayNC configuration (enables native inline-reply boxes inside SwayNC popups & Control Center, backing up your existing `~/.config/swaync/` files first):
   ```bash
   ./install.sh --with-swaync
   ```
   *(The target folder must be `~/.config/waybar/themes/bolt` because `config.jsonc` loads modules and scripts from `~/.config/waybar/themes/bolt/`.)*

2. **Activate the theme:**
   * Press **`SUPER + CTRL + T`** to open the ML4W Waybar theme switcher and select **Bolt**.
   * Or reload Waybar manually with **`SUPER + SHIFT + B`** (or `~/.config/waybar/launch.sh`).

---

## Module Interactions

| Module | Interaction | Action |
| --- | --- | --- |
| **Clock / Calendar** | Hover | Rich card calendar tooltip (month grid, week numbers, year progress) |
|  | Left click | Toggle interactive GTK4 calendar & date-notes popup |
|  | Right click | Toggle 1-Month / 3-Month hover view |
|  | Middle click | Jump back to today (or toggle 24h / 12h when on current month) |
|  | Scroll up / down | Shift calendar month forward / backward |
| **Notifications (`󰂚`)** | Hover | Preview latest notifications + slide out quick-action drawer |
|  | Left click | Open/close SwayNC panel |
|  | Right click | Toggle Do Not Disturb |
|  | Middle click | Copy latest notification to clipboard |
| **Copy Icon (`󰆏`)** | Left click | Copy latest notification text (`wl-copy`) |
|  | Right click | Copy detected OTP / verification code |
| **Copy & Reply (`󰍪`)** | Left click | Open Copy & Reply Center (selectable text, OTP/URL chips, KDE Connect reply) |
| **Workspaces** | Left click / Scroll | Switch between Pac-Man workspaces |
| **Bluetooth** | Left click / Right click | Open `blueman-manager` / Toggle Bluetooth power |
| **Power Menu (`⏻`)** | Left click | Open ML4W power menu |

---

## Customization

* **Colors:** Edit `tokens/colors.css` or link it with `matugen` to adapt automatically to your wallpaper (both Waybar and the Python calendar/notification popups read `tokens/colors.css`).
* **Modules:** Enable, disable, or reorder modules in `config.jsonc` and `config`.

---

## Acknowledgments

* **[Waybar](https://github.com/Alexays/Waybar)** — Created by Alexays.
* Based on the **Athena** Waybar structure by Muhammad Haikal Hakim, customized into **Bolt** for ML4W Hyprland by [Pranav Somawar](https://github.com/pranavsomawar17).
