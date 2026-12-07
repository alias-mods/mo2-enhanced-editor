"""Writing edited text back to disk the way it was read (encoding, BOM, line ends). No Qt, no mobase."""
from __future__ import annotations

import codecs
import os
import shutil
import tempfile
from dataclasses import dataclass, replace

# textio.decode_bytes' encoding names -> (codec, BOM written first)
_CODECS = {
    "UTF-8": ("utf-8", b""),
    "UTF-8 BOM": ("utf-8", codecs.BOM_UTF8),
    "UTF-16 LE": ("utf-16-le", codecs.BOM_UTF16_LE),
    "UTF-16 BE": ("utf-16-be", codecs.BOM_UTF16_BE),
    "Windows-1252": ("cp1252", b""),
}
_RESERVED = {"con", "prn", "aux", "nul", "overwrite", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}
_BAD_CHARS = set('\\/:*?"<>|')


@dataclass(frozen=True)
class TextFormat:
    encoding: str = "UTF-8"      # as textio.decode_bytes names it
    newline: str = "\n"
    final_newline: bool = True   # only used when text is rebuilt from a list of lines


def text_format(text: str, encoding: str) -> TextFormat:
    """The format of text as read from disk (before an editor turns every line end into \\n)."""
    if "\r\n" in text:
        newline = "\r\n"
    elif "\r" in text:
        newline = "\r"
    else:
        newline = "\n"
    return TextFormat(encoding, newline, text.endswith(("\n", "\r")))


def join_lines(lines: list[str], fmt: TextFormat) -> str:
    text = "\n".join(lines)
    return text + "\n" if lines and fmt.final_newline else text


def encode_text(text: str, fmt: TextFormat) -> tuple[bytes, str]:
    """(bytes, encoding used). Line ends become the file's own. Text that Windows-1252 cannot hold (a character
    typed in that is not in it) is saved as UTF-8 rather than lost."""
    body = text.replace("\r\n", "\n").replace("\r", "\n")
    if fmt.newline != "\n":
        body = body.replace("\n", fmt.newline)
    codec, bom = _CODECS.get(fmt.encoding, _CODECS["UTF-8"])
    used = fmt.encoding if fmt.encoding in _CODECS else "UTF-8"
    try:
        return bom + body.encode(codec), used
    except UnicodeEncodeError:
        return body.encode("utf-8"), "UTF-8"


def with_encoding(fmt: TextFormat, encoding: str) -> TextFormat:
    return replace(fmt, encoding=encoding)


def write_atomic(path: str, data: bytes, backup: bool = False) -> None:
    """Writes through a temporary file in the same folder, so a failure never leaves half a file. With
    `backup`, the old file is copied to `<name>.bak` first."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    if backup and os.path.isfile(path):
        shutil.copy2(path, path + ".bak")
    fd, tmp = tempfile.mkstemp(prefix=".~ee-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def is_inside(path: str, folder: str) -> bool:
    if not path or not folder:
        return False
    p = os.path.normcase(os.path.abspath(path))
    f = os.path.normcase(os.path.abspath(folder)).rstrip("\\/")
    return p.startswith(f + os.sep)


def default_mod_name(relative: str) -> str:
    return f"{os.path.basename(relative.replace('/', os.sep).replace(chr(92), os.sep))} (edited)"


def mod_name_problem(name: str) -> str | None:
    """Why a name cannot be a mod folder, or None."""
    n = name.strip()
    if not n:
        return "Give the mod a name."
    if any(c in _BAD_CHARS or ord(c) < 32 for c in n):
        return 'A mod name cannot contain \\ / : * ? " < > |'
    if n.endswith("."):
        return "A mod name cannot end with a dot."
    if n.lower() in _RESERVED:
        return f'"{n}" is a reserved name.'
    if n.lower().endswith("_separator"):
        return "Names ending in _separator are separators in MO2."
    return None


def priority_above(new: int, winner: int) -> int:
    """setPriority target that puts a mod directly above (winning over) another. MO2 shifts the mods in
    between, so from below the target is the winner's own slot."""
    return winner + 1 if new > winner else winner


@dataclass(frozen=True)
class FileTarget:
    """Where an edited file goes."""
    path: str | None          # the real file, None for one inside an archive
    relative: str | None      # its path inside Data, for "save in new mod"
    fmt: TextFormat
    writable: bool            # may be saved where it is (not the game folder, not an archive)
    owner: str = ""           # mod name, for titles
