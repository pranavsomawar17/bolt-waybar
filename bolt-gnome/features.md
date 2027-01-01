# Bolt Top Bar — Features & Status

A Shell-native extension (**GNOME Shell 46–51**, UUID `bolt-topbar@pranavsomawar17.github.io`) in `bolt-gnome/` that restyles and reorganizes GNOME Shell's existing `Main.panel` into Bolt's customizable Waybar-style floating pill top bar (without spawning a second bar) while adding smart notification actions and compact messages.

## Top Bar Replacement (`Main.panel`)

- [x] **Single Native Bar (No Second Bar):** Replaces/restyles GNOME Shell's existing `Main.panel` in-place, coordinates cleanly with external panel-hiding extensions (such as Hide Top Bar), and restores all stock widgets, parents, clock text, inline styles, and gestures cleanly on disable.
- [x] **Live Dynamic CSS Customization:** Slider controls for bar thickness (`34–72 px`), vertical & horizontal panel padding, inner pill padding, pill spacing, Quick Settings icon gap, corner roundness (`0–28 px`), bar backdrop & pill opacity, border opacity, font size (`9–15 pt`), icon size (`12–24 px`), and accent highlight color (6 presets + full color picker with WCAG contrast text), loaded cleanly via `St.ThemeContext`.
- [x] **Top-Left App Launcher Icon (`bolt-appmenu`):** Native `view-app-grid-symbolic` dark pill (`Left-click`: Applications Grid, `Right-click`: Activities Overview), toggleable in preferences.
- [x] **Left Clock & Notifications Pill (`dateMenu`):** Reparented into the left box with selectable formats (`Waybar`, `Date first`, `Time only`, or `Stock GNOME`), optional clock icon, left-click Calendar & Notifications drawer, and toggleable middle-click copy & right-click Do Not Disturb shortcuts.
- [x] **Left Active App Pill (`bolt-window-title`):** Displays the focused application's icon and name beside the clock (`App name`, `App name · Title`, or `Window title`), configurable icon visibility, max character limit, and empty workspace behavior (`Show Desktop` or `Hide`).
- [x] **Center Workspaces Capsule (`bolt-workspaces`):** Centered workspace switcher supporting `Pac-Man & Ghosts` (custom `bolt-pacman-symbolic.svg` + `background-app-ghost-symbolic`), `Numbers`, or `Minimal Dots` styles, toggleable active app icons, click-to-switch, scroll-to-switch, file drag-hover switching, and right-click Overview toggle.
- [x] **Right Unified System & Power Pills (`quickSettings`, `bolt-power`):** Unified Quick Settings pill supporting `Percentage number only`, `Icon + Percentage`, or `Icon only` battery readout next to the toggleable coral-pink (`#f38ba8`) Power Menu pill.

## Notification Enhancements (`Main.messageTray` + `NotificationMessage`)

- [x] **Password / OTP Copy (`Copy <code>`):** Detects 4–8 digit verification/OTP/password codes (ignoring URLs, years, and phone numbers) and adds a one-click clipboard copy action button.
- [x] **Link Extraction (`↗ Open Link`):** Extracts `http://`/`https://` URLs from plain text, Markdown `[label](url)`, `<a href="...">`, and `www.` links, adding up to 2 clickable open-in-browser action buttons.
- [x] **Compact Long Notifications + Click-to-Expand:** Trims long notification bodies (`> 140` chars or `> 2` lines by default, configurable `60–400` chars and `1–6` lines) to a compact preview (`… (Click to expand)`). Clicking expands/collapses in place.
- [x] **Immediate Action Visibility:** Keeps `Copy` / `Open Link` buttons clickable on compact banners without hovering first (`show-actions-on-compact`).
- [x] **Live Notification Tester:** Built-in "Send test notification" action inside Preferences to preview OTP, link, and compact formatting immediately.

## Configuration & Tooling

- [x] **3-Tab Libadwaita Preferences UI (`prefs.js`):** Organized into **Appearance** (sliders for sizing, padding, radius, opacity, typography/icons, color picker), **Layout & Bar**, and **Notifications** pages with live test notification and reset-to-defaults support.
- [x] **Installer & E.G.O. Packager (`install.sh`):** Compiles schemas (`glib-compile-schemas --strict`), migrates legacy UUID installs, installs via symlink/copy to `~/.local/share/gnome-shell/extensions/`, builds clean `extensions.gnome.org` bundles via `--pack`, supports `--uninstall`, and enables the extension.
- [x] **E.G.O. Review Compliance:** Trademark-clean metadata (`Bolt Top Bar` / `bolt-topbar@pranavsomawar17.github.io`), explicit clipboard access declaration, bundled GPL-2.0-or-later `LICENSE`, strict `enable()`/`disable()` lifecycle cleanup, and clean `prefs.js` isolation.
- [x] **Multi-Version Manifest (`shell-version` 46–51):** Supports GNOME Shell `46`, `47`, `48`, `49`, `50`, and `51` cleanly (uses `captured-event` + `skip_taskbar` across releases).
- [x] **Unit-Tested Pure Parsers (`lib/parsers.js`):** Verified with `gjs -m` for link extraction, OTP extraction, compaction boundaries, clock patterns, dynamic CSS generation, and color contrast helpers.

## Planned / Future Ideas

- [ ] **Live VM Verification on GNOME 46–49:** Tested on GNOME 51 host; confirm visual layout across Fedora 41–43 (GNOME 47–49) VMs.
