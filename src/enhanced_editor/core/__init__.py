"""Pure-Python core: detection, lexers, palettes. Must never import mobase or Qt (it is unit-tested without MO2)."""

from .detect import DEFAULT_RULES, Detection, detect, sniff
from .lexers import LEXERS, lex_text
from .model import LANGUAGES, TOKENS, Span, to_utf16
from .themes import DARK, LIGHT, PALETTES, Palette, Style, contrast_ratio, is_dark, palette_for

__all__ = [
    "DEFAULT_RULES", "Detection", "detect", "sniff",
    "LEXERS", "lex_text",
    "LANGUAGES", "TOKENS", "Span", "to_utf16",
    "DARK", "LIGHT", "PALETTES", "Palette", "Style", "contrast_ratio", "is_dark", "palette_for",
]
