"""Remembers the language picked by hand for a file. No Qt, no mobase.

Choices are keyed by the file's path *inside its mod* (lower case, forward slashes), so they survive renaming
or moving the mod and apply to the same file in another mod list.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Iterable

from .model import LANGUAGES

log = logging.getLogger(__name__)
FORMAT_VERSION = 1


def _norm(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").lower()


def file_key(path: str, roots: Iterable[tuple[str, bool]] = ()) -> str:
    """Key for `path`. `roots` are (folder, strip_mod_folder): with strip_mod_folder the first folder below the
    root (the mod's own folder in MO2's mods directory) is dropped too. Paths under no root keep their full
    normalised form, minus a drive letter."""
    p = _norm(path)
    for root, strip_mod in roots:
        r = _norm(root)
        if r and p.startswith(r + "/"):
            rest = p[len(r) + 1:]
            if strip_mod:
                _, _, rest = rest.partition("/")
            if rest:
                return rest
    if len(p) > 2 and p[1] == ":":
        p = p[2:]
    return p.lstrip("/")


def data_relative(path: str, roots: Iterable[tuple[str, bool]] = ()) -> str | None:
    """Like file_key, but keeps the case and uses backslashes, as MO2's getFileOrigins wants: the path inside the
    virtual Data folder. None when `path` is under none of the roots."""
    original = path.replace("\\", "/")
    p = _norm(path)
    for root, strip_mod in roots:
        r = _norm(root)
        if r and p.startswith(r + "/"):
            rest = original[len(r) + 1:]
            if strip_mod:
                _, _, rest = rest.partition("/")
            if rest:
                return rest.replace("/", "\\")
    return None


class ChoiceStore:
    """A small JSON file: {"version": 1, "files": {key: language}}. Unreadable files start empty."""

    def __init__(self, path: str):
        self.path = path
        self._files: dict[str, str] | None = None

    def _load(self) -> dict[str, str]:
        if self._files is None:
            self._files = {}
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                files = data.get("files", {}) if isinstance(data, dict) else {}
                self._files = {k: v for k, v in files.items()
                               if isinstance(k, str) and isinstance(v, str) and v in LANGUAGES}
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                log.warning(f"enhanced editor: ignoring unreadable {self.path} ({e})")
        return self._files

    def get(self, key: str) -> str | None:
        return self._load().get(key)

    def set(self, key: str, language: str | None) -> None:
        """Remembers `language` for `key`; None forgets it. Saves at once."""
        files = self._load()
        if language is None:
            if files.pop(key, None) is None:
                return
        elif language in LANGUAGES:
            if files.get(key) == language:
                return
            files[key] = language
        else:
            raise ValueError(f"unknown language: {language!r}")
        self._save()

    def clear(self) -> int:
        n = len(self._load())
        self._files = {}
        self._save()
        return n

    def __len__(self) -> int:
        return len(self._load())

    def _save(self) -> None:
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": FORMAT_VERSION, "files": dict(sorted(self._load().items()))}, f, indent=1)
        os.replace(tmp, self.path)  # atomic: a crash never leaves half a file
