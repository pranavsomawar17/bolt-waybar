const HTML_ENTITIES = {
    amp: '&',
    lt: '<',
    gt: '>',
    quot: '"',
    apos: '\'',
    '#39': '\'',
    nbsp: ' ',
};

const MAX_NOTIFICATION_BUTTONS = 3;

const COMPACT_SUFFIX = '… (Click to expand)';

const URL_EXTRACT_RE = /https?:\/\/[^\s<>"'`]+|(?<![\w@.-])www\.[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:\/[^\s<>"'`]*)?/gi;
const ANCHOR_TAG_RE = /<a\b[^>]*\bhref\s*=\s*(?:"([^"]+)"|'([^']+)')[^>]*>([\s\S]*?)<\/a>/gi;
const MARKDOWN_LINK_RE = /\[([^\]\r\n]+)\]\((https?:\/\/[^\s)]+|www\.[^\s)]+)\)/gi;

const STRONG_OTP_FORWARD_RE = new RegExp(
    '(?:otp|one[-\\s]?time\\s+(?:password|passcode|pin|code)|passcode|verification\\s+code|security\\s+code|auth(?:entication)?\\s+code|login\\s+code|confirmation\\s+code|2fa\\s+code|mfa\\s+code|(?:your|the)\\s+(?:code|pin)|\\bcode|\\bpin)\\s*(?:is\\b|:|=|-|#)?\\s*(?:is\\s+)?[(\\[]?((?:G-)?\\d{4,8}|\\d{3}[-\\s]\\d{3})(?!\\d)',
    'gi'
);

