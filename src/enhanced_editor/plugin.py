"""The MO2 plugin: a preview plugin (official IPluginPreview API) that shows text files highlighted, and the
hook that highlights MO2's own text editors (Mod Info dialog). One plugin, so one place for every setting.
"""
from __future__ import annotations

import logging
import os

import mobase
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QLabel, QMessageBox, QWidget

from .core.detect import DEFAULT_RULES_TEXT, Detection, detect, parse_rules
from .core.saving import FileTarget, is_inside, text_format
from .core.store import ChoiceStore, data_relative, file_key
from .core.textio import decode_bytes, read_text
from .hook import EditorHook
from .qt.diffview import Contender, DiffDialog
from .qt.editor import EditorDialog
from .qt.keys import ACTIONS, KeyConfig
from .qt.viewer import Viewer
from .version import VERSION
from .qt.safe import safe
from .saver import Mo2Saver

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
        self._hook: EditorHook | None = None
        self._saver: Mo2Saver | None = None

    # ------------------------------------------------------------------ IPlugin

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        self._store = ChoiceStore(os.path.join(organizer.pluginDataPath(), "enhanced_editor", "choices.json"))
        self._saver = Mo2Saver(organizer, self._setting, guess=mobase.GuessedString)
        organizer.onUserInterfaceInitialized(self._on_ui_ready)
        return True

    def name(self) -> str:
        return NAME

    def author(self) -> str:
        return "alias"

    def description(self) -> str:
        return ("Syntax highlighting for JSON, TOML, INI, SPID/KID/BOS and log files in MO2's preview window "
                "and in the Mod Info dialog's text editors, with line numbers, find (Ctrl+F) and go to line (Ctrl+G).")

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
            mobase.PluginSetting("highlight_mo2_editors", "Also highlight MO2's own text editors (Mod Info "
                                 "dialog: Text Files and INI Files tabs). Takes effect after a restart.", True),
            mobase.PluginSetting("indent", "Indent with: auto (what the file already uses), tab, 2 or 4 (spaces).",
                                 "auto"),
            mobase.PluginSetting("auto_indent", "Enter keeps the current line's indentation.", True),
            mobase.PluginSetting("smart_home", "Home goes to the first non-blank character, then to column 0.",
                                 True),
            mobase.PluginSetting("backup_on_save", "When saving a file where it is, keep the old one as "
                                 "<name>.bak next to it.", False),
            *(mobase.PluginSetting(f"key_{name}", f"Shortcut: {label}. Empty turns it off.", default)
              for name, (default, label) in ACTIONS.items()),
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
            return self._viewer(fileName, text, encoding, truncated, compare=True)
        except Exception as e:  # never raise into MO2
            log.exception(f"enhanced editor: preview of {fileName} failed")
            return QLabel(f"Enhanced Editor could not preview this file:\n{e}")

    def genDataPreview(self, fileData, fileName: str, maxSize: QSize) -> QWidget:  # noqa: N802
        try:
            text, encoding = decode_bytes(bytes(fileData))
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

    @safe
    def _open_compare(self, path: str, text: str, relative: str, contenders: list[Contender],
                      parent: QWidget) -> None:
        detection, auto = self._resolve(path, text)
        norm = os.path.normcase(os.path.normpath(path))
        shown = next((i for i, c in enumerate(contenders) if os.path.normcase(os.path.normpath(c.path)) == norm), 0)
        # the file being previewed on the left; against the winner, or the runner-up when it is the winner
        other = 0 if shown != 0 else 1
        dialog = DiffDialog(relative, contenders, detection, auto, theme=self._theme(),
                            on_language=lambda language: self._remember(path, language),
                            left=shown, right=other, saver=self._saver, keys=self._keys(), parent=parent.window())
        dialog.saved.connect(lambda saved_path, saved_text: self._refresh_viewer(parent, path, saved_path, saved_text))
        dialog.resize(dialog.sizeHint())
        dialog.show()

    @staticmethod
    def _refresh_viewer(viewer: QWidget, shown: str, saved_path: str, text: str) -> None:
        """The preview shows the file that was just saved: show the new text."""
        same = os.path.normcase(os.path.normpath(shown)) == os.path.normcase(os.path.normpath(saved_path))
        if same and isinstance(viewer, Viewer):
            try:
                viewer.set_text(text)
            except RuntimeError:  # the preview was closed meanwhile
                pass

    def _owner(self, path: str) -> str:
        org = self._organizer
        if is_inside(path, org.modsPath()):
            rest = os.path.relpath(path, org.modsPath())
            return rest.split(os.sep, 1)[0]
        if is_inside(path, org.overwritePath()):
            return "Overwrite"
        return "Game Data folder"

    @safe
    def _open_editor(self, target: FileTarget, text: str, note: str, parent: QWidget) -> None:
        path = target.path or target.relative or ""
        detection, auto = self._resolve(path, text)
        dialog = EditorDialog(target, text, detection, auto, saver=self._saver, theme=self._theme(),
                              wrap=bool(self._setting("wrap_lines")), note=note, keys=self._keys(),
                              on_language=lambda language: self._remember(path, language), parent=parent.window())
        if target.path:
            dialog.saved.connect(lambda saved_path, saved_text: self._refresh_viewer(parent, target.path, saved_path,
                                                                                   saved_text))
        dialog.resize(dialog.sizeHint())
        dialog.show()

    def _edit_target(self, path: str, text: str, encoding: str, archive: bool) -> FileTarget | None:
        """What the Edit button would save, or None when the file cannot be edited at all."""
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
        holder: list[QWidget] = []
        compare_with = edit_with = None
        if compare:
            try:
                found = self._contenders(path)
            except Exception:
                log.exception(f"enhanced editor: could not list the other copies of {path}")
                found = None
            if found:
                relative, contenders = found
                compare_with = (f"Compare ({len(contenders)})",
                                lambda: self._open_compare(path, text, relative, contenders, holder[0]))

        note = encoding if encoding != "UTF-8" else ""
        edit_note = note
        if truncated:
            note = (note + " · " if note else "") + "only the start of this file is shown"
        else:
            try:
                target = self._edit_target(path, text, encoding, archive)
            except Exception:
                log.exception(f"enhanced editor: could not tell whether {path} can be edited")
                target = None
            if target is not None:
                edit_with = ("Edit", lambda: self._open_editor(target, holder[0].text(), edit_note, holder[0]))

        viewer = Viewer(text, detection, auto, theme=self._theme(),
                        wrap=bool(self._setting("wrap_lines")), note=note,
                        on_language=lambda language: self._remember(path, language), keys=self._keys(),
                        compare=compare_with, edit=edit_with)
        holder.append(viewer)
        return viewer

    def _keys(self) -> KeyConfig:
        return KeyConfig.from_settings(self._setting)

    def _theme(self) -> str:
        return str(self._setting("theme") or "auto")

    # ------------------------------------------------------------------ first-run offer

    def _on_ui_ready(self, main_window) -> None:
        try:
            if self._setting("highlight_mo2_editors"):
                self._hook = EditorHook(self._resolve, self._remember, self._theme, self._keys, parent=main_window)
                self._hook.install()
        except Exception:
            log.exception("enhanced editor: could not hook MO2's editors")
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
