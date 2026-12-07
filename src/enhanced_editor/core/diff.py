"""Side-by-side line diff for the compare window. Pure Python (difflib), so it is unit-tested without Qt.

The result is a list of aligned rows: each row has a line on the left, on the right, or both. A side without a
line gets a filler row in the view, so both panes scroll together line for line.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

EQUAL, CHANGED, REMOVED, ADDED = "equal", "changed", "removed", "added"
_SPACES = re.compile(r"\s+")


@dataclass
class Row:
    kind: str                 # equal / changed / removed (left only) / added (right only)
    left: int | None          # 0-based line index on the left, None for a filler
    right: int | None
    left_spans: list[tuple[int, int]] = field(default_factory=list)   # (start, length) of changed characters
    right_spans: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class Summary:
    changed: int = 0
    removed: int = 0
    added: int = 0
    blocks: int = 0           # runs of non-equal rows: what next / previous change steps through

    @property
    def identical(self) -> bool:
        return not (self.changed or self.removed or self.added)


def _key(line: str, ignore_whitespace: bool) -> str:
    return _SPACES.sub(" ", line).strip() if ignore_whitespace else line


def intraline(a: str, b: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The character ranges that differ between two lines, for each side. Lines that share little get no
    character marks (the whole row is already tinted; marking everything adds nothing)."""
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if matcher.ratio() < 0.3:
        return [], []
    left, right = [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i2 > i1:
            left.append((i1, i2 - i1))
        if j2 > j1:
            right.append((j1, j2 - j1))
    return left, right


def diff_lines(a: list[str], b: list[str], ignore_whitespace: bool = False) -> list[Row]:
    ka = [_key(x, ignore_whitespace) for x in a]
    kb = [_key(x, ignore_whitespace) for x in b]
    rows: list[Row] = []
    matcher = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            rows.extend(Row(EQUAL, i1 + k, j1 + k) for k in range(i2 - i1))
            continue
        # a replaced block: pair lines one to one, the rest is removed or added
        pairs = min(i2 - i1, j2 - j1) if tag == "replace" else 0
        for k in range(pairs):
            ls, rs = intraline(a[i1 + k], b[j1 + k])
            rows.append(Row(CHANGED, i1 + k, j1 + k, ls, rs))
        rows.extend(Row(REMOVED, i, None) for i in range(i1 + pairs, i2))
        rows.extend(Row(ADDED, None, j) for j in range(j1 + pairs, j2))
    return rows


def change_starts(rows: list[Row]) -> list[int]:
    """Row indices where each run of differences begins."""
    out, previous = [], EQUAL
    for i, row in enumerate(rows):
        if row.kind != EQUAL and previous == EQUAL:
            out.append(i)
        previous = row.kind
    return out


def summarize(rows: list[Row]) -> Summary:
    s = Summary(blocks=len(change_starts(rows)))
    for row in rows:
        if row.kind == CHANGED:
            s.changed += 1
        elif row.kind == REMOVED:
            s.removed += 1
        elif row.kind == ADDED:
            s.added += 1
    return s


def split_lines(text: str) -> list[str]:
    """Lines as the editor shows them (a final newline does not make an extra empty line)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) > 1 and lines[-1] == "":
        lines.pop()
    return lines


def block_end(rows: list[Row], start: int) -> int:
    """End (exclusive) of the run of differences starting at `start`."""
    end = start
    while end < len(rows) and rows[end].kind != EQUAL:
        end += 1
    return end


def block_at(rows: list[Row], row: int) -> tuple[int, int] | None:
    """(start, end) of the run of differences that holds `row`, or None on an equal row."""
    if not 0 <= row < len(rows) or rows[row].kind == EQUAL:
        return None
    start = row
    while start > 0 and rows[start - 1].kind != EQUAL:
        start -= 1
    return start, block_end(rows, start)


def take_block(rows: list[Row], start: int, end: int, a: list[str], b: list[str], into: str) -> list[str]:
    """The new lines of one side after copying the other side's version of rows start..end over it.
    `into` is "left" (a gets b's lines) or "right" (b gets a's lines)."""
    a_at = sum(1 for r in rows[:start] if r.left is not None)
    a_n = sum(1 for r in rows[start:end] if r.left is not None)
    b_at = sum(1 for r in rows[:start] if r.right is not None)
    b_n = sum(1 for r in rows[start:end] if r.right is not None)
    if into == "left":
        return a[:a_at] + b[b_at:b_at + b_n] + a[a_at + a_n:]
    return b[:b_at] + a[a_at:a_at + a_n] + b[b_at + b_n:]
