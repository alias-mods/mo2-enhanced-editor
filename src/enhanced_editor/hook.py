"""Attaches highlighting to MO2's own text editors: the Mod Info dialog's Text Files and INI Files tabs, and the
INI Editor (Tools menu).

MO2's Mod Info editor is a C++ class, `TextEditor` (a QPlainTextEdit), with a small highlighter that only paints
the stylesheet's text and background colours. We swap that highlighter for ours on the same document, keep those
colours as a base layer, and add a language button to the editor's toolbar. Loading and saving stay MO2's.

The INI Editor is uibase's `MOBase::TextViewer`: a dialog with one plain QTextEdit per file in a QTabWidget
(`editorTabs`), saving with its own Ctrl+S. There the language button goes in the tab bar's corner and the find
bar below the tabs; the file name comes from the tab.

Both get the font setting (`qt/fonts.py`) when one is set; with the defaults their font is left as MO2 has it.

Each kind of editor can be turned off (`editor_kind`, the hook's `enabled(kind)`): an editor of a kind that is off
is left as MO2 made it, and is looked at again the next time it gets focus, so turning a kind back on needs no
restart.

No application-wide event filter (every event of MO2 would pass through Python): editors are found when a
window gets focus and when focus moves into an editor.
"""
from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QColor, QPalette, QSyntaxHighlighter
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QHBoxLayout, QLayout, QLineEdit, QPlainTextEdit, QTabWidget,
                             QTextEdit, QWidget)

from .core.detect import Detection
from .core.themes import palette_for
from .qt.finder import Finder, ask_go_to_line
from .qt.findbar import FindBar
from .qt.fonts import manager as font_manager
from .qt.highlighter import Highlighter
from .qt.keys import KeyConfig, KeyHandler
from .qt.langbutton import LanguageButton
from .qt.safe import safe

log = logging.getLogger(__name__)

EDITOR_CLASS = "TextEditor"
TOOLBAR_CLASS = "TextEditorToolbar"
VIEWER_CLASS = "TextViewer"          # MOBase::TextViewer, the INI Editor's dialog
CORNER_NAME = "enhancedEditorCorner"
MARK = "enhancedEditorAttached"

Editor = QPlainTextEdit | QTextEdit

# resolve(path or None, text) -> (applied detection, auto detection)
Resolver = Callable[[str | None, str], "tuple[Detection, Detection]"]
# remember(path, language or None)
Rememberer = Callable[[str, str | None], None]

# the kinds of MO2 editor, each with its own on/off setting
MOD_INFO_TEXT = "mod_info_text"   # Mod Info dialog, Text Files tab (TextEditor "textFileEditor")
MOD_INFO_INI = "mod_info_ini"     # Mod Info dialog, INI Files tab (TextEditor "iniFileEditor")
INI_EDITOR = "ini_editor"         # Tools > INI Editor (a QTextEdit per tab in MOBase::TextViewer)


def _class(obj: QObject) -> str:
    return obj.metaObject().className()


def is_mo2_editor(widget: QObject | None) -> bool:
    """MO2's Mod Info editor, or a file's QTextEdit in the INI Editor."""
    if isinstance(widget, QPlainTextEdit):
        return _class(widget) == EDITOR_CLASS
    if isinstance(widget, QTextEdit) and _class(widget) == "QTextEdit":   # not a QTextBrowser or a subclass
        return _class(widget.window()).split("::")[-1] == VIEWER_CLASS
    return False


def editor_kind(widget: QObject) -> str:
    """Which of MO2's editors this is (call on a widget `is_mo2_editor` accepts)."""
    if isinstance(widget, QTextEdit):
        return INI_EDITOR
    return MOD_INFO_INI if "ini" in widget.objectName().lower() else MOD_INFO_TEXT


