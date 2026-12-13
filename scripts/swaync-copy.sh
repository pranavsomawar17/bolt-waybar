#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENHANCER="${SCRIPT_DIR}/swaync-enhancer.py"
RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp}"
LATEST_FILE="${RUNTIME_DIR}/bolt-swaync-latest.txt"

clean_body() {
    python3 -c '
import html, re, sys
raw = sys.stdin.read()
raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
raw = re.sub(r"</?(?:b|i|u|s|tt|big|small|sub|sup|span|a|img|p|div|font|strong|em)\b[^>]*>", "", raw, flags=re.I)
print(html.unescape(raw).strip(), end="")
'
}

extract_otp_code() {
    python3 -c '
import re, sys
text = sys.stdin.read()

scrubbed = re.sub(r"https?://\S+", " ", text)
scrubbed = re.sub(r"(?<!\w)\+\d[\d\s\-().]{6,18}\d(?!\d)", " ", scrubbed)
scrubbed = re.sub(r"\(\d{3}\)\s*\d{3}[\s-]?\d{4}\b", " ", scrubbed)
scrubbed = re.sub(r"\b(?:\d[\s-]?){10,15}\b", " ", scrubbed)

for pat in (
    r"(?:otp|code|pin|passcode|token|verify|verification|2fa|auth(?:entication)?)\b[^0-9\n]{0,24}([0-9]{4,8})\b",
    r"\b([0-9]{4,8})\b(?=\s+(?:is\s+your|is\s+the|verification|otp|code|pin))",
):
    for m in re.finditer(pat, scrubbed, flags=re.I):
        val = m.group(1)
        if len(val) == 4 and 1900 <= int(val) <= 2099:
            continue
        print(val, end="")
        raise SystemExit(0)

candidates = []
for m in re.finditer(r"(?<!\d)(\d{4,8})(?!\d)", scrubbed):
    val = m.group(1)
    if len(val) == 4 and 1900 <= int(val) <= 2099:
        continue
    candidates.append(val)
if candidates:
    print(candidates[-1], end="")
'
}

kdeconnect_latest_text() {
    python3 - <<'PY' 2>/dev/null || true
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
has_owner = bus.call_sync(
    "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
    "NameHasOwner", GLib.Variant("(s)", ("org.kde.kdeconnect",)),
    None, Gio.DBusCallFlags.NONE, 1000, None
).unpack()[0]
if not has_owner:
    raise SystemExit(0)

devs = bus.call_sync(
    "org.kde.kdeconnect", "/modules/kdeconnect", "org.kde.kdeconnect.daemon",
    "devices", GLib.Variant("(bb)", (True, True)),
    None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None
).unpack()[0]

for dev in devs:
    nids = bus.call_sync(
        "org.kde.kdeconnect", f"/modules/kdeconnect/devices/{dev}/notifications",
        "org.kde.kdeconnect.device.notifications", "activeNotifications",
        None, None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None
    ).unpack()[0]
    for nid in nids:
        props = bus.call_sync(
            "org.kde.kdeconnect", f"/modules/kdeconnect/devices/{dev}/notifications/{nid}",
            "org.freedesktop.DBus.Properties", "GetAll",
            GLib.Variant("(s)", ("org.kde.kdeconnect.device.notifications.notification",)),
            None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None
        ).unpack()[0]
        if props.get("silent"):
            continue
        text = str(props.get("text") or props.get("ticker") or props.get("title") or "").strip()
        if text:
            print(text, end="")
            raise SystemExit(0)
PY
}

notify_user() {
    local title="$1"
    local msg="$2"
    if command -v notify-send >/dev/null 2>&1; then
        notify-send -a "Bolt Copy" -t 1800 \
            -h string:x-canonical-private-synchronous:bolt-copy \
            "$title" "$msg" || true
    fi
}

get_latest_text() {
    if [ -s "$LATEST_FILE" ]; then
        cat "$LATEST_FILE"
    else
        kdeconnect_latest_text
    fi
}

case "${1:-}" in
    --save)
        app="${SWAYNC_APP_NAME:-}"
        summary="${SWAYNC_SUMMARY:-}"
        body="${SWAYNC_BODY:-}"
        augmented="${SWAYNC_HINT_X_BOLT_AUGMENTED:-}"
        if [ "$app" = "Bolt Copy" ] || [ "$app" = "Bolt Agent" ] || [ "$app" = "Bolt" ]; then
            exit 0
        fi
        if [ "$augmented" = "true" ] || [ "$augmented" = "1" ]; then
            exit 0
        fi

        text=""
        if [ -n "$body" ]; then
            text="$(printf '%s' "$body" | clean_body)"
        elif [ -n "$summary" ]; then
            text="$(printf '%s' "$summary" | clean_body)"
        fi
        if [ -n "$text" ]; then
            printf '%s' "$text" > "$LATEST_FILE"
        fi

        if [ -x "${ENHANCER}" ]; then
            "${ENHANCER}" --emit >/dev/null 2>&1 || true
        fi
        ;;
    --copy)
        text="$(get_latest_text)"
        if [ -z "$text" ]; then
            notify_user "No notification to copy" "Waiting for next notification."
            exit 0
        fi
        printf '%s' "$text" | wl-copy
        preview="$(printf '%s' "$text" | tr '\n' ' ' | cut -c1-70)"
        notify_user "Copied message" "$preview"
        ;;
    --copy-code)
        text="$(get_latest_text)"
        if [ -z "$text" ]; then
            notify_user "No notification" "Waiting for next notification."
            exit 0
        fi
        code="$(printf '%s' "$text" | extract_otp_code)"
        if [ -z "$code" ]; then
            notify_user "No code found" "Use Copy Message to copy the full text."
            exit 0
        fi
        printf '%s' "$code" | wl-copy
        notify_user "Copied code" "$code"
        ;;
    --open-link)
        text="$(get_latest_text)"
        if [ -z "$text" ]; then
            notify_user "No notification" "Waiting for next notification."
            exit 0
        fi
        url="$(printf '%s' "$text" | "${ENHANCER}" --extract-links | head -n 1 || true)"
        if [ -z "$url" ]; then
            notify_user "No link found" "Latest notification has no HTTP/HTTPS link."
            exit 0
        fi
        xdg-open "$url" >/dev/null 2>&1 &
        notify_user "Opening link" "$url"
        ;;
    *)
        echo "Usage: $0 [--save|--copy|--copy-code|--open-link]" >&2
        exit 1
        ;;
esac
