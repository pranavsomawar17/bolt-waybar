#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WAYBAR_BOLT_DIR="${HOME}/.config/waybar/themes/bolt"
SWAYNC_DIR="${HOME}/.config/swaync"
WITH_SWAYNC=false

for arg in "$@"; do
    case "$arg" in
        --with-swaync) WITH_SWAYNC=true ;;
        -h|--help)
            cat <<'EOF'
Usage: ./install.sh [--with-swaync]

Links this repository to ~/.config/waybar/themes/bolt (backing up any existing
non-matching directory) and makes scripts executable.

Options:
  --with-swaync   Also back up and install Bolt's SwayNC config.json & style.css
                  (enables native KDE Connect inline replies and 2FA copy).
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

chmod +x "${REPO_DIR}"/scripts/*.py "${REPO_DIR}"/scripts/*.sh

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

if [ "${WITH_SWAYNC}" = true ]; then
    mkdir -p "${SWAYNC_DIR}"
    TS="$(date +%Y%m%d%H%M%S)"
    for f in config.json style.css; do
        if [ -e "${SWAYNC_DIR}/${f}" ] || [ -L "${SWAYNC_DIR}/${f}" ]; then
            cp -a "${SWAYNC_DIR}/${f}" "${SWAYNC_DIR}/${f}.bak.${TS}"
            echo ":: Backed up ${SWAYNC_DIR}/${f} -> ${SWAYNC_DIR}/${f}.bak.${TS}"
        fi
        cp "${REPO_DIR}/swaync/${f}" "${SWAYNC_DIR}/${f}"
    done
    echo ":: Installed Bolt SwayNC config & style to ${SWAYNC_DIR}"
    if pgrep -x swaync >/dev/null 2>&1; then
        swaync-client -R -sw >/dev/null 2>&1 || true
        swaync-client -rs -sw >/dev/null 2>&1 || true
        echo ":: Reloaded SwayNC"
    fi
fi

if [ -x "${HOME}/.config/waybar/launch.sh" ]; then
    echo ":: Run ~/.config/waybar/launch.sh (or SUPER + SHIFT + B) to reload Waybar."
fi