def _tabs_of(widget: QWidget) -> QTabWidget | None:
    """The QTabWidget a tab page belongs to (a page's parent is the tab widget's inner stack)."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QTabWidget):
            return parent
        parent = parent.parentWidget()
    return None


def _layout_with(widget: QWidget) -> tuple[QBoxLayout, int] | None:
    """The box layout holding `widget` (nested layouts included) and its index there."""
    parent = widget.parentWidget()

    def walk(layout: QLayout | None):
        if layout is None:
            return None
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item.widget() is widget:
                return (layout, i) if isinstance(layout, QBoxLayout) else None
            found = walk(item.layout())
            if found:
                return found
        return None

    return walk(parent.layout()) if parent is not None else None


def _color(value) -> QColor | None:
    return value if isinstance(value, QColor) and value.isValid() else None


class EditorHook(QObject):
    def __init__(self, resolve: Resolver, remember: Rememberer, theme: Callable[[], str],
                 keys: Callable[[], KeyConfig], parent: QObject | None = None,
                 enabled: Callable[[str], bool] | None = None):
        super().__init__(parent)
        self.resolve, self.remember, self.theme, self.keys = resolve, remember, theme, keys
        self.enabled = enabled or (lambda _kind: True)
        self._installed = False

    def install(self) -> None:
        if self._installed:
            return
        app = QApplication.instance()
        app.focusWindowChanged.connect(self._on_focus_window)
        app.focusChanged.connect(self._on_focus)
        self._installed = True
        self.scan_all()

    @safe
    def _on_focus_window(self, _window) -> None:
        QTimer.singleShot(0, self.scan_all)  # let the new window finish showing first

    @safe
    def _on_focus(self, _old: QWidget | None, new: QWidget | None) -> None:
        if is_mo2_editor(new) and not new.property(MARK) and self._wanted(new):
            self.attach(new)

    def _wanted(self, editor: Editor) -> bool:
        try:
            return bool(self.enabled(editor_kind(editor)))
        except Exception:
            log.exception("enhanced editor: could not read the editor settings")
            return False

    def scan_all(self) -> None:
        try:
            for top in QApplication.topLevelWidgets():
                if not top.isVisible():
                    continue
                kinds = (QPlainTextEdit, QTextEdit) if _class(top).split("::")[-1] == VIEWER_CLASS \
                    else (QPlainTextEdit,)
                for kind in kinds:
                    for editor in top.findChildren(kind):
                        if is_mo2_editor(editor) and not editor.property(MARK) and self._wanted(editor):
                            self.attach(editor)
        except Exception:
            log.exception("enhanced editor: scanning for MO2 editors failed")

    def attach(self, editor: Editor) -> None:
        editor.setProperty(MARK, True)  # set first: never try twice, even after a failure
        try:
            _Attachment(editor, self)
        except Exception:
            log.exception("enhanced editor: could not attach to an MO2 editor; it stays as it was")


class _Attachment(QObject):
    """Lives as a child of the editor, so it dies with it."""

    def __init__(self, editor: Editor, hook: EditorHook):
        super().__init__(editor)
        self.editor, self.hook = editor, hook
        doc = editor.document()
        # the INI Editor: one tab per file, no toolbar, no path field
        self.tabs = _tabs_of(editor) if isinstance(editor, QTextEdit) else None
        self._tab_path = self._read_tab_path()

        # MO2's own highlighter(s): children of the document. Detach, but keep them to restore on failure.
        self._theirs = [h for h in doc.findChildren(QSyntaxHighlighter) if not isinstance(h, Highlighter)]
        foreground = _color(editor.property("textColor"))
        background = _color(editor.property("backgroundColor"))
        for h in self._theirs:
            h.setDocument(None)
        try:
            pal = editor.palette()
            bg = background or pal.color(QPalette.ColorRole.Base)
            palette = palette_for(hook.theme(), (bg.red(), bg.green(), bg.blue()))
            # the INI Editor's QTextEdit reports format changes as edits: hold its signals while re-highlighting
            self.highlighter = Highlighter(doc, "plain", palette, quiet=editor if self.tabs is not None else None)
            self.highlighter.settle()
            self.highlighter.set_base(foreground, background)

            self.path_edit = self._find_path_edit()
            self.button = LanguageButton()
            self.button.picked.connect(self._picked)
            self._place_button()

            self.finder = Finder(editor)
            self.finder.set_colors(QColor(palette.base["find_match"]), QColor(palette.base["find_current"]))
            self.find_bar = self._place_find_bar()
            self.keys = KeyHandler(editor, hook.keys(), lambda: self.highlighter.language, self._navigate)

            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.setInterval(0)
            self._timer.timeout.connect(self._redetect)
            doc.contentsChange.connect(self._on_contents_change)
            if self.path_edit is not None:
                self.path_edit.textChanged.connect(self._timer.start)
            if self.tabs is not None:
                self.tabs.currentChanged.connect(self._tab_changed)
                self._tab_changed()
            self._redetect()
            font_manager().track(editor)   # the font setting; with the defaults MO2's font stays
        except Exception:
            for h in self._theirs:  # put MO2's highlighter back
                h.setDocument(doc)
            raise
        log.debug(f"enhanced editor: shortcuts on, find bar: {self.find_bar is not None}, "
                  f"kind: {editor_kind(editor)} ({editor.objectName() or 'no name'})")
        if self.tabs is not None:
            log.debug(f"enhanced editor: attached to an INI Editor tab ({self._tab_path}, "
                      f"button in the tab corner: {self._in_toolbar})")
        else:
            log.debug(f"enhanced editor: attached to an MO2 editor (path field: {self.path_edit is not None}, "
                      f"button in toolbar: {self._in_toolbar})")

    # ------------------------------------------------------------------ widgets around the editor

    def _read_tab_path(self) -> str | None:
        """The INI Editor names each tab after its file (a trailing * marks unsaved changes)."""
        if self.tabs is None:
            return None
        index = self.tabs.indexOf(self.editor)
        if index < 0:
            return None
        name = (self.tabs.tabToolTip(index) or self.tabs.tabText(index)).strip().rstrip("*").strip()
        return name.replace("&&", "&") or None

    def _find_path_edit(self) -> QLineEdit | None:
        """The read-only field in MO2's editor toolbar that shows the file path."""
        parent = self.editor.parentWidget()
        if self.tabs is not None or parent is None:
            return None
        edits = [e for e in parent.findChildren(QLineEdit) if not self.editor.isAncestorOf(e)]
        for e in edits:
            if e.parentWidget() is not None and _class(e.parentWidget()) == TOOLBAR_CLASS:
                return e
        for e in edits:
            text = e.text()
            if ("/" in text or "\\" in text) and "." in text.rsplit("/", 1)[-1]:
                return e
        return None

    def _corner(self) -> QWidget | None:
        """One holder in the tab bar's top-right corner, shared by the tabs' buttons (each shows with its tab)."""
        corner = self.tabs.cornerWidget(Qt.Corner.TopRightCorner)
        if corner is not None:
            return corner if corner.objectName() == CORNER_NAME else None  # someone else's corner
        corner = QWidget(self.tabs)
        corner.setObjectName(CORNER_NAME)
        layout = QHBoxLayout(corner)
        layout.setContentsMargins(0, 0, 2, 0)
        self.tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        corner.show()
        return corner

    def _place_button(self) -> None:
        self._in_toolbar = False
        corner = self._corner() if self.tabs is not None else None
        if corner is not None:
            self.button.setAutoRaise(True)
            corner.layout().addWidget(self.button)
            self.editor.destroyed.connect(self.button.deleteLater)  # the corner outlives a closed tab
            self._in_toolbar = True
            return
        bar = self.path_edit.parentWidget() if self.path_edit is not None else None
        layout = bar.layout() if bar is not None else None
        if isinstance(layout, QBoxLayout):
            layout.addWidget(self.button)
            self._in_toolbar = True
            return
        # no toolbar found: float the button over the editor's top-right corner
        self.button.setParent(self.editor)
        self.button.setAutoRaise(True)
        self.editor.installEventFilter(self)
        self._move_floating()
        self.button.show()

    def _place_find_bar(self) -> FindBar | None:
        """Below the editor, in the layout MO2 put the toolbar and the editor in; in the INI Editor, below the
        tabs (one bar per tab, only the current tab's can be open)."""
        anchor = self.tabs if self.tabs is not None else self.editor
        found = _layout_with(anchor)
        if found is None:
            return None
        layout, index = found
        bar = FindBar(self.editor, self.finder, anchor.parentWidget())
        bar.hide()
        layout.insertWidget(index + 1, bar)
        if self.tabs is not None:
            self.editor.destroyed.connect(bar.deleteLater)
        return bar

    @safe
    def _tab_changed(self, _index: int = -1) -> None:
        current = self.tabs.currentWidget() is self.editor
        self.button.setVisible(current)
        if not current and self.find_bar is not None and self.find_bar.isVisible():
            self.find_bar.hide()
            self.finder.clear()

    @safe
    def _navigate(self, name: str) -> None:
        if name == "go_to_line":
            ask_go_to_line(self.editor)
        elif self.find_bar is None:
            return
        elif name == "find":
            self.find_bar.open_bar()
        elif name == "find_next":
            self.find_bar.step()
        elif name == "find_previous":
            self.find_bar.step(backward=True)

    def _move_floating(self) -> None:
        vp = self.editor.viewport().geometry()
        self.button.adjustSize()
        self.button.move(vp.right() - self.button.width() - 4, vp.top() + 4)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is self.editor and event.type() == QEvent.Type.Resize:
            self._move_floating()
        return False

    # ------------------------------------------------------------------ detection

    def _path(self) -> str | None:
        if self.tabs is not None:
            return self._tab_path
        if self.path_edit is None:
            return None
        return self.path_edit.text().strip() or None

    @safe
    def _on_contents_change(self, pos: int, removed: int, added: int) -> None:
        # MO2 loads a file with setPlainText: the whole document is replaced. Typing never looks like that.
        if pos == 0 and added and added >= self.editor.document().characterCount() - 1:
            self._timer.start()

    def _redetect(self) -> None:
        try:
            path, text = self._path(), self.editor.toPlainText()
            current, auto = self.hook.resolve(path, text)
            self.highlighter.set_language(current.language)
            self.button.show_state(current, auto)
            self.button.setEnabled(bool(path or text))  # nothing loaded yet: nothing to pick for
        except Exception:
            log.exception("enhanced editor: detection failed for an MO2 editor")

    @safe
    def _picked(self, language: str | None) -> None:
        path = self._path()
        if path:
            self.hook.remember(path, language)
            self._redetect()
        else:  # no path known: apply for now, nothing to remember it by
            self.highlighter.set_language(language or "plain")
