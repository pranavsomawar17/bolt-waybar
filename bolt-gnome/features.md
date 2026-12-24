# Bolt GNOME Extension — Features & Status

A GNOME-native extension (GNOME Shell 51) in `bolt-gnome/` that restyles and reorganizes GNOME Shell's existing `Main.panel` into Bolt's Waybar-style floating pill top bar (without spawning a second bar) while adding smart notification actions and compact messages.

## Top Bar Replacement (`Main.panel`)

- [x] **Single Native Bar (No Second Bar):** Replaces/restyles GNOME Shell's existing `Main.panel` in-place and restores all stock widgets, parents, clock text, and gestures cleanly on disable.
- [x] **Bolt Waybar Floating Pill Look:** Transparent `#panel` background with dark `#111113` rounded (`14px`) pills, subtle hairline border (`rgba(255,255,255,0.08)`), `#222226` hover state, and consistent spacing across normal desktop and Overview modes.
- [x] **Top-Left App Launcher Icon (`bolt-appmenu`):** Native `view-app-grid-symbolic` dark pill at left index `0` (`Left-click`: Applications Grid, `Right-click`: Activities Overview).
- [x] **Left Clock & Calendar Pill (`dateMenu`):** Reparented into the left box alongside the launcher with clock icon and Bolt `HH:MM | Day, DD Mon` (or 12h) formatting, native GNOME Calendar & Notifications popover on left-click, middle-click copy latest notification, and right-click Do Not Disturb toggle.
- [x] **Left Active App Name Pill (`bolt-window-title`):** Displays the focused application's icon and name beside the clock pill (falling back to `Desktop` when empty, with `App name`, `App name · Title`, or `Window title` options in Preferences).
- [x] **Center Pac-Man & Ghosts Workspaces Capsule (`bolt-workspaces`):** Centered dark capsule highlighting the active workspace with Bolt's Pac-Man icon (`bolt-pacman-symbolic.svg`) + running app icons inside a cyan (`#88d1ec` / `#003544`) pill, lavender ghost icons (`background-app-ghost-symbolic`) for occupied workspaces, and subtle dots for empty ones — supporting click-to-switch, scroll-to-switch, and right-click Overview toggle.
- [x] **Right Modular System Pills (`quickSettings`):** Keeps GNOME's native Quick Settings functionality while styling each visible indicator (`Volume`, `Network`, `Bluetooth`, green `Power/Battery`) as an individual floating dark pill.
- [x] **Right Notification Bell & Power Pills (`bolt-notifications`, `bolt-power`):** Dedicated unread/DND-aware notification bell pill and coral-pink (`#f38ba8`) power menu pill (`Lock`, `Suspend`, `Log Out`, `Restart`, `Power Off`).

## Notification Enhancements (`Main.messageTray` + `NotificationMessage`)

- [x] **Password / OTP Copy (`Copy <code>`):** Detects 4–8 digit verification/OTP/password codes (ignoring URLs, years, and phone numbers) and adds a one-click clipboard copy action button.
- [x] **Link Extraction (`↗ Open Link`):** Extracts `http://`/`https://` URLs from plain text, Markdown `[label](url)`, `<a href="...">`, and `www.` links, adding up to 2 clickable open-in-browser action buttons.
- [x] **Compact Long Notifications + Click-to-Expand:** Trims long notification bodies (`> 140` chars or `> 2` lines by default) to a compact preview (`… (Click to expand)`). Clicking the message expands the full text in-place instead of dismissing; clicking again collapses cleanly.
- [x] **Immediate Action Visibility:** Keeps `Copy` / `Open Link` buttons clickable on compact banners without hovering first (`show-actions-on-compact`).
- [x] **Full Text Preservation:** Middle-click copy, OTP detection, and link extraction always inspect the full uncompacted message even when the preview is shortened.

## Configuration & Tooling

- [x] **GSettings Schema & Preferences UI (`prefs.js`):** Libadwaita settings dialog (`gnome-extensions prefs bolt-gnome@pranavsomawar17.github.io`) with toggles for top-bar pills and notification behavior.
- [x] **Installer Script (`install.sh`):** Compiles schemas, installs via symlink/copy to `~/.local/share/gnome-shell/extensions/`, supports `--uninstall`, and enables the extension.
- [x] **Unit-Tested Pure Parsers (`lib/parsers.js`):** Verified with `gjs -m` for link extraction, OTP extraction, and compaction boundaries.

## Planned / Future Ideas

- [ ] **GNOME 47–50 Multi-Version Testing:** Verify compatibility on older GNOME releases in addition to GNOME Shell 51.
- [ ] **Custom Clock Format Setting:** Allow choosing between Waybar `HH:MM | Day, DD Mon` and stock GNOME date/time format directly in preferences.
