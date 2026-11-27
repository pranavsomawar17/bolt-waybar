# Bolt Waybar Theme (ML4W Hyprland)

A clean, dark-pill Waybar theme customized for **ML4W Hyprland**, featuring Pac-Man workspace indicators, SwayNC notification center integration, an expandable hardware drawer, a dedicated power menu button, and native ML4W theme switcher support.

![Waybar Preview](waybar.jpg)

### Full Desktop Preview
![Full Desktop Preview](full_preview.jpg)

---

## Features
- **Native ML4W Theme Switcher Support:** Structured with a `config` symlink and `default/` variant folder so it appears automatically in `SUPER + CTRL + T` without modifying `themeswitcher.sh`.
- **Pac-Man Workspaces:** Custom workspace indicators (`workspace.jsonc` & `workspace.css`) with smooth active transitions.
- **SwayNC Integration:** Notification bell icon with unread badges and Do Not Disturb toggles (`tray-notif.jsonc`).
- **Dedicated Power Button:** One-click ML4W power menu (`⏻`) styled in a matching dark pill (`power.jsonc`).
- **Expandable Hardware Drawer:** Compact group for CPU, RAM, and disk usage (`groups.jsonc`).
- **Matugen-Ready Colors:** Modular CSS tokens under `tokens/` (`colors.css`) for easy theming.

---

## Directory Structure

```text
bolt/
├── config                           # Symlink to config.jsonc (for ML4W launch.sh)
├── config.jsonc                     # Entry point, loads all modules
├── config.sh                        # Theme metadata
├── style.css                        # Main stylesheet
├── waybar.jpg                       # Waybar banner screenshot
├── full_preview.jpg                 # Full desktop screenshot
├── default/                         # ML4W theme switcher variant folder
│   ├── config.sh                    # Theme display name ("Bolt")
│   └── style.css                    # Imports ../style.css
├── modules/
│   ├── audio.jsonc
│   ├── battery.jsonc
│   ├── clock.jsonc
│   ├── connections.jsonc
│   ├── distro.jsonc
│   ├── groups.jsonc                 # Drawer grouping
│   ├── idle-ihibitor.jsonc
│   ├── ml4w-glass.jsonc
│   ├── power.jsonc                  # Dedicated power menu button
│   ├── power-profiles-daemon.jsonc
│   ├── storage.jsonc
│   ├── system.jsonc
│   ├── tray-notif.jsonc             # Tray + SwayNC
│   └── workspace.jsonc              # Pac-Man workspaces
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
| [nm-applet](https://wiki.archlinux.org/title/NetworkManager) | Network manager tray applet |
| [blueman](https://wiki.archlinux.org/title/Blueman) | Bluetooth manager |
| [PipeWire](https://wiki.archlinux.org/title/PipeWire) / [PulseAudio](https://wiki.archlinux.org/title/PulseAudio) | Audio controls |
| JetBrainsMono Nerd Font | Icons and glyphs |

---

## Installation

1. **Clone the repository directly into your ML4W Waybar themes directory as `bolt`:**
```bash
git clone [https://github.com/pranavsomawar17/bolt-waybar.git](https://github.com/pranavsomawar17/bolt-waybar.git) ~/.config/waybar/themes/bolt

```


*(Important: The target folder must be named `bolt` because `config.jsonc` loads modules from `~/.config/waybar/themes/bolt/modules/*.jsonc`.)*
2. **Activate the theme:**
* Press **`SUPER + CTRL + T`** to open the ML4W Waybar theme switcher and select **Bolt**.
* Or reload Waybar manually with **`SUPER + SHIFT + B`** (or `~/.config/waybar/launch.sh`).



---

## Module Interactions

| Module | Interaction | Action |
| --- | --- | --- |
| **Workspaces** | Left click / Scroll | Switch between Pac-Man workspaces |
| **Network** | Left click | Show `nm-applet` in tray |
|  | Right click | Hide `nm-applet` in tray |
| **Bluetooth** | Left click | Open `blueman-manager` |
|  | Right click | Toggle Bluetooth power |
| **SwayNC** | Left click | Open/close notification panel |
|  | Right click | Toggle Do Not Disturb |
| **Power Profiles** | Left click | Cycle Power Saver / Balanced / Performance |
| **Power Menu (`⏻`)** | Left click | Open ML4W power menu |

---

## Customization

* **Colors:** Edit `tokens/colors.css` or link it with `matugen` to adapt automatically to your wallpaper.
* **Modules:** Enable, disable, or reorder modules in `config.jsonc` under `modules-left`, `modules-center`, and `modules-right`.

---

## Acknowledgments

* **[Waybar](https://github.com/Alexays/Waybar)** — Created by Alexays.
* Based on the **Athena** Waybar structure by Muhammad Haikal Hakim, customized into **Bolt** for ML4W Hyprland by [Pranav Somawar](https://www.google.com/search?q=https://github.com/pranavsomawar17).
