"""The MO2 plugin: a preview plugin (official IPluginPreview API) that shows text files highlighted.

Later milestones attach to MO2's own editors from here too, so this one plugin holds every setting.
"""
from __future__ import annotations

import logging
import os

import mobase
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QLabel, QMessageBox, QWidget

from .core.detect import DEFAULT_RULES_TEXT, Detection, detect, parse_rules
from .core.store import ChoiceStore, file_key
from .core.textio import decode_bytes, read_text
from .qt.viewer import Viewer
from .version import VERSION

log = logging.getLogger(__name__)

NAME = "Enhanced Editor"
EXTENSIONS = {"txt", "ini", "json", "jsonc", "json5", "toml", "log", "cfg"}
PREVIEW_BASE = "Preview Base"
PREVIEW_BASE_BLACKLIST = "blacklisted_extensions"  # Preview Base's own setting


class EnhancedEditorPlugin(mobase.IPluginPreview):
    def __init__(self):
        super().__init__()
        self._organizer: mobase.IOrganizer | None = None
        self._store: ChoiceStore | None = None

    # ------------------------------------------------------------------ IPlugin

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        self._store = ChoiceStore(os.path.join(organizer.pluginDataPath(), "enhanced_editor", "choices.json"))
        organizer.onUserInterfaceInitialized(self._on_ui_ready)
        return True

    def name(self) -> str:
        return NAME

    def author(self) -> str:
        return "alias"

    def description(self) -> str:
        return ("Syntax highlighting for JSON, TOML, INI, SPID/KID/BOS and log files in MO2's preview window, "
                "with line numbers, find (Ctrl+F) and go to line (Ctrl+G).")

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(*(int(p) for p in VERSION.split(".")[:3]))

    def settings(self) -> list[mobase.PluginSetting]:
        return [
            mobase.PluginSetting("theme", "Colours: auto (follow the MO2 style), light or dark.", "auto"),
            mobase.PluginSetting("wrap_lines", "Wrap long lines by default.", False),
            mobase.PluginSetting("max_highlight_kb", "Files larger than this (KB) open as plain text, unless "
                                 "you pick a language for them.", 1024),
            mobase.PluginSetting("pattern_rules", "File name patterns that force a language, as "
                                 "pattern=language separated by ; (languages: json, toml, ini, spid, log, plain).",
                                 DEFAULT_RULES_TEXT),
            mobase.PluginSetting("offer_preview_base_setup", "On startup, offer to let this plugin preview the "
                                 "text files Preview Base would otherwise take.", True),
        ]

    def _setting(self, key: str):
        return self._organizer.pluginSetting(NAME, key)

    # ------------------------------------------------------------------ IPluginPreview

    def supportedExtensions(self) -> set[str]:  # noqa: N802
        return set(EXTENSIONS)

    def supportsArchives(self) -> bool:  # noqa: N802
        return True

    def genFilePreview(self, fileName: str, maxSize: QSize) -> QWidget:  # noqa: N802
        try:
            text, encoding, truncated = read_text(fileName)
            return self._viewer(fileName, text, encoding, truncated)
        except Exception as e:  # never raise into MO2
            log.exception(f"enhanced editor: preview of {fileName} failed")
            return QLabel(f"Enhanced Editor could not preview this file:\n{e}")

    def genDataPreview(self, fileData, fileName: str, maxSize: QSize) -> QWidget:  # noqa: N802
        try:
            text, encoding = decode_bytes(bytes(fileData))
            return self._viewer(fileName, text, encoding, False)
        except Exception as e:
            log.exception(f"enhanced editor: preview of {fileName} (in an archive) failed")
            return QLabel(f"Enhanced Editor could not preview this file:\n{e}")

    # ------------------------------------------------------------------ helpers

    def _roots(self) -> list[tuple[str, bool]]:
        org = self._organizer
        roots = [(org.modsPath(), True), (org.overwritePath(), False)]
        try:
            roots.append((org.managedGame().dataDirectory().absolutePath(), False))
        except Exception:
            pass
        return roots

    def _viewer(self, path: str, text: str, encoding: str, truncated: bool) -> QWidget:
        key = file_key(path, self._roots())
        rules = parse_rules(str(self._setting("pattern_rules") or ""))
        auto = detect(text, path, rules=rules)
        manual = self._store.get(key)
        detection = Detection(manual, "manual") if manual else auto

        limit_kb = int(self._setting("max_highlight_kb") or 0)
        if detection.reason != "manual" and limit_kb > 0 and len(text) > limit_kb * 1024:
            detection = Detection("plain", "size")

        note = encoding if encoding != "UTF-8" else ""
        if truncated:
            note = (note + " · " if note else "") + "only the start of this file is shown"

        def remember(language: str | None) -> None:
            try:
                self._store.set(key, language)
            except OSError:
                log.exception("enhanced editor: could not save the language choice")

        return Viewer(text, detection, auto, theme=str(self._setting("theme") or "auto"),
                      wrap=bool(self._setting("wrap_lines")), note=note, on_language=remember)

    # ------------------------------------------------------------------ first-run offer

    def _on_ui_ready(self, main_window) -> None:
        try:
            self._offer_preview_base_setup(main_window)
        except Exception:
            log.exception("enhanced editor: Preview Base setup offer failed")

    def _offer_preview_base_setup(self, main_window) -> None:
        org = self._organizer
        if not self._setting("offer_preview_base_setup"):
            return
        if org.persistent(NAME, "preview_base_asked", False):
            return
        if not org.isPluginEnabled(PREVIEW_BASE):
            return  # nothing competes with us
        current = str(org.pluginSetting(PREVIEW_BASE, PREVIEW_BASE_BLACKLIST) or "")
        have = {e.strip().lower().lstrip(".") for e in current.split(",") if e.strip()}
        missing = sorted(EXTENSIONS - have)
        if not missing:
            return
        answer = QMessageBox.question(
            main_window, NAME,
            "Enhanced Editor can show these files highlighted in the preview window:\n\n"
            f"    {', '.join(missing)}\n\n"
            "MO2's built-in Preview Base plugin also previews some of them and normally wins. "
            "Hand them to Enhanced Editor? This adds them to Preview Base's \"blacklisted extensions\" setting "
            "(Settings > Plugins > Preview Base), where you can undo it.\n\n"
            "It takes effect after restarting MO2.")
        org.setPersistent(NAME, "preview_base_asked", True)
        if answer == QMessageBox.StandardButton.Yes:
            merged = ",".join(sorted(have | EXTENSIONS))
            org.setPluginSetting(PREVIEW_BASE, PREVIEW_BASE_BLACKLIST, merged)
            log.info(f"enhanced editor: Preview Base blacklisted_extensions set to {merged}")
