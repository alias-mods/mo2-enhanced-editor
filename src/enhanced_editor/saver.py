"""Saving edited files for MO2: where they are, or in a new mod placed to win the file.

Uses MO2's own API to create, enable and place the mod (never edits modlist.txt). The organizer is passed in,
and `guess` turns a name into MO2's GuessedString, so tests can run it with stand-ins.
"""
from __future__ import annotations

import logging
import os
from typing import Callable

from PyQt6.QtWidgets import QInputDialog, QLineEdit, QMessageBox, QWidget

from .core.saving import (FileTarget, default_mod_name, encode_text, is_inside, mod_name_problem, priority_above,
                          with_encoding, write_atomic)

log = logging.getLogger(__name__)
TITLE = "Enhanced Editor"


class Mo2Saver:
    def __init__(self, organizer, setting: Callable[[str], object], guess: Callable[[str], object] | None = None):
        self.org = organizer
        self.setting = setting
        self.guess = guess

    # ------------------------------------------------------------------ where files may be written

    def _game_data(self) -> str:
        try:
            return self.org.managedGame().dataDirectory().absolutePath()
        except Exception:
            return ""

    def writable(self, path: str | None) -> bool:
        """Files in a mod folder or Overwrite may be saved where they are. Never the game's own folder."""
        if not path or not os.path.isfile(path):
            return False
        game = self._game_data()
        if game and is_inside(path, game):
            return False
        return is_inside(path, self.org.modsPath()) or is_inside(path, self.org.overwritePath())

    # ------------------------------------------------------------------ saving

    def _write(self, path: str, target: FileTarget, text: str, parent: QWidget | None) -> FileTarget | None:
        data, used = encode_text(text, target.fmt)
        try:
            write_atomic(path, data, backup=bool(self.setting("backup_on_save")))
        except OSError as e:
            log.exception(f"enhanced editor: could not save {path}")
            QMessageBox.warning(parent, TITLE, f"Could not save\n{path}\n\n{e}")
            return None
        log.info(f"enhanced editor: saved {path} ({used})")
        if used != target.fmt.encoding:
            QMessageBox.information(parent, TITLE, f"Saved as {used}: {target.fmt.encoding} cannot hold some of "
                                                   f"the characters in it.")
        return FileTarget(path, target.relative, with_encoding(target.fmt, used), True, target.owner)

    def save_in_place(self, target: FileTarget, text: str, parent: QWidget | None = None) -> bool:
        if not target.writable or not target.path or not self.writable(target.path):
            QMessageBox.warning(parent, TITLE, "This file cannot be saved where it is. Use Save in new mod.")
            return False
        return self._write(target.path, target, text, parent) is not None

    def _ask_name(self, relative: str, parent: QWidget | None) -> str | None:
        name = default_mod_name(relative)
        while True:
            name, ok = QInputDialog.getText(parent, TITLE, f"Save {relative.replace(chr(92), '/')} in the mod named:",
                                            QLineEdit.EchoMode.Normal, name)
            if not ok:
                return None
            name = name.strip()
            problem = mod_name_problem(name)
            if problem is None:
                return name
            QMessageBox.warning(parent, TITLE, problem)

    def _winner(self, relative: str) -> str | None:
        try:
            origins = list(self.org.getFileOrigins(relative))
        except Exception:
            return None
        return origins[0] if origins else None

    def save_in_new_mod(self, target: FileTarget, text: str, parent: QWidget | None = None) -> FileTarget | None:
        """Asks for a mod name (an existing mod is offered too), writes the file at the same path inside it, and
        for a new mod enables it and places it right above the mod that wins the file now."""
        if not target.relative:
            return None
        name = self._ask_name(target.relative, parent)
        if name is None:
            return None
        mods = self.org.modList()
        winner = self._winner(target.relative)
        existing = mods.getMod(name)
        created = False
        if existing is not None:
            if existing.isSeparator() or existing.isOverwrite() or existing.isBackup():
                QMessageBox.warning(parent, TITLE, f'"{name}" is not a mod that files can be saved in.')
                return None
            folder = existing.absolutePath()
            replaces = os.path.isfile(os.path.join(folder, target.relative))
            answer = QMessageBox.question(
                parent, TITLE, f'A mod named "{name}" exists. Save the file in it?'
                + ("\n\nIt already has this file: its copy is replaced." if replaces else ""))
            if answer != QMessageBox.StandardButton.Yes:
                return None
        else:
            if os.path.exists(os.path.join(self.org.modsPath(), name)):
                QMessageBox.warning(parent, TITLE, f'A folder named "{name}" exists in the mods folder but is not '
                                                   f'in the mod list. Pick another name.')
                return None
            mod = self.org.createMod(self.guess(name) if self.guess else name)
            if mod is None:
                QMessageBox.warning(parent, TITLE, "MO2 did not create the mod.")
                return None
            folder, name, created = mod.absolutePath(), mod.name(), True

        saved = self._write(os.path.join(folder, target.relative), target, text, parent)
        if saved is None:
            return None
        saved = FileTarget(saved.path, saved.relative, saved.fmt, True, name)
        self._after_save(name, created, winner, parent)
        return saved

    def _after_save(self, name: str, created: bool, winner: str | None, parent: QWidget | None) -> None:
        if winner and winner.lower() == "overwrite":
            QMessageBox.information(parent, TITLE, f'Saved in "{name}". Overwrite also has this file and always '
                                                   f'wins over mods: move or delete that copy for this one to apply.')

        def place() -> None:
            try:
                mods = self.org.modList()
                if created:
                    mods.setActive(name, True)
                win = mods.getMod(winner) if winner else None
                if win is None or win.isOverwrite() or winner == name:
                    return
                mine, theirs = mods.priority(name), mods.priority(winner)
                if created and mine != theirs + 1:
                    # right above the winner: it wins, and sits under the same separator
                    mods.setPriority(name, priority_above(mine, theirs))
                    log.info(f"enhanced editor: placed {name} above {winner}")
            except Exception:
                log.exception(f"enhanced editor: could not enable or place {name}")

        if created:
            self.org.onNextRefresh(place, False)
            self.org.refresh(True)
        else:
            place()
            self.org.refresh(True)
            mods = self.org.modList()
            try:
                if winner and winner != name and mods.getMod(winner) is not None \
                        and not mods.getMod(winner).isOverwrite() and mods.priority(name) < mods.priority(winner):
                    QMessageBox.information(parent, TITLE, f'Saved in "{name}", but "{winner}" has a higher priority '
                                                           f'and still wins this file.')
            except Exception:
                pass
