"""Turning file bytes into text for display. No Qt, no mobase."""
from __future__ import annotations

import codecs

MAX_PREVIEW_BYTES = 20 * 1024 * 1024  # above this only the start of the file is shown


def decode_bytes(data: bytes, truncated: bool = False) -> tuple[str, str]:
    """(text, encoding name). BOMs first, then strict UTF-8, then Windows-1252 (what old Skyrim INIs and logs
    use), which can decode any byte sequence."""
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8", errors="replace"), "UTF-8 BOM"
    if data.startswith(codecs.BOM_UTF16_LE):
        return data[2:].decode("utf-16-le", errors="replace"), "UTF-16 LE"
    if data.startswith(codecs.BOM_UTF16_BE):
        return data[2:].decode("utf-16-be", errors="replace"), "UTF-16 BE"
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError as e:
        # a file we cut at the size limit may end inside a UTF-8 sequence: still UTF-8
        if truncated and e.start >= len(data) - 3 and e.reason == "unexpected end of data":
            return data[:e.start].decode("utf-8"), "UTF-8"
    return data.decode("cp1252", errors="replace"), "Windows-1252"


def read_text(path: str, limit: int = MAX_PREVIEW_BYTES) -> tuple[str, str, bool]:
    """(text, encoding, truncated) for a file on disk, reading at most `limit` bytes."""
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    truncated = len(data) > limit
    text, encoding = decode_bytes(data[:limit], truncated)
    return text, encoding, truncated
