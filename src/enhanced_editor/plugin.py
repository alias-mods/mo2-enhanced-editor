"""The MO2 plugin: a preview plugin (official IPluginPreview API) that shows text files highlighted, and the
hook that highlights MO2's own text editors (Mod Info dialog, INI Editor). One plugin, so one place for every setting.

`SettingsTool` adds "Enhanced Editor settings" to the Tools menu (Tools > Tool Plugins); it opens the same dialog
as the language menu's last entry. It has no settings of its own (`master()` groups it under this plugin).
"""
from __future__ import annotations

import logging
import os

import mobase
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QLabel, QWidget

from .core.detect import Detection, detect, parse_rules
from .core.filetypes import blacklist_with, blacklist_without, extensions_of, supported, types_off
from .core.saving import FileTarget, is_inside, text_format
from .core.store import ChoiceStore, data_relative, file_key
from .core.textio import decode_bytes, read_text
from .hook import EditorHook
from .qt.diffview import Contender, DiffView
from .qt.fonts import FontSpec, manager as font_manager
from .qt.langbutton import LanguageButton
from .qt.preview import PreviewPanel, plain_preview
from .qt.keys import KeyConfig
from .version import VERSION
from .qt.safe import safe
from .qt.settings_dialog import DEFAULTS, DESCRIPTIONS, open_settings
from .saver import Mo2Saver

log = logging.getLogger(__name__)

NAME = "Enhanced Editor"
PREVIEW_BASE = "Preview Base"
PREVIEW_BASE_BLACKLIST = "blacklisted_extensions"  # Preview Base's own setting
FONT_KEYS = {"font_family", "font_size"}


