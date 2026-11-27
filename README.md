# Bolt Waybar Theme (ML4W Hyprland)

A clean, dark-pill Waybar theme customized for **ML4W Hyprland**, featuring Pac-Man workspace indicators, SwayNC notification center integration, a unified hardware drawer, and a dedicated power menu button.

---

### Structure

```text
bolt/
├── config.jsonc                     # Entry point, loads all modules
├── config.sh                        # Theme metadata for ML4W theme switcher
├── style.css                        # Main stylesheet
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
    ├── colors.css                   # Edit theme colors here
    ├── batt-clock.css
    ├── slider.css
    ├── state.css
    ├── widget.css
    └── workspace.css
```

---

### Dependencies

| Package | Purpose |
| --- | --- |
| [Waybar](https://github.com/Alexays/Waybar) | Status bar |
| [SwayNC](https://github.com/ErikReider/SwayNotificationCenter) | Notification center |
| [nm-applet](https://wiki.archlinux.org/title/NetworkManager) | Network manager tray applet |
| [blueman](https://wiki.archlinux.org/title/Blueman) | Bluetooth manager |
| [PipeWire](https://wiki.archlinux.org/title/PipeWire) / [PulseAudio](https://wiki.archlinux.org/title/PulseAudio) | Audio controls |
| JetBrainsMono Nerd Font | Icons and glyphs |

---

### Installation

1. Clone or extract this theme into your ML4W Waybar themes directory as `bolt`:
   ```bash
   git clone https://github.com/<your-username>/bolt-waybar.git ~/.config/waybar/themes/bolt
   ```
2. Switch to **Bolt** using the ML4W Waybar theme switcher (`SUPER + CTRL + T`) or reload Waybar (`SUPER + SHIFT + B`).

---

### Modules

| Module | Interaction | Action |
| --- | --- | --- |
| Workspaces | Click / Scroll | Switch between Pac-Man workspaces |
| Network | Left click | Show `nm-applet` in tray |
| | Right click | Hide `nm-applet` in tray |
| Bluetooth | Left click | Open `blueman-manager` |
| | Right click | Toggle Bluetooth power |
| SwayNC | Left click | Open/close notification panel |
| | Right click | Toggle Do Not Disturb |
| Power Profiles | Click | Cycle Saver / Balanced / Performance |
| Power Menu (`⏻`) | Left click | Open ML4W power menu |

---

### Colors

Edit `tokens/colors.css` to customize the palette or connect it to your `matugen` wallpaper colors.

---

## Acknowledgments
* **[Waybar](https://github.com/Alexays/Waybar)** — Created by Alexays.
* Based on the **Athena** Waybar structure by Muhammad Haikal Hakim, customized into **Bolt** for ML4W Hyprland.
