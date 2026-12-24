#!/usr/bin/env bash
set -euo pipefail

UUID="bolt-gnome@pranavsomawar17.github.io"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
EXTENSIONS_DIR="${HOME}/.local/share/gnome-shell/extensions"
TARGET_DIR="${EXTENSIONS_DIR}/${UUID}"

usage() {
    cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Options:
  --copy         Copy files instead of creating a symlink
  --uninstall    Disable and remove the installed extension
  -h, --help     Show this help message
EOF
}

MODE="symlink"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --copy)
            MODE="copy"
            shift
            ;;
        --uninstall)
            MODE="uninstall"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

if [[ "$MODE" == "uninstall" ]]; then
    if command -v gnome-extensions >/dev/null 2>&1; then
        gnome-extensions disable "$UUID" >/dev/null 2>&1 || true
    fi
    rm -rf "$TARGET_DIR"
    echo "Uninstalled ${UUID} from ${TARGET_DIR}."
    exit 0
fi

if ! command -v glib-compile-schemas >/dev/null 2>&1; then
    echo "Error: glib-compile-schemas is required to compile GSettings schemas." >&2
    exit 1
fi

echo "Compiling GSettings schema in ${SCRIPT_DIR}/schemas..."
glib-compile-schemas "${SCRIPT_DIR}/schemas"

mkdir -p "$EXTENSIONS_DIR"
rm -rf "$TARGET_DIR"

if [[ "$MODE" == "copy" ]]; then
    mkdir -p "$TARGET_DIR"
    cp -r \
        "${SCRIPT_DIR}/metadata.json" \
        "${SCRIPT_DIR}/extension.js" \
        "${SCRIPT_DIR}/prefs.js" \
        "${SCRIPT_DIR}/stylesheet.css" \
        "${SCRIPT_DIR}/icons" \
        "${SCRIPT_DIR}/lib" \
        "${SCRIPT_DIR}/schemas" \
        "$TARGET_DIR/"
    echo "Copied ${UUID} to ${TARGET_DIR}."
else
    ln -s "$SCRIPT_DIR" "$TARGET_DIR"
    echo "Symlinked ${TARGET_DIR} -> ${SCRIPT_DIR}."
fi

if command -v gnome-extensions >/dev/null 2>&1; then
    if gnome-extensions enable "$UUID" >/dev/null 2>&1; then
        echo "Enabled ${UUID}."
    else
        echo "Installed ${UUID}. Restart your GNOME session (log out/in on Wayland, or Alt+F2 -> 'r' on X11) and run:"
        echo "  gnome-extensions enable ${UUID}"
    fi
else
    echo "Installed ${UUID}. Log out and back in on GNOME, then enable Bolt GNOME in Extensions."
fi
