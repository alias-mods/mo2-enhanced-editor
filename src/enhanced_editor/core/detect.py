"""Language detection: manual choice > pattern rule > extension > content > default. No Qt, no mobase."""
from __future__ import annotations

import fnmatch
import json
import re
from typing import Iterable, NamedTuple

from .lexers import LOG_LEVEL, LOG_TIMESTAMP
from .model import LANGUAGES

# extensions that decide on their own; everything else (.txt, .log, .cfg, unknown) is sniffed
EXTENSIONS: dict[str, str] = {
    ".json": "json",
    ".jsonc": "json",
    ".json5": "json",
    ".toml": "toml",
    ".ini": "ini",
    ".psc": "papyrus",
}
# used when sniffing finds nothing
FALLBACK_BY_EXTENSION: dict[str, str] = {".log": "log"}

# (filename pattern, language), case-insensitive, matched on the file name only
DEFAULT_RULES: tuple[tuple[str, str], ...] = (
    ("*_DISTR.ini", "spid"),  # Spell Perk Item Distributor
    ("*_KID.ini", "spid"),    # Keyword Item Distributor
    ("*_SWAP.ini", "spid"),   # Base Object Swapper
)

DEFAULT_RULES_TEXT = ";".join(f"{p}={lang}" for p, lang in DEFAULT_RULES)


def parse_rules(text: str) -> list[tuple[str, str]]:
    """Parses the settings form "*_DISTR.ini=spid; *.cfg=ini" (also one per line). Bad entries are skipped."""
    rules = []
    for part in text.replace("\n", ";").split(";"):
        pattern, sep, language = part.partition("=")
        pattern, language = pattern.strip(), language.strip().lower()
        if sep and pattern and language in LANGUAGES:
            rules.append((pattern, language))
    return rules


SNIFF_LINES = 200            # non-empty lines looked at
SNIFF_CHARS = 200_000        # characters looked at for the line statistics
JSON_FULL_PARSE_MAX = 2_000_000


class Detection(NamedTuple):
    language: str
    reason: str  # "manual", "rule", "extension", "content", "default"


def detect(text: str, filename: str | None = None, *,
           rules: Iterable[tuple[str, str]] = DEFAULT_RULES, manual: str | None = None) -> Detection:
    if manual in LANGUAGES:
        return Detection(manual, "manual")
    name = re.split(r"[\\/]", filename)[-1] if filename else ""
    ext = ""
    if name:
        low = name.lower()
        for pattern, language in rules:
            if language in LANGUAGES and fnmatch.fnmatchcase(low, pattern.lower()):
                return Detection(language, "rule")
        dot = low.rfind(".")
        ext = low[dot:] if dot > 0 else ""
        if ext in EXTENSIONS:
            return Detection(EXTENSIONS[ext], "extension")
    if language := sniff(text):
        return Detection(language, "content")
    if ext in FALLBACK_BY_EXTENSION:
        return Detection(FALLBACK_BY_EXTENSION[ext], "extension")
    return Detection("plain", "default")


# --------------------------------------------------------------------------------------------- sniffing

_JSON_ARRAY_START = re.compile(r'\[\s*(?:[\[{"\d-]|true\b|false\b|null\b|\]|$)')
_JSON_KEY_LINE = re.compile(r'^\s*"(?:\\.|[^"\\])*"\s*:', re.M)
_JSONC_STRIP = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.S)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")

_SECTION = re.compile(r"^\s*\[[^\[\]]+\]\s*(?:[;#].*)?$")
_TOML_ARRAY_TABLE = re.compile(r"^\s*\[\[[^\[\]]+\]\]\s*(?:#.*)?$")
# keys never start with < (XML: <hkparam name="x">) and never hold ; (DynDOLOD lists: skyrim.esm;000E1ECD;Fern,Scale=2)
_KV = re.compile(r"^\s*([^=;#\s\[<][^=;]*?)\s*=(?!=)\s*(.*)$")
_INI_INLINE_COMMENT = re.compile(r"\s;")
_TOML_VALUE = re.compile(r"""^(?:"[^"]*"|'[^']*'|\[.*|\{.*|\"\"\"|''')\s*(?:#.*)?$""")
# the line every Papyrus script starts with (comments may come first): ScriptName Foo extends Bar Hidden
_PAPYRUS_HEADER = re.compile(r"^[ \t]*scriptname[ \t]+[a-z_][\w:]*"
                             r"(?:[ \t]+extends[ \t]+[a-z_][\w:]*)?"
                             r"(?:[ \t]+(?:hidden|conditional|native|const|debugonly|betaonly|default))*"
                             r"[ \t]*(?:[;{].*)?\r?$", re.I | re.M)
