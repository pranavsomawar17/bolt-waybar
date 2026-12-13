#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    --keybindings)
        if [ -x "${HOME}/.config/hypr/scripts/keybindings.sh" ]; then
            exec "${HOME}/.config/hypr/scripts/keybindings.sh"
        fi
        exit 0
        ;;
    ""|--launch)
        if [ -x "${HOME}/.config/ml4w/scripts/ml4w-launcher" ]; then
            exec "${HOME}/.config/ml4w/scripts/ml4w-launcher"
        elif command -v walker >/dev/null 2>&1; then
            exec walker
        elif command -v rofi >/dev/null 2>&1; then
            pkill rofi >/dev/null 2>&1 || true
            exec rofi -show drun -replace -i
        elif command -v wofi >/dev/null 2>&1; then
            pkill wofi >/dev/null 2>&1 || true
            exec wofi --show drun
        elif command -v fuzzel >/dev/null 2>&1; then
            exec fuzzel
        else
            command -v notify-send >/dev/null 2>&1 && notify-send -a "Bolt" "No application launcher found" "Install walker, rofi, wofi, or fuzzel."
            exit 1
        fi
        ;;
    *)
        echo "Usage: $0 [--launch|--keybindings]" >&2
        exit 1
        ;;
esac
