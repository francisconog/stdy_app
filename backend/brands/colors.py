"""Color arithmetic for brand palettes: WCAG contrast and sRGB mixing, matching the frontend's styles.css.

A brand picks three colors; everything else its pages wear is derived here, so that text stays readable in
both themes whatever the teacher picks. The default values in styles.css are the platform's own palette.
"""
import re

from django.utils.translation import gettext as _

HEX = re.compile(r"^#[0-9a-f]{6}$")
WHITE, BLACK = "#ffffff", "#000000"
# the surfaces in styles.css that accent text sits on, and the two text colors used on colored backgrounds
LIGHT_SURFACES = ("#ffffff", "#f1f1f1")  # --card, --bg (light)
DARK_SURFACES = ("#2e2e2e", "#1f1d1c")  # --card, --bg (dark)
LIGHT_TEXT, DARK_TEXT = "#f1f1f1", "#2e2e2e"
TEXT_CONTRAST = 4.5  # WCAG AA for body text
UI_CONTRAST = 3.0  # WCAG AA for non-text marks (the top bar's active underline)


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _luminance(color: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(color: str, other: str, amount: float) -> str:
    """`color` with `amount` (0–1) of `other` mixed in, like CSS color-mix(in srgb, …)."""
    return "#" + "".join(f"{round(a + (b - a) * amount):02x}" for a, b in zip(_rgb(color), _rgb(other)))


def text_on(background: str) -> str:
    """The more readable of the palette's light and dark text colors on `background`."""
    return max((LIGHT_TEXT, DARK_TEXT), key=lambda t: contrast(t, background))


def palette(accent: str, accent_dark: str, topbar: str) -> dict[str, str]:
    """The CSS custom properties a brand sets (styles.css reads each as `var(--brand-…, <platform default>)`).

    accent: links, buttons and selection in the light theme; accent_dark: the same in the dark theme (a light
    color: it sits on charcoal); topbar: the bar at the top of every page, in both themes.
    """
    highlight = accent_dark if contrast(accent_dark, topbar) >= UI_CONTRAST else text_on(topbar)
    return {
        "--brand-light-accent": accent,
        "--brand-light-accent-hover": mix(accent, BLACK, 0.35),
        "--brand-light-accent-contrast": text_on(accent),
        "--brand-light-tag-bg": mix(accent_dark, WHITE, 0.75),
        "--brand-light-tag-text": mix(accent, BLACK, 0.35),
        "--brand-dark-accent": accent_dark,
        "--brand-dark-accent-hover": mix(accent_dark, WHITE, 0.3),
        "--brand-dark-accent-contrast": text_on(accent_dark),
        "--brand-dark-tag-bg": topbar,
        "--brand-dark-tag-text": mix(accent_dark, WHITE, 0.3),
        "--brand-topbar-bg": topbar,
        "--brand-topbar-text": text_on(topbar),
        "--brand-topbar-highlight": highlight,
        "--brand-topbar-highlight-text": text_on(highlight),
    }


def problems(accent: str, accent_dark: str, topbar: str) -> dict[str, str]:
    """What makes this palette unreadable, by field: empty when every text and mark has enough contrast."""
    out = {}
    for field, color in (("accent", accent), ("accent_dark", accent_dark), ("topbar", topbar)):
        if not HEX.match(color or ""):
            out[field] = _("Use a color like #8c1b28.")
    if out:
        return out
    if min(contrast(accent, s) for s in LIGHT_SURFACES) < TEXT_CONTRAST:
        out["accent"] = _("Too light: links and buttons in this color are hard to read on the light theme.")
    if min(contrast(accent_dark, s) for s in DARK_SURFACES) < TEXT_CONTRAST:
        out["accent_dark"] = _("Too dark: links and buttons in this color are hard to read on the dark theme.")
    if contrast(topbar, text_on(topbar)) < TEXT_CONTRAST:
        out["topbar"] = _("The menu's text is hard to read on this color: pick a darker or a lighter one.")
    if not out:
        p = palette(accent, accent_dark, topbar)
        if contrast(p["--brand-light-tag-text"], p["--brand-light-tag-bg"]) < TEXT_CONTRAST:
            out["accent_dark"] = _("Labels in the light theme are hard to read with this pair of accents.")
        elif contrast(p["--brand-dark-tag-text"], p["--brand-dark-tag-bg"]) < TEXT_CONTRAST:
            out["topbar"] = _("Labels in the dark theme are hard to read with this top bar color.")
    return out