const PASSWORD_COLON_RE = /(?:temporary\s+password|temp\s+password|one[-\s]?time\s+password|password)\s*[:=]\s*([^\s"'<>]{4,24})/gi;

const STRONG_OTP_REVERSE_RE = /(?:^|[\s(])((?:G-)?\d{4,8}|\d{3}[-\s]\d{3})(?=\s+(?:is\s+(?:your|the)\s+[\w\s-]{0,24}?(?:otp|code|pin|passcode|password)|to\s+(?:verify|confirm|log\s+in|sign\s+in)))/gi;

const NEGATIVE_NUMBER_CONTEXT_RE = /\b(?:order|invoice|ticket|issue|pr|pull\s+request|tracking|shipment|flight|room|port|version|year|total|amount|price|usd|inr|eur|gbp)\s*(?:#|no\.?|number|:)?\s*$/i;
const CURRENCY_PREFIX_RE = /[$₹€£¥]\s*$/;
const PHONE_CONTEXT_RE = /(?:\+\d{1,3}[-\s]?|\(\d{2,4}\)\s*)$/;

/**
 * Decode basic HTML/XML entities and strip markup tags from notification text.
 *
 * @param {string|null|undefined} text Raw notification text.
 * @returns {string} Plain text with normalized newlines.
 */
export function stripMarkup(text) {
    if (!text)
        return '';

    let plain = String(text)
        .replace(/\r\n?/g, '\n')
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/<\/?(?:p|div|li|tr)\b[^>]*>/gi, '\n')
        .replace(/<\/?[a-zA-Z][^>]*>/g, '');

    plain = plain.replace(/&(amp|lt|gt|quot|apos|nbsp|#39|#(\d+)|#x([0-9a-fA-F]+));/g, (match, name, dec, hex) => {
        if (dec) {
            const code = Number.parseInt(dec, 10);
            return Number.isFinite(code) && code > 0 ? String.fromCodePoint(code) : match;
        }
        if (hex) {
            const code = Number.parseInt(hex, 16);
            return Number.isFinite(code) && code > 0 ? String.fromCodePoint(code) : match;
        }
        return HTML_ENTITIES[name] ?? match;
    });

    return plain.replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * Clean trailing sentence punctuation from a matched URL while keeping balanced parens.
 *
 * @param {string} rawUrl Raw URL match.
 * @returns {string} Cleaned HTTP/HTTPS URL or empty string if invalid.
 */
function normalizeUrl(rawUrl) {
    if (!rawUrl)
        return '';

    let url = rawUrl.trim().replace(/&amp;/gi, '&');
    if (/^www\./i.test(url))
        url = `https://${url}`;

    while (url.length > 0) {
        const last = url[url.length - 1];
        if (/[.,;!?'"`>\]]/.test(last)) {
            url = url.slice(0, -1);
            continue;
        }
        if (last === ')') {
            const opens = (url.match(/\(/g) || []).length;
            const closes = (url.match(/\)/g) || []).length;
            if (closes > opens) {
                url = url.slice(0, -1);
                continue;
            }
        }
        break;
    }

    if (!/^https?:\/\/[^\s/$.?#][^\s]*$/i.test(url))
        return '';

    return url;
}

/**
 * Build a concise button label for a link.
 *
 * @param {string} url Normalized HTTP/HTTPS URL.
 * @param {string} [explicitLabel] Optional anchor or markdown label.
 * @returns {string} Button label such as "↗ Open github.com".
 */
export function formatLinkLabel(url, explicitLabel = '') {
    const cleanLabel = stripMarkup(explicitLabel).replace(/\s+/g, ' ').trim();
    if (cleanLabel && !/^https?:\/\//i.test(cleanLabel) && !/^www\./i.test(cleanLabel) && cleanLabel.length <= 18)
        return `↗ ${cleanLabel}`;

    const hostMatch = /^https?:\/\/([^/:?#]+)/i.exec(url);
    const host = hostMatch ? hostMatch[1].replace(/^www\./i, '') : '';
    if (!host)
        return '↗ Open Link';

    const clippedHost = host.length > 20 ? `${host.slice(0, 19)}…` : host;
    return `↗ Open ${clippedHost}`;
}

/**
 * Extract unique HTTP/HTTPS links from notification title/body text.
 * Supports HTML anchors, Markdown links, bare URLs, and "www." URLs.
 *
 * @param {string} rawText Combined raw text to inspect.
 * @returns {Array<{url: string, label: string}>} Deduplicated links in order of appearance.
 */
export function extractLinks(rawText) {
    if (!rawText)
        return [];

    const text = String(rawText);
    const byUrl = new Map();

    const record = (candidateUrl, label = '') => {
        const normalized = normalizeUrl(candidateUrl);
        if (!normalized)
            return;

        const cleanLabel = stripMarkup(label).trim();
        if (!byUrl.has(normalized)) {
            byUrl.set(normalized, {
                url: normalized,
                label: formatLinkLabel(normalized, cleanLabel),
            });
        }
    };

    for (const match of text.matchAll(ANCHOR_TAG_RE))
        record(match[1] || match[2], match[3]);

    for (const match of text.matchAll(MARKDOWN_LINK_RE))
        record(match[2], match[1]);

    // Decode common HTML entities before scanning bare URLs in HTML-formatted bodies.
    const entityDecoded = text.replace(/&amp;/g, '&');
    for (const match of entityDecoded.matchAll(URL_EXTRACT_RE))
        record(match[0], '');

    return [...byUrl.values()];
}

/**
 * Return true if candidate digits look like a phone number, currency, year, or order ID.
 *
 * @param {string} text Clean source text.
 * @param {number} index Match start index.
 * @param {string} rawCandidate Matched token.
 * @param {boolean} hasStrongCue Whether matched next to an explicit OTP/code keyword.
 * @returns {boolean} True when candidate should be rejected.
 */
function isFalsePositiveOtp(text, index, rawCandidate, hasStrongCue) {
    const before = text.slice(Math.max(0, index - 32), index);
    const after = text.slice(index + rawCandidate.length, index + rawCandidate.length + 12);

    if (CURRENCY_PREFIX_RE.test(before) || PHONE_CONTEXT_RE.test(before))
        return true;

    if (/^[-]\d{3,4}/.test(after) || /^:\d{2}/.test(after))
        return true;

    if (NEGATIVE_NUMBER_CONTEXT_RE.test(before))
        return true;

    // Without an explicit OTP cue, reject likely years (1900-2099).
    if (!hasStrongCue && /^(?:19|20)\d{2}$/.test(rawCandidate))
        return true;

    return false;
}

/**
 * Normalize an OTP candidate while preserving "G-" prefixes and collapsing grouped spaces/hyphens.
 *
 * @param {string} rawCandidate Raw matched OTP/password token.
 * @returns {string} Clipboard-ready code string.
 */
function normalizeOtpCandidate(rawCandidate) {
    const trimmed = rawCandidate.trim();
    if (/^G-\d{4,8}$/i.test(trimmed))
        return trimmed.toUpperCase();
    if (/^\d{3}[-\s]\d{3}$/.test(trimmed))
        return trimmed.replace(/[-\s]/g, '');
    return trimmed;
}

/**
 * Extract the primary OTP, PIN, verification code, or temporary password from a notification.
 *
 * @param {string} title Raw or plain notification title.
 * @param {string} body Raw or plain notification body.
 * @returns {string|null} Extracted code suitable for clipboard copy, or null if none found.
 */
export function extractOtpCode(title, body) {
    const plain = `${stripMarkup(title)}\n${stripMarkup(body)}`
        .replace(URL_EXTRACT_RE, ' ')
        .trim();

    if (!plain)
        return null;

    for (const regex of [STRONG_OTP_FORWARD_RE, STRONG_OTP_REVERSE_RE]) {
        regex.lastIndex = 0;
        let match;
        while ((match = regex.exec(plain)) !== null) {
            const rawToken = match[1];
            const tokenIndex = match.index + match[0].lastIndexOf(rawToken);
            if (!isFalsePositiveOtp(plain, tokenIndex, rawToken, true))
                return normalizeOtpCandidate(rawToken);
        }
    }

    PASSWORD_COLON_RE.lastIndex = 0;
    let pwMatch;
    while ((pwMatch = PASSWORD_COLON_RE.exec(plain)) !== null) {
        const candidate = pwMatch[1].replace(/[.,;!?]+$/, '');
        // Require a digit or symbol so prose like "password: required" does not trigger.
        if (candidate.length >= 4 && /[\d!@#$%^&*_+=?-]/.test(candidate))
            return candidate;
    }

    // Fallback when title already signals OTP/PIN/code or for short standalone 6-digit messages.
    const titleHasOtpCue = /\b(?:otp|pin|code|passcode|2fa|mfa|verification)\b/i.test(stripMarkup(title));
    if (titleHasOtpCue || (plain.length <= 90 && !/\b(?:order|invoice|ticket|port|total|year)\b/i.test(plain))) {
        const bareRe = titleHasOtpCue
            ? /(?:^|[\s:(])(\d{4,8})(?=$|[\s).,!?])/g
            : /(?:^|[\s:(])(\d{6})(?=$|[\s).,!?])/g;
        let bareMatch;
        while ((bareMatch = bareRe.exec(plain)) !== null) {
            const token = bareMatch[1];
            const tokenIndex = bareMatch.index + bareMatch[0].lastIndexOf(token);
            if (!isFalsePositiveOtp(plain, tokenIndex, token, titleHasOtpCue))
                return token;
        }
    }

    return null;
}

/**
 * Compute a compact notification preview when body exceeds length or line limits.
 *
 * @param {string} body Raw notification body.
 * @param {number} [maxChars=140] Maximum character threshold before compacting.
 * @param {number} [maxLines=2] Maximum non-empty line count before compacting.
 * @returns {{isCompact: boolean, compactBody: string, fullBody: string}} Compact/full body pair.
 */
export function makeCompactBody(body, maxChars = 140, maxLines = 2) {
    const fullBody = stripMarkup(body);
    if (!fullBody)
        return {isCompact: false, compactBody: '', fullBody: ''};

    const effectiveMaxChars = Math.max(40, Math.floor(maxChars));
    const lines = fullBody
        .split('\n')
        .map(line => line.replace(/[ \t]+/g, ' ').trim())
        .filter(Boolean);

    const needsCompact = fullBody.length > effectiveMaxChars || lines.length > maxLines;
    if (!needsCompact)
        return {isCompact: false, compactBody: fullBody, fullBody};

    const previewLines = lines.slice(0, maxLines).join(' · ');
    const budget = Math.max(24, effectiveMaxChars - COMPACT_SUFFIX.length - 1);

    let snippet = previewLines;
    if (snippet.length > budget) {
        snippet = snippet.slice(0, budget);
        const lastSpace = snippet.lastIndexOf(' ');
        if (lastSpace >= Math.floor(budget * 0.5))
            snippet = snippet.slice(0, lastSpace);
    }

    snippet = snippet.replace(/[.,;:\-·\s]+$/, '');
    const compactBody = snippet
        ? `${snippet} ${COMPACT_SUFFIX}`
        : COMPACT_SUFFIX;

    return {
        isCompact: true,
        compactBody,
        fullBody,
    };
}

/**
 * Plan quick action buttons and compact body metadata for a notification.
 * Respects GNOME Shell's 3-button action limit on NotificationMessage.
 *
 * @param {string} title Notification title.
 * @param {string} body Notification body.
 * @param {object} [options] Extension options and existing notification state.
 * @param {boolean} [options.enableLink=true] Whether to extract Open Link actions.
 * @param {boolean} [options.enableOtp=true] Whether to extract OTP/password copy actions.
 * @param {boolean} [options.compactLong=true] Whether to compact long message bodies.
 * @param {number} [options.maxChars=140] Character limit for compact mode.
 * @param {number} [options.existingActionCount=0] Existing action buttons already attached.
 * @param {string[]} [options.existingLabels=[]] Existing action button labels to avoid duplication.
 * @returns {{otp: string|null, links: Array<{url: string, label: string}>, compact: {isCompact: boolean, compactBody: string, fullBody: string}, actions: Array<{type: 'otp'|'link', label: string, value: string}>}}
 */
export function planNotificationActions(title, body, options = {}) {
    const {
        enableLink = true,
        enableOtp = true,
        compactLong = true,
        maxChars = 140,
        existingActionCount = 0,
        existingLabels = [],
    } = options;

    const rawCombined = `${title ?? ''}\n${body ?? ''}`;
    const otp = enableOtp ? extractOtpCode(title, body) : null;
    const links = enableLink ? extractLinks(rawCombined) : [];
    const compact = compactLong
        ? makeCompactBody(body, maxChars, 2)
        : {
            isCompact: false,
            compactBody: stripMarkup(body),
            fullBody: stripMarkup(body),
        };

    const actions = [];
    const lowerExisting = existingLabels.map(label => String(label).toLowerCase());
    let slotsLeft = Math.max(0, MAX_NOTIFICATION_BUTTONS - existingActionCount);

    if (otp && slotsLeft > 0) {
        const alreadyHasCopy = lowerExisting.some(label => label.includes(otp.toLowerCase()));
        if (!alreadyHasCopy) {
            actions.push({
                type: 'otp',
                label: `Copy ${otp}`,
                value: otp,
            });
            slotsLeft--;
        }
    }

    if (links.length > 0 && slotsLeft > 0) {
        let linksAdded = 0;
        for (const link of links) {
            if (slotsLeft <= 0 || linksAdded >= 2)
                break;

            const duplicate = lowerExisting.some(label => label.includes('open') && label.includes(link.label.toLowerCase().replace(/^↗\s*/, '')));
            if (duplicate)
                continue;

            actions.push({
                type: 'link',
                label: link.label,
                value: link.url,
            });
            slotsLeft--;
            linksAdded++;
        }
    }

    return {
        otp,
        links,
        compact,
        actions,
    };
}

/**
 * Format the top-bar active app / window pill text.
 *
 * @param {string|null|undefined} appName Resolved desktop application name.
 * @param {string|null|undefined} windowTitle Focused window title.
 * @param {'app-name'|'app-and-title'|'window-title'} [mode='app-name'] Display mode.
 * @param {number} [maxChars=34] Maximum length before ellipsizing.
 * @returns {string} Formatted single-line label or empty string when nothing is focused.
 */
export function formatActiveWindowLabel(appName, windowTitle, mode = 'app-name', maxChars = 34) {
    const cleanApp = String(appName ?? '').replace(/\s+/g, ' ').trim();
    const cleanTitle = String(windowTitle ?? '').replace(/\s+/g, ' ').trim();

    let text = '';
    if (mode === 'window-title') {
        text = cleanTitle || cleanApp;
    } else if (mode === 'app-and-title') {
        if (cleanApp && cleanTitle && cleanTitle.toLowerCase() !== cleanApp.toLowerCase())
            text = `${cleanApp} · ${cleanTitle}`;
        else
            text = cleanApp || cleanTitle;
    } else {
        text = cleanApp || cleanTitle;
    }

    if (!text)
        return '';

    const limit = Math.max(8, Math.floor(maxChars));
    if (text.length > limit)
        return `${text.slice(0, limit - 1)}…`;

    return text;
}

/**
 * Return the GLib.DateTime strftime format pattern for a clock style, or null for stock GNOME.
 *
 * @param {'waybar'|'date-time'|'time-only'|'gnome'} [style='waybar'] Clock format preset.
 * @param {boolean} [is12h=false] Whether 12-hour clock format is enabled.
 * @returns {string|null} Format pattern string or null to preserve GNOME's stock label.
 */
export function formatClockPattern(style = 'waybar', is12h = false) {
    if (style === 'gnome')
        return null;

    const timeFmt = is12h ? '%I:%M %p' : '%H:%M';
    if (style === 'time-only')
        return timeFmt;
    if (style === 'date-time')
        return `%a, %d %b · ${timeFmt}`;

    return `${timeFmt} | %a, %d %b`;
}

/**
 * Normalize a hex color string (#rgb or #rrggbb) into lowercase #rrggbb format.
 *
 * @param {string|null|undefined} hex Candidate hex color string.
 * @param {string} [fallback='#88d1ec'] Fallback color when invalid.
 * @returns {string} Valid 7-character hex color string.
 */
export function parseHexColor(hex, fallback = '#88d1ec') {
    const raw = String(hex ?? '').trim();
    const shortMatch = /^#?([0-9a-fA-F]{3})$/.exec(raw);
    if (shortMatch) {
        const [r, g, b] = shortMatch[1];
        return `#${r}${r}${g}${g}${b}${b}`.toLowerCase();
    }

    const fullMatch = /^#?([0-9a-fA-F]{6})$/.exec(raw);
    if (fullMatch)
        return `#${fullMatch[1].toLowerCase()}`;

    return fallback;
}

/**
 * Pick a high-contrast foreground color (#0b1418 or #f8fafc) for a background hex color.
 *
 * @param {string|null|undefined} hex Background hex color.
 * @returns {string} Dark or light foreground hex color.
 */
export function pickContrastForeground(hex) {
    const normalized = parseHexColor(hex);
    const r = Number.parseInt(normalized.slice(1, 3), 16) / 255;
    const g = Number.parseInt(normalized.slice(3, 5), 16) / 255;
    const b = Number.parseInt(normalized.slice(5, 7), 16) / 255;
    const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    return luminance > 0.36 ? '#003544' : '#f8fafc';
}