class EnhancedEditorPlugin(mobase.IPluginPreview):
    def __init__(self):
        super().__init__()
        self._organizer: mobase.IOrganizer | None = None
        self._store: ChoiceStore | None = None
        self._hook: EditorHook | None = None
        self._saver: Mo2Saver | None = None

    # ------------------------------------------------------------------ IPlugin

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        self._store = ChoiceStore(os.path.join(organizer.pluginDataPath(), "enhanced_editor", "choices.json"))
        self._saver = Mo2Saver(organizer, self._setting, guess=mobase.GuessedString)
        organizer.onUserInterfaceInitialized(self._on_ui_ready)
        try:
            organizer.onPluginSettingChanged(self._on_setting_changed)   # edits in Settings > Plugins
        except Exception as e:   # MO2's log keeps no traceback: put the error in the line
            log.exception(f"enhanced editor: cannot follow setting changes ({e!r}); a new font shows after a "
                          "restart")
        try:
            self._take_over_if_late()
        except Exception:
            log.exception("enhanced editor: could not check Preview Base's file types")
        self._apply_font()
        LanguageButton.settings_opener = self.open_settings
        return True

    def name(self) -> str:
        return NAME

    def author(self) -> str:
        return "alias"

    def description(self) -> str:
        return ("Syntax highlighting for JSON, TOML, INI, SPID/KID/BOS, Papyrus and log files in MO2's preview window "
                "and in MO2's own text editors (Mod Info dialog, INI Editor), with find (Ctrl+F), go to line (Ctrl+G) "
                "and editing shortcuts.")

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(*(int(p) for p in VERSION.split(".")[:3]))

    def settings(self) -> list[mobase.PluginSetting]:
        # one table for MO2's list and the settings page (qt/settings_dialog.py), so they cannot drift apart
        return [mobase.PluginSetting(key, DESCRIPTIONS[key], default) for key, default in DEFAULTS.items()]

    def _setting(self, key: str):
        return self._organizer.pluginSetting(NAME, key)

    def _put_setting(self, key: str, value) -> None:
        self._organizer.setPluginSetting(NAME, key, value)

    # ------------------------------------------------------------------ settings page and font

    @safe
    def open_settings(self, parent: QWidget | None = None) -> None:
        if open_settings(self._setting, self._put_setting, parent):
            self._apply_font()   # also done by the setting-changed callback; harmless twice

    def _apply_font(self) -> None:
        try:
            font_manager().set_spec(FontSpec.from_settings(self._setting))
        except Exception:
            log.exception("enhanced editor: could not apply the font setting")

    def _on_setting_changed(self, plugin: str, key: str, old, new) -> None:
        # not @safe: MO2 checks that the callback takes exactly these four arguments, and a wrapper hides them
        try:
            if plugin == NAME and key in FONT_KEYS:
                self._apply_font()
            elif plugin == NAME and key == "preview_types_off":
                self._give_back(str(old or ""), str(new or ""))
        except Exception:
            log.exception("enhanced editor: setting change not applied")

    # ------------------------------------------------------------------ IPluginPreview

    def supportedExtensions(self) -> set[str]:  # noqa: N802
        # MO2 asks each time it needs a preview, so a change in the settings applies at once
        try:
            return supported(str(self._setting("preview_types_off") or ""))
        except Exception:
            return supported("")

    def supportsArchives(self) -> bool:  # noqa: N802
        return True

    def genFilePreview(self, fileName: str, maxSize: QSize) -> QWidget:  # noqa: N802
        try:
            text, encoding, truncated = read_text(fileName)
            if not self._setting("highlight_preview"):
                return plain_preview(text)
            return self._viewer(fileName, text, encoding, truncated, compare=True)
        except Exception as e:  # never raise into MO2
            log.exception(f"enhanced editor: preview of {fileName} failed")
            return QLabel(f"Enhanced Editor could not preview this file:\n{e}")

    def genDataPreview(self, fileData, fileName: str, maxSize: QSize) -> QWidget:  # noqa: N802
        try:
            text, encoding = decode_bytes(bytes(fileData))
            if not self._setting("highlight_preview"):
                return plain_preview(text)
            return self._viewer(fileName, text, encoding, False, archive=True)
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

    def _resolve(self, path: str | None, text: str) -> tuple[Detection, Detection]:
        """(language to apply, what detection alone says). Without a path: content only, nothing remembered."""
        rules = parse_rules(str(self._setting("pattern_rules") or ""))
        auto = detect(text, path or "", rules=rules)
        manual = self._store.get(file_key(path, self._roots())) if path else None
        detection = Detection(manual, "manual") if manual else auto
        limit_kb = int(self._setting("max_highlight_kb") or 0)
        if detection.reason != "manual" and limit_kb > 0 and len(text) > limit_kb * 1024:
            detection = Detection("plain", "size")
        return detection, auto

    @safe
    def _remember(self, path: str, language: str | None) -> None:
        try:
            self._store.set(file_key(path, self._roots()), language)
        except OSError:
            log.exception("enhanced editor: could not save the language choice")

    def _origin_dir(self, origin: str) -> tuple[str, str] | None:
        """(display name, folder) for one of getFileOrigins' names."""
        org = self._organizer
        mod = org.modList().getMod(origin)
        if mod is not None:
            return origin, mod.absolutePath()
        if origin.lower() == "overwrite":
            return "Overwrite", org.overwritePath()
        if origin.lower() == "data":
            return "Game Data folder", org.managedGame().dataDirectory().absolutePath()
        return None

    def _contenders(self, path: str) -> tuple[str, list[Contender]] | None:
        """(path inside Data, every loose copy of it, winner first) when more than one mod has the file."""
        relative = data_relative(path, self._roots())
        if not relative:
            return None
        found = []
        for i, origin in enumerate(self._organizer.getFileOrigins(relative)):
            where = self._origin_dir(origin)
            if where is None:
                continue
            real = os.path.join(where[1], relative)
            if os.path.isfile(real):  # a copy inside a BSA has no loose file to compare
                found.append(Contender(where[0], real, winner=i == 0, writable=self._saver.writable(real)))
        return (relative, found) if len(found) > 1 else None

    def _compare_view(self, path: str, text: str, relative: str, contenders: list[Contender],
                      panel: PreviewPanel) -> DiffView:
        """The compare view for a preview panel, built the first time Compare is pressed."""
        detection, auto = self._resolve(path, text)
        norm = os.path.normcase(os.path.normpath(path))
        shown = next((i for i, c in enumerate(contenders) if os.path.normcase(os.path.normpath(c.path)) == norm), 0)
        # priority reads left to right: the winner is always on the right, the file being previewed on the left
        # (the runner-up when the previewed file is the winner)
        left = shown if shown != 0 else 1
        return DiffView(relative, contenders, detection, auto, theme=self._theme(),
                        on_language=lambda language: self._remember(path, language),
                        left=left, right=0, saver=self._saver, keys=self._keys(), on_back=panel.show_view,
                        parent=panel)

    def _owner(self, path: str) -> str:
        org = self._organizer
        if is_inside(path, org.modsPath()):
            rest = os.path.relpath(path, org.modsPath())
            return rest.split(os.sep, 1)[0]
        if is_inside(path, org.overwritePath()):
            return "Overwrite"
        return "Game Data folder"

    def _edit_target(self, path: str, text: str, encoding: str, archive: bool) -> FileTarget | None:
        """What editing would save, or None when the file cannot be edited at all."""
        fmt = text_format(text, encoding)
        if archive:
            # a file inside a BSA: no file of its own, only "save in new mod"
            relative = data_relative(path, self._roots()) or (
                path.replace("/", "\\").lstrip("\\") if path and not os.path.isabs(path) else None)
            return FileTarget(None, relative, fmt, False, "archive") if relative else None
        relative = data_relative(path, self._roots())
        writable = self._saver.writable(path)
        if not writable and not relative:
            return None
        return FileTarget(path, relative, fmt, writable, self._owner(path))

    def _viewer(self, path: str, text: str, encoding: str, truncated: bool, compare: bool = False,
                archive: bool = False) -> QWidget:
        detection, auto = self._resolve(path, text)
        compare_with = None
        if compare:
            try:
                found = self._contenders(path)
            except Exception:
                log.exception(f"enhanced editor: could not list the other copies of {path}")
                found = None
            if found:
                relative, contenders = found
                compare_with = (f"Compare ({len(contenders)})",
                                lambda panel: self._compare_view(path, text, relative, contenders, panel))

        note = encoding if encoding != "UTF-8" else ""
        target = None
        if truncated:
            note = (note + " · " if note else "") + "only the start of this file is shown"
        else:
            try:
                target = self._edit_target(path, text, encoding, archive)
            except Exception:
                log.exception(f"enhanced editor: could not tell whether {path} can be edited")

        return PreviewPanel(text, detection, auto, target=target, saver=self._saver, theme=self._theme(),
                            wrap=bool(self._setting("wrap_lines")), note=note,
                            on_language=lambda language: self._remember(path, language), keys=self._keys(),
                            compare=compare_with)

    def _editor_enabled(self, kind: str) -> bool:
        """MO2's editors of this kind (hook.MOD_INFO_TEXT, MOD_INFO_INI, INI_EDITOR) get highlighting."""
        return bool(self._setting(f"highlight_{kind}"))

    def _keys(self) -> KeyConfig:
        return KeyConfig.from_settings(self._setting)

    def _theme(self) -> str:
        return str(self._setting("theme") or "auto")

    # ------------------------------------------------------------------ MO2's editors

    def _on_ui_ready(self, main_window) -> None:
        try:
            # always installed: each kind of editor is checked against its setting when it gets focus
            self._hook = EditorHook(self._resolve, self._remember, self._theme, self._keys, parent=main_window,
                                    enabled=self._editor_enabled)
            self._hook.install()
        except Exception:
            log.exception("enhanced editor: could not hook MO2's editors")
    # ------------------------------------------------------------------ Preview Base

    # MO2 asks its preview plugins in the order they were registered and takes the first enabled one that supports
    # the extension. It goes through its plugins folder by name, and the Python plugins register along with
    # plugin_python.dll, before preview_base.dll: we win without touching Preview Base.

    def _blacklist(self) -> str | None:
        """Preview Base's blacklist; None while that plugin is not registered (or not installed)."""
        value = self._organizer.pluginSetting(PREVIEW_BASE, PREVIEW_BASE_BLACKLIST)
        return None if value is None else str(value)

    def _put_blacklist(self, old: str, new: str) -> None:
        if new != old:
            self._organizer.setPluginSetting(PREVIEW_BASE, PREVIEW_BASE_BLACKLIST, new)
            log.info(f"enhanced editor: Preview Base blacklisted_extensions set to {new}")

    def _take_over_if_late(self) -> None:
        """Called from init. Preview Base is already there only where the folder is not listed by name (some file
        systems): then it would win, so our types go on its blacklist. It reads that at MO2's next start."""
        blacklist = self._blacklist()
        if blacklist is not None:
            self._put_blacklist(blacklist, blacklist_with(blacklist, self.supportedExtensions()))

    def _give_back(self, old: str, new: str) -> None:
        """Types just turned off leave Preview Base's blacklist, where 1.0 and 1.1 (or the above) put them:
        otherwise nothing would preview them. Preview Base picks that up at MO2's next start."""
        blacklist = self._blacklist()
        freed = extensions_of(set(types_off(new)) - set(types_off(old)))
        if blacklist and freed:
            self._put_blacklist(blacklist, blacklist_without(blacklist, freed))


class SettingsTool(mobase.IPluginTool):
    """Tools > Tool Plugins > Enhanced Editor settings."""

    def __init__(self, main: EnhancedEditorPlugin):
        super().__init__()
        self._main = main

    def init(self, organizer: mobase.IOrganizer) -> bool:
        return True

    def name(self) -> str:
        return f"{NAME} Settings"

    def master(self) -> str:
        return NAME

    def author(self) -> str:
        return "alias"

    def description(self) -> str:
        return "Opens Enhanced Editor's settings: font, colours and editing options."

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(*(int(p) for p in VERSION.split(".")[:3]))

    def settings(self) -> list[mobase.PluginSetting]:
        return []

    def displayName(self) -> str:  # noqa: N802
        return "Enhanced Editor settings"

    def tooltip(self) -> str:
        return "Font, colours and editing options of Enhanced Editor"

    def icon(self) -> QIcon:
        return QIcon()

    def display(self) -> None:
        try:
            parent = self._parentWidget()
        except Exception:
            parent = None
        self._main.open_settings(parent)
