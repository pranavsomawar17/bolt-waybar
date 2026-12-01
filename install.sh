#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WAYBAR_BOLT_DIR="${HOME}/.config/waybar/themes/bolt"
WAYBAR_SYSTEM_COLORS="${HOME}/.config/waybar/colors.css"
SWAYNC_DIR="${HOME}/.config/swaync"
WITH_SWAYNC=false

for arg in "$@"; do
    case "$arg" in
        --with-swaync) WITH_SWAYNC=true ;;
        -h|--help)
            cat <<'EOF'
Usage: ./install.sh [--with-swaync]

Links this repository to ~/.config/waybar/themes/bolt (backing up any existing
directory) and wires live Matugen system colors (~/.config/waybar/colors.css).

Options:
  --with-swaync   Also back up and install Bolt's SwayNC config & action button fixes
                  (keeps ML4W's themes/glass look if present).
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

chmod +x "${REPO_DIR}/scripts/clock-calendar.py" "${REPO_DIR}/scripts/swaync-copy.sh"

mkdir -p "$(dirname "${WAYBAR_BOLT_DIR}")"
if [ -L "${WAYBAR_BOLT_DIR}" ] && [ "$(readlink -f "${WAYBAR_BOLT_DIR}")" = "${REPO_DIR}" ]; then
    echo ":: Waybar theme already linked at ${WAYBAR_BOLT_DIR}"
else
    if [ -e "${WAYBAR_BOLT_DIR}" ] || [ -L "${WAYBAR_BOLT_DIR}" ]; then
        BACKUP="${WAYBAR_BOLT_DIR}.bak.$(date +%Y%m%d%H%M%S)"
        echo ":: Backing up existing ${WAYBAR_BOLT_DIR} -> ${BACKUP}"
        mv "${WAYBAR_BOLT_DIR}" "${BACKUP}"
    fi
    ln -s "${REPO_DIR}" "${WAYBAR_BOLT_DIR}"
    echo ":: Linked ${REPO_DIR} -> ${WAYBAR_BOLT_DIR}"
fi

# Wire live Matugen system colors automatically via ML4W's style-custom.css hook
if [ -f "${WAYBAR_SYSTEM_COLORS}" ]; then
    cat > "${REPO_DIR}/default/style-custom.css" <<'CSS'
@import "../style.css";
@import "../../../colors.css";
CSS
    echo ":: Enabled live Matugen colors via default/style-custom.css"
fi

if [ "${WITH_SWAYNC}" = true ]; then
    mkdir -p "${SWAYNC_DIR}"
    TS="$(date +%Y%m%d%H%M%S)"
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
fi

if [ -x "${HOME}/.config/waybar/launch.sh" ]; then
    echo ":: Run ~/.config/waybar/launch.sh (or SUPER + SHIFT + B) to reload Waybar."
fi
