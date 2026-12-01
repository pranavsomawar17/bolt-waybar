# Bolt Waybar Theme (ML4W Hyprland)

A clean, dark-pill Waybar theme customized for **ML4W Hyprland**, featuring a simple 1-month hover calendar, Pac-Man workspace indicators, SwayNC notification center integration with KDE Connect inline replies & manual copy, an expandable hardware drawer, a dedicated power menu button, and native ML4W theme switcher support.

![Waybar Preview](waybar.jpg)

### Full Desktop Preview
![Full Desktop Preview](full_preview.jpg)

---

## Features
- **Simple 1-Month Hover Calendar (`modules/clock.jsonc`):** Combined time & date pill (`󰥔 HH:MM | Day, DD Mon`) with a clean 1-month dark-pill hover view and cyan today highlight (no extra headers, year view, or scroll switching).
- **SwayNC + KDE Connect Inline Reply & Manual Copy (`swaync/` + `scripts/swaync-copy.sh`):**
  - **Inline Reply:** Enables `"notification-inline-replies": true` with Glass-matched `.inline-reply` styling so you can reply to KDE Connect notifications directly from floating popups or the bell panel.
  - **Single-Row Quick Toggles:** Keeps the Control Center quick-button grid strictly to **Wi-Fi, Bluetooth, Audio Mute, and Lock** in a single row.
  - **Manual Copy (No Auto OTP Guessing):** Disables SwayNC's automatic `notification-2fa-action` regex (so phone numbers aren't mistaken for codes) and provides manual clipboard copying via middle-click on the Waybar bell icon (`swaync-copy.sh --copy`) or keybinding (`--copy-code`).
  - **Preserves ML4W Glass Look:** `install.sh --with-swaync` keeps your existing `~/.config/swaync/themes/glass/` look intact and overlays `bolt-actions.css`.
- **Native ML4W Theme Switcher Support:** Structured with `config` and `default/` variant folder so it appears automatically in `SUPER + CTRL + T` without modifying `themeswitcher.sh`.
- **Pac-Man Workspaces:** Custom workspace indicators (`workspace.jsonc` & `workspace.css`) with smooth active transitions.
- **Expandable Hardware Drawer:** Compact group for CPU, RAM, and disk usage (`modules/ml4w-glass.jsonc`).
- **Dedicated Power Button:** One-click ML4W power menu (`⏻`) styled in a matching dark pill (`power.jsonc`).
- **Matugen-Ready Colors:** Modular CSS tokens under `tokens/` (`colors.css`) for easy theming.

---

## Directory Structure

```text
bolt-waybar/
├── .gitignore
├── config                           # Entry config (for ML4W launch.sh)
├── config.jsonc                     # Entry point, loads all modules
├── config.sh                        # Theme metadata
├── install.sh                       # Links theme & optionally configures SwayNC
├── style.css                        # Main stylesheet
├── waybar.jpg                       # Waybar banner screenshot
├── full_preview.jpg                 # Full desktop screenshot
├── default/                         # ML4W theme switcher variant folder
│   ├── config.sh                    # Theme display name ("Bolt")
│   └── style.css                    # Imports ../style.css
├── modules/
│   ├── audio.jsonc
│   ├── battery.jsonc
│   ├── clock.jsonc                  # Combined clock + 1-month hover calendar
│   ├── connections.jsonc
│   ├── distro.jsonc
│   ├── groups.jsonc                 # Drawer grouping
│   ├── idle-ihibitor.jsonc
│   ├── ml4w-glass.jsonc
│   ├── power.jsonc                  # Dedicated power menu button
│   ├── power-profiles-daemon.jsonc
│   ├── storage.jsonc
│   ├── system.jsonc
│   ├── tray-notif.jsonc             # Tray + SwayNC bell
│   └── workspace.jsonc              # Pac-Man workspaces
├── scripts/
│   └── swaync-copy.sh               # Manual copy helper (--copy / --copy-code)
├── swaync/                          # SwayNC config & Glass-compatible CSS overlay
│   ├── bolt-actions.css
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
| `wl-clipboard` (`wl-copy`) | Clipboard copy helper |
| `python3`, `python3-gobject` | HTML cleanup, OTP extraction & KDE Connect D-Bus fallback |
| [KDE Connect](https://kdeconnect.kde.org/) *(optional)* | Phone notifications & inline replies |
| [nm-applet](https://wiki.archlinux.org/title/NetworkManager) | Network manager tray applet |
| [blueman](https://wiki.archlinux.org/title/Blueman) | Bluetooth manager |
| [PipeWire](https://wiki.archlinux.org/title/PipeWire) / [PulseAudio](https://wiki.archlinux.org/title/PulseAudio) | Audio controls |
| JetBrainsMono Nerd Font | Icons and glyphs |

---

## Installation

1. **Clone and link into `~/.config/waybar/themes/bolt`:**
   ```bash
   git clone https://github.com/pranavsomawar17/bolt-waybar.git ~/Projects/bolt-waybar
   cd ~/Projects/bolt-waybar
   ./install.sh
   ```
   To also install the SwayNC config & Glass-compatible inline-reply styling (backs up existing `~/.config/swaync/` files and preserves ML4W's `themes/glass` look if present):
   ```bash
   ./install.sh --with-swaync
   ```
   *(Important: Waybar expects the theme at `~/.config/waybar/themes/bolt` because `config.jsonc` loads modules from `~/.config/waybar/themes/bolt/modules/*.jsonc`.)*

2. **Activate the theme:**
   * Press **`SUPER + CTRL + T`** to open the ML4W Waybar theme switcher and select **Bolt**.
   * Or reload Waybar manually with **`SUPER + SHIFT + B`** (or `~/.config/waybar/launch.sh`).

---

## Module Interactions

| Module | Interaction | Action |
| --- | --- | --- |
| **Clock / Calendar** | Hover | Simple 1-month calendar |
|  | Left click | Toggle full date format on bar |
| **Workspaces** | Left click / Scroll | Switch between Pac-Man workspaces |
| **Network** | Left / Right click | Show / hide `nm-applet` in tray |
| **Bluetooth** | Left / Right click | Open `blueman-manager` / Toggle Bluetooth power |
| **SwayNC (`󰂚`)** | Left click | Open/close notification panel |
|  | Right click | Toggle Do Not Disturb |
|  | Middle click | Manually copy latest notification message (`wl-copy`) |
| **Power Profiles** | Left click | Cycle Power Saver / Balanced / Performance |
| **Power Menu (`⏻`)** | Left click | Open ML4W power menu |

---

## Customization

* **Colors:** Edit `tokens/colors.css` or link it with `matugen` to adapt automatically to your wallpaper.
* **Modules:** Enable, disable, or reorder modules in `config.jsonc` and `config` under `modules-left`, `modules-center`, and `modules-right`.

---

## Acknowledgments

* **[Waybar](https://github.com/Alexays/Waybar)** — Created by Alexays.
* Based on the **Athena** Waybar structure by Muhammad Haikal Hakim, customized into **Bolt** for ML4W Hyprland by [Pranav Somawar](https://github.com/pranavsomawar17).
