"""Shared vocabulary: languages, token classes, spans. No Qt, no mobase."""
from __future__ import annotations

import re
from typing import Iterable, NamedTuple

# language id -> name shown in the selector, in menu order
LANGUAGES: dict[str, str] = {
    "json": "JSON",
    "toml": "TOML",
    "ini": "INI",
    "spid": "SPID / KID / BOS",
    "papyrus": "Papyrus",
    "log": "Log",
    "plain": "Plain text",
}

# every token class a lexer may emit; each palette styles all of them
TOKENS: tuple[str, ...] = (
    "comment",
    "section",      # [Section] / [table] names
    "key",
    "string",
    "escape",       # \n, \" ... inside strings
    "number",       # also dates and times in TOML
    "constant",     # true / false / null / NONE
    "punctuation",
    "keyword",      # Papyrus: Function, If, EndIf, Property ...
    "type",         # Papyrus: Int, Actor, ObjectReference ...
    "function",     # Papyrus: a name before (
    "formid",       # 0x00012EB7
    "plugin",       # Skyrim.esm
    "timestamp",
    "error",
    "warning",
    "info",
    "debug",
)


class Span(NamedTuple):
    """A run of `length` characters starting at `start` (Python str indices) to style as `token`.

    Spans from one line may overlap (escapes inside a string): apply them in order, later spans win.
    """
    start: int
    length: int
    token: str


_ASTRAL = re.compile("[\U00010000-\U0010FFFF]")


def to_utf16(line: str, spans: Iterable[Span]) -> list[Span]:
    """Converts spans from Python indices (code points) to Qt indices (UTF-16 code units).

    They only differ when the line holds characters outside the BMP (emoji and the like), which take two UTF-16
    units each. Lines without any are returned unchanged.
    """
    spans = list(spans)
    if not _ASTRAL.search(line):
        return spans
    offsets = [0]
    for ch in line:
        offsets.append(offsets[-1] + (2 if ord(ch) > 0xFFFF else 1))
    out = []
    for s in spans:
        a = offsets[s.start]
        b = offsets[min(s.start + s.length, len(line))]
        out.append(Span(a, b - a, s.token))
    return out
