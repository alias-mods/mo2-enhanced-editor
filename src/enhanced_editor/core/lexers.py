"""Per-language line tokenisers. No Qt, no mobase.

Each lexer has the shape of Qt's QSyntaxHighlighter.highlightBlock: it gets one line plus the state the
previous line ended in, and returns the spans to style plus the state this line ends in. State 0 means "nothing
open". Indices are Python str indices; the Qt layer converts them with model.to_utf16().
"""
from __future__ import annotations

import re
from typing import Callable

from .model import Span

Lexer = Callable[[str, int], "tuple[list[Span], int]"]


def _esc(spans: list[Span], line: str, rx: re.Pattern, start: int, end: int) -> None:
    for m in rx.finditer(line, start, end):
        spans.append(Span(m.start(), m.end() - m.start(), "escape"))


# --------------------------------------------------------------------------------------------- plain

def lex_plain(line: str, state: int = 0) -> tuple[list[Span], int]:
    return [], 0


# ---------------------------------------------------------------------------------------------- JSON
# JSON with the usual relaxations seen in mod configs: // and /* */ comments, NaN / Infinity.
# State: 0 normal, 1 inside a /* */ comment.

_J_STR = re.compile(r'"(?:\\.|[^"\\])*(?:"|\\?$)')  # unterminated strings run to the end of the line
_J_NUM = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.])")
_J_WORD = re.compile(r"(?:[^\W\d]|\$)[\w$]*")  # any letter: c.isalpha() below is Unicode-aware
_J_KEYTAIL = re.compile(r"\s*:")
_J_ESC = re.compile(r'\\(?:["\\/bfnrt]|u[0-9A-Fa-f]{4})')


def lex_json(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    pos, n = 0, len(line)
    if state == 1:
        end = line.find("*/")
        if end < 0:
            return ([Span(0, n, "comment")] if n else []), 1
        spans.append(Span(0, end + 2, "comment"))
        pos = end + 2
    while pos < n:
        c = line[pos]
        if c in " \t\r":
            pos += 1
        elif line.startswith("//", pos):
            spans.append(Span(pos, n - pos, "comment"))
            break
        elif line.startswith("/*", pos):
            end = line.find("*/", pos + 2)
            if end < 0:
                spans.append(Span(pos, n - pos, "comment"))
                return spans, 1
            spans.append(Span(pos, end + 2 - pos, "comment"))
            pos = end + 2
        elif c == '"':
            e = _J_STR.match(line, pos).end()
            spans.append(Span(pos, e - pos, "key" if _J_KEYTAIL.match(line, e) else "string"))
            _esc(spans, line, _J_ESC, pos + 1, e)
            pos = e
        elif (c == "-" or c.isdigit()) and (m := _J_NUM.match(line, pos)):
            spans.append(Span(pos, m.end() - pos, "number"))
            pos = m.end()
        elif c.isalpha() or c in "_$":
            m = _J_WORD.match(line, pos)
            word = m.group()
            if word in ("true", "false", "null"):
                spans.append(Span(pos, len(word), "constant"))
            elif word in ("NaN", "Infinity"):
                spans.append(Span(pos, len(word), "number"))
            pos = m.end()
        else:
            if c in "{}[],:":
                spans.append(Span(pos, 1, "punctuation"))
            pos += 1
    return spans, 0


# ---------------------------------------------------------------------------------------------- TOML
# State bits: 0-1 open multi-line string (0 none, 1 """, 2 '''), 2+ bracket depth (to tell a [table] header
# from a nested array that starts a line inside a multi-line array).

_T_BARE = r"[A-Za-z0-9_-]+"
_T_KEY = rf"""(?:{_T_BARE}|"(?:\\.|[^"\\])*"|'[^']*')"""
_T_KEYCHAIN = rf"{_T_KEY}(?:\s*\.\s*{_T_KEY})*"
_T_KEYEQ = re.compile(rf"({_T_KEYCHAIN})\s*(=)(?!=)")
_T_HEADER = re.compile(rf"\s*(\[\[?)\s*({_T_KEYCHAIN})\s*(\]\]?)")
_T_BASIC = re.compile(r'"(?:\\.|[^"\\])*(?:"|\\?$)')
_T_LITERAL = re.compile(r"'[^']*(?:'|$)")
_T_DATETIME = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:\d{2})?)?(?![\w:-])"
    r"|\d{2}:\d{2}:\d{2}(?:\.\d+)?(?![\w:])")
