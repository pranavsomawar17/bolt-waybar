import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageList from 'resource:///org/gnome/shell/ui/messageList.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {planNotificationActions, formatActiveWindowLabel} from './lib/parsers.js';

const NOTIFICATIONS_SCHEMA = 'org.gnome.desktop.notifications';
const INTERFACE_SCHEMA = 'org.gnome.desktop.interface';
const MAX_WINDOW_TITLE_CHARS = 34;

const BoltAppMenuButton = GObject.registerClass(
class BoltAppMenuButton extends PanelMenu.Button {
    _init() {
        super._init(0.0, 'Applications', true);

        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-appmenu-button');
        this.accessible_name = 'Applications';

        this._icon = new St.Icon({
            icon_name: 'view-app-grid-symbolic',
            style_class: 'system-status-icon bolt-appmenu-icon',
        });
        this.add_child(this._icon);

        // Disable PanelMenu.Button's primary-only click gesture so primary and secondary clicks work uniformly.
        this._clickGesture?.set_enabled(false);
        this.connect('button-press-event', this._onButtonPress.bind(this));
    }

    _onButtonPress(_actor, event) {
        const button = event.get_button();
        if (button === Clutter.BUTTON_PRIMARY) {
            if (Main.overview.visible && Main.overview.dash?.showAppsButton?.checked)
                Main.overview.hide();
            else
                Main.overview.showApps();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_SECONDARY) {
            Main.overview.toggle();
            return Clutter.EVENT_STOP;
        }

        return Clutter.EVENT_PROPAGATE;
    }
});

