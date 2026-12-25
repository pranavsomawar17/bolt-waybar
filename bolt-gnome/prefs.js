import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';
import {parseHexColor} from './lib/parsers.js';

const ACCENT_PRESETS = [
    {hex: '#88d1ec', name: 'Bolt Cyan'},
    {hex: '#3584e4', name: 'GNOME Blue'},
    {hex: '#c3c3eb', name: 'Lavender'},
    {hex: '#a6e3a1', name: 'Emerald'},
    {hex: '#f9e2af', name: 'Amber'},
    {hex: '#f38ba8', name: 'Coral'},
];

export default class BoltGnomePreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        const signalIds = [];
        window.set_default_size(640, 720);

        const display = Gdk.Display.get_default();
        const cssProvider = new Gtk.CssProvider();
        const swatchCss = ACCENT_PRESETS.map(
            (p, idx) => `.bolt-swatch-${idx} { background: ${p.hex}; min-width: 24px; min-height: 24px; padding: 0; border-radius: 999px; }`
        ).join('\n');
        cssProvider.load_from_string(`${swatchCss}\n.bolt-swatch-active { outline: 2px solid @accent_color; outline-offset: 2px; }`);
        if (display)
            Gtk.StyleContext.add_provider_for_display(display, cssProvider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);

        const watchSensitivity = (widget, depKeys) => {
            if (!depKeys.length)
                return;
            const sync = () => {
                widget.sensitive = depKeys.every(k => settings.get_boolean(k));
            };
            for (const depKey of depKeys)
                signalIds.push(settings.connect(`changed::${depKey}`, sync));
            sync();
        };

        const addSwitchRow = (group, key, title, subtitle, ...depKeys) => {
            const row = new Adw.SwitchRow({title, subtitle});
            group.add(row);
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            watchSensitivity(row, depKeys);
            return row;
        };

        const addSpinRow = (group, key, title, subtitle, lower, upper, step, ...depKeys) => {
            const row = new Adw.SpinRow({
                title,
                subtitle,
                adjustment: new Gtk.Adjustment({
                    lower,
                    upper,
                    step_increment: step,
                    page_increment: step * 2,
                }),
            });
            group.add(row);
            settings.bind(key, row, 'value', Gio.SettingsBindFlags.DEFAULT);
            watchSensitivity(row, depKeys);
            return row;
        };

        const addComboRow = (group, key, title, subtitle, entries, ...depKeys) => {
            const values = entries.map(e => e.value);
            const labels = entries.map(e => e.label);
            const row = new Adw.ComboRow({
                title,
                subtitle,
                model: Gtk.StringList.new(labels),
            });

            let syncing = false;
            const syncFromSettings = () => {
                syncing = true;
                try {
                    const idx = Math.max(0, values.indexOf(settings.get_string(key)));
                    if (row.get_selected() !== idx)
                        row.set_selected(idx);
                } finally {
                    syncing = false;
                }
            };

            row.connect('notify::selected', () => {
                if (syncing)
                    return;
                const idx = row.get_selected();
                if (idx >= 0 && idx < values.length)
                    settings.set_string(key, values[idx]);
            });
            signalIds.push(settings.connect(`changed::${key}`, syncFromSettings));
            syncFromSettings();

            group.add(row);
            watchSensitivity(row, depKeys);
            return row;
        };

        // === Page 1: Top Bar & Appearance ===
        const topBarPage = new Adw.PreferencesPage({
            title: 'Top Bar',
            icon_name: 'preferences-desktop-appearance-symbolic',
        });
        window.add(topBarPage);

        const appearanceGroup = new Adw.PreferencesGroup({
            title: 'Appearance & Sizing',
            description: 'Changes apply live to GNOME Shell’s existing top panel without creating a second bar.',
        });
        topBarPage.add(appearanceGroup);

        addSwitchRow(
            appearanceGroup,
            'enhance-top-bar',
            'Use Bolt floating pill top bar',
            'Transform the panel into Bolt’s Waybar-style layout and pill styling'
        );
        addSpinRow(
            appearanceGroup,
            'bar-height',
            'Bar thickness (px)',
            'Overall top panel height and proportional pill padding (default 52 px)',
            36, 68, 2,
            'enhance-top-bar'
        );
        addComboRow(
            appearanceGroup,
            'bar-transparency',
            'Bar background',
            'Choose how pills sit over your wallpaper',
            [
                {value: 'transparent', label: 'Transparent (Floating pills)'},
                {value: 'frosted', label: 'Frosted dark translucent'},
                {value: 'solid', label: 'Solid dark bar'},
            ],
            'enhance-top-bar'
        );
        addComboRow(
            appearanceGroup,
            'pill-style',
            'Pill corner shape',
            'Corner roundness for top bar pills and workspace capsule',
            [
                {value: 'rounded', label: 'Rounded (16px)'},
                {value: 'pill', label: 'Full capsule (999px)'},
                {value: 'sharp', label: 'Compact (8px)'},
            ],
            'enhance-top-bar'
        );

        const accentRow = new Adw.ActionRow({
            title: 'Accent highlight color',
            subtitle: 'Used for the active workspace pill, copy confirmation, and highlights',
            activatable: false,
        });
        const accentBox = new Gtk.Box({
            orientation: Gtk.Orientation.HORIZONTAL,
            spacing: 6,
            valign: Gtk.Align.CENTER,
        });
        const colorDialog = new Gtk.ColorDialog({
            title: 'Choose Bolt Accent Color',
            with_alpha: false,
        });
        const colorButton = new Gtk.ColorDialogButton({
            dialog: colorDialog,
            valign: Gtk.Align.CENTER,
            tooltip_text: 'Pick custom color',
        });

        const swatchButtons = ACCENT_PRESETS.map((preset, idx) => {
            const btn = new Gtk.Button({
                valign: Gtk.Align.CENTER,
                tooltip_text: preset.name,
                css_classes: ['circular', 'flat', `bolt-swatch-${idx}`],
            });
            btn.connect('clicked', () => settings.set_string('accent-color', preset.hex));
            accentBox.append(btn);
            return {btn, hex: preset.hex};
        });
        accentBox.append(colorButton);
        accentRow.add_suffix(accentBox);
        appearanceGroup.add(accentRow);
        watchSensitivity(accentRow, ['enhance-top-bar']);

        let syncingAccent = false;
        const syncAccentUi = () => {
            syncingAccent = true;
            try {
                const hex = parseHexColor(settings.get_string('accent-color'));
                const rgba = new Gdk.RGBA();
                if (rgba.parse(hex))
                    colorButton.set_rgba(rgba);
                for (const item of swatchButtons) {
                    if (item.hex === hex)
                        item.btn.add_css_class('bolt-swatch-active');
                    else
                        item.btn.remove_css_class('bolt-swatch-active');
                }
            } finally {
                syncingAccent = false;
            }
        };
        colorButton.connect('notify::rgba', () => {
            if (syncingAccent)
                return;
            const c = colorButton.get_rgba();
            const r = Math.round(c.red * 255).toString(16).padStart(2, '0');
            const g = Math.round(c.green * 255).toString(16).padStart(2, '0');
            const b = Math.round(c.blue * 255).toString(16).padStart(2, '0');
            settings.set_string('accent-color', `#${r}${g}${b}`);
        });
        signalIds.push(settings.connect('changed::accent-color', syncAccentUi));
        syncAccentUi();

        const leftGroup = new Adw.PreferencesGroup({
            title: 'Launcher & Clock',
        });
        topBarPage.add(leftGroup);

        addSwitchRow(
            leftGroup,
            'show-app-launcher',
            'Show top-left App Launcher pill',
            'Add the grid button for Applications Grid (left-click) and Overview (right-click)',
            'enhance-top-bar'
        );
        addComboRow(
            leftGroup,
            'clock-format-style',
            'Clock display format',
            'Respects GNOME 12h / 24h clock preference',
            [
                {value: 'waybar', label: 'Waybar (HH:MM | Day, Date)'},
                {value: 'date-time', label: 'Date first (Day, Date · HH:MM)'},
                {value: 'time-only', label: 'Time only'},
                {value: 'gnome', label: 'Stock GNOME clock text'},
            ],
            'enhance-top-bar'
        );
        addSwitchRow(
            leftGroup,
            'show-clock-icon',
            'Show clock icon',
            'Display the leading clock icon inside the date & time pill',
            'enhance-top-bar'
        );

        const activeAppGroup = new Adw.PreferencesGroup({
            title: 'Active App Pill',
        });
        topBarPage.add(activeAppGroup);

        addSwitchRow(
            activeAppGroup,
            'show-window-pill',
            'Show active app pill',
            'Display the currently focused app beside the clock on the left',
            'enhance-top-bar'
        );
        addComboRow(
            activeAppGroup,
            'window-pill-mode',
            'Active pill text format',
            'Choose how the focused application or window is labeled',
            [
                {value: 'app-name', label: 'App name'},
                {value: 'app-and-title', label: 'App name · Window title'},
                {value: 'window-title', label: 'Window title'},
            ],
            'enhance-top-bar',
            'show-window-pill'
        );
        addSwitchRow(
            activeAppGroup,
            'show-window-icon',
            'Show application icon',
            'Display the active application’s icon inside the pill',
            'enhance-top-bar',
            'show-window-pill'
        );
        addComboRow(
            activeAppGroup,
            'window-empty-behavior',
            'When no window is focused',
            'Choose whether empty workspaces display Desktop or hide the pill',
            [
                {value: 'desktop', label: 'Show “Desktop” pill'},
                {value: 'hide', label: 'Hide pill on empty workspace'},
            ],
            'enhance-top-bar',
            'show-window-pill'
        );
        addSpinRow(
            activeAppGroup,
            'window-max-chars',
            'Max label length (chars)',
            'Clip long app or window titles cleanly with an ellipsis',
            12, 60, 2,
            'enhance-top-bar',
            'show-window-pill'
        );

        // === Page 2: Workspaces & System ===
        const workspacePage = new Adw.PreferencesPage({
            title: 'Workspaces & System',
            icon_name: 'view-grid-symbolic',
        });
        window.add(workspacePage);

        const wsGroup = new Adw.PreferencesGroup({
            title: 'Center Workspaces Capsule',
            description: 'Replaces GNOME’s default Activities dots with an interactive workspace switcher.',
        });
        workspacePage.add(wsGroup);

        addSwitchRow(
            wsGroup,
            'show-workspace-capsule',
            'Show centered workspace capsule',
            'Display workspaces in the center of the panel',
            'enhance-top-bar'
        );
        addComboRow(
            wsGroup,
            'workspace-style',
            'Workspace indicator style',
            'Visual style for active, occupied, and empty workspaces',
            [
                {value: 'pacman', label: 'Pac-Man & Ghosts (Bolt)'},
                {value: 'numbers', label: 'Workspace numbers (1, 2, 3…)'},
                {value: 'dots', label: 'Minimal pill dots'},
            ],
            'enhance-top-bar',
            'show-workspace-capsule'
        );
        addSwitchRow(
            wsGroup,
            'workspace-show-app-icons',
            'Show running app icons in active pill',
            'Display app icons beside Pac-Man or the active workspace number',
            'enhance-top-bar',
            'show-workspace-capsule'
        );
        addSwitchRow(
            wsGroup,
            'workspace-scroll-switch',
            'Mouse wheel switches workspaces',
            'Scroll up or down over the center capsule to change workspaces',
            'enhance-top-bar',
            'show-workspace-capsule'
        );
        addSwitchRow(
            wsGroup,
            'hide-activities-button',
            'Hide default Activities pill',
            'Hide stock Activities dots even if centered workspace capsule is turned off',
            'enhance-top-bar'
        );

        const systemGroup = new Adw.PreferencesGroup({
            title: 'Right System & Power Pills',
        });
        workspacePage.add(systemGroup);

        addComboRow(
            systemGroup,
            'battery-display-mode',
            'Battery indicator format',
            'Show battery number, icon + number, or icon only inside the Quick Settings pill',
            [
                {value: 'number', label: 'Percentage number only (80%)'},
                {value: 'icon-and-number', label: 'Icon + Percentage'},
                {value: 'icon', label: 'Icon only'},
            ],
            'enhance-top-bar'
        );
        addSwitchRow(
            systemGroup,
            'show-power-pill',
            'Show dedicated power menu pill',
            'Display Lock, Suspend, Log Out, Restart, and Power Off on the far right',
            'enhance-top-bar'
        );

        const controlsGroup = new Adw.PreferencesGroup({
            title: 'Mouse Controls',
        });
        workspacePage.add(controlsGroup);

        controlsGroup.add(new Adw.ActionRow({
            title: 'App Launcher pill',
            subtitle: 'Left-click: Applications Grid   ·   Right-click: Activities Overview',
        }));
        controlsGroup.add(new Adw.ActionRow({
            title: 'Clock / Notifications pill',
            subtitle: 'Left-click: Calendar & Notifications   ·   Middle-click: Copy latest   ·   Right-click: Do Not Disturb',
        }));
        controlsGroup.add(new Adw.ActionRow({
            title: 'Workspaces capsule',
            subtitle: 'Left-click: Switch workspace (active toggles Overview)   ·   Scroll: Next/Prev   ·   Right-click: Overview',
        }));
        controlsGroup.add(new Adw.ActionRow({
            title: 'Power pill',
            subtitle: 'Left-click: Power menu   ·   Right-click: Power Off prompt',
        }));

        const maintenanceGroup = new Adw.PreferencesGroup({
            title: 'Reset',
        });
        workspacePage.add(maintenanceGroup);

        const resetRow = new Adw.ActionRow({
            title: 'Reset all Bolt GNOME settings',
            subtitle: 'Restore every appearance, workspace, and notification preference to defaults',
        });
        const resetBtn = new Gtk.Button({
            label: 'Reset',
            valign: Gtk.Align.CENTER,
            css_classes: ['destructive-action'],
        });
        resetBtn.connect('clicked', () => {
            for (const key of settings.settings_schema.list_keys())
                settings.reset(key);
            window.add_toast(new Adw.Toast({title: 'All Bolt GNOME settings reset to defaults'}));
        });
        resetRow.add_suffix(resetBtn);
        maintenanceGroup.add(resetRow);

        // === Page 3: Notifications ===
        const notifPage = new Adw.PreferencesPage({
            title: 'Notifications',
            icon_name: 'preferences-system-notifications-symbolic',
        });
        window.add(notifPage);

        const notifActionsGroup = new Adw.PreferencesGroup({
            title: 'Smart Action Buttons',
            description: 'Enhances GNOME Shell’s native notification banners and tray cards.',
        });
        notifPage.add(notifActionsGroup);

        addSwitchRow(
            notifActionsGroup,
            'enable-otp-action',
            'Add Copy button for OTP & password codes',
            'Detects 4–8 digit verification codes and temporary passwords for one-click clipboard copy'
        );
        addSwitchRow(
            notifActionsGroup,
            'enable-link-action',
            'Add Open Link buttons',
            'Extracts HTTP/HTTPS, Markdown, HTML anchor, and www links into clickable buttons'
        );
        addSwitchRow(
            notifActionsGroup,
            'show-actions-on-compact',
            'Always show quick action buttons',
            'Keep Copy and Open Link buttons immediately clickable without hovering or expanding first'
        );

        const notifCompactGroup = new Adw.PreferencesGroup({
            title: 'Compact Long Messages',
        });
        notifPage.add(notifCompactGroup);

        addSwitchRow(
            notifCompactGroup,
            'compact-long-notifications',
            'Compact long notifications',
            'Shorten long notification bodies to a compact summary until clicked to expand in place'
        );
        addSpinRow(
            notifCompactGroup,
            'compact-max-chars',
            'Compact character threshold',
            'Compact notification bodies longer than this many characters (default 140)',
            60, 400, 10,
            'compact-long-notifications'
        );

        const notifClockGroup = new Adw.PreferencesGroup({
            title: 'Clock Notification Shortcuts',
        });
        notifPage.add(notifClockGroup);

        addSwitchRow(
            notifClockGroup,
            'clock-middle-click-copy',
            'Middle-click clock copies latest notification',
            'Copies full uncompacted title and body of the newest notification to clipboard',
            'enhance-top-bar'
        );
        addSwitchRow(
            notifClockGroup,
            'clock-right-click-dnd',
            'Right-click clock toggles Do Not Disturb',
            'Toggles org.gnome.desktop.notifications show-banners and tints the clock icon when muted',
            'enhance-top-bar'
        );

        const testGroup = new Adw.PreferencesGroup({
            title: 'Try It Out',
        });
        notifPage.add(testGroup);

        const testRow = new Adw.ActionRow({
            title: 'Send test notification',
            subtitle: 'Preview OTP copy, Open Link, and click-to-expand compact formatting live',
        });
        const testBtn = new Gtk.Button({
            label: 'Send',
            valign: Gtk.Align.CENTER,
            css_classes: ['suggested-action'],
        });
        testBtn.connect('clicked', () => {
            try {
                const body = 'Your verification code is 482910. Review recent session details at https://github.com/pranavsomawar17/bolt-waybar and verify all active devices on your account before dismissing this alert.';
                Gio.DBus.session.call(
                    'org.freedesktop.Notifications',
                    '/org/freedesktop/Notifications',
                    'org.freedesktop.Notifications',
                    'Notify',
                    new GLib.Variant('(susssasa{sv}i)', [
                        'Bolt GNOME',
                        0,
                        'preferences-system-notifications-symbolic',
                        'Bolt Security Test',
                        body,
                        [],
                        {},
                        -1,
                    ]),
                    null,
                    Gio.DBusCallFlags.NONE,
                    -1,
                    null,
                    null
                );
                window.add_toast(new Adw.Toast({title: 'Test notification sent'}));
            } catch (e) {
                window.add_toast(new Adw.Toast({title: `Failed to send test: ${e.message}`}));
            }
        });
        testRow.add_suffix(testBtn);
        testGroup.add(testRow);

        window.connect('destroy', () => {
            for (const id of signalIds)
                settings.disconnect(id);
            signalIds.length = 0;
            if (display)
                Gtk.StyleContext.remove_provider_for_display(display, cssProvider);
        });
    }
}