_T_NUM = re.compile(
    r"[+-]?(?:0x[0-9A-Fa-f](?:_?[0-9A-Fa-f])*|0o[0-7](?:_?[0-7])*|0b[01](?:_?[01])*|inf|nan"
    r"|\d(?:_?\d)*(?:\.\d(?:_?\d)*)?(?:[eE][+-]?\d(?:_?\d)*)?)(?![\w.])")
_T_WORD = re.compile(r"[\w-]+")  # Unicode letters too: c.isalpha() below is Unicode-aware
_T_ESC = re.compile(r'\\(?:[btnfr"\\e]|x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|\s*$)')
_T_MAX_DEPTH = 1000


def _toml_ml_close(line: str, start: int, delim: str) -> int:
    """End index (exclusive) of a multi-line string closing at or after `start`, or -1. Up to two extra quote
    characters right before the delimiter belong to the string."""
    end = line.find(delim, start)
    if end < 0:
        return -1
    e = end + 3
    while e < len(line) and line[e] == delim[0] and e - end < 5:
        e += 1
    return e


def lex_toml(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    n = len(line)
    mode, depth = state & 3, state >> 2
    pos = 0
    expect_key = True

    if mode:  # continuing a multi-line string
        delim = '"""' if mode == 1 else "'''"
        e = _toml_ml_close(line, 0, delim)
        if e < 0:
            if n:
                spans.append(Span(0, n, "string"))
                if mode == 1:
                    _esc(spans, line, _T_ESC, 0, n)
            return spans, state
        spans.append(Span(0, e, "string"))
        if mode == 1:
            _esc(spans, line, _T_ESC, 0, e - 3)
        pos, mode, expect_key = e, 0, False
    elif depth == 0 and (m := _T_HEADER.match(line)):
        rest = line[m.end():].lstrip()
        if not rest or rest.startswith("#"):
            spans.append(Span(m.start(1), len(m.group(1)), "punctuation"))
            spans.append(Span(m.start(2), len(m.group(2)), "section"))
            spans.append(Span(m.start(3), len(m.group(3)), "punctuation"))
            pos, expect_key = m.end(), False

    while pos < n:
        c = line[pos]
        if c in " \t\r":
            pos += 1
            continue
        if c == "#":
            spans.append(Span(pos, n - pos, "comment"))
            break
        if expect_key:
            expect_key = False
            if m := _T_KEYEQ.match(line, pos):
                spans.append(Span(pos, m.end(1) - pos, "key"))
                spans.append(Span(m.start(2), 1, "punctuation"))
                pos = m.end()
                continue
        if line.startswith('"""', pos) or line.startswith("'''", pos):
            delim = line[pos:pos + 3]
            e = _toml_ml_close(line, pos + 3, delim)
            if e < 0:
                spans.append(Span(pos, n - pos, "string"))
                if delim[0] == '"':
                    _esc(spans, line, _T_ESC, pos + 3, n)
                return spans, (1 if delim[0] == '"' else 2) | (min(depth, _T_MAX_DEPTH) << 2)
            spans.append(Span(pos, e - pos, "string"))
            if delim[0] == '"':
                _esc(spans, line, _T_ESC, pos + 3, e - 3)
            pos = e
        elif c == '"':
            e = _T_BASIC.match(line, pos).end()
            spans.append(Span(pos, e - pos, "string"))
            _esc(spans, line, _T_ESC, pos + 1, e)
            pos = e
        elif c == "'":
            e = _T_LITERAL.match(line, pos).end()
            spans.append(Span(pos, e - pos, "string"))
            pos = e
        elif (c.isdigit() or c in "+-") and (m := (c.isdigit() and _T_DATETIME.match(line, pos))
                                              or _T_NUM.match(line, pos)):
            spans.append(Span(pos, m.end() - pos, "number"))
            pos = m.end()
        elif c.isalpha() or c == "_":
            m = _T_WORD.match(line, pos)
            word = m.group()
            if word in ("true", "false"):
                spans.append(Span(pos, len(word), "constant"))
            elif word in ("inf", "nan"):
                spans.append(Span(pos, len(word), "number"))
            pos = m.end()
        else:
            if c in "[{":
                depth += 1
                expect_key = c == "{"
            elif c in "]}":
                depth = max(0, depth - 1)
            elif c == ",":
                expect_key = True  # next key of an inline table (in an array a value never matches key =)
            if c in "[]{},.=":
                spans.append(Span(pos, 1, "punctuation"))
            pos += 1
    return spans, min(depth, _T_MAX_DEPTH) << 2


# ----------------------------------------------------------------------------------------------- INI
# Skyrim-style INI: [Section], key=value, full-line ; or # comments, inline comments after "whitespace ;".

_I_COMMENT = re.compile(r"\s*[;#]")
_I_SECTION = re.compile(r"(\s*)(\[)([^\]]*)(\])(\s*)(.*)$")
_I_KV = re.compile(r"\s*([^=;#\s\[][^=]*?)\s*(=)\s*")
_I_INLINE_COMMENT = re.compile(r"\s;")
_I_NUMBER = re.compile(r"[+-]?(?:0[xX][0-9A-Fa-f]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"
                       r"(?:\s*,\s*[+-]?(?:\d+\.?\d*|\.\d+))*$")
_I_CONST = {"true", "false", "on", "off", "yes", "no", "null", "none"}


def _ini_value(spans: list[Span], line: str, start: int) -> None:
    value = line[start:]
    if value.startswith(";"):  # "key= ; note": empty value, then a comment
        spans.append(Span(start, len(value), "comment"))
        return
    if m := _I_INLINE_COMMENT.search(value):
        spans_comment = Span(start + m.start() + 1, len(value) - m.start() - 1, "comment")
        value = value[:m.start()]
    else:
        spans_comment = None
    v = value.rstrip()
    if v:
        token = None
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            token = "string"
        elif _I_NUMBER.match(v):
            token = "number"
        elif v.lower() in _I_CONST:
            token = "constant"
        if token:
            spans.append(Span(start, len(v), token))
    if spans_comment:
        spans.append(spans_comment)


def lex_ini(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    if not line.strip():
        return spans, 0
    if m := _I_COMMENT.match(line):
        start = m.end() - 1
        return [Span(start, len(line) - start, "comment")], 0
    if m := _I_SECTION.match(line):
        spans.append(Span(m.start(2), 1, "punctuation"))
        spans.append(Span(m.start(3), len(m.group(3)), "section"))
        spans.append(Span(m.start(4), 1, "punctuation"))
        if m.group(6)[:1] in (";", "#"):
            spans.append(Span(m.start(6), len(m.group(6)), "comment"))
        return spans, 0
    if m := _I_KV.match(line):
        spans.append(Span(m.start(1), len(m.group(1)), "key"))
        spans.append(Span(m.start(2), 1, "punctuation"))
        _ini_value(spans, line, m.end())
    return spans, 0


# ---------------------------------------------------------------------------------- SPID / KID / BOS
# One mode for three formats, told apart per line:
#   SPID  Type = Form|StringFilters|FormFilters|Level|Traits|Count|Chance    (_DISTR.ini)
#   KID   Keyword = Form|ItemType|Filters|Traits|Chance                       (_KID.ini)
#   BOS   [Forms] / [References] / [Transforms], optionally [Forms|filters], then
#         Original|Swap,Swap|properties|chance                                (_SWAP.ini)
# Forms are 0xID~Plugin.esp or EditorIDs. Filters use , (or) + (and) - (not) * (partial match), NONE means
# empty. Traits are letters or codes (F, -U, E, OneHandSword, GEM(1)). BOS properties are calls: PosA(1, 2, 3).

KID_TYPES = frozenset(t.lower() for t in (
    "Weapon", "Armor", "Ammo", "Magic Effect", "Potion", "Scroll", "Location", "Ingredient", "Book", "Misc Item",
    "Key", "Soul Gem", "Spell", "Activator", "Flora", "Furniture", "Race", "Talking Activator", "Enchantment",
    "Light", "Static", "Moveable Static", "Tree", "Container", "Door", "Shout", "Word of Power", "Projectile"))

_S_SECTION = re.compile(r"\s*(\[)\s*([^\]|;]*?)\s*(?:(\|)([^\]]*))?(\])")
_S_KEY = re.compile(r"\s*([A-Za-z][\w ]*?)\s*(=)")
_S_PLUGIN_EXT = re.compile(r"\.(?:esp|esm|esl)\s*$", re.IGNORECASE)
_S_ITEM = re.compile(
    r"(?P<ws>\s+)"
    r"|(?P<formid>0[xX][0-9A-Fa-f]+)"
    r"|(?P<tildes>~~+)"                                   # a typo SPID rejects: flag it
    r"|(?P<tilde>~)"
    r"|(?P<call>[A-Za-z_]\w*)(?=\s*\()"                   # BOS properties: PosA( ... ), chanceR( ... )
    r"|(?P<number>[+-]?(?:\d+\.?\d*|\.\d+)(?![\w.]))"
    r"|(?P<punct>[,+\-*/()!])"
    r"|(?P<word>[^\s|,+~;()/]+)")


def _s_plugin_end(line: str, pos: int, end: int) -> int:
    """If line[pos:end] starts a plugin name (up to the next , + | or ;), returns where it ends, else -1.
    Plugin names may hold spaces, brackets and apostrophes: '(SmolSaltLemon) Desert Trader.esp'."""
    stop = pos
    while stop < end and line[stop] not in ",+|;":
        stop += 1
    text = line[pos:stop]
    m = _S_PLUGIN_EXT.search(text)
    return pos + m.start() + 4 if m else -1


def _s_field(spans: list[Span], line: str, pos: int, end: int, role: str) -> None:
    """Tokens of one |-separated field. role: 'kid_type', 'traits' or 'generic'."""
    text = line[pos:end]
    stripped = text.strip()
    if not stripped:
        return
    lead = pos + len(text) - len(text.lstrip())
    if stripped == "NONE":
        spans.append(Span(lead, 4, "constant"))
        return
    if role == "kid_type":
        spans.append(Span(lead, len(stripped), "string"))
        return
    item_start = True  # a plugin name can stand alone at the start of an item (or right after ~)
    while pos < end:
        if item_start and not line[pos].isspace() and line[pos] not in "-*+!" \
                and not line.startswith(("0x", "0X"), pos):
            stop = _s_plugin_end(line, pos, end)
            if stop > 0:
                spans.append(Span(pos, stop - pos, "plugin"))
                pos, item_start = stop, False
                continue
        m = _S_ITEM.match(line, pos, end)
        if m is None:  # a stray character such as ;
            pos += 1
            continue
        kind, value = m.lastgroup, m.group()
        if kind == "formid":
            spans.append(Span(pos, len(value), "formid"))
        elif kind == "tildes":
            spans.append(Span(pos, len(value), "error"))
        elif kind in ("tilde", "punct"):
            spans.append(Span(pos, len(value), "punctuation"))
        elif kind == "call":  # GEM(1) in a traits field is a trait; PosA(...) elsewhere is a BOS property
            spans.append(Span(pos, len(value), "constant" if role == "traits" else "key"))
        elif kind == "number":
            spans.append(Span(pos, len(value), "number"))
        elif kind == "word":
            if value == "NONE":
                spans.append(Span(pos, len(value), "constant"))
            elif role == "traits":
                spans.append(Span(pos, len(value), "constant"))
        if kind != "ws":
            item_start = kind in ("tilde", "tildes") or (kind == "punct" and value in ",+-*!")
        pos = m.end()


def _s_split(line: str, pos: int) -> tuple[list[tuple[int, int]], int]:
    """(start, end) of each |-separated field from pos, and where a ; comment starts (len(line) if none).
    A ; only starts a comment at the start of the value or after whitespace, so 'a;b' stays data."""
    fields, start, i, n = [], pos, pos, len(line)
    while i < n:
        c = line[i]
        if c == "|":
            fields.append((start, i))
            start = i + 1
        elif c == ";" and (i == pos or line[i - 1].isspace()):
            break
        i += 1
    fields.append((start, i))
    return fields, i


def _s_fields(spans: list[Span], line: str, pos: int, roles: dict[int, str]) -> None:
    fields, comment = _s_split(line, pos)
    for index, (start, end) in enumerate(fields):
        if index:
            spans.append(Span(start - 1, 1, "punctuation"))
        _s_field(spans, line, start, end, roles.get(index, "generic"))
    if comment < len(line):
        spans.append(Span(comment, len(line) - comment, "comment"))


def lex_spid(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    if line.startswith("﻿"):  # a BOM the editor kept
        line = " " + line[1:]
    if not line.strip():
        return spans, 0
    if m := _I_COMMENT.match(line):
        start = m.end() - 1
        return [Span(start, len(line) - start, "comment")], 0
    if m := _S_SECTION.match(line):  # [Forms] or [Forms|filters]
        spans.append(Span(m.start(1), 1, "punctuation"))
        if m.group(2):
            spans.append(Span(m.start(2), len(m.group(2)), "section"))
        if m.group(3):
            spans.append(Span(m.start(3), 1, "punctuation"))
            _s_field(spans, line, m.start(4), m.end(4), "generic")
        spans.append(Span(m.start(5), 1, "punctuation"))
        rest = line[m.end():]
        if rest.strip().startswith((";", "#")):
            start = m.end() + len(rest) - len(rest.lstrip())
            spans.append(Span(start, len(line) - start, "comment"))
        return spans, 0
    if (m := _S_KEY.match(line)) and "|" not in line[:m.start(2)]:
        spans.append(Span(m.start(1), len(m.group(1)), "key"))
        spans.append(Span(m.start(2), 1, "punctuation"))
        fields, _ = _s_split(line, m.end())
        second = line[fields[1][0]:fields[1][1]].strip().lower() if len(fields) > 1 else ""
        if m.group(1).lower() == "keyword" and second in KID_TYPES:
            roles = {1: "kid_type", 3: "traits"}            # KID
        elif m.group(1).lower() == "exclusivegroup":
            roles = {}                                     # SPID: ExclusiveGroup = Name|Form,Form
        else:
            roles = {4: "traits"}                          # SPID
        _s_fields(spans, line, m.end(), roles)
        return spans, 0
    fields, comment = _s_split(line, 0)
    if len(fields) == 1:
        # neither a comment, a section, Type = ... nor a|b: SPID, KID and BOS all skip it. Usually a note that
        # lost its ; or a BOS entry without its swap.
        body = line[:comment].rstrip()
        lead = len(body) - len(body.lstrip())
        divider = not any(c.isalnum() for c in body)  # ----- or ===== lines: decoration, read as a comment
        spans.append(Span(lead, len(body) - lead, "comment" if divider else "warning"))
        if comment < len(line):
            spans.append(Span(comment, len(line) - comment, "comment"))
        return spans, 0
    _s_fields(spans, line, 0, {})                         # BOS: Original|Swaps|properties|chance
    return spans, 0


# ----------------------------------------------------------------------------------------------- log
# Timestamps at the start of a line (ISO, time only, Papyrus "[12/06/2026 - 06:35:12PM]"), level markers
# ([error], [W], ERROR, warning:), quoted strings, hex numbers, plugin file names.

LOG_TIMESTAMP = re.compile(
    r"\s*[\[(]?(?:"
    r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\d{1,2}/\d{1,2}/\d{4}\s*-?\s*\d{1,2}:\d{2}:\d{2}\s?(?:[AaPp][Mm])?"
    r"|\d{1,2}:\d{2}:\d{2}(?:[.,]\d+)?"
    r")[\])]?")
_LEVELS = {
    "error": "error", "err": "error", "fatal": "error", "critical": "error", "crit": "error", "e": "error",
    "f": "error", "c": "error",
    "warning": "warning", "warn": "warning", "w": "warning",
    "info": "info", "information": "info", "notice": "info", "i": "info",
    "debug": "debug", "trace": "debug", "verbose": "debug", "d": "debug", "t": "debug",
}
LOG_LEVEL = re.compile(
    r"\[(?P<b>error|err|fatal|critical|crit|warning|warn|info|information|notice|debug|trace|verbose|[EFCWIDT])\]"
    r"|<(?P<a>error|warning|warn|info|debug|trace)>"
    r"|(?-i:\b(?P<u>ERROR|FATAL|CRITICAL|WARNING|WARN|INFO|DEBUG|TRACE|VERBOSE)\b)"  # bare words: capitals only
    r"|(?-i:\b(?P<c>[Ee]rror|[Ww]arning|[Ff]atal)(?=:))",                             # "error: ..."
    re.IGNORECASE)
_L_OTHER = re.compile(
    r'(?P<string>"[^"\n]*")'
    r"|(?P<number>\b0[xX][0-9A-Fa-f]+\b)"
    r"|(?P<plugin>[\w\-'&!]+\.(?:esp|esm|esl)\b)",
    re.IGNORECASE)


def log_level_of(match: re.Match) -> str:
    word = next(g for g in match.groups() if g)
    return _LEVELS[word.lower()]


def lex_log(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    if not line.strip():
        return spans, 0
    if (m := LOG_TIMESTAMP.match(line)) and m.end() > m.start():
        start = len(m.group()) - len(m.group().lstrip())
        spans.append(Span(start, m.end() - start, "timestamp"))
    for m in _L_OTHER.finditer(line):
        spans.append(Span(m.start(), m.end() - m.start(), m.lastgroup))
    for m in LOG_LEVEL.finditer(line):
        spans.append(Span(m.start(), m.end() - m.start(), log_level_of(m)))
    return spans, 0


# ------------------------------------------------------------------------------------------- Papyrus
# Skyrim's script language, plus the words Fallout 4 added. Case-insensitive.
# State: 0 normal, 1 inside a ;/ /; comment, 2 inside a { } documentation comment.

_P_KEYWORDS = frozenset("""
    scriptname extends import hidden conditional native global auto autoreadonly
    function endfunction event endevent state endstate property endproperty
    if elseif else endif while endwhile return new as
    is const mandatory
    """.split())
# Fallout 4 words that are ordinary names in Skyrim scripts ("Group = 0"): keywords only where they open or
# close a block
_P_LINE_KEYWORD = re.compile(r"\s*(?:(?:group|struct|customevent)\s+[a-z_]|end(?:group|struct)\s*(?:[;{]|$))", re.I)
_P_CONSTANTS = frozenset("true false none self parent".split())
_P_TYPES = frozenset("bool int float string var".split())
_P_BEFORE_TYPE = frozenset("extends import as is new".split())     # the next word is a type
_P_BEFORE_TITLE = frozenset("scriptname state group struct".split())  # the next word names a block

_P_TOKEN = re.compile(
    r'(?P<string>"(?:\\.|[^"\\])*(?:"|\\?$))'                    # unterminated: to the end of the line
    r"|(?P<number>0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)"
    r"|(?P<word>[A-Za-z_]\w*(?::[A-Za-z_]\w*)*)"                   # Namespace:Script is Fallout 4
    r"|(?P<punctuation>[()\[\],.=+\-*/%!<>&|\\]+)")
_P_ESC = re.compile(r'\\[nt"\\]')
_P_CALL = re.compile(r"\s*\(")
_P_DECLARED = re.compile(r"\s*\[\s*\]|\s+([A-Za-z_]\w*)")       # Actor[] or Actor akTarget


def _papyrus_word(line: str, m: re.Match, previous: str, first: bool) -> str | None:
    word = m.group().lower()
    if previous in _P_BEFORE_TITLE:
        return "section"
    if word in _P_KEYWORDS or (first and _P_LINE_KEYWORD.match(line)):
        return "keyword"
    if word in _P_CONSTANTS:
        return "constant"
    if word in _P_TYPES or previous in _P_BEFORE_TYPE:
        return "type"
    if previous == "property":
        return "key"
    if _P_CALL.match(line, m.end()):
        return "function"
    # two names in a row are always a declaration: Type name, Type Property, Type Function
    if (d := _P_DECLARED.match(line, m.end())) and (d.group(1) or "").lower() not in ("as", "is"):
        return "type"
    return None


def lex_papyrus(line: str, state: int = 0) -> tuple[list[Span], int]:
    spans: list[Span] = []
    pos, n = 0, len(line)
    previous, first = "", True   # the word before, when only spaces lie between; is this the line's first word?
    while pos < n or state:
        if state:
            close = "/;" if state == 1 else "}"
            end = line.find(close, pos)
            stop = n if end < 0 else end + len(close)
            if stop > pos:
                spans.append(Span(pos, stop - pos, "comment"))
            if end < 0:
                return spans, state
            pos, state = stop, 0
        elif line.startswith(";/", pos) or line[pos] == "{":
            state = 1 if line[pos] == ";" else 2
            width = 2 if state == 1 else 1
            spans.append(Span(pos, width, "comment"))
            pos += width
        elif line[pos] == ";":
            spans.append(Span(pos, n - pos, "comment"))
            break
        elif m := _P_TOKEN.match(line, pos):
            kind = m.lastgroup
            if kind == "word":
                token = _papyrus_word(line, m, previous, first)
                previous, first = m.group().lower() if token == "keyword" else "", False
            else:
                token, previous = kind, ""
                first = False
            if token:
                spans.append(Span(pos, m.end() - pos, token))
            if kind == "string":
                _esc(spans, line, _P_ESC, pos + 1, m.end())
            pos = m.end()
        else:
            pos += 1
    return spans, 0


# ---------------------------------------------------------------------------------------------------

LEXERS: dict[str, Lexer] = {
    "json": lex_json,
    "toml": lex_toml,
    "ini": lex_ini,
    "spid": lex_spid,
    "papyrus": lex_papyrus,
    "log": lex_log,
    "plain": lex_plain,
}


def lex_text(text: str, language: str) -> list[list[Span]]:
    """Lexes a whole text line by line, carrying state (what the Qt highlighter does block by block)."""
    lexer = LEXERS.get(language, lex_plain)
    state, out = 0, []
    for line in text.split("\n"):
        spans, state = lexer(line.rstrip("\r"), state)
        out.append(spans)
    return out
