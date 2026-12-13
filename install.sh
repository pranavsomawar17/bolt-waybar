#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
THEMES_ROOT="${HOME}/.config/waybar/themes"
WAYBAR_BOLT_DIR="${THEMES_ROOT}/bolt"
WAYBAR_SYSTEM_COLORS="${HOME}/.config/waybar/colors.css"
ML4W_THEME_FILE="${HOME}/.config/ml4w/settings/waybar-theme.sh"
BACKUP_ROOT="${XDG_DATA_HOME:-${HOME}/.local/share}/bolt-waybar/backups"
SWAYNC_DIR="${HOME}/.config/swaync"
ANTIGRAVITY_HOOKS_FILE="${HOME}/.gemini/config/hooks.json"
WITH_SWAYNC=false
WITH_ANTIGRAVITY_HOOK=false

for arg in "$@"; do
    case "$arg" in
        --with-swaync) WITH_SWAYNC=true ;;
        --with-antigravity-hook) WITH_ANTIGRAVITY_HOOK=true ;;
        -h|--help)
            cat <<'EOF'
Usage: ./install.sh [--with-swaync] [--with-antigravity-hook]

Installs Bolt into ~/.config/waybar/themes/bolt as a real directory (required by
ML4W themeswitcher.sh) with symlinks to this repository and live Matugen colors.

Options:
  --with-swaync            Also back up and install Bolt's SwayNC config & action button fixes
                           (keeps ML4W's themes/glass look if present).
  --with-antigravity-hook  Register Bolt's PreToolUse notification approval hook in
                           ~/.gemini/config/hooks.json for run_command when unfocused.
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

chmod +x \
    "${REPO_DIR}/scripts/app-launcher.sh" \
    "${REPO_DIR}/scripts/bolt-agent-notify.py" \
    "${REPO_DIR}/scripts/clock-calendar.py" \
    "${REPO_DIR}/scripts/swaync-copy.sh" \
    "${REPO_DIR}/scripts/swaync-enhancer.py" \
    "${REPO_DIR}/scripts/swaync-waybar.sh" \
    "${REPO_DIR}/scripts/workspaces-dnd.py"

mkdir -p "${THEMES_ROOT}" "${BACKUP_ROOT}"
TS="$(date +%Y%m%d%H%M%S)"

# Move any old bolt.bak.* directories out of themes/ so themeswitcher.sh won't list them
shopt -s nullglob
for old_bak in "${THEMES_ROOT}"/bolt.bak.*; do
    dest="${BACKUP_ROOT}/$(basename "${old_bak}")"
    mv "${old_bak}" "${dest}"
    echo ":: Moved old backup out of themes/ -> ${dest}"
done
shopt -u nullglob

# Replace symlinked or older bolt directory cleanly (backup kept outside themes/)
if [ -L "${WAYBAR_BOLT_DIR}" ]; then
    rm -f "${WAYBAR_BOLT_DIR}"
elif [ -d "${WAYBAR_BOLT_DIR}" ]; then
    # Check if this is an unmanaged/non-linked install; back it up safely outside themes/
    if [ ! -L "${WAYBAR_BOLT_DIR}/config" ] || [ "$(readlink -f "${WAYBAR_BOLT_DIR}/config")" != "${REPO_DIR}/config" ]; then
        mv "${WAYBAR_BOLT_DIR}" "${BACKUP_ROOT}/bolt.bak.${TS}"
        echo ":: Backed up existing ${WAYBAR_BOLT_DIR} -> ${BACKUP_ROOT}/bolt.bak.${TS}"
    fi
fi

# Create real directories for bolt/ and bolt/default/ so `find -maxdepth 2 -type d`
# in ML4W themeswitcher.sh discovers "Bolt" cleanly without listing subdirs.
mkdir -p "${WAYBAR_BOLT_DIR}/default"

for item in config config.jsonc config.sh style.css modules scripts tokens; do
    ln -sfn "${REPO_DIR}/${item}" "${WAYBAR_BOLT_DIR}/${item}"
done

ln -sfn "${REPO_DIR}/default/config.sh" "${WAYBAR_BOLT_DIR}/default/config.sh"
ln -sfn "${REPO_DIR}/default/style.css" "${WAYBAR_BOLT_DIR}/default/style.css"

if [ -f "${WAYBAR_SYSTEM_COLORS}" ]; then
    cat > "${WAYBAR_BOLT_DIR}/default/style-custom.css" <<'CSS'
@import "../style.css";
@import "../../../colors.css";
CSS
    echo ":: Enabled live Matugen colors via ${WAYBAR_BOLT_DIR}/default/style-custom.css"
else
    rm -f "${WAYBAR_BOLT_DIR}/default/style-custom.css"
fi

# Clean up any previously generated style-custom.css inside the git checkout
rm -f "${REPO_DIR}/default/style-custom.css"

# Ensure ML4W active theme points to /bolt;/bolt/default if missing or pointing at an old backup
if [ -f "${ML4W_THEME_FILE}" ]; then
    cur_theme="$(cat "${ML4W_THEME_FILE}" 2>/dev/null || true)"
    case "${cur_theme}" in
        /bolt.bak.*)
            printf '/bolt;/bolt/default\n' > "${ML4W_THEME_FILE}"
            echo ":: Updated ${ML4W_THEME_FILE} -> /bolt;/bolt/default"
            ;;
    esac
