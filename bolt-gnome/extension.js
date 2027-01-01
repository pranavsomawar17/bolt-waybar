import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageList from 'resource:///org/gnome/shell/ui/messageList.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {
    planNotificationActions,
    makeCompactBody,
    formatActiveWindowLabel,
    formatClockPattern,
    parseHexColor,
    pickContrastForeground,
    buildDynamicPanelCss,
} from './lib/parsers.js';

const NOTIFICATIONS_SCHEMA = 'org.gnome.desktop.notifications';
const INTERFACE_SCHEMA = 'org.gnome.desktop.interface';
const WORKSPACE_DND_HOVER_MS = 300;

/**
 * Detach PanelMenu.Button's PopupDummyMenu from Main.panel.menuManager so extensions
 * like Hide Top Bar never treat menu-less pills as open menus, and restore DND delegate.
 *
 * @param {PanelMenu.Button} button Panel button without a popup menu.
 */
function configureMenuFreeButton(button) {
    if (!button)
        return;

    if (button.menu) {
        Main.panel.menuManager?.removeMenu(button.menu);
        button.menu.isOpen = false;
        button.menu.open = () => {};
        button.menu.close = () => {};
        button.menu.toggle = () => {};
    }
    button._delegate = button;
}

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

        // Handle clicks via captured-event so GNOME 46-49 (vfunc_event) and 50-51 (ClickGesture) behave identically.
        this._clickGesture?.set_enabled(false);
        this.connect('captured-event', this._onCapturedEvent.bind(this));
    }

    _onCapturedEvent(_actor, event) {
        if (event.type() !== Clutter.EventType.BUTTON_PRESS)
            return Clutter.EVENT_PROPAGATE;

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
    _init(getConfig) {
        super._init(0.0, 'Active App', true);

        this._getConfig = getConfig;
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
        this._lastIconSize = 0;

        this._focusSignalId = global.display.connect('notify::focus-window', () => this._sync());
        this._focusAppSignalId = this._windowTracker.connect('notify::focus-app', () => this._updateLabel());
        this._clickGesture?.set_enabled(false);
        this.connect('captured-event', (_actor, event) => {
            if (event.type() === Clutter.EventType.BUTTON_PRESS && event.get_button() === Clutter.BUTTON_PRIMARY) {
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
        this._lastIconSize = 0;
    }

    _disconnectFocusedWindow() {
        if (this._focusedWindow && this._windowTitleSignalId) {
            if (GObject.signal_handler_is_connected(this._focusedWindow, this._windowTitleSignalId))
                this._focusedWindow.disconnect(this._windowTitleSignalId);
        }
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
        const cfg = this._getConfig();
        const win = this._focusedWindow ?? global.display.focus_window;
        if (win?.skip_taskbar) {
            this._clearIcon();
            this.container.hide();
            return;
        }

        const app = (win ? this._windowTracker.get_window_app(win) : null) ?? this._windowTracker.focus_app;
        const rawTitle = (win?.get_title() ?? '').trim();
        const appName = (app?.get_name() || win?.get_wm_class_instance() || win?.get_wm_class() || '').trim();
        const formatted = formatActiveWindowLabel(appName, rawTitle, cfg.mode, cfg.maxChars);

        if (!formatted && cfg.emptyBehavior === 'hide') {
            this._clearIcon();
            this.container.hide();
            return;
        }

        const text = formatted || 'Desktop';

        if (!cfg.showIcon) {
            this._clearIcon();
        } else if (app) {
            const appId = app.get_id() ?? appName;
            if (this._lastAppId !== appId || this._lastIconSize !== cfg.iconSize || !this._iconBin.get_child()) {
                this._clearIcon();
                const tex = app.create_icon_texture(cfg.iconSize);
                tex.y_align = Clutter.ActorAlign.CENTER;
                this._iconBin.set_child(tex);
                this._iconBin.show();
                this._lastAppId = appId;
                this._lastIconSize = cfg.iconSize;
            }
        } else {
            const desktopIconId = '__bolt_desktop__';
            if (this._lastAppId !== desktopIconId || this._lastIconSize !== cfg.iconSize || !this._iconBin.get_child()) {
                this._clearIcon();
                const fallbackIcon = new St.Icon({
                    icon_name: 'user-desktop-symbolic',
                    icon_size: cfg.iconSize,
                    style_class: 'system-status-icon',
                });
                fallbackIcon.y_align = Clutter.ActorAlign.CENTER;
                this._iconBin.set_child(fallbackIcon);
                this._iconBin.show();
                this._lastAppId = desktopIconId;
                this._lastIconSize = cfg.iconSize;
            }
        }

        this._label.text = text;
        this.accessible_name = text;
        this.container.show();
    }
});

const BoltWorkspacesButton = GObject.registerClass(
class BoltWorkspacesButton extends PanelMenu.Button {
    _init(extPath, getConfig) {
        super._init(0.5, 'Workspaces', true);

        this._getConfig = getConfig;
        this.add_style_class_name('bolt-pill');
        this.add_style_class_name('bolt-workspaces-capsule');
        this.accessible_name = 'Workspaces';

        const pacBoltFile = Gio.File.new_for_path(`${extPath}/icons/pac-bolt-symbolic.svg`);
        const pacmanFile = Gio.File.new_for_path(`${extPath}/icons/bolt-pacman-symbolic.svg`);
        const wsIconFile = pacBoltFile.query_exists(null) ? pacBoltFile : pacmanFile;
        this._pacmanIcon = wsIconFile.query_exists(null) ? new Gio.FileIcon({file: wsIconFile}) : null;

        this._box = new St.BoxLayout({
            style_class: 'bolt-workspaces-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._box);

        this._windowTracker = Shell.WindowTracker.get_default();
        this._workspaceManager = global.workspace_manager;
        this._wsSignals = [];
        this._workspaceWindowSignals = new Map();
        this._wsButtons = [];
        this._dndTimerId = 0;
        this._dndTargetIndex = -1;
        this._xdndActive = false;
        this._xdndSignals = [];

        this._clickGesture?.set_enabled(false);
        this.connect('scroll-event', (_actor, event) => {
            if (!this._getConfig().scrollSwitch)
                return Clutter.EVENT_PROPAGATE;
            return Main.wm.handleWorkspaceScroll(event);
        });
        this.connect('captured-event', (_actor, event) => {
            if (event.type() === Clutter.EventType.BUTTON_PRESS && event.get_button() === Clutter.BUTTON_SECONDARY) {
                Main.overview.toggle();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._dragMonitor = {
            dragMotion: this._onDragMotion.bind(this),
        };
        DND.addDragMonitor(this._dragMonitor);

        if (Main.xdndHandler) {
            this._xdndSignals.push(
                Main.xdndHandler.connect('drag-begin', () => {
                    this._xdndActive = true;
                }),
                Main.xdndHandler.connect('drag-end', () => {
                    this._xdndActive = false;
                    this._cancelDndHover();
                }),
            );
        }

        this._wsSignals.push(
            this._workspaceManager.connect('notify::n-workspaces', () => this._rebuild()),
            this._workspaceManager.connect('active-workspace-changed', () => this._rebuild()),
            global.display.connect('notify::focus-window', () => this._rebuild()),
        );

        this.connect('destroy', () => {
            this._cancelDndHover();
            if (this._dragMonitor) {
                DND.removeDragMonitor(this._dragMonitor);
                this._dragMonitor = null;
            }
            for (const id of this._xdndSignals) {
                if (id && Main.xdndHandler)
                    Main.xdndHandler.disconnect(id);
            }
            this._xdndSignals = [];
            this._wsButtons = [];

            for (const id of this._wsSignals) {
                if (!id)
                    continue;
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

    handleDragOver(source, _actor, _x, _y, _time) {
        if (!this._getConfig().dndSwitch || source !== Main.xdndHandler)
            return DND.DragMotionResult.CONTINUE;

        this._xdndActive = true;
        const [px, py] = global.get_pointer();
        const picked = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, px, py);
        const entry = this._findWorkspaceButtonForActor(picked);
        if (entry)
            this._updateDndHover(entry);
        else
            this._cancelDndHover();

        return DND.DragMotionResult.CONTINUE;
    }

    _onDragMotion(dragEvent) {
        if (!this._getConfig().dndSwitch || dragEvent.source !== Main.xdndHandler) {
            this._cancelDndHover();
            return DND.DragMotionResult.CONTINUE;
        }

        this._xdndActive = true;
        const entry = this._findWorkspaceButtonForActor(dragEvent.targetActor);
        if (!entry) {
            this._cancelDndHover();
            return DND.DragMotionResult.CONTINUE;
        }

        this._updateDndHover(entry);
        return DND.DragMotionResult.CONTINUE;
    }

    _findWorkspaceButtonForActor(actor) {
        if (!actor)
            return null;
        for (const entry of this._wsButtons) {
            if (entry.btn === actor || entry.btn.contains(actor))
                return entry;
        }
        return null;
    }

    _clearDndHoverStyles() {
        for (const entry of this._wsButtons)
            entry.btn.remove_style_class_name('bolt-ws-dnd-hover');
    }

    _cancelDndHover() {
        if (this._dndTimerId) {
            GLib.Source.remove(this._dndTimerId);
            this._dndTimerId = 0;
        }
        this._dndTargetIndex = -1;
        this._clearDndHoverStyles();
    }

    _updateDndHover(entry) {
        const activeIndex = this._workspaceManager.get_active_workspace_index();
        if (!entry || entry.index === activeIndex) {
            this._cancelDndHover();
            return;
        }

        if (this._dndTargetIndex === entry.index) {
            entry.btn.add_style_class_name('bolt-ws-dnd-hover');
            return;
        }

        this._cancelDndHover();
        this._dndTargetIndex = entry.index;
        entry.btn.add_style_class_name('bolt-ws-dnd-hover');

        const targetIndex = entry.index;
        this._dndTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WORKSPACE_DND_HOVER_MS, () => {
            this._dndTimerId = 0;
            if (!this._xdndActive || !this._getConfig().dndSwitch) {
                this._cancelDndHover();
                return GLib.SOURCE_REMOVE;
            }

            const currentActive = this._workspaceManager.get_active_workspace_index();
            if (targetIndex === currentActive || targetIndex >= this._workspaceManager.get_n_workspaces()) {
                this._cancelDndHover();
                return GLib.SOURCE_REMOVE;
            }

            const currentEntry = this._wsButtons.find(item => item.index === targetIndex);
            if (!currentEntry) {
                this._cancelDndHover();
                return GLib.SOURCE_REMOVE;
            }

            const [px, py] = global.get_pointer();
            const picked = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, px, py);
            if (!picked || (picked !== currentEntry.btn && !currentEntry.btn.contains(picked))) {
                this._cancelDndHover();
                return GLib.SOURCE_REMOVE;
            }

            this._dndTargetIndex = -1;
            this._clearDndHoverStyles();
            const targetWs = this._workspaceManager.get_workspace_by_index(targetIndex);
            targetWs?.activate(global.get_current_time());
            return GLib.SOURCE_REMOVE;
        });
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
        this._wsButtons = [];
        this._box.destroy_all_children();

        const cfg = this._getConfig();
        const accent = parseHexColor(cfg.accentColor);
        const contrastFg = pickContrastForeground(accent);

        const nWorkspaces = this._workspaceManager.get_n_workspaces();
        const activeIndex = this._workspaceManager.get_active_workspace_index();
        if (this._dndTargetIndex === activeIndex)
            this._dndTargetIndex = -1;

        for (let i = 0; i < nWorkspaces; i++) {
            const ws = this._workspaceManager.get_workspace_by_index(i);
            this._connectWorkspaceSignals(ws);

            const windows = ws.list_windows().filter(w => !w.skip_taskbar);
            const isActive = i === activeIndex;
            const isOccupied = windows.length > 0;

            const itemBtn = new St.Button({
                style_class: 'bolt-ws-item',
                can_focus: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            if (isActive) {
                itemBtn.add_style_class_name('active');
                itemBtn.set_style(`background-color: ${accent}; color: ${contrastFg};`);
            } else if (isOccupied) {
                itemBtn.add_style_class_name('occupied');
            } else {
                itemBtn.add_style_class_name('empty');
            }
            if (!isActive && this._dndTargetIndex === i)
                itemBtn.add_style_class_name('bolt-ws-dnd-hover');

            const content = new St.BoxLayout({
                style_class: 'bolt-ws-item-box',
                y_align: Clutter.ActorAlign.CENTER,
            });
            itemBtn.set_child(content);

            if (cfg.style === 'numbers') {
                const label = new St.Label({
                    text: `${i + 1}`,
                    style_class: 'bolt-ws-number',
                    y_align: Clutter.ActorAlign.CENTER,
                });
                if (isActive)
                    label.set_style(`color: ${contrastFg};`);
                content.add_child(label);
                if (isActive && cfg.showAppIcons)
                    this._appendAppIcons(content, windows, 2, cfg.iconSize);
            } else if (cfg.style === 'dots') {
                const dot = new St.Widget({
                    style_class: isActive
                        ? 'bolt-ws-active-dot'
                        : `bolt-ws-dot ${isOccupied ? 'occupied' : 'empty'}`,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                if (isActive)
                    dot.set_style(`background-color: ${contrastFg};`);
                content.add_child(dot);
            } else {
                // Default 'pacman' style matching Waybar
                if (isActive) {
                    if (this._pacmanIcon) {
                        const pacman = new St.Icon({
                            gicon: this._pacmanIcon,
                            style_class: 'bolt-ws-pacman-icon',
                            y_align: Clutter.ActorAlign.CENTER,
                        });
                        pacman.set_style(`color: ${contrastFg};`);
                        content.add_child(pacman);
                    } else {
                        const badge = new St.Label({
                            text: `${i + 1}`,
                            style_class: 'bolt-ws-number',
                            y_align: Clutter.ActorAlign.CENTER,
                        });
                        badge.set_style(`color: ${contrastFg};`);
                        content.add_child(badge);
                    }
                    if (cfg.showAppIcons)
                        this._appendAppIcons(content, windows, 2, cfg.iconSize);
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
            }

            itemBtn.connect('clicked', () => {
                if (i === this._workspaceManager.get_active_workspace_index())
                    Main.overview.toggle();
                else
                    ws.activate(global.get_current_time());
            });

            const wsEntry = {btn: itemBtn, ws, index: i};
            itemBtn._delegate = {
                handleDragOver: source => {
                    if (!this._getConfig().dndSwitch || source !== Main.xdndHandler)
                        return DND.DragMotionResult.CONTINUE;
                    this._xdndActive = true;
                    this._updateDndHover(wsEntry);
                    return DND.DragMotionResult.CONTINUE;
                },
            };
            this._wsButtons.push(wsEntry);

            this._box.add_child(itemBtn);
        }
    }

    _appendAppIcons(container, windows, limit, iconSize = 16) {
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

            const icon = app.create_icon_texture(iconSize);
            icon.add_style_class_name('bolt-ws-app-icon');
            icon.y_align = Clutter.ActorAlign.CENTER;
            container.add_child(icon);
            added++;
        }

        return added;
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
        this._bindings = [];
        this._populateMenu();

        this.connect('destroy', () => {
            for (const binding of this._bindings)
                binding.unbind();
            this._bindings = [];
            this._systemActions = null;
        });

        this._clickGesture?.set_enabled(false);
        this.connect('captured-event', (_actor, event) => {
            if (event.type() !== Clutter.EventType.BUTTON_PRESS)
                return Clutter.EVENT_PROPAGATE;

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

        this._bindings.push(this._systemActions.bind_property(
            propName,
            item,
            'visible',
            GObject.BindingFlags.DEFAULT | GObject.BindingFlags.SYNC_CREATE
        ));
    }
});

export default class BoltTopBarExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._notifSettings = new Gio.Settings({schema_id: NOTIFICATIONS_SCHEMA});
        this._interfaceSettings = new Gio.Settings({schema_id: INTERFACE_SCHEMA});
        this._injectionManager = new InjectionManager();

        this._appButton = null;
        this._windowButton = null;
        this._workspacesButton = null;
        this._powerButton = null;
        this._qsChildAddedSignalId = 0;
        this._systemSyncProto = null;

        this._dynamicCssDir = GLib.build_filenamev([GLib.get_user_cache_dir(), this.uuid]);
        this._dynamicCssSlot = 0;
        this._dynamicCssFile = null;
        this._activeTheme = null;
        this._dynamicCssTimeoutId = 0;
        this._themeContextSignalId = 0;
        this._panelSignalIds = [];
        this._panelParent = null;
        this._panelParentSignalIds = [];
        this._origPanelClip = null;
        this._origPanelParentClip = null;
        this._syncingPanelVisibility = false;
        this._lastPanelHeight = 0;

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
        this._syncTopBar(true);
        this._setupNotifications();

        const themeContext = St.ThemeContext.get_for_stage(global.stage);
        this._themeContextSignalId = themeContext.connect('changed', () => {
            if (!this._settings?.get_boolean('enhance-top-bar'))
                return;
            if (themeContext.get_theme() !== this._activeTheme)
                this._applyDynamicStylesheet();
        });

        this._sessionModeSignalId = Main.sessionMode.connect('updated', () => {
            this._syncTopBar(true);
        });
    }

    disable() {
        if (this._flashTimeoutId) {
            GLib.Source.remove(this._flashTimeoutId);
            this._flashTimeoutId = 0;
        }

        if (this._dynamicCssTimeoutId) {
            GLib.Source.remove(this._dynamicCssTimeoutId);
            this._dynamicCssTimeoutId = 0;
        }

        if (this._themeContextSignalId) {
            St.ThemeContext.get_for_stage(global.stage).disconnect(this._themeContextSignalId);
            this._themeContextSignalId = 0;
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
        this._unloadDynamicStylesheet(true);

        this._injectionManager?.clear();
        this._injectionManager = null;

        this._settings = null;
        this._notifSettings = null;
        this._interfaceSettings = null;
        this._sourceSignals = null;
        this._notificationSignals = null;
        this._processedNotifications = null;
        this._notificationMeta = null;
        this._settingsSignalIds = null;
        this._traySignalIds = null;
        this._dynamicCssDir = null;
    }

    _setupSettingsWatchers() {
        const styleKeys = [
            'changed::bar-height',
            'changed::bar-padding-v',
            'changed::bar-padding-h',
            'changed::pill-padding-h',
            'changed::pill-spacing',
            'changed::qs-item-spacing',
            'changed::pill-radius',
            'changed::bar-bg-opacity',
            'changed::pill-opacity',
            'changed::pill-border-opacity',
            'changed::font-size',
            'changed::icon-size',
            'changed::accent-color',
        ];
        for (const signal of styleKeys) {
            this._settingsSignalIds.push(
                this._settings.connect(signal, () => {
                    if (this._settings?.get_boolean('enhance-top-bar')) {
                        this._scheduleDynamicCss();
                        this._windowButton?._updateLabel();
                        this._workspacesButton?._rebuild();
                    }
                })
            );
        }

        const topBarKeys = [
            'changed::enhance-top-bar',
            'changed::show-app-launcher',
            'changed::clock-format-style',
            'changed::show-clock-icon',
            'changed::hide-activities-button',
            'changed::show-window-pill',
            'changed::window-pill-mode',
            'changed::show-window-icon',
            'changed::window-empty-behavior',
            'changed::window-max-chars',
            'changed::show-workspace-capsule',
            'changed::workspace-style',
            'changed::workspace-show-app-icons',
            'changed::workspace-scroll-switch',
            'changed::workspace-dnd-switch',
            'changed::battery-display-mode',
            'changed::show-power-pill',
        ];
        for (const signal of topBarKeys) {
            this._settingsSignalIds.push(
                this._settings.connect(signal, () => this._syncTopBar(signal === 'changed::enhance-top-bar'))
            );
        }

        const notifKeys = [
            'changed::enable-link-action',
            'changed::max-link-buttons',
            'changed::enable-otp-action',
            'changed::compact-long-notifications',
            'changed::compact-max-chars',
            'changed::compact-max-lines',
            'changed::show-actions-on-compact',
        ];
        for (const signal of notifKeys) {
            this._settingsSignalIds.push(
                this._settings.connect(signal, () => this._refreshActiveNotificationStates())
            );
        }
    }

    _getWindowConfig() {
        return {
            mode: this._settings?.get_string('window-pill-mode') ?? 'app-name',
            showIcon: this._settings?.get_boolean('show-window-icon') ?? true,
            emptyBehavior: this._settings?.get_string('window-empty-behavior') ?? 'desktop',
            maxChars: this._settings?.get_int('window-max-chars') ?? 34,
            iconSize: this._settings?.get_int('icon-size') ?? 16,
        };
    }

    _getWorkspaceConfig() {
        return {
            style: this._settings?.get_string('workspace-style') ?? 'pacman',
            showAppIcons: this._settings?.get_boolean('workspace-show-app-icons') ?? true,
            scrollSwitch: this._settings?.get_boolean('workspace-scroll-switch') ?? true,
            dndSwitch: this._settings?.get_boolean('workspace-dnd-switch') ?? true,
            accentColor: this._settings?.get_string('accent-color') ?? '#88d1ec',
            iconSize: this._settings?.get_int('icon-size') ?? 16,
        };
    }

    _getStyleOptions() {
        return {
            barHeight: this._settings.get_int('bar-height'),
            barPaddingV: this._settings.get_int('bar-padding-v'),
            barPaddingH: this._settings.get_int('bar-padding-h'),
            pillPaddingH: this._settings.get_int('pill-padding-h'),
            pillSpacing: this._settings.get_int('pill-spacing'),
            qsItemSpacing: this._settings.get_int('qs-item-spacing'),
            pillRadius: this._settings.get_int('pill-radius'),
            barBgOpacity: this._settings.get_int('bar-bg-opacity'),
            pillOpacity: this._settings.get_int('pill-opacity'),
            pillBorderOpacity: this._settings.get_int('pill-border-opacity'),
            fontSize: this._settings.get_int('font-size'),
            iconSize: this._settings.get_int('icon-size'),
            accentColor: this._settings.get_string('accent-color'),
        };
    }

    _scheduleDynamicCss() {
        if (this._dynamicCssTimeoutId)
            GLib.Source.remove(this._dynamicCssTimeoutId);

        this._dynamicCssTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
            this._dynamicCssTimeoutId = 0;
            if (this._settings?.get_boolean('enhance-top-bar'))
                this._applyDynamicStylesheet();
            return GLib.SOURCE_REMOVE;
        });
    }

    _applyDynamicStylesheet() {
        if (!this._settings)
            return;

        const prevHeight = Math.round(Main.panel?.height ?? this._lastPanelHeight ?? 0);
        const styleOptions = this._getStyleOptions();
        const css = buildDynamicPanelCss(styleOptions);
        GLib.mkdir_with_parents(this._dynamicCssDir, 0o755);

        const nextSlot = 1 - this._dynamicCssSlot;
        const nextPath = GLib.build_filenamev([this._dynamicCssDir, `dynamic-${nextSlot}.css`]);
        GLib.file_set_contents(nextPath, css);

        const nextFile = Gio.File.new_for_path(nextPath);
        const themeContext = St.ThemeContext.get_for_stage(global.stage);
        const theme = themeContext.get_theme();
        const prevFile = this._dynamicCssFile;

        this._activeTheme = theme;
        try {
            theme?.load_stylesheet(nextFile);
            this._dynamicCssFile = nextFile;
            this._dynamicCssSlot = nextSlot;
        } catch (e) {
            console.error(`[Bolt Top Bar] Failed to load dynamic CSS: ${e.message}`);
            return;
        }

        if (prevFile && !prevFile.equal(nextFile)) {
            this._unloadThemeStylesheet(theme, prevFile);
            this._deleteFileIfExists(prevFile);
        }

        const panelParent = Main.panel?.get_parent();
        const newHeight = styleOptions.barHeight;
        if (
            panelParent &&
            prevHeight > 4 &&
            newHeight !== prevHeight &&
            !panelParent.get_transition('translation-y') &&
            !panelParent.get_transition('y')
        ) {
            if (panelParent.translation_y <= -(prevHeight - 2)) {
                panelParent.translation_y = -newHeight;
            } else {
                const monitor = Main.layoutManager.findMonitorForActor(panelParent) ?? Main.layoutManager.primaryMonitor;
                if (monitor && panelParent.y < monitor.y && panelParent.y <= monitor.y - (prevHeight - 2))
                    panelParent.y = monitor.y - newHeight;
            }
        }

        Main.panel?.queue_relayout();
        panelParent?.queue_relayout();
        this._syncExternalPanelVisibility();
    }

    _unloadThemeStylesheet(theme, file) {
        if (!theme || !file)
            return;
        try {
            theme.unload_stylesheet(file);
        } catch (e) {
            console.warn(`[Bolt Top Bar] Could not unload stylesheet: ${e.message}`);
        }
    }

    _deleteFileIfExists(file) {
        if (!file?.query_exists(null))
            return;
        try {
            file.delete(null);
        } catch (e) {
            console.warn(`[Bolt Top Bar] Could not delete temp CSS file: ${e.message}`);
        }
    }

    _unloadDynamicStylesheet(cleanupDisk = false) {
        if (this._dynamicCssTimeoutId) {
            GLib.Source.remove(this._dynamicCssTimeoutId);
            this._dynamicCssTimeoutId = 0;
        }

        const theme = this._activeTheme ?? St.ThemeContext.get_for_stage(global.stage).get_theme();
        if (this._dynamicCssFile) {
            this._unloadThemeStylesheet(theme, this._dynamicCssFile);
            this._dynamicCssFile = null;
        }
        this._activeTheme = null;

        if (cleanupDisk && this._dynamicCssDir) {
            for (const slot of [0, 1]) {
                const file = Gio.File.new_for_path(
                    GLib.build_filenamev([this._dynamicCssDir, `dynamic-${slot}.css`])
                );
                this._deleteFileIfExists(file);
            }
        }
    }

    _syncTopBar(applyCss = false) {
        const enabled = this._settings.get_boolean('enhance-top-bar');
        if (!enabled) {
            this._teardownTopBar();
            return;
        }

        Main.panel.add_style_class_name('bolt-gnome-panel');
        this._connectPanelVisibilityWatchers();
        if (applyCss || !this._dynamicCssFile)
            this._applyDynamicStylesheet();

        // 1. Left: App Launcher pill at index 0
        const showLauncher = this._settings.get_boolean('show-app-launcher');
        if (showLauncher && !this._appButton) {
            this._appButton = new BoltAppMenuButton();
            Main.panel.addToStatusArea('bolt-appmenu', this._appButton, 0, 'left');
            configureMenuFreeButton(this._appButton);
        } else if (!showLauncher && this._appButton) {
            this._appButton.destroy();
            this._appButton = null;
        }

        // 2. Move GNOME Clock / DateMenu into Left box and update clock formatting/icon
        this._attachDateMenuEnhancements();

        // 3. Left: Active App / Window pill after Clock
        const showWindowPill = this._settings.get_boolean('show-window-pill');
        if (showWindowPill && !this._windowButton) {
            this._windowButton = new BoltWindowPill(() => this._getWindowConfig());
            Main.panel.addToStatusArea('bolt-window-title', this._windowButton, 2, 'left');
            configureMenuFreeButton(this._windowButton);
            this._windowButton._sync();
        } else if (showWindowPill && this._windowButton) {
            this._windowButton._updateLabel();
        } else if (!showWindowPill && this._windowButton) {
            this._windowButton.destroy();
            this._windowButton = null;
        }

        this._enforceLeftOrder();

        // 4. Center: Floating Workspace capsule
        const showWorkspaces = this._settings.get_boolean('show-workspace-capsule');
        if (showWorkspaces && !this._workspacesButton) {
            this._workspacesButton = new BoltWorkspacesButton(this.path, () => this._getWorkspaceConfig());
            Main.panel.addToStatusArea('bolt-workspaces', this._workspacesButton, 0, 'center');
            configureMenuFreeButton(this._workspacesButton);
        } else if (showWorkspaces && this._workspacesButton) {
            this._workspacesButton._rebuild();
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

        // 5. Right: Unified QuickSettings pill + Power pill
        this._attachRightPills();
        this._syncExternalPanelVisibility();
    }

    _rebindPanelParent(nextParent) {
        if (this._panelParent) {
            for (const id of this._panelParentSignalIds) {
                if (id && GObject.signal_handler_is_connected(this._panelParent, id))
                    this._panelParent.disconnect(id);
            }
            if (this._origPanelParentClip !== null)
                this._panelParent.clip_to_allocation = this._origPanelParentClip;
        }
        this._panelParentSignalIds = [];
        this._panelParent = nextParent ?? null;
        this._origPanelParentClip = this._panelParent ? this._panelParent.clip_to_allocation : null;

        if (!this._panelParent)
            return;

        for (const prop of ['notify::height', 'notify::allocation', 'notify::visible', 'notify::translation-y', 'notify::y']) {
            this._panelParentSignalIds.push(
                this._panelParent.connect(prop, () => this._syncExternalPanelVisibility())
            );
        }
        this._panelParentSignalIds.push(
            this._panelParent.connect('destroy', () => {
                this._panelParent = null;
                this._panelParentSignalIds = [];
                this._origPanelParentClip = null;
            })
        );
    }

    _connectPanelVisibilityWatchers() {
        if (!Main.panel || this._panelSignalIds.length > 0)
            return;

        this._origPanelClip = Main.panel.clip_to_allocation;
        this._lastPanelHeight = Math.round(Main.panel.height ?? 0);

        for (const sig of ['notify::height', 'notify::allocation', 'notify::visible']) {
            this._panelSignalIds.push(
                Main.panel.connect(sig, () => this._syncExternalPanelVisibility())
            );
        }
        this._panelSignalIds.push(
            Main.panel.connect('parent-set', () => this._syncExternalPanelVisibility())
        );

        this._rebindPanelParent(Main.panel.get_parent() ?? Main.layoutManager.panelBox);
    }

    _disconnectPanelVisibilityWatchers() {
        for (const id of this._panelSignalIds) {
            if (id && Main.panel && GObject.signal_handler_is_connected(Main.panel, id))
                Main.panel.disconnect(id);
        }
        this._panelSignalIds = [];

        if (Main.panel) {
            Main.panel.remove_style_class_name('bolt-panel-collapsed');
            if (this._origPanelClip !== null)
                Main.panel.clip_to_allocation = this._origPanelClip;
        }
        this._origPanelClip = null;

        this._rebindPanelParent(null);
        this._lastPanelHeight = 0;
    }

    _syncExternalPanelVisibility() {
        if (this._syncingPanelVisibility || !Main.panel)
            return;

        this._syncingPanelVisibility = true;
        try {
            const panelParent = Main.panel.get_parent();
            if (panelParent !== this._panelParent)
                this._rebindPanelParent(panelParent);

            const panelHeight = Math.round(Main.panel.height ?? 0);
            if (panelHeight > 4)
                this._lastPanelHeight = panelHeight;

            const isAllocated = Math.round(panelParent?.width ?? Main.panel.width ?? 0) > 0;
            const parentHeight = Math.round(panelParent?.height ?? panelHeight);
            const parentCollapsed = Boolean(
                isAllocated && panelParent && (parentHeight <= 4 || (panelHeight > 4 && parentHeight < panelHeight - 1))
            );
            const panelCollapsed = isAllocated && panelHeight <= 4;
            const hidePills = isAllocated && (parentHeight <= 2 || panelHeight <= 2);

            if (panelParent) {
                const targetParentClip = parentCollapsed ? true : this._origPanelParentClip;
                if (targetParentClip !== null && panelParent.clip_to_allocation !== targetParentClip)
                    panelParent.clip_to_allocation = targetParentClip;
            }

            const targetPanelClip = panelCollapsed ? true : this._origPanelClip;
            if (targetPanelClip !== null && Main.panel.clip_to_allocation !== targetPanelClip)
                Main.panel.clip_to_allocation = targetPanelClip;

            if (hidePills)
                Main.panel.add_style_class_name('bolt-panel-collapsed');
            else
                Main.panel.remove_style_class_name('bolt-panel-collapsed');
        } finally {
            this._syncingPanelVisibility = false;
        }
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
        const showClockIcon = this._settings.get_boolean('show-clock-icon');
        if (clockBox) {
            clockBox.add_style_class_name('bolt-clock-box');
            if (!this._clockIcon) {
                this._clockIcon = new St.Icon({
                    icon_name: 'preferences-system-time-symbolic',
                    style_class: 'system-status-icon bolt-clock-icon',
                });
                clockBox.insert_child_at_index(this._clockIcon, 0);
            }
            this._clockIcon.visible = showClockIcon;
        }

        if (clockDisplay && !this._clockTextSignalId) {
            this._lastRawClockText = clockDisplay.text;
            this._clockTextSignalId = clockDisplay.connect('notify::text', () => {
                this._formatClockDisplay();
            });
        }
        this._formatClockDisplay();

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
                'captured-event',
                this._onDateMenuCapturedEvent.bind(this)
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
        const dateMenu = Main.panel.statusArea.dateMenu;
        const clockDisplay = dateMenu?._clockDisplay;
        if (!clockDisplay || this._updatingClock)
            return;

        if (clockDisplay.text && !clockDisplay.text.includes('|') && !clockDisplay.text.includes('·'))
            this._lastRawClockText = clockDisplay.text;

        const style = this._settings?.get_string('clock-format-style') ?? 'waybar';
        const use12h = this._interfaceSettings?.get_string('clock-format') === '12h';
        const pattern = formatClockPattern(style, use12h);

        let nextText = null;
        if (pattern === null) {
            nextText = dateMenu?._clock?.clock || this._lastRawClockText;
        } else {
            nextText = GLib.DateTime.new_now_local().format(pattern);
        }

        if (!nextText || clockDisplay.text === nextText)
            return;

        this._updatingClock = true;
        try {
            clockDisplay.text = nextText;
        } finally {
            this._updatingClock = false;
        }
    }

    _attachRightPills() {
        const quickSettings = Main.panel.statusArea.quickSettings;
        if (quickSettings) {
            quickSettings.add_style_class_name('bolt-qs-pill');
            quickSettings._indicators?.add_style_class_name('bolt-qs-strip');
            this._ensureBatteryDisplayMode(quickSettings);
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

    _ensureBatteryDisplayMode(quickSettings) {
        if (quickSettings._system) {
            this._patchSystemIndicator(quickSettings._system);
            quickSettings._system._sync();
            return;
        }

        if (!this._qsChildAddedSignalId && quickSettings._indicators) {
            this._qsChildAddedSignalId = quickSettings._indicators.connect('child-added', () => {
                if (quickSettings._system) {
                    if (this._qsChildAddedSignalId) {
                        quickSettings._indicators.disconnect(this._qsChildAddedSignalId);
                        this._qsChildAddedSignalId = 0;
                    }
                    this._patchSystemIndicator(quickSettings._system);
                    quickSettings._system._sync();
                }
            });
        }
    }

    _patchSystemIndicator(systemIndicator) {
        if (!systemIndicator || this._systemSyncProto)
            return;

        this._systemSyncProto = Object.getPrototypeOf(systemIndicator);
        const ext = this;
        this._injectionManager.overrideMethod(
            this._systemSyncProto,
            '_sync',
            originalMethod => {
                return function (...args) {
                    originalMethod.apply(this, args);
                    const hasBattery = Boolean(this._systemItem?.powerToggle?.visible);
                    if (!hasBattery || !ext._settings?.get_boolean('enhance-top-bar'))
                        return;

                    const mode = ext._settings.get_string('battery-display-mode');
                    if (mode === 'number') {
                        this._percentageLabel?.show();
                        this._indicator?.hide();
                    } else if (mode === 'icon-and-number') {
                        this._percentageLabel?.show();
                        this._indicator?.show();
                    } else if (mode === 'icon') {
                        this._percentageLabel?.hide();
                        this._indicator?.show();
                    }
                };
            }
        );
    }

    _teardownTopBar() {
        this._disconnectPanelVisibilityWatchers();
        Main.panel?.remove_style_class_name('bolt-gnome-panel');
        this._unloadDynamicStylesheet(false);
        Main.panel?.queue_relayout();
        Main.panel?.get_parent()?.queue_relayout();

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

        if (this._powerButton) {
            this._powerButton.destroy();
            this._powerButton = null;
        }

        const quickSettings = Main.panel.statusArea.quickSettings;
        if (quickSettings) {
            if (this._qsChildAddedSignalId && quickSettings._indicators) {
                quickSettings._indicators.disconnect(this._qsChildAddedSignalId);
                this._qsChildAddedSignalId = 0;
            }
            quickSettings.remove_style_class_name('bolt-qs-pill');
            quickSettings._indicators?.remove_style_class_name('bolt-qs-strip');
            if (this._systemSyncProto) {
                this._injectionManager?.restoreMethod(this._systemSyncProto, '_sync');
                this._systemSyncProto = null;
            }
            if (quickSettings._system) {
                quickSettings._system._indicator?.show();
                quickSettings._system._sync?.();
            }
        }

        const dateMenu = Main.panel.statusArea.dateMenu;
        if (dateMenu) {
            const clockDisplay = dateMenu._clockDisplay;
            if (this._clockTextSignalId && clockDisplay) {
                clockDisplay.disconnect(this._clockTextSignalId);
                const stockText = dateMenu._clock?.clock || this._lastRawClockText;
                if (stockText)
                    clockDisplay.text = stockText;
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
            dateMenu.set_style(null);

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

    _onDateMenuCapturedEvent(_actor, event) {
        if (event.type() !== Clutter.EventType.BUTTON_PRESS)
            return Clutter.EVENT_PROPAGATE;

        const dateMenu = Main.panel.statusArea.dateMenu;
        const button = event.get_button();

        if (button === Clutter.BUTTON_PRIMARY) {
            dateMenu?.menu?.toggle();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_MIDDLE && this._settings?.get_boolean('clock-middle-click-copy')) {
            this._copyLatestNotification();
            return Clutter.EVENT_STOP;
        }

        if (button === Clutter.BUTTON_SECONDARY && this._settings?.get_boolean('clock-right-click-dnd')) {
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
        const dateMenu = Main.panel.statusArea.dateMenu;
        if (!dateMenu)
            return;

        const accent = parseHexColor(this._settings?.get_string('accent-color'));
        dateMenu.add_style_class_name('bolt-copied-flash');
        dateMenu.set_style(`border-color: ${accent} !important;`);

        if (this._flashTimeoutId)
            GLib.Source.remove(this._flashTimeoutId);

        this._flashTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 600, () => {
            const dm = Main.panel.statusArea.dateMenu;
            dm?.remove_style_class_name('bolt-copied-flash');
            dm?.set_style(null);
            this._flashTimeoutId = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    _setupNotifications() {
        const ext = this;
        const msgProto = MessageList.NotificationMessage.prototype;

        this._injectionManager.overrideMethod(
            msgProto,
            'vfunc_clicked',
            originalMethod => {
                return function (...args) {
                    const meta = ext._notificationMeta?.get(this.notification);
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
            msgProto,
            'setActionArea',
            originalMethod => {
                return function (actor) {
                    originalMethod.call(this, actor);
                    const meta = ext._notificationMeta?.get(this.notification);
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
            maxLines: this._settings.get_int('compact-max-lines'),
            maxLinkButtons: this._settings.get_int('max-link-buttons'),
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
        const maxChars = this._settings.get_int('compact-max-chars');
        const maxLines = this._settings.get_int('compact-max-lines');

        for (const notification of this._notificationSignals.keys()) {
            const meta = this._notificationMeta.get(notification);
            if (!meta)
                continue;

            const updated = makeCompactBody(meta.fullBody, maxChars, maxLines);
            meta.compactBody = updated.compactBody;
            meta.isCompact = updated.isCompact;

            if (!compactEnabled || !meta.isCompact) {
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
            console.error(`[Bolt Top Bar] Failed to launch URI ${url}: ${e.message}`);
        }
    }
}
