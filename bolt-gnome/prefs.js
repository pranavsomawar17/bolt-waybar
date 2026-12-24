import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class BoltGnomePreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(600, 680);

        const page = new Adw.PreferencesPage({
            title: 'Bolt GNOME',
            icon_name: 'preferences-system-symbolic',
        });
        window.add(page);

        const topBarGroup = new Adw.PreferencesGroup({
            title: 'Waybar-Style Top Bar',
            description: 'Replaces GNOME’s solid bar look with floating dark pills in place while keeping native menus.',
        });
        page.add(topBarGroup);

        const enhanceTopBarRow = new Adw.SwitchRow({
            title: 'Use Bolt floating pill top bar',
            subtitle: 'Transparent bar with #111113 pills, left clock & app, center Pac-Man workspaces, and unified right status pill',
        });
        topBarGroup.add(enhanceTopBarRow);
        settings.bind('enhance-top-bar', enhanceTopBarRow, 'active', Gio.SettingsBindFlags.DEFAULT);

        const windowPillRow = new Adw.SwitchRow({
            title: 'Show active app pill',
            subtitle: 'Display the focused application name and icon beside the clock pill on the left',
        });
        topBarGroup.add(windowPillRow);
        settings.bind('show-window-pill', windowPillRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('enhance-top-bar', windowPillRow, 'sensitive', Gio.SettingsBindFlags.GET);

        const pillModes = ['app-name', 'app-and-title', 'window-title'];
        const windowModeRow = new Adw.ComboRow({
            title: 'Active pill display format',
            subtitle: 'Choose what appears inside the active app pill',
            model: Gtk.StringList.new(['App name', 'App name · Window title', 'Window title']),
        });
        const currentModeIdx = Math.max(0, pillModes.indexOf(settings.get_string('window-pill-mode')));
        windowModeRow.set_selected(currentModeIdx);
        windowModeRow.connect('notify::selected', () => {
            const idx = windowModeRow.get_selected();
            if (idx >= 0 && idx < pillModes.length)
                settings.set_string('window-pill-mode', pillModes[idx]);
        });
        topBarGroup.add(windowModeRow);
        const syncWindowModeSensitivity = () => {
            windowModeRow.sensitive =
                settings.get_boolean('enhance-top-bar') && settings.get_boolean('show-window-pill');
        };
        settings.connect('changed::enhance-top-bar', syncWindowModeSensitivity);
        settings.connect('changed::show-window-pill', syncWindowModeSensitivity);
        syncWindowModeSensitivity();

        const workspaceCapsuleRow = new Adw.SwitchRow({
            title: 'Show centered workspace capsule',
            subtitle: 'Replace default Activities dots with a clickable cyan-accented workspace pill in the center',
        });
        topBarGroup.add(workspaceCapsuleRow);
        settings.bind('show-workspace-capsule', workspaceCapsuleRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('enhance-top-bar', workspaceCapsuleRow, 'sensitive', Gio.SettingsBindFlags.GET);

        const powerPillRow = new Adw.SwitchRow({
            title: 'Show dedicated power menu pill',
            subtitle: 'Display a quick Lock / Suspend / Log Out / Restart / Power Off pill at the far right',
        });
        topBarGroup.add(powerPillRow);
        settings.bind('show-power-pill', powerPillRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('enhance-top-bar', powerPillRow, 'sensitive', Gio.SettingsBindFlags.GET);

        const hideActivitiesRow = new Adw.SwitchRow({
            title: 'Hide default Activities pill',
            subtitle: 'Used when centered workspace capsule is off and only the App Launcher icon is desired',
        });
        topBarGroup.add(hideActivitiesRow);
        settings.bind('hide-activities-button', hideActivitiesRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('enhance-top-bar', hideActivitiesRow, 'sensitive', Gio.SettingsBindFlags.GET);

        const notifGroup = new Adw.PreferencesGroup({
            title: 'Notifications',
            description: 'Smart actions and compact formatting inside GNOME’s native notification tray.',
        });
        page.add(notifGroup);

        const otpRow = new Adw.SwitchRow({
            title: 'Add Copy button for OTP & password codes',
            subtitle: 'Detects 4–8 digit verification codes and temporary passwords for one-click clipboard copy',
        });
        notifGroup.add(otpRow);
        settings.bind('enable-otp-action', otpRow, 'active', Gio.SettingsBindFlags.DEFAULT);

        const linkRow = new Adw.SwitchRow({
            title: 'Add Open Link buttons',
            subtitle: 'Extracts HTTP/HTTPS, Markdown, HTML, and www links from notification text',
        });
        notifGroup.add(linkRow);
        settings.bind('enable-link-action', linkRow, 'active', Gio.SettingsBindFlags.DEFAULT);

        const compactRow = new Adw.SwitchRow({
            title: 'Compact long notifications',
            subtitle: 'Shorten long notification bodies until you click to expand them in place',
        });
        notifGroup.add(compactRow);
        settings.bind('compact-long-notifications', compactRow, 'active', Gio.SettingsBindFlags.DEFAULT);

        const maxCharsRow = new Adw.SpinRow({
            title: 'Compact character threshold',
            subtitle: 'Compact notification messages exceeding this length',
            adjustment: new Gtk.Adjustment({
                lower: 60,
                upper: 400,
                step_increment: 10,
                page_increment: 20,
            }),
        });
        notifGroup.add(maxCharsRow);
        settings.bind('compact-max-chars', maxCharsRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('compact-long-notifications', maxCharsRow, 'sensitive', Gio.SettingsBindFlags.GET);

        const showActionsRow = new Adw.SwitchRow({
            title: 'Always show quick action buttons',
            subtitle: 'Keep Copy and Open Link buttons visible on compact notifications without expanding first',
        });
        notifGroup.add(showActionsRow);
        settings.bind('show-actions-on-compact', showActionsRow, 'active', Gio.SettingsBindFlags.DEFAULT);

        const shortcutsGroup = new Adw.PreferencesGroup({
            title: 'Mouse Controls',
        });
        page.add(shortcutsGroup);

        shortcutsGroup.add(new Adw.ActionRow({
            title: 'Top-left App Launcher pill',
            subtitle: 'Left-click: Applications Grid   ·   Right-click: Activities Overview',
        }));

        shortcutsGroup.add(new Adw.ActionRow({
            title: 'Left Clock / Notifications pill',
            subtitle: 'Left-click: Calendar & Notifications   ·   Middle-click: Copy latest notification   ·   Right-click: Do Not Disturb',
        }));

        shortcutsGroup.add(new Adw.ActionRow({
            title: 'Center Workspaces capsule',
            subtitle: 'Left-click: Switch workspace (active toggles Overview)   ·   Scroll: Next/Prev workspace   ·   Right-click: Overview',
        }));

        shortcutsGroup.add(new Adw.ActionRow({
            title: 'Right Power pill',
            subtitle: 'Left-click: Power menu   ·   Right-click: Power Off prompt',
        }));
    }
}
