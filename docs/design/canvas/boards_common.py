"""Shared tokens, fonts and SVG icon helpers for the Lumen design boards."""

FONT_LINK = (
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
    'family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">'
)
SANS = "'IBM Plex Sans', 'Helvetica Neue', Arial, sans-serif"
MONO = "'IBM Plex Mono', 'SF Mono', Menlo, Consolas, monospace"

# Console (dark ops room) surfaces
BG = "#0f1216"
PANEL = "#151a21"
PANEL2 = "#1b222b"
LINE = "#273040"
LINE2 = "#324056"
INK = "#e6eaf0"
INK2 = "#9aa6b6"
INK3 = "#7c8797"

# Tier palette - validated with the dataviz palette validator (dark mode, all checks pass)
TIER = {
    "T0-D": "#d55181",
    "T0": "#3987e5",
    "T1": "#d95926",
    "T2": "#199e70",
    "T3": "#9085e9",
    "T4": "#c98500",
}
# Status colours (reserved, never reused as series)
GOOD = "#2fa84f"
WARN = "#fab219"
SERIOUS = "#ec835a"
CRIT = "#e0474a"

# Supply sources: one cyan hue, light -> dark (magnitude stack, direct-labelled)
SRC = [
    ("Private EVs (V2G)", "#8ad6ea"),
    ("Buses + vans", "#4db5d6"),
    ("Taxi / car-share", "#2492b5"),
    ("Batteries", "#186f8c"),
    ("Gensets", "#124f66"),
    ("PV", "#e3c766"),
]

# Citizen (light, warm) surfaces
C_BG = "#faf7f2"
C_CARD = "#ffffff"
C_LINE = "#e8e1d6"
C_INK = "#1d1a17"
C_INK2 = "#6b645c"
C_INK3 = "#9a928a"
C_ACCENT = "#0f6e8c"
C_ACCENT2 = "#c9622a"


def icon(name, size=16, color="currentColor", sw=1.6):
    paths = {
        "layers": '<path d="M12 3 3 8l9 5 9-5-9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 16 9 5 9-5"/>',
        "pause": '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
        "play": '<path d="M7 5v14l11-7-7-4.5Z"/>',
        "bell": '<path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2H4.5L6 17Z"/><path d="M10 21a2 2 0 0 0 4 0"/>',
        "bolt": '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z"/>',
        "pin": '<path d="M12 22s7-6.5 7-12a7 7 0 0 0-14 0c0 5.5 7 12 7 12Z"/><circle cx="12" cy="10" r="2.5"/>',
        "battery": '<rect x="2" y="7" width="18" height="10" rx="2"/><path d="M22 11v2"/><path d="M6 11v2M9 11v2M12 11v2"/>',
        "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5"/>',
        "wind": '<path d="M3 8h11a3 3 0 1 0-3-3"/><path d="M3 12h16a3 3 0 1 1-3 3"/><path d="M3 16h8a2 2 0 1 1-2 2"/>',
        "thermo": '<path d="M10 14.5V5a2 2 0 1 1 4 0v9.5a4 4 0 1 1-4 0Z"/><path d="M12 10v6"/>',
        "alert": '<path d="M12 3 2 21h20L12 3Z"/><path d="M12 10v5"/><path d="M12 18v.5"/>',
        "chev": '<path d="m9 6 6 6-6 6"/>',
        "chevd": '<path d="m6 9 6 6 6-6"/>',
        "check": '<path d="m4 12 5 5L20 6"/>',
        "x": '<path d="M6 6l12 12M18 6 6 18"/>',
        "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
        "search": '<circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5"/>',
        "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        "home": '<path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/>',
        "car": '<path d="M4 15v-3l2-5h12l2 5v3"/><path d="M4 15h16v3H4z"/><circle cx="7.5" cy="18" r="1.5"/><circle cx="16.5" cy="18" r="1.5"/>',
        "plug": '<path d="M9 3v5M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0V8Z"/><path d="M12 17v4"/>',
        "shield": '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3Z"/>',
        "hospital": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M12 8v8M8 12h8"/>',
        "drop": '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11Z"/>',
        "radio": '<circle cx="12" cy="13" r="3"/><path d="M6.5 7.5a8 8 0 0 0 0 11M17.5 7.5a8 8 0 0 1 0 11M4 5a12 12 0 0 0 0 16M20 5a12 12 0 0 1 0 16"/>',
        "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
        "bus": '<rect x="4" y="4" width="16" height="14" rx="2"/><path d="M4 11h16M8 18v2M16 18v2"/><circle cx="8" cy="15" r="1"/><circle cx="16" cy="15" r="1"/>',
        "leaf": '<path d="M20 4c-9 0-15 5-15 12a5 5 0 0 0 5 4c7 0 10-7 10-16Z"/><path d="M5 20c3-4 6-7 10-10"/>',
        "euro": '<path d="M18 6a7 7 0 1 0 0 12"/><path d="M5 10h10M5 14h10"/>',
        "wave": '<path d="M2 12c2-4 4-4 6 0s4 4 6 0 4-4 6 0"/>',
        "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
        "share": '<path d="M12 3v12"/><path d="m8 7 4-4 4 4"/><path d="M5 12v7h14v-7"/>',
        "flag": '<path d="M5 21V4h11l-1 4h5l-1 4H15"/>',
        "expand": '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',
        "collapse": '<path d="M4 10V4h6M20 14v6h-6M4 4l7 7M20 20l-7-7"/>',
        "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    }
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths[name]}</svg>'
    )


def head(body_css):
    return (
        "<!doctype html>\n<html>\n<head>\n  <meta charset=\"utf-8\">\n"
        "  <script src=\"./support.js\"></script>\n</head>\n<body>\n<x-dc>\n<helmet>\n"
        f"  {FONT_LINK}\n  <style>\n{body_css}\n  </style>\n</helmet>\n"
    )


TAIL = "</x-dc>\n</body>\n</html>\n"


def write(name, html):
    with open(name, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"wrote {name} ({len(html)//1024} KB)")


def logo(size, ink, accent=None):
    """Lumen mark (direction B, "Cell"): resilience hexagon with an energised core. Core colour = accent."""
    a = accent or ink
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" aria-label="Lumen">'
            f'<path d="M12 2.5 20.2 7.25v9.5L12 21.5 3.8 16.75v-9.5L12 2.5Z" fill="none" stroke="{ink}" stroke-width="1.8" stroke-linejoin="round"/>'
            f'<circle cx="12" cy="12" r="3.6" fill="{a}"/></svg>')
