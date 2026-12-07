"""Merge by key for INI and TOML: one file's layout (sections, comments, order, new keys) with another file's
values. The compare window's wand: a mod was updated, its settings file gained keys, your copy is outdated, and
you want the new file with your values.

There is no common ancestor, so this does not guess who changed what: for every key both files have, the
values file wins; keys only the layout file has keep their new defaults; keys only the values file has are
left out and reported. Pure Python, no Qt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LANGUAGES = ("ini", "toml")

_INI_SECTION = re.compile(r"^\s*\[([^\]]*)\]")
_TOML_TABLE = re.compile(r"^\s*(\[\[?)\s*(.+?)\s*\]\]?\s*(?:#.*)?$")
_INI_COMMENT = re.compile(r"\s[;#].*$")


@dataclass
class Entry:
    section: str
    key: str
    occurrence: int           # nth time this key appears in this section (duplicates are matched in order)
    first: int                # line index of `key = ...`
    last: int                 # last line of the value (TOML values can span lines)
    eq: int                   # column of the `=`
    shown: str = ""           # "[Section] key" as written, for reports

    @property
    def id(self) -> tuple[str, str, int]:
        return self.section, self.key, self.occurrence

    def label(self) -> str:
        return self.shown if not self.occurrence else f"{self.shown} #{self.occurrence + 1}"


@dataclass
class MergeResult:
    text: str
    kept: list[str] = field(default_factory=list)      # your value differs from the new default: kept
    same: int = 0                                      # same value on both sides
    new: list[str] = field(default_factory=list)       # only in the layout file: its value stays
    dropped: list[str] = field(default_factory=list)   # only in the values file: left out

    def summary(self) -> str:
        parts = [f"{len(self.kept)} of your values kept"]
        if self.same:
            parts.append(f"{self.same} already the same")
        if self.new:
            parts.append(f"{len(self.new)} new keys with their new defaults")
        if self.dropped:
            parts.append(f"{len(self.dropped)} of your keys are not in the new file and were left out")
        return ", ".join(parts) + "."


# ---------------------------------------------------------------------- parsing

def _toml_key_end(line: str) -> int:
    """Column of the `=` after a TOML key (quoted keys may hold `=`), or -1."""
    i, quote = 0, ""
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 2
                continue
            if c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c == "#":
            return -1
        elif c == "=":
            return i
        i += 1
    return -1


class _TomlScanner:
    """Follows strings and brackets across lines to find where a TOML value ends."""

    def __init__(self):
        self.depth = 0
        self.multiline = ""   # '"""' or "'''" while inside one

    def feed(self, text: str) -> bool:
        """True once the value is complete after this text."""
        i = 0
        while i < len(text):
            if self.multiline:
                if text.startswith(self.multiline, i):
                    i += 3
                    self.multiline = ""
                    continue
                if text[i] == "\\" and self.multiline == '"""':
                    i += 2
                    continue
                i += 1
                continue
            c = text[i]
            if text.startswith('"""', i) or text.startswith("'''", i):
                self.multiline = text[i:i + 3]
                i += 3
                continue
            if c in "\"'":
                end = i + 1
                while end < len(text) and text[end] != c:
                    end += 2 if (c == '"' and text[end] == "\\") else 1
                i = end + 1
                continue
            if c == "#":
                break
            if c in "[{":
                self.depth += 1
            elif c in "]}":
                self.depth = max(0, self.depth - 1)
            i += 1
        return not self.multiline and self.depth == 0


def parse(lines: list[str], language: str) -> list[Entry]:
    entries: list[Entry] = []
    section, shown_section, counts, tables = "", "", {}, {}
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped[0] in (";#" if language == "ini" else "#"):
            i += 1
            continue
        if language == "ini":
            m = _INI_SECTION.match(line)
            if m:
                shown_section = m.group(1).strip()
                section = shown_section.lower()
                i += 1
                continue
            eq = line.find("=")
            if eq <= 0 or not line[:eq].strip():
                i += 1
                continue
            shown_key = line[:eq].strip()
            key = shown_key.lower()
            last = i
        else:
            m = _TOML_TABLE.match(line)
            if m and _toml_key_end(line) < 0:
                name = shown_section = m.group(2)
                if m.group(1) == "[[":  # array of tables: each [[x]] is its own section
                    tables[name] = tables.get(name, -1) + 1
                    section = f"{name}#{tables[name]}"
                else:
                    section = name
                i += 1
                continue
            eq = _toml_key_end(line)
            if eq <= 0:
                i += 1
                continue
            key = shown_key = line[:eq].strip()
            scanner, last = _TomlScanner(), i
            done = scanner.feed(line[eq + 1:])
            while not done and last + 1 < len(lines):
                last += 1
                done = scanner.feed("\n" + lines[last])
        n = counts.get((section, key), 0)
        counts[(section, key)] = n + 1
        shown = f"[{shown_section}] {shown_key}" if shown_section else shown_key
        entries.append(Entry(section, key, n, i, last, eq, shown))
        i = last + 1
    return entries


# ---------------------------------------------------------------------- merging

def _value(lines: list[str], e: Entry) -> list[str]:
    return [lines[e.first][e.eq + 1:].lstrip()] + lines[e.first + 1:e.last + 1]


def _comparable(value: list[str], language: str) -> str:
    text = "\n".join(v.rstrip() for v in value)
    if language == "ini":
        text = _INI_COMMENT.sub("", text)
    return text.strip()


def merge_values(layout: str, values: str, language: str) -> MergeResult:
    """`layout` gives the file's shape (and the defaults of new keys), `values` the values to keep."""
    if language not in LANGUAGES:
        raise ValueError(f"no key merge for {language!r}")
    lay = layout.replace("\r\n", "\n").split("\n")
    val = values.replace("\r\n", "\n").split("\n")
    theirs = {e.id: e for e in parse(val, language)}
    result = MergeResult("")
    out: list[str] = []
    seen = set()
    entries = {e.first: e for e in parse(lay, language)}
    i = 0
    while i < len(lay):
        e = entries.get(i)
        if e is None:
            out.append(lay[i])
            i += 1
            continue
        mine = theirs.get(e.id)
        if mine is None:
            result.new.append(e.label())
            out.extend(lay[e.first:e.last + 1])
        else:
            seen.add(e.id)
            new_value, my_value = _value(lay, e), _value(val, mine)
            if _comparable(new_value, language) == _comparable(my_value, language):
                result.same += 1
                out.extend(lay[e.first:e.last + 1])
            else:
                result.kept.append(e.label())
                rest = lay[e.first][e.eq + 1:]
                gap = rest[:len(rest) - len(rest.lstrip())]
                out.append(lay[e.first][:e.eq + 1] + gap + my_value[0])
                out.extend(my_value[1:])
        i = e.last + 1
    result.dropped = [e.label() for k, e in theirs.items() if k not in seen]
    result.text = "\n".join(out)
    return result
