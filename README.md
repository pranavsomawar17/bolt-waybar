# Bolt Waybar Theme (ML4W Hyprland)

A clean, dark-pill Waybar theme customized for **ML4W Hyprland**, featuring a system-themed 1-month hover calendar, Pac-Man workspace indicators, SwayNC notification center integration with KDE Connect inline replies & OTP/manual copy, an expandable hardware drawer, a dedicated power menu button, and native ML4W theme switcher support.

![Waybar Preview](waybar.jpg)

### Full Desktop Preview
![Full Desktop Preview](full_preview.jpg)

---

## Features
- **Top-Left Application Launcher (`modules/appmenu.jsonc` + `scripts/app-launcher.sh`):** Simple `󰀻` pill icon at the top-left of Waybar that opens your configured ML4W launcher (`walker` / `rofi`, with `wofi` / `fuzzel` fallback) on left-click and Hyprland keybindings on right-click.
- **System-Themed 1-Month Hover Calendar (`modules/clock.jsonc` + `scripts/clock-calendar.py`):** Combined time & date pill (`󰥔 HH:MM | Day, DD Mon`) with a simple 1-month hover view styled directly from your live system Matugen colors (`~/.config/waybar/colors.css`) and a solid `@primary`/`@on_primary` highlight box on today's date.
- **SwayNC Link Extraction, AI Agent Actions & KDE Connect (`swaync/` + `scripts/swaync-enhancer.py` + `scripts/swaync-copy.sh`):**
  - **Open Link Action:** Automatically extracts HTTP/HTTPS links (plain URLs, Markdown links, `<a href="...">` tags) from incoming notifications and adds clickable `↗ Open Link` buttons right on the popup and Control Center card (preserving original actions like inline-reply).
  - **Antigravity & AI Agent Controls:** Detects notifications from Antigravity, Cursor, Claude Code, Codex, OpenCode, Gemini CLI, and terminal approval prompts, adding **`✓ Accept`** and **`✕ Reject`** buttons plus click-to-focus on the popup. Works with native callback hints/FIFOs, the included `scripts/bolt-agent-notify.py` hook CLI, or Hyprland focus + `wtype` keystrokes (`Alt+Enter` / `Alt+Shift+Enter` for Antigravity diffs, `Return` / `Escape` for CLI agents; customizable in `swaync/agents.json`).
  - **Inline Reply:** Enables `"notification-inline-replies": true` with Glass-matched `.inline-reply` styling so you can reply to KDE Connect notifications directly from floating popups or the bell panel.
  - **OTP / Code Copy & Manual Copy:** Enables `"notification-2fa-action": true` (so clickable `COPY "..."` buttons appear directly on OTP/code notifications) plus manual message/code/link actions via `swaync-copy.sh` (`--copy`, `--copy-code`, `--open-link`).
  - **Single-Row Quick Toggles:** Keeps the Control Center quick-button grid strictly to **Wi-Fi, Bluetooth, Audio Mute, and Lock** in a single row.
  - **Preserves ML4W Glass Look:** `install.sh --with-swaync` keeps your existing `~/.config/swaync/themes/glass/` look intact and overlays `bolt-actions.css`.
- **Native ML4W Theme Switcher Support:** Structured with `config` and `default/` variant folder so it appears automatically in `SUPER + CTRL + T` without modifying `themeswitcher.sh`.
- **Pac-Man Workspaces:** Custom workspace indicators (`workspace.jsonc` & `workspace.css`) with smooth active transitions.
- **Expandable Hardware Drawer:** Compact group for CPU, RAM, and disk usage (`modules/ml4w-glass.jsonc`).
- **Dedicated Power Button:** One-click ML4W power menu (`⏻`) styled in a matching dark pill (`power.jsonc`).
- **Matugen-Ready Colors:** Reads `tokens/colors.css` and automatically hooks live `~/.config/waybar/colors.css` via `install.sh` (`default/style-custom.css`).

---

## Directory Structure

```text
bolt-waybar/
├── .gitignore
├── config                           # Entry config (for ML4W launch.sh)
├── config.jsonc                     # Entry point, loads all modules
├── config.sh                        # Theme metadata
├── install.sh                       # Links theme, live colors & optional SwayNC config
├── style.css                        # Main stylesheet
├── waybar.jpg                       # Waybar banner screenshot
├── full_preview.jpg                 # Full desktop screenshot
├── default/                         # ML4W theme switcher variant folder
│   ├── config.sh                    # Theme display name ("Bolt")
│   └── style.css                    # Imports ../style.css
├── modules/
│   ├── appmenu.jsonc                # Top-left application launcher icon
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
│   ├── app-launcher.sh              # ML4W / Wayland app launcher wrapper
│   ├── bolt-agent-notify.py         # Interactive Accept/Reject notification & hook CLI
│   ├── clock-calendar.py            # Simple system-colored 1-month hover calendar
│   ├── swaync-copy.sh               # Notification save/copy/open-link helper
│   ├── swaync-enhancer.py           # Link extraction & AI agent action daemon
│   ├── swaync-waybar.sh             # Starts enhancer daemon + swaync-client -swb
│   └── workspaces-dnd.py            # Layer-shell DnD workspaces overlay
├── swaync/                          # SwayNC config, agent profiles & CSS overlay
│   ├── agents.json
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
| `python3`, `python3-gobject` | HTML cleanup, OTP/link extraction, enhancer daemon & KDE Connect D-Bus fallback |
| `wtype` | Sends Accept / Reject shortcuts to Antigravity or terminal agent windows |
| `xdg-utils` (`xdg-open`) | Opens extracted notification links in your default browser |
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
   To also install the SwayNC config & Glass-compatible inline-reply / copy-button styling (backs up existing `~/.config/swaync/` files and preserves ML4W's `themes/glass` look if present):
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
| **App Launcher (`󰀻`)** | Left / Right click | Open application launcher (`walker` / `rofi`) / Show keybindings |
| **Clock / Calendar** | Hover | Simple system-colored 1-month calendar |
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

* **Colors:** Edit `tokens/colors.css` or let `install.sh` hook `~/.config/waybar/colors.css` automatically so `matugen` wallpaper updates theme your bar and calendar.
* **Modules:** Enable, disable, or reorder modules in `config.jsonc` and `config` under `modules-left`, `modules-center`, and `modules-right`.
* **AI Agent Notification Profiles:** Edit `swaync/agents.json` (or place overrides at `~/.config/swaync/agents.json`) to customize agent matching, `Accept` / `Reject` shortcuts, or `return_focus_after_action`.
* **Antigravity `PreToolUse` Hook (for running/blocking commands directly from notifications):** Native `notify-send` alerts from Antigravity cannot submit webview command prompts on their own; to approve (`allow`) or reject (`deny`) `run_command` directly from notification popups when Antigravity is unfocused, run:
  ```bash
  ./install.sh --with-swaync --with-antigravity-hook
  ```
  (Or add manually to `~/.gemini/config/hooks.json`:)
  ```json
  {
    "bolt-notify-approval": {
      "PreToolUse": [
        {
          "matcher": "run_command",
          "hooks": [
            {
              "type": "command",
              "command": "~/.config/waybar/themes/bolt/scripts/bolt-agent-notify.py --hook antigravity --only-unfocused",
              "timeout": 60
            }
          ]
        }
      ]
    }
  }
  ```

---

## Acknowledgments

* **[Waybar](https://github.com/Alexays/Waybar)** — Created by Alexays.
* Based on the **Athena** Waybar structure by Muhammad Haikal Hakim, customized into **Bolt** for ML4W Hyprland by [Pranav Somawar](https://github.com/pranavsomawar17).
