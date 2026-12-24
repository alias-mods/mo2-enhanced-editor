"""The file types the preview window opens with us, and Preview Base's blacklist. No Qt, no mobase."""
from __future__ import annotations

from typing import Iterable

# setting name -> the extensions it stands for, in the order the settings page shows them
FILE_TYPES: dict[str, tuple[str, ...]] = {
    "txt": ("txt",),
    "ini": ("ini",),
    "cfg": ("cfg",),
    "json": ("json", "jsonc", "json5"),
    "toml": ("toml",),
    "psc": ("psc",),
    "log": ("log",),
}


def parse_extensions(text: str) -> set[str]:
    """"txt, .INI" -> {"txt", "ini"}"""
    return {e for part in text.split(",") if (e := part.strip().lower().lstrip("."))}


def types_off(text: str) -> list[str]:
    """The file types a `preview_types_off` value turns off. Unknown names are ignored."""
    named = parse_extensions(text)
    return [t for t in FILE_TYPES if t in named]


def extensions_of(types: Iterable[str]) -> set[str]:
    return {e for t in types for e in FILE_TYPES[t]}


def supported(off_text: str) -> set[str]:
    """The extensions to preview. Everything is on unless turned off, so a new type starts on."""
    off = types_off(off_text)
    return extensions_of(t for t in FILE_TYPES if t not in off)


def blacklist_with(blacklist: str, extensions: set[str]) -> str:
    """`blacklist` plus the extensions it lacks; unchanged when it has them all."""
    missing = sorted(extensions - parse_extensions(blacklist))
    return ",".join([p for p in (blacklist.strip().strip(","),) if p] + missing) if missing else blacklist


def blacklist_without(blacklist: str, extensions: set[str]) -> str:
    """`blacklist` minus these extensions; unchanged when it has none of them."""
    if not parse_extensions(blacklist) & extensions:
        return blacklist
    return ",".join(p.strip() for p in blacklist.split(",") if p.strip() and not parse_extensions(p) & extensions)