fi

echo ":: Installed Bolt Waybar theme at ${WAYBAR_BOLT_DIR}"

if [ "${WITH_SWAYNC}" = true ]; then
    mkdir -p "${SWAYNC_DIR}"
    for f in config.json style.css; do
        if [ -e "${SWAYNC_DIR}/${f}" ] || [ -L "${SWAYNC_DIR}/${f}" ]; then
            cp -a "${SWAYNC_DIR}/${f}" "${SWAYNC_DIR}/${f}.bak.${TS}"
            echo ":: Backed up ${SWAYNC_DIR}/${f} -> ${SWAYNC_DIR}/${f}.bak.${TS}"
        fi
    done

    cp "${REPO_DIR}/swaync/config.json" "${SWAYNC_DIR}/config.json"
    if [ -f "${SWAYNC_DIR}/themes/glass/style.css" ]; then
        cp "${REPO_DIR}/swaync/bolt-actions.css" "${SWAYNC_DIR}/bolt-actions.css"
        cat > "${SWAYNC_DIR}/style.css" <<'CSS'
@import "themes/glass/style.css";
@import "bolt-actions.css";
CSS
        echo ":: Installed SwayNC config preserving existing themes/glass look"
    else
        cp "${REPO_DIR}/swaync/style.css" "${SWAYNC_DIR}/style.css"
        echo ":: Installed standalone SwayNC config & style to ${SWAYNC_DIR}"
    fi

    if pgrep -x swaync >/dev/null 2>&1; then
        swaync-client -R -sw >/dev/null 2>&1 || true
        swaync-client -rs -sw >/dev/null 2>&1 || true
        echo ":: Reloaded SwayNC"
    fi

    "${REPO_DIR}/scripts/swaync-enhancer.py" --daemon --replace >/dev/null 2>&1 &
    echo ":: Restarted Bolt SwayNC notification enhancer"
fi

if [ "${WITH_ANTIGRAVITY_HOOK}" = true ]; then
    mkdir -p "$(dirname "${ANTIGRAVITY_HOOKS_FILE}")"
    if [ -f "${ANTIGRAVITY_HOOKS_FILE}" ]; then
        cp -a "${ANTIGRAVITY_HOOKS_FILE}" "${BACKUP_ROOT}/hooks.json.bak.${TS}"
        echo ":: Backed up ${ANTIGRAVITY_HOOKS_FILE} -> ${BACKUP_ROOT}/hooks.json.bak.${TS}"
    fi
    python3 - "${ANTIGRAVITY_HOOKS_FILE}" <<'PY'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
data = {}
if p.is_file():
    try:
        loaded = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except ValueError:
        pass
data["bolt-notify-approval"] = {
    "PreToolUse": [
        {
            "matcher": "run_command",
            "hooks": [
                {
                    "type": "command",
                    "command": "~/.config/waybar/themes/bolt/scripts/bolt-agent-notify.py --hook antigravity --only-unfocused",
                    "timeout": 60,
                }
            ],
        }
    ]
}
p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
    echo ":: Installed Antigravity PreToolUse notification hook at ${ANTIGRAVITY_HOOKS_FILE}"
fi

if [ -x "${HOME}/.config/waybar/launch.sh" ]; then
    echo ":: Run ~/.config/waybar/launch.sh (or press SUPER + CTRL + T and choose Bolt)."
fi