_NUMBERISH = re.compile(r"^[+-]?[\d.,xXa-fA-F_]+$")
_BOS_LINE = re.compile(r"^\s*0x[0-9A-Fa-f]+~[^|]+\.es[pml]\s*\|", re.I)
_SPID_KEYS = {"spell", "perk", "item", "shout", "levspell", "package", "outfit", "sleepoutfit", "keyword",
              "faction", "deathitem", "skin"}


def _strip_jsonc(text: str) -> str:
    text = _JSONC_STRIP.sub(lambda m: m.group() if m.group().startswith('"') else "", text)
    return _TRAILING_COMMA.sub(r"\1", text)


def _is_json(text: str, head: str) -> bool:
    if not (head.startswith("{") or (head.startswith("[") and _JSON_ARRAY_START.match(head))):
        return False
    if len(text) <= JSON_FULL_PARSE_MAX:
        for candidate in (text, _strip_jsonc(text)):
            try:
                json.loads(candidate)
                return True
            except ValueError:
                pass
    # too big to parse, or broken (truncated, hand-edited): an object with "key": lines is still JSON to look at
    return head.startswith("{") and len(_JSON_KEY_LINE.findall(head[:SNIFF_CHARS])) >= 2


def _is_log_line(line: str) -> bool:
    if LOG_TIMESTAMP.match(line):
        return True
    m = LOG_LEVEL.search(line[:120])
    if not m:
        return False
    # "[Info]" alone on a line is an INI section, not a log level
    return bool(line[m.end():].strip())


def sniff(text: str) -> str | None:
    """Guesses the language from the content alone; None when nothing fits (plain text)."""
    head = text[:SNIFF_CHARS].lstrip("\ufeff \t\r\n")
    if not head:
        return None
    if _is_json(text.lstrip("\ufeff \t\r\n"), head):
        return "json"
    if _PAPYRUS_HEADER.search(head):
        return "papyrus"

    lines = [ln for ln in head.splitlines() if ln.strip()][:SNIFF_LINES]
    total = len(lines)
    # XML (Nemesis behaviour fragments, FOMOD configs) is not a supported language yet: leave it plain
    if sum(1 for ln in lines if ln.lstrip().startswith("<")) >= 0.5 * total:
        return None
    log = sum(1 for ln in lines if _is_log_line(ln))
    if log >= max(1, 0.3 * total) and (total >= 3 or log == total):
        return "log"

    sections = toml_tables = comments_semi = comments_hash = kv = toml_values = ini_values = spid = bos = 0
    for ln in lines:
        stripped = ln.strip()
        if _TOML_ARRAY_TABLE.match(ln):
            toml_tables += 1
        elif _SECTION.match(ln):
            sections += 1
        elif stripped.startswith(";"):
            comments_semi += 1
        elif stripped.startswith("#"):
            comments_hash += 1
        elif _BOS_LINE.match(ln):
            bos += 1
        elif m := _KV.match(ln):
            kv += 1
            key, value = m.group(1).strip(), m.group(2).strip()
            if key.lower() in _SPID_KEYS and ("|" in value or "~" in value):
                spid += 1
            # dotted keys prove nothing (SkyUI's INI uses controls.pc.search = 57); a ; comment proves INI
            if _INI_INLINE_COMMENT.search(value):
                ini_values += 1
            elif _TOML_VALUE.match(value):
                toml_values += 1
            elif value and not _NUMBERISH.match(value) and value.lower() not in ("true", "false"):
                ini_values += 1  # bare text: legal INI, invalid TOML

    if spid + bos and spid + bos >= 0.5 * (kv + bos):
        return "spid"
    structured = sections + toml_tables + comments_semi + comments_hash + kv
    if kv and structured >= 0.6 * total:
        tomlish = toml_values + 2 * toml_tables
        iniish = ini_values + comments_semi
        return "toml" if tomlish > iniish else "ini"
    return None
