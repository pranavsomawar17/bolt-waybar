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

export default class BoltTopBarPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        const signalIds = [];
        window.set_default_size(680, 760);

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

        const addSliderRow = (group, key, title, subtitle, lower, upper, step, unit = '', ...depKeys) => {
            const row = new Adw.ActionRow({
                title,
                subtitle,
                activatable: false,
            });

            const box = new Gtk.Box({
                orientation: Gtk.Orientation.HORIZONTAL,
                spacing: 10,
                valign: Gtk.Align.CENTER,
            });

            const adjustment = new Gtk.Adjustment({
                value: settings.get_int(key),
                lower,
                upper,
                step_increment: step,
                page_increment: step * 2,
            });

            const scale = new Gtk.Scale({
                orientation: Gtk.Orientation.HORIZONTAL,
                adjustment,
                draw_value: false,
                digits: 0,
                round_digits: 0,
                width_request: 170,
                valign: Gtk.Align.CENTER,
            });

            const formatValue = val => unit ? `${Math.round(val)} ${unit}` : `${Math.round(val)}`;
            const valueLabel = new Gtk.Label({
                label: formatValue(settings.get_int(key)),
                width_chars: 7,
                xalign: 1.0,
                valign: Gtk.Align.CENTER,
                css_classes: ['numeric', 'dim-label'],
            });

            let syncing = false;
            const syncFromSettings = () => {
                syncing = true;
                try {
                    const val = settings.get_int(key);
                    if (Math.round(adjustment.get_value()) !== val)
                        adjustment.set_value(val);
                    valueLabel.set_label(formatValue(val));
                } finally {
                    syncing = false;
                }
            };

            adjustment.connect('value-changed', () => {
                const snapped = Math.round(adjustment.get_value() / step) * step;
                valueLabel.set_label(formatValue(snapped));
                if (!syncing && settings.get_int(key) !== snapped)
                    settings.set_int(key, snapped);
            });
            signalIds.push(settings.connect(`changed::${key}`, syncFromSettings));

            box.append(scale);
            box.append(valueLabel);
            row.add_suffix(box);
            group.add(row);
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

        // === Page 1: Appearance ===
        const appearancePage = new Adw.PreferencesPage({
            title: 'Appearance',
            icon_name: 'preferences-desktop-appearance-symbolic',
        });
        window.add(appearancePage);

        const brandGroup = new Adw.PreferencesGroup();
        const brandRow = new Adw.ActionRow({
            title: 'Bolt Top Bar',
            subtitle: 'Floating pill layout, Pac-Bolt workspaces, and smart notifications',
            activatable: false,
        });
        const logoPath = GLib.build_filenamev([this.path, 'icons', 'pac-bolt-icon.png']);
        if (GLib.file_test(logoPath, GLib.FileTest.EXISTS)) {
            const logo = Gtk.Image.new_from_file(logoPath);
            logo.set_pixel_size(40);
            logo.set_valign(Gtk.Align.CENTER);
            brandRow.add_prefix(logo);
        }
        brandGroup.add(brandRow);
        appearancePage.add(brandGroup);

        const geometryGroup = new Adw.PreferencesGroup({
            title: 'Bar Size, Padding & Spacing',
            description: 'Every slider updates GNOME Shell’s existing top bar live without restarting.',
        });
        appearancePage.add(geometryGroup);

        addSwitchRow(
            geometryGroup,
            'enhance-top-bar',
            'Use Bolt floating pill top bar',
            'Restyle GNOME Shell’s single top panel with floating pills and live customizations'
        );
        addSliderRow(
            geometryGroup,
            'bar-height',
            'Bar height',
            'Overall top panel thickness in pixels',
            34, 72, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            geometryGroup,
            'bar-padding-v',
            'Top & bottom bar padding',
            'Space between pills and the top/bottom panel edges',
            0, 14, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            geometryGroup,
            'bar-padding-h',
            'Left & right edge padding',
            'Margin between outer pills and the screen edges',
            0, 32, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            geometryGroup,
            'pill-padding-h',
            'Inner pill horizontal padding',
            'Horizontal breathing room inside every pill',
            4, 28, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            geometryGroup,
            'pill-spacing',
            'Gap between pills',
            'Horizontal separation between panel pills',
            0, 20, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            geometryGroup,
            'qs-item-spacing',
            'System pill icon spacing',
            'Spacing between icons inside the right Quick Settings pill',
            4, 22, 1, 'px',
            'enhance-top-bar'
        );

        const surfaceGroup = new Adw.PreferencesGroup({
            title: 'Corner Roundness, Opacity & Color',
        });
        appearancePage.add(surfaceGroup);

        addSliderRow(
            surfaceGroup,
            'pill-radius',
            'Corner roundness',
            '0 px = square corners · 16 px = Bolt default · 28 px = full capsule',
            0, 28, 1, 'px',
            'enhance-top-bar'
        );
        addSliderRow(
            surfaceGroup,
            'bar-bg-opacity',
            'Bar backdrop opacity',
            '0% = transparent floating pills · 100% = solid dark panel',
            0, 100, 5, '%',
            'enhance-top-bar'
        );
        addSliderRow(
            surfaceGroup,
            'pill-opacity',
            'Pill background opacity',
            'Transparency of the charcoal #111113 pill surfaces',
            25, 100, 5, '%',
            'enhance-top-bar'
        );
        addSliderRow(
            surfaceGroup,
            'pill-border-opacity',
            'Pill border opacity',
            'Hairline outline intensity around pills (0% hides borders)',
            0, 40, 2, '%',
            'enhance-top-bar'
        );

        const accentRow = new Adw.ActionRow({
            title: 'Accent highlight color',
            subtitle: 'Active workspace pill, hover tint, and copy confirmation highlight',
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
        surfaceGroup.add(accentRow);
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

        const typoGroup = new Adw.PreferencesGroup({
            title: 'Typography & Icons',
        });
        appearancePage.add(typoGroup);

        addSliderRow(
            typoGroup,
            'font-size',
            'Font size',
            'Panel text size for clock, active app, numbers, and battery',
            9, 15, 1, 'pt',
            'enhance-top-bar'
        );
        addSliderRow(
            typoGroup,
            'icon-size',
            'Icon size',
            'Panel icon size for launcher, clock, Pac-Man/ghosts, status, and power',
            12, 24, 1, 'px',
            'enhance-top-bar'
        );

        // === Page 2: Layout & Modules ===
        const layoutPage = new Adw.PreferencesPage({
            title: 'Layout & Bar',
            icon_name: 'view-grid-symbolic',
        });
        window.add(layoutPage);

        const leftGroup = new Adw.PreferencesGroup({
            title: 'Left: Launcher & Clock',
        });
        layoutPage.add(leftGroup);

        addSwitchRow(
            leftGroup,
            'show-app-launcher',
            'Show top-left App Launcher pill',
            'Left-click opens Applications Grid · Right-click toggles Overview',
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
            title: 'Left: Active App Pill',
        });
        layoutPage.add(activeAppGroup);

        addSwitchRow(
            activeAppGroup,
            'show-window-pill',
            'Show active app pill',
            'Display the focused application beside the clock',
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
            'Behavior on an empty workspace with no active window',
            [
                {value: 'desktop', label: 'Show “Desktop” pill'},
                {value: 'hide', label: 'Hide pill on empty workspace'},
            ],
            'enhance-top-bar',
            'show-window-pill'
        );
        addSliderRow(
            activeAppGroup,
            'window-max-chars',
            'Max label length',
            'Ellipsize long app or window titles beyond this character count',
            12, 60, 2, 'ch',
            'enhance-top-bar',
            'show-window-pill'
        );

        const wsGroup = new Adw.PreferencesGroup({
            title: 'Center: Workspaces Capsule',
        });
        layoutPage.add(wsGroup);

        addSwitchRow(
            wsGroup,
            'show-workspace-capsule',
            'Show centered workspace capsule',
            'Display interactive workspace switcher in the center of the panel',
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
            'Scroll up or down over the center capsule to switch workspaces',
            'enhance-top-bar',
            'show-workspace-capsule'
        );
        addSwitchRow(
            wsGroup,
            'workspace-dnd-switch',
            'Drag file hover switches workspaces',
            'Hold a dragged file over a workspace indicator to switch to that workspace',
            'enhance-top-bar',
            'show-workspace-capsule'
        );
        addSwitchRow(
            wsGroup,
            'hide-activities-button',
            'Hide default Activities pill',
            'Hide stock Activities dots even if centered workspace capsule is off',
            'enhance-top-bar'
        );

        const systemGroup = new Adw.PreferencesGroup({
            title: 'Right: System & Power Pills',
        });
        layoutPage.add(systemGroup);

        addComboRow(
            systemGroup,
            'battery-display-mode',
            'Battery indicator format',
            'How battery status renders inside the unified Quick Settings pill',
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
            'Display Lock, Suspend, Log Out, Restart, and Power Off at the far right',
            'enhance-top-bar'
        );

        const maintenanceGroup = new Adw.PreferencesGroup({
            title: 'Reset',
        });
        layoutPage.add(maintenanceGroup);

        const resetRow = new Adw.ActionRow({
            title: 'Reset all Bolt Top Bar settings',
            subtitle: 'Restore padding, roundness, opacity, layout, and notification defaults',
        });
        const resetBtn = new Gtk.Button({
            label: 'Reset',
            valign: Gtk.Align.CENTER,
            css_classes: ['destructive-action'],
        });
        resetBtn.connect('clicked', () => {
            for (const key of settings.settings_schema.list_keys())
                settings.reset(key);
            window.add_toast(new Adw.Toast({title: 'All Bolt Top Bar settings reset to defaults'}));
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
        addSpinRow(
            notifActionsGroup,
            'max-link-buttons',
            'Max Open Link buttons',
            'Limit how many link buttons can be added to a single notification (1–2)',
            1, 2, 1,
            'enable-link-action'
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
        addSliderRow(
            notifCompactGroup,
            'compact-max-chars',
            'Compact character limit',
            'Shorten notification bodies exceeding this character length',
            60, 400, 10, 'ch',
            'compact-long-notifications'
        );
        addSpinRow(
            notifCompactGroup,
            'compact-max-lines',
            'Compact line limit',
            'Shorten multi-line notifications exceeding this number of lines (1–6)',
            1, 6, 1,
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

        const controlsGroup = new Adw.PreferencesGroup({
            title: 'Mouse Controls',
        });
        notifPage.add(controlsGroup);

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
            subtitle: 'Left-click: Switch workspace (active toggles Overview)   ·   Drag hover: Switch workspace   ·   Scroll: Next/Prev   ·   Right-click: Overview',
        }));
        controlsGroup.add(new Adw.ActionRow({
            title: 'Power pill',
            subtitle: 'Left-click: Power menu   ·   Right-click: Power Off prompt',
        }));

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
                        'Bolt Top Bar',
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
