"""Light and dark palettes as plain data, plus the colour maths to pick one. No Qt, no mobase.

Token colours are checked by the tests for contrast against the base background and against the backgrounds
common MO2 styles use for their editors, so they stay readable whatever stylesheet is active.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import TOKENS


@dataclass(frozen=True)
class Style:
    color: str            # "#RRGGBB"
    bold: bool = False
    italic: bool = False


@dataclass(frozen=True)
class Palette:
    name: str             # "dark" or "light"
    base: dict[str, str] = field(default_factory=dict)
    tokens: dict[str, Style] = field(default_factory=dict)


# base: colours for the views we draw ourselves (preview, gutter, find bar). In MO2's own editor the
# stylesheet's background and text colours win; only the token colours apply there.
DARK = Palette(
    name="dark",
    base={
        "background": "#1E1E1E",
        "foreground": "#D4D4D4",
        "gutter_background": "#1E1E1E",
        "gutter_foreground": "#858585",
        "gutter_active": "#C6C6C6",
        "current_line": "#2A2D2E",
        "find_match": "#623315",
        "find_current": "#8A5A12",
        # compare window: lines only on the left, only on the right, changed on both, changed characters
        "diff_removed": "#4A2026",
        "diff_added": "#1F3D29",
        "diff_changed": "#1B2A3D",
        "diff_char": "#253F63",
    },
    tokens={
        "comment": Style("#999999", italic=True),
        "section": Style("#4EC9B0", bold=True),
        "key": Style("#9CDCFE"),
        "string": Style("#CE9178"),
        "escape": Style("#D7BA7D"),
        "number": Style("#B5CEA8"),
        "constant": Style("#6CA8E0"),
        "punctuation": Style("#8C8C8C"),
        "keyword": Style("#C586C0"),
        "type": Style("#4EC9B0"),
        "function": Style("#DCDCAA"),
        "formid": Style("#DCDCAA"),
        "plugin": Style("#C586C0"),
        "timestamp": Style("#8C96A0"),
        "error": Style("#FF6B6B", bold=True),
        "warning": Style("#CCA700", bold=True),
        "info": Style("#4EA1FF"),
        "debug": Style("#8C8C8C"),
    },
)

LIGHT = Palette(
    name="light",
    base={
        "background": "#FFFFFF",
        "foreground": "#1F1F1F",
        "gutter_background": "#FFFFFF",
        "gutter_foreground": "#6E7781",
        "gutter_active": "#1F1F1F",
        "current_line": "#F2F5F9",
        "find_match": "#FFE8A3",
        "find_current": "#FFC94D",
        "diff_removed": "#FFE3E5",
        "diff_added": "#DCF5E2",
        "diff_changed": "#E1ECFB",
        "diff_char": "#BCD5F7",
    },
    tokens={
        "comment": Style("#737373", italic=True),
        "section": Style("#1B6E85", bold=True),
        "key": Style("#0451A5"),
        "string": Style("#A31515"),
        "escape": Style("#C80000"),
        "number": Style("#06754D"),
        "constant": Style("#0000FF"),
        "punctuation": Style("#6E6E6E"),
        "keyword": Style("#AF00DB"),
        "type": Style("#1B6E85"),
        "function": Style("#795E26"),
        "formid": Style("#795E26"),
        "plugin": Style("#AF00DB"),
        "timestamp": Style("#6E7781"),
        "error": Style("#CD3131", bold=True),
        "warning": Style("#8A5C00", bold=True),
        "info": Style("#0070C1"),
        "debug": Style("#6E6E6E"),
    },
)

PALETTES = {"dark": DARK, "light": LIGHT}
assert all(set(p.tokens) == set(TOKENS) for p in PALETTES.values()), "every palette must style every token"


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        raise ValueError(f"not a #RRGGBB colour: {color!r}")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """WCAG 2 relative luminance, 0 (black) to 1 (white)."""
    def channel(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(a: str | tuple[int, int, int], b: str | tuple[int, int, int]) -> float:
    la = relative_luminance(hex_to_rgb(a) if isinstance(a, str) else a)
    lb = relative_luminance(hex_to_rgb(b) if isinstance(b, str) else b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def is_dark(background: str | tuple[int, int, int]) -> bool:
    """True when light text reads better than dark text on this background."""
    return contrast_ratio(background, "#FFFFFF") > contrast_ratio(background, "#000000")


def palette_for(mode: str = "auto", background: str | tuple[int, int, int] | None = None) -> Palette:
    """mode "dark" / "light" forces a palette; "auto" picks from the background (dark when unknown)."""
    if mode in PALETTES:
        return PALETTES[mode]
    if background is None:
        return DARK
    return DARK if is_dark(background) else LIGHT
