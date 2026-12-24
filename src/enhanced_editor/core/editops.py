"""Line editing operations behind the keyboard shortcuts. Pure Python on lists of lines, so they are unit-tested
without Qt; the Qt side only works out which lines are selected and writes the result back."""
from __future__ import annotations

import re

INDENT_CHOICES = ("auto", "tab", "2", "4")
DEFAULT_INDENT = "    "

# what Ctrl+/ inserts, per language; None: the language has no line comments we should write
COMMENTS: dict[str, str | None] = {"ini": ";", "spid": ";", "papyrus": ";", "toml": "# ", "json": None, "log": None,
                                   "plain": None}

_LEADING = re.compile(r"[ \t]*")


def leading_ws(line: str) -> str:
    return _LEADING.match(line).group(0)


def is_blank(line: str) -> bool:
    return not line.strip()


def detect_indent(text: str, setting: str = "auto", max_lines: int = 500) -> str:
    """The indent unit: from the setting, or the one the text already uses (tab, 2 or 4 spaces)."""
    if setting == "tab":
        return "\t"
    if setting in ("2", "4"):
        return " " * int(setting)
    tabs = twos = fours = 0
    for line in text.splitlines()[:max_lines]:
        ws = leading_ws(line)
        if not ws or is_blank(line):
            continue
        if ws.startswith("\t"):
            tabs += 1
        elif len(ws) % 4 == 0:
            fours += 1
        elif len(ws) % 2 == 0:
            twos += 1
    if tabs > twos + fours:
        return "\t"
    if twos > fours // 2:  # 4-space indents are also 2-space ones; only a real 2-space file has many odd pairs
        return "  "
    return DEFAULT_INDENT


def indent_lines(lines: list[str], unit: str) -> list[str]:
    """One more level on every non-blank line."""
    return [line if is_blank(line) else unit + line for line in lines]


def outdent_one(line: str, unit: str) -> str:
    if line.startswith("\t"):
        return line[1:]
    if line.startswith(unit):
        return line[len(unit):]
    spaces = len(line) - len(line.lstrip(" "))
    width = len(unit) if unit != "\t" else 4
    return line[min(spaces, width):]


def outdent_lines(lines: list[str], unit: str) -> list[str]:
    return [outdent_one(line, unit) for line in lines]


def spaces_to_next_stop(column: int, unit: str) -> str:
    """What Tab inserts at `column` with no selection."""
    if unit == "\t":
        return "\t"
    width = len(unit)
    return " " * (width - column % width)


def comment_prefix(language: str, text: str = "") -> str | None:
    """`;` for Papyrus and INI, unless an INI file's own comments use `#`; `# ` for TOML; None where we should not write one."""
    prefix = COMMENTS.get(language)
    if language == "ini" and text:
        hashes = semis = 0
        for line in text.splitlines()[:500]:
            s = line.lstrip()
            if s.startswith("#"):
                hashes += 1
            elif s.startswith(";"):
                semis += 1
        if hashes > semis:
            return "#"
    return prefix


def _is_commented(line: str, prefix: str) -> bool:
    return line.lstrip().startswith(prefix.rstrip())


def toggle_comment(lines: list[str], prefix: str) -> list[str]:
    """Uncomments when every non-blank line is commented, otherwise comments them all at the smallest
    indentation, so a block stays aligned. Blank lines are left alone."""
    body = [line for line in lines if not is_blank(line)]
    if not body:
        return list(lines)
    mark = prefix.rstrip()
    if all(_is_commented(line, prefix) for line in body):
        out = []
        for line in lines:
            if is_blank(line):
                out.append(line)
                continue
            ws = leading_ws(line)
            rest = line[len(ws):]
            rest = rest[len(prefix):] if rest.startswith(prefix) else rest[len(mark):]
            out.append(ws + rest)
        return out
    column = min(len(leading_ws(line)) for line in body)
    return [line if is_blank(line) else line[:column] + prefix + line[column:] for line in lines]


def smart_home(line: str, column: int) -> int:
    """Home goes to the first non-blank character, or to column 0 when already there."""
    first = len(leading_ws(line))
    if first == len(line):  # blank line
        return 0
    return 0 if column == first else first


def enter_indent(line: str, column: int) -> str:
    """The indentation a new line gets when Enter is pressed at `column`."""
    return leading_ws(line[:column])


def move_lines(lines: list[str], first: int, last: int, delta: int) -> tuple[list[str], int] | None:
    """Moves lines[first..last] by -1 (up) or +1 (down). Returns the new lines and the block's new first index,
    or None at the edge of the document."""
    if delta not in (-1, 1) or first < 0 or last >= len(lines) or first > last:
        return None
    if delta < 0:
        if first == 0:
            return None
        out = lines[:first - 1] + lines[first:last + 1] + [lines[first - 1]] + lines[last + 1:]
        return out, first - 1
    if last == len(lines) - 1:
        return None
    out = lines[:first] + [lines[last + 1]] + lines[first:last + 1] + lines[last + 2:]
    return out, first + 1
