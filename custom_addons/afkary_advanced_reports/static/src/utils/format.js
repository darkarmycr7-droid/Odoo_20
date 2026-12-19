import { cookie } from "@web/core/browser/cookie";
import { deserializeDate, deserializeDateTime, formatDate, formatDateTime } from "@web/core/l10n/dates";
import { formatFloat, formatInteger, formatMonetary } from "@web/views/fields/formatters";

/** Format a raw report value; the server sends numbers unformatted. */
export function formatValue(value, unit, currencyId, { compact = false } = {}) {
    if (value === null || value === undefined || value === false) {
        return "";
    }
    switch (unit) {
        case "monetary":
            return formatMonetary(value, { currencyId, humanReadable: compact });
        case "number":
        case "integer":
            return formatInteger(value, { humanReadable: compact });
        case "float":
            return formatFloat(value, { digits: [16, 2], human_readable: compact });
        case "percent":
            return `${formatFloat(value, { digits: [16, 1] })} %`;
        case "date":
            return formatDate(deserializeDate(String(value).slice(0, 10)));
        case "datetime":
            // server datetimes are UTC "YYYY-MM-DD HH:MM:SS"; shown in the user's time zone
            return formatDateTime(deserializeDateTime(String(value).slice(0, 19)));
        default:
            return String(value);
    }
}

/** "+12.4 %" / "−3.0 %"; null when there is nothing to compare with. */
export function formatGrowth(growth) {
    if (growth === null || growth === undefined) {
        return null;
    }
    const sign = growth > 0 ? "+" : growth < 0 ? "−" : "";
    return `${sign}${formatFloat(Math.abs(growth), { digits: [16, 1] })} %`;
}

export function isDarkMode() {
    return cookie.get("color_scheme") === "dark";
}

/**
 * Categorical palette, fixed slot order (validated for colour-vision
 * deficiency on adjacent pairs in light and dark mode). Colour follows the
 * series identity: a series keeps its slot whatever else is displayed.
 */
const SERIES = {
    light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
};

export function seriesColor(slot) {
    const palette = isDarkMode() ? SERIES.dark : SERIES.light;
    return palette[(Math.max(slot, 1) - 1) % palette.length];
}

export function chartInk() {
    return isDarkMode()
        ? { text: "#efefef", muted: "#9c9c9c", grid: "rgba(255,255,255,0.08)", surface: "#262a36" }
        : { text: "#191919", muted: "#666666", grid: "rgba(0,0,0,0.06)", surface: "#ffffff" };
}