const BoltWindowPill = GObject.registerClass(
class BoltWindowPill extends PanelMenu.Button {
    _init(getMode) {
        super._init(0.0, 'Focused Window', true);

        this._getMode = getMode;
        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-window-pill');

        this._box = new St.BoxLayout({
            style_class: 'bolt-window-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._box);

        this._iconBin = new St.Bin({
            style_class: 'bolt-window-icon',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        this._box.add_child(this._iconBin);

        this._label = new St.Label({
            style_class: 'bolt-window-label',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._box.add_child(this._label);

        this._windowTracker = Shell.WindowTracker.get_default();
        this._focusedWindow = null;
        this._windowTitleSignalId = 0;
        this._lastAppId = null;

        this._focusSignalId = global.display.connect('notify::focus-window', () => this._sync());
        this._focusAppSignalId = this._windowTracker.connect('notify::focus-app', () => this._updateLabel());
        this._clickGesture?.set_enabled(false);
        this.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === Clutter.BUTTON_PRIMARY) {
                Main.overview.toggle();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this.connect('destroy', () => {
            if (this._focusSignalId) {
                global.display.disconnect(this._focusSignalId);
                this._focusSignalId = 0;
            }
            if (this._focusAppSignalId && this._windowTracker) {
                this._windowTracker.disconnect(this._focusAppSignalId);
                this._focusAppSignalId = 0;
            }
            this._disconnectFocusedWindow();
            this._clearIcon();
        });

        this._sync();
    }

    _clearIcon() {
        const old = this._iconBin.get_child();
        if (old) {
            this._iconBin.set_child(null);
            old.destroy();
        }
        this._iconBin.hide();
        this._lastAppId = null;
    }

    _disconnectFocusedWindow() {
        if (this._focusedWindow && this._windowTitleSignalId)
            this._focusedWindow.disconnect(this._windowTitleSignalId);
        this._focusedWindow = null;
        this._windowTitleSignalId = 0;
    }

    _sync() {
        const win = global.display.focus_window;
        if (this._focusedWindow !== win) {
            this._disconnectFocusedWindow();
            if (win) {
                this._focusedWindow = win;
                this._windowTitleSignalId = win.connect('notify::title', () => this._updateLabel());
            }
        }
        this._updateLabel();
    }

    _updateLabel() {
        const win = this._focusedWindow ?? global.display.focus_window;
        if (win?.is_skip_taskbar()) {
            this._clearIcon();
            this.container.hide();
            return;
        }

        const app = (win ? this._windowTracker.get_window_app(win) : null) ?? this._windowTracker.focus_app;
        const rawTitle = (win?.get_title() ?? '').trim();
        const appName = (app?.get_name() || win?.get_wm_class_instance() || win?.get_wm_class() || '').trim();
        const mode = this._getMode();
        const formatted = formatActiveWindowLabel(appName, rawTitle, mode, MAX_WINDOW_TITLE_CHARS);
        const text = formatted || 'Desktop';

        if (app) {
            const appId = app.get_id() ?? appName;
            if (this._lastAppId !== appId || !this._iconBin.get_child()) {
                this._clearIcon();
                const tex = app.create_icon_texture(15);
                tex.y_align = Clutter.ActorAlign.CENTER;
                this._iconBin.set_child(tex);
                this._iconBin.show();
                this._lastAppId = appId;
            }
        } else {
            const desktopIconId = '__bolt_desktop__';
            if (this._lastAppId !== desktopIconId || !this._iconBin.get_child()) {
                this._clearIcon();
                const fallbackIcon = new St.Icon({
                    icon_name: 'user-desktop-symbolic',
                    style_class: 'system-status-icon',
                });
                fallbackIcon.y_align = Clutter.ActorAlign.CENTER;
                this._iconBin.set_child(fallbackIcon);
                this._iconBin.show();
                this._lastAppId = desktopIconId;
            }
        }

        this._label.text = text;
        this.accessible_name = text;
        this.container.show();
    }
});

const BoltWorkspacesButton = GObject.registerClass(
class BoltWorkspacesButton extends PanelMenu.Button {
    _init(extPath) {
        super._init(0.5, 'Workspaces', true);

        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-workspaces-capsule');
        this.accessible_name = 'Workspaces';

        const pacmanFile = Gio.File.new_for_path(`${extPath}/icons/bolt-pacman-symbolic.svg`);
        this._pacmanIcon = pacmanFile.query_exists(null) ? new Gio.FileIcon({file: pacmanFile}) : null;

        this._box = new St.BoxLayout({
            style_class: 'bolt-workspaces-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._box);

        this._windowTracker = Shell.WindowTracker.get_default();
        this._workspaceManager = global.workspace_manager;
        this._wsSignals = [];
        this._workspaceWindowSignals = new Map();

        this._clickGesture?.set_enabled(false);
        this.connect('scroll-event', (_actor, event) => Main.wm.handleWorkspaceScroll(event));
        this.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === Clutter.BUTTON_SECONDARY) {
                Main.overview.toggle();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._wsSignals.push(
            this._workspaceManager.connect('notify::n-workspaces', () => this._rebuild()),
            this._workspaceManager.connect('active-workspace-changed', () => this._rebuild()),
            global.display.connect('notify::focus-window', () => this._rebuild()),
        );

        this.connect('destroy', () => {
            for (const id of this._wsSignals) {
                if (!id)
                    continue;
                // Signals come from either workspaceManager or global.display.
                if (this._workspaceManager && GObject.signal_handler_is_connected(this._workspaceManager, id))
                    this._workspaceManager.disconnect(id);
                else if (GObject.signal_handler_is_connected(global.display, id))
                    global.display.disconnect(id);
            }
            this._wsSignals = [];
            this._clearWorkspaceWindowSignals();
        });

        this._rebuild();
    }

    _clearWorkspaceWindowSignals() {
        for (const [ws, ids] of this._workspaceWindowSignals.entries()) {
            for (const id of ids) {
                if (GObject.signal_handler_is_connected(ws, id))
                    ws.disconnect(id);
            }
        }
        this._workspaceWindowSignals.clear();
    }

    _connectWorkspaceSignals(ws) {
        if (this._workspaceWindowSignals.has(ws))
            return;
        const ids = [
            ws.connect('window-added', () => this._rebuild()),
            ws.connect('window-removed', () => this._rebuild()),
        ];
        this._workspaceWindowSignals.set(ws, ids);
    }

    _rebuild() {
        this._clearWorkspaceWindowSignals();
        this._box.destroy_all_children();

        const nWorkspaces = this._workspaceManager.get_n_workspaces();
        const activeIndex = this._workspaceManager.get_active_workspace_index();

        for (let i = 0; i < nWorkspaces; i++) {
            const ws = this._workspaceManager.get_workspace_by_index(i);
            this._connectWorkspaceSignals(ws);

            const windows = ws.list_windows().filter(w => !w.is_skip_taskbar());
            const isActive = i === activeIndex;
            const isOccupied = windows.length > 0;

            const itemBtn = new St.Button({
                style_class: 'bolt-ws-item',
                can_focus: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            if (isActive)
                itemBtn.add_style_class_name('active');
            else if (isOccupied)
                itemBtn.add_style_class_name('occupied');
            else
                itemBtn.add_style_class_name('empty');

            const content = new St.BoxLayout({
                style_class: 'bolt-ws-item-box',
                y_align: Clutter.ActorAlign.CENTER,
            });
            itemBtn.set_child(content);

            if (isActive) {
                if (this._pacmanIcon) {
                    content.add_child(new St.Icon({
                        gicon: this._pacmanIcon,
                        style_class: 'bolt-ws-pacman-icon',
                        y_align: Clutter.ActorAlign.CENTER,
                    }));
                } else {
                    content.add_child(new St.Label({
                        text: `${i + 1}`,
                        style_class: 'bolt-ws-number',
                        y_align: Clutter.ActorAlign.CENTER,
                    }));
                }

                this._appendAppIcons(content, windows, 2);
            } else if (isOccupied) {
                const ghostCount = Math.min(windows.length, 3);
                for (let g = 0; g < ghostCount; g++) {
                    content.add_child(new St.Icon({
                        icon_name: 'background-app-ghost-symbolic',
                        style_class: 'bolt-ws-ghost-icon',
                        y_align: Clutter.ActorAlign.CENTER,
                    }));
                }
            } else {
                content.add_child(new St.Widget({
                    style_class: 'bolt-ws-dot empty',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }

            itemBtn.connect('clicked', () => {
                if (i === this._workspaceManager.get_active_workspace_index())
                    Main.overview.toggle();
                else
                    ws.activate(global.get_current_time());
            });

            this._box.add_child(itemBtn);
        }
    }

    _appendAppIcons(container, windows, limit) {
        let added = 0;
        const seenIds = new Set();

        for (const win of windows) {
            if (added >= limit)
                break;

            const app = this._windowTracker.get_window_app(win);
            if (!app)
                continue;

            const id = app.get_id();
            if (seenIds.has(id))
                continue;
            seenIds.add(id);

            const icon = app.create_icon_texture(14);
            icon.add_style_class_name('bolt-ws-app-icon');
            icon.y_align = Clutter.ActorAlign.CENTER;
            container.add_child(icon);
            added++;
        }

        return added;
    }
});

const BoltNotificationButton = GObject.registerClass(
class BoltNotificationButton extends PanelMenu.Button {
    _init(onCopyLatest, notifSettings) {
        super._init(0.5, 'Notifications', true);

        this._onCopyLatest = onCopyLatest;
        this._notifSettings = notifSettings;

        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-notif-pill');
        this.accessible_name = 'Notifications';

        const box = new St.BoxLayout({
            style_class: 'bolt-notif-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(box);

        this._icon = new St.Icon({
            icon_name: 'preferences-system-notifications-symbolic',
            style_class: 'system-status-icon bolt-notif-icon',
        });
        box.add_child(this._icon);

        this._badgeDot = new St.Widget({
            style_class: 'bolt-notif-dot',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        box.add_child(this._badgeDot);

        this._clickGesture?.set_enabled(false);
        this.connect('button-press-event', this._onButtonPress.bind(this));

        this._sourceSignals = new Map();
        this._trayIds = [
            Main.messageTray.connect('source-added', (_tray, source) => {
                this._trackSource(source);
                this.syncState();
            }),
        ];
        this._bannerId = this._notifSettings.connect('changed::show-banners', () => this.syncState());

        for (const source of Main.messageTray.getSources())
            this._trackSource(source);

        this.connect('destroy', () => {
            for (const id of this._trayIds)
                Main.messageTray?.disconnect(id);
            this._trayIds = [];

            if (this._bannerId && this._notifSettings)
                this._notifSettings.disconnect(this._bannerId);
            this._bannerId = 0;

            for (const [source, ids] of this._sourceSignals.entries()) {
                for (const id of ids) {
                    if (GObject.signal_handler_is_connected(source, id))
                        source.disconnect(id);
                }
            }
            this._sourceSignals.clear();
        });

        this.syncState();
    }

    _trackSource(source) {
        if (!source || this._sourceSignals.has(source))
            return;

        const ids = [
            source.connect('notification-added', () => this.syncState()),
            source.connect('notify::count', () => this.syncState()),
            source.connect('destroy', () => {
                const tracked = this._sourceSignals.get(source);
                if (tracked) {
                    for (const id of tracked) {
                        if (GObject.signal_handler_is_connected(source, id))
                            source.disconnect(id);
                    }
                    this._sourceSignals.delete(source);
                }
                this.syncState();
            }),
        ];
        this._sourceSignals.set(source, ids);
    }

    syncState() {
        const showBanners = this._notifSettings?.get_boolean('show-banners') ?? true;
        const hasUnread = (Main.messageTray?.getSources() ?? []).some(
            source => (source.notifications?.length ?? 0) > 0
        );

        this.remove_style_class_name('bolt-notif-dnd');
        this.remove_style_class_name('bolt-notif-unread');

        if (!showBanners) {
            this._icon.icon_name = 'notifications-disabled-symbolic';
            this.add_style_class_name('bolt-notif-dnd');
            this._badgeDot.hide();
        } else {
            this._icon.icon_name = 'preferences-system-notifications-symbolic';
            if (hasUnread) {
                this.add_style_class_name('bolt-notif-unread');
                this._badgeDot.show();
            } else {
                this._badgeDot.hide();
            }
        }
    }

    _onButtonPress(_actor, event) {
        const button = event.get_button();
        if (button === Clutter.BUTTON_PRIMARY) {
            Main.panel.statusArea.dateMenu?.menu?.toggle();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_MIDDLE) {
            this._onCopyLatest();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_SECONDARY) {
            const current = this._notifSettings.get_boolean('show-banners');
            this._notifSettings.set_boolean('show-banners', !current);
            this.syncState();
            return Clutter.EVENT_STOP;
        }

        return Clutter.EVENT_PROPAGATE;
    }
});

const BoltPowerButton = GObject.registerClass(
class BoltPowerButton extends PanelMenu.Button {
    _init() {
        super._init(0.0, 'Power', false);

        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-power-pill');
        this.accessible_name = 'Power Menu';

        this._icon = new St.Icon({
            icon_name: 'system-shutdown-symbolic',
            style_class: 'system-status-icon bolt-power-icon',
        });
        this.add_child(this._icon);

        this._systemActions = SystemActions.getDefault();
        this._populateMenu();

        this._clickGesture?.set_enabled(false);
        this.connect('button-press-event', (_actor, event) => {
            const button = event.get_button();
            if (button === Clutter.BUTTON_PRIMARY) {
                this._systemActions.forceUpdate();
                this.menu.toggle();
                return Clutter.EVENT_STOP;
            }
            if (button === Clutter.BUTTON_SECONDARY) {
                this.menu.close();
                this._systemActions.activatePowerOff();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _populateMenu() {
        this._addAction('Lock Screen', 'system-lock-screen-symbolic', 'can-lock-screen',
            () => this._systemActions.activateLockScreen());
        this._addAction('Suspend', 'media-playback-pause-symbolic', 'can-suspend',
            () => this._systemActions.activateSuspend());
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._addAction('Log Out…', 'system-log-out-symbolic', 'can-logout',
            () => this._systemActions.activateLogout());
        this._addAction('Restart…', 'system-reboot-symbolic', 'can-restart',
            () => this._systemActions.activateRestart());
        this._addAction('Power Off…', 'system-shutdown-symbolic', 'can-power-off',
            () => this._systemActions.activatePowerOff());
    }

    _addAction(label, iconName, propName, callback) {
        const item = new PopupMenu.PopupImageMenuItem(label, iconName);
        item.connect('activate', () => {
            this.menu.close();
            callback();
        });
        this.menu.addMenuItem(item);

        this._systemActions.bind_property(
            propName,
            item,
            'visible',
            GObject.BindingFlags.DEFAULT | GObject.BindingFlags.SYNC_CREATE
        );
    }
});

export default class BoltGnomeExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._notifSettings = new Gio.Settings({schema_id: NOTIFICATIONS_SCHEMA});
        this._interfaceSettings = new Gio.Settings({schema_id: INTERFACE_SCHEMA});
        this._injectionManager = new InjectionManager();

        this._appButton = null;
        this._windowButton = null;
        this._workspacesButton = null;
        this._notifButton = null;
        this._powerButton = null;

        this._hidActivities = false;
        this._dateMenuMoved = false;
        this._dateMenuOrigParent = null;
        this._dateMenuOrigIndex = 0;
        this._clockIcon = null;
        this._clockTextSignalId = 0;
        this._clockFormatSignalId = 0;
        this._updatingClock = false;
        this._lastRawClockText = '';

        this._dateMenuSignalId = 0;
        this._dateMenuPreviousGestureEnabled = true;
        this._notifBannerSignalId = 0;
        this._sessionModeSignalId = 0;
        this._flashTimeoutId = 0;

        this._settingsSignalIds = [];
        this._traySignalIds = [];
        this._sourceSignals = new Map();
        this._notificationSignals = new Map();
        this._processedNotifications = new WeakSet();
        this._notificationMeta = new WeakMap();

        this._setupSettingsWatchers();
        this._syncTopBar();
        this._setupNotifications();

        this._sessionModeSignalId = Main.sessionMode.connect('updated', () => {
            this._syncTopBar();
        });
    }

    disable() {
        if (this._flashTimeoutId) {
            GLib.Source.remove(this._flashTimeoutId);
            this._flashTimeoutId = 0;
        }

        if (this._sessionModeSignalId) {
            Main.sessionMode.disconnect(this._sessionModeSignalId);
            this._sessionModeSignalId = 0;
        }

        for (const id of this._settingsSignalIds)
            this._settings?.disconnect(id);
        this._settingsSignalIds = [];

        this._teardownNotifications();
        this._teardownTopBar();

        this._injectionManager?.clear();
        this._injectionManager = null;

        this._settings = null;
        this._notifSettings = null;
        this._interfaceSettings = null;
    }

    _setupSettingsWatchers() {
        const topBarKeys = [
            'changed::enhance-top-bar',
            'changed::hide-activities-button',
            'changed::show-window-pill',
            'changed::window-pill-mode',
            'changed::show-workspace-capsule',
            'changed::show-power-pill',
        ];
        for (const signal of topBarKeys) {
            this._settingsSignalIds.push(
                this._settings.connect(signal, () => this._syncTopBar())
            );
        }

        const notifKeys = [
            'changed::enable-link-action',
            'changed::enable-otp-action',
            'changed::compact-long-notifications',
            'changed::compact-max-chars',
            'changed::show-actions-on-compact',
        ];
        for (const signal of notifKeys) {
            this._settingsSignalIds.push(
                this._settings.connect(signal, () => this._refreshActiveNotificationStates())
            );
        }
    }

    _syncTopBar() {
        const enabled = this._settings.get_boolean('enhance-top-bar');
        if (!enabled) {
            this._teardownTopBar();
            return;
        }

        Main.panel.add_style_class_name('bolt-gnome-panel');

        // 1. Left: App Launcher pill at index 0
        if (!this._appButton) {
            this._appButton = new BoltAppMenuButton();
            Main.panel.addToStatusArea('bolt-appmenu', this._appButton, 0, 'left');
        }

        // 2. Move GNOME Clock / DateMenu into Left box right after App Launcher
        this._attachDateMenuEnhancements();

        // 3. Left: Active App / Window pill after Clock
        const showWindowPill = this._settings.get_boolean('show-window-pill');
        if (showWindowPill && !this._windowButton) {
            this._windowButton = new BoltWindowPill(() => this._settings?.get_string('window-pill-mode') ?? 'app-name');
            Main.panel.addToStatusArea('bolt-window-title', this._windowButton, 2, 'left');
            this._windowButton._sync();
        } else if (showWindowPill && this._windowButton) {
            this._windowButton._updateLabel();
        } else if (!showWindowPill && this._windowButton) {
            this._windowButton.destroy();
            this._windowButton = null;
        }

        // Keep left-box pills ordered cleanly: appmenu -> clock -> active app.
        this._enforceLeftOrder();

        // 4. Center: Floating Workspace capsule with Pac-Man + Ghosts
        const showWorkspaces = this._settings.get_boolean('show-workspace-capsule');
        if (showWorkspaces && !this._workspacesButton) {
            this._workspacesButton = new BoltWorkspacesButton(this.path);
            Main.panel.addToStatusArea('bolt-workspaces', this._workspacesButton, 0, 'center');
        } else if (!showWorkspaces && this._workspacesButton) {
            this._workspacesButton.destroy();
            this._workspacesButton = null;
        }

        const hideActivities = showWorkspaces || this._settings.get_boolean('hide-activities-button');
        const activities = Main.panel.statusArea.activities;
        if (activities?.container) {
            if (hideActivities && activities.container.visible) {
                activities.container.hide();
                this._hidActivities = true;
            } else if (!hideActivities && this._hidActivities) {
                activities.container.show();
                this._hidActivities = false;
            }
        }

        // 5. Right: Split QuickSettings indicators into individual dark pills + Notification + Power pills
        this._attachRightPills();
    }

    _enforceLeftOrder() {
        const leftBox = Main.panel._leftBox;
        if (!leftBox)
            return;

        const ordered = [
            this._appButton?.container,
            Main.panel.statusArea.dateMenu?.container,
            this._windowButton?.container,
        ].filter(Boolean);

        let idx = 0;
        for (const actor of ordered) {
            if (actor.get_parent() === leftBox) {
                leftBox.set_child_at_index(actor, idx);
                idx++;
            }
        }
    }

    _attachDateMenuEnhancements() {
        const dateMenu = Main.panel.statusArea.dateMenu;
        if (!dateMenu)
            return;

        if (dateMenu.container) {
            const currentParent = dateMenu.container.get_parent();
            if (currentParent && currentParent !== Main.panel._leftBox) {
                this._dateMenuOrigParent = currentParent;
                this._dateMenuOrigIndex = currentParent.get_children().indexOf(dateMenu.container);
                currentParent.remove_child(dateMenu.container);
                Main.panel._leftBox.insert_child_at_index(dateMenu.container, 1);
                this._dateMenuMoved = true;
            }
        }

        dateMenu.add_style_class_name('bolt-clock-pill');

        const clockDisplay = dateMenu._clockDisplay;
        const clockBox = clockDisplay?.get_parent();
        if (clockBox) {
            clockBox.add_style_class_name('bolt-clock-box');
            if (!this._clockIcon) {
                this._clockIcon = new St.Icon({
                    icon_name: 'preferences-system-time-symbolic',
                    style_class: 'system-status-icon bolt-clock-icon',
                });
                clockBox.insert_child_at_index(this._clockIcon, 0);
            }
        }

        if (clockDisplay && !this._clockTextSignalId) {
            this._lastRawClockText = clockDisplay.text;
            this._clockTextSignalId = clockDisplay.connect('notify::text', () => {
                this._formatClockDisplay();
            });
            this._formatClockDisplay();
        }

        if (!this._clockFormatSignalId) {
            this._clockFormatSignalId = this._interfaceSettings.connect(
                'changed::clock-format',
                () => this._formatClockDisplay()
            );
        }

        if (!this._dateMenuSignalId) {
            if (dateMenu._clickGesture) {
                this._dateMenuPreviousGestureEnabled = dateMenu._clickGesture.enabled;
                dateMenu._clickGesture.set_enabled(false);
            }
            this._dateMenuSignalId = dateMenu.connect(
                'button-press-event',
                this._onDateMenuButtonPress.bind(this)
            );
        }

        if (!this._notifBannerSignalId) {
            this._notifBannerSignalId = this._notifSettings.connect(
                'changed::show-banners',
                () => this._syncDndVisual()
            );
        }

        this._syncDndVisual();
    }

    _formatClockDisplay() {
        const clockDisplay = Main.panel.statusArea.dateMenu?._clockDisplay;
        if (!clockDisplay || this._updatingClock)
            return;

        if (clockDisplay.text && !clockDisplay.text.includes('|'))
            this._lastRawClockText = clockDisplay.text;

        const use12h = this._interfaceSettings?.get_string('clock-format') === '12h';
        const fmt = use12h ? '%I:%M %p | %a, %d %b' : '%H:%M | %a, %d %b';
        const formatted = GLib.DateTime.new_now_local().format(fmt);
        if (!formatted)
            return;

        this._updatingClock = true;
        try {
            clockDisplay.text = formatted;
        } finally {
            this._updatingClock = false;
        }
    }

    _attachRightPills() {
        const quickSettings = Main.panel.statusArea.quickSettings;
        if (quickSettings) {
            quickSettings.add_style_class_name('bolt-qs-container');
            quickSettings._indicators?.add_style_class_name('bolt-qs-strip');
        }

        if (!this._notifButton) {
            this._notifButton = new BoltNotificationButton(
                () => this._copyLatestNotification(),
                this._notifSettings
            );
            Main.panel.addToStatusArea(
                'bolt-notifications',
                this._notifButton,
                Main.panel._rightBox.get_n_children(),
                'right'
            );
        }

        const showPowerPill = this._settings.get_boolean('show-power-pill');
        if (showPowerPill && !this._powerButton) {
            this._powerButton = new BoltPowerButton();
            Main.panel.addToStatusArea(
                'bolt-power',
                this._powerButton,
                Main.panel._rightBox.get_n_children(),
                'right'
            );
        } else if (!showPowerPill && this._powerButton) {
            this._powerButton.destroy();
            this._powerButton = null;
        }
    }

    _teardownTopBar() {
        Main.panel?.remove_style_class_name('bolt-gnome-panel');

        if (this._hidActivities) {
            Main.panel.statusArea.activities?.container?.show();
            this._hidActivities = false;
        }

        if (this._appButton) {
            this._appButton.destroy();
            this._appButton = null;
        }

        if (this._windowButton) {
            this._windowButton.destroy();
            this._windowButton = null;
        }

        if (this._workspacesButton) {
            this._workspacesButton.destroy();
            this._workspacesButton = null;
        }

        if (this._notifButton) {
            this._notifButton.destroy();
            this._notifButton = null;
        }

        if (this._powerButton) {
            this._powerButton.destroy();
            this._powerButton = null;
        }

        const quickSettings = Main.panel.statusArea.quickSettings;
        if (quickSettings) {
            quickSettings.remove_style_class_name('bolt-qs-container');
            quickSettings._indicators?.remove_style_class_name('bolt-qs-strip');
        }

        const dateMenu = Main.panel.statusArea.dateMenu;
        if (dateMenu) {
            const clockDisplay = dateMenu._clockDisplay;
            if (this._clockTextSignalId && clockDisplay) {
                clockDisplay.disconnect(this._clockTextSignalId);
                if (this._lastRawClockText)
                    clockDisplay.text = this._lastRawClockText;
            }
            this._clockTextSignalId = 0;

            if (this._clockIcon) {
                this._clockIcon.destroy();
                this._clockIcon = null;
            }

            clockDisplay?.get_parent()?.remove_style_class_name('bolt-clock-box');
            dateMenu.remove_style_class_name('bolt-clock-pill');
            dateMenu.remove_style_class_name('bolt-dnd-muted');
            dateMenu.remove_style_class_name('bolt-copied-flash');

            if (this._dateMenuSignalId) {
                dateMenu.disconnect(this._dateMenuSignalId);
                dateMenu._clickGesture?.set_enabled(this._dateMenuPreviousGestureEnabled);
            }
            this._dateMenuSignalId = 0;

            if (this._dateMenuMoved && dateMenu.container) {
                const currentParent = dateMenu.container.get_parent();
                const targetParent = this._dateMenuOrigParent ?? Main.panel._centerBox;
                if (currentParent && targetParent && currentParent !== targetParent) {
                    currentParent.remove_child(dateMenu.container);
                    const targetIndex = Math.min(this._dateMenuOrigIndex, targetParent.get_n_children());
                    targetParent.insert_child_at_index(dateMenu.container, targetIndex);
                }
                this._dateMenuMoved = false;
                this._dateMenuOrigParent = null;
            }
        }

        if (this._clockFormatSignalId && this._interfaceSettings) {
            this._interfaceSettings.disconnect(this._clockFormatSignalId);
            this._clockFormatSignalId = 0;
        }

        if (this._notifBannerSignalId && this._notifSettings) {
            this._notifSettings.disconnect(this._notifBannerSignalId);
            this._notifBannerSignalId = 0;
        }
    }

    _onDateMenuButtonPress(_actor, event) {
        const dateMenu = Main.panel.statusArea.dateMenu;
        const button = event.get_button();

        if (button === Clutter.BUTTON_PRIMARY) {
            dateMenu?.menu?.toggle();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_MIDDLE) {
            this._copyLatestNotification();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_SECONDARY) {
            const current = this._notifSettings.get_boolean('show-banners');
            this._notifSettings.set_boolean('show-banners', !current);
            this._syncDndVisual();
            return Clutter.EVENT_STOP;
        }

        return Clutter.EVENT_PROPAGATE;
    }

    _syncDndVisual() {
        const dateMenu = Main.panel.statusArea.dateMenu;
        if (!dateMenu || !this._notifSettings)
            return;

        const showBanners = this._notifSettings.get_boolean('show-banners');
        if (showBanners)
            dateMenu.remove_style_class_name('bolt-dnd-muted');
        else
            dateMenu.add_style_class_name('bolt-dnd-muted');

        this._notifButton?.syncState();
    }

    _copyLatestNotification() {
        const sources = Main.messageTray?.getSources() ?? [];
        let latest = null;
        let latestTimestamp = -1;

        for (const source of sources) {
            for (const notification of source.notifications ?? []) {
                const ts = notification.datetime ? notification.datetime.to_unix() : 0;
                if (latest === null || ts >= latestTimestamp) {
                    latest = notification;
                    latestTimestamp = ts;
                }
            }
        }

        if (!latest)
            return;

        const meta = this._notificationMeta.get(latest);
        const title = (meta?.fullTitle ?? latest.title ?? '').trim();
        const body = (meta?.fullBody ?? latest.body ?? '').trim();
        const text = title && body ? `${title}\n${body}` : (body || title);
        if (!text)
            return;

        this._copyToClipboard(text);
        this._flashCopied();
    }

    _flashCopied() {
        const targets = [
            Main.panel.statusArea.dateMenu,
            this._notifButton,
        ].filter(Boolean);

        for (const actor of targets)
            actor.add_style_class_name('bolt-copied-flash');

        if (this._flashTimeoutId)
            GLib.Source.remove(this._flashTimeoutId);

        this._flashTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 600, () => {
            Main.panel.statusArea.dateMenu?.remove_style_class_name('bolt-copied-flash');
            this._notifButton?.remove_style_class_name('bolt-copied-flash');
            this._flashTimeoutId = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    _setupNotifications() {
        const ext = this;

        this._injectionManager.overrideMethod(
            MessageList.NotificationMessage.prototype,
            'vfunc_clicked',
            originalMethod => {
                return function (...args) {
                    const meta = ext._notificationMeta.get(this.notification);
                    if (meta?.isCompact && ext._settings?.get_boolean('compact-long-notifications')) {
                        meta.isExpandedByUser = !meta.isExpandedByUser;
                        const nextBody = meta.isExpandedByUser ? meta.fullBody : meta.compactBody;
                        ext._setNotificationText(this.notification, this, nextBody);

                        if (meta.isExpandedByUser && !this.expanded)
                            this.expand(true);
                        else if (!meta.isExpandedByUser && this.expanded)
                            this.unexpand(true);
                        return;
                    }
                    return originalMethod.apply(this, args);
                };
            }
        );

        this._injectionManager.overrideMethod(
            MessageList.NotificationMessage.prototype,
            'setActionArea',
            originalMethod => {
                return function (actor) {
                    originalMethod.call(this, actor);
                    const meta = ext._notificationMeta.get(this.notification);
                    if (
                        actor &&
                        meta?.hasQuickActions &&
                        ext._settings?.get_boolean('show-actions-on-compact')
                    ) {
                        this._actionBin?.show();
                    }
                };
            }
        );

        for (const source of Main.messageTray.getSources())
            this._connectSource(source);

        this._traySignalIds.push(
            Main.messageTray.connect('source-added', (_tray, source) => {
                this._connectSource(source);
            })
        );
    }

    _teardownNotifications() {
        for (const id of this._traySignalIds)
            Main.messageTray?.disconnect(id);
        this._traySignalIds = [];

        for (const [source, ids] of this._sourceSignals.entries()) {
            for (const id of ids)
                source.disconnect(id);
        }
        this._sourceSignals.clear();

        for (const [notification, destroyId] of this._notificationSignals.entries()) {
            notification.disconnect(destroyId);
            const meta = this._notificationMeta.get(notification);
            if (meta?.fullBody)
                notification.body = meta.fullBody;
        }
        this._notificationSignals.clear();
    }

    _connectSource(source) {
        if (!source || this._sourceSignals.has(source))
            return;

        const addedId = source.connect('notification-added', (_src, notification) => {
            this._enhanceNotification(notification);
        });
        const destroyId = source.connect('destroy', () => {
            const ids = this._sourceSignals.get(source);
            if (ids) {
                for (const id of ids)
                    source.disconnect(id);
                this._sourceSignals.delete(source);
            }
        });
        this._sourceSignals.set(source, [addedId, destroyId]);

        for (const notification of source.notifications ?? [])
            this._enhanceNotification(notification);
    }

    _enhanceNotification(notification) {
        if (!notification || this._processedNotifications.has(notification))
            return;

        this._processedNotifications.add(notification);

        const existingActions = Array.isArray(notification.actions) ? notification.actions : [];
        const existingLabels = existingActions
            .map(action => action?.label ?? '')
            .filter(Boolean);

        const plan = planNotificationActions(notification.title ?? '', notification.body ?? '', {
            enableLink: this._settings.get_boolean('enable-link-action'),
            enableOtp: this._settings.get_boolean('enable-otp-action'),
            compactLong: this._settings.get_boolean('compact-long-notifications'),
            maxChars: this._settings.get_int('compact-max-chars'),
            existingActionCount: existingActions.length,
            existingLabels,
        });

        const meta = {
            fullTitle: notification.title ?? '',
            fullBody: plan.compact.fullBody || (notification.body ?? ''),
            compactBody: plan.compact.compactBody,
            isCompact: plan.compact.isCompact,
            isExpandedByUser: false,
            hasQuickActions: plan.actions.length > 0,
        };
        this._notificationMeta.set(notification, meta);

        for (const action of plan.actions) {
            if (action.type === 'otp') {
                notification.addAction(action.label, () => {
                    this._copyToClipboard(action.value);
                });
            } else if (action.type === 'link') {
                notification.addAction(action.label, () => {
                    this._openUrl(action.value);
                });
            }
        }

        if (meta.isCompact) {
            notification.body = meta.compactBody;
            const destroyId = notification.connect('destroy', () => {
                this._notificationSignals.delete(notification);
            });
            this._notificationSignals.set(notification, destroyId);
        }
    }

    _refreshActiveNotificationStates() {
        const compactEnabled = this._settings.get_boolean('compact-long-notifications');
        for (const notification of this._notificationSignals.keys()) {
            const meta = this._notificationMeta.get(notification);
            if (!meta)
                continue;

            if (!compactEnabled) {
                notification.body = meta.fullBody;
            } else if (!meta.isExpandedByUser) {
                notification.body = meta.compactBody;
            }
        }
    }

    _setNotificationText(notification, messageWidget, text) {
        if (notification && notification.body !== text)
            notification.body = text;
        if (messageWidget && 'body' in messageWidget && messageWidget.body !== text)
            messageWidget.body = text;
    }

    _copyToClipboard(text) {
        const clipboard = St.Clipboard.get_default();
        clipboard.set_text(St.ClipboardType.CLIPBOARD, text);
    }

    _openUrl(url) {
        try {
            const context = global.create_app_launch_context(0, -1);
            Gio.app_info_launch_default_for_uri(url, context);
        } catch (e) {
            console.error(`[bolt-gnome] Failed to launch URI ${url}: ${e.message}`);
        }
    }
}
