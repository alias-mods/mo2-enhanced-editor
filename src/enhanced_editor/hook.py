"""Attaches highlighting to MO2's own text editors (Mod Info dialog: Text Files and INI Files tabs).

MO2's editor is a C++ class, `TextEditor` (a QPlainTextEdit), with a small highlighter that only paints the
stylesheet's text and background colours. We swap that highlighter for ours on the same document, keep those
colours as a base layer, and add a language button to the editor's toolbar. Loading and saving stay MO2's.

No application-wide event filter (every event of MO2 would pass through Python): editors are found when a
window gets focus and when focus moves into an editor.
"""
from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtCore import QEvent, QObject, QTimer
from PyQt6.QtGui import QColor, QPalette, QSyntaxHighlighter
from PyQt6.QtWidgets import QApplication, QBoxLayout, QLineEdit, QPlainTextEdit, QWidget

from .core.detect import Detection
from .core.themes import palette_for
from .qt.finder import Finder, ask_go_to_line
from .qt.findbar import FindBar
from .qt.highlighter import Highlighter
from .qt.keys import KeyConfig, KeyHandler
from .qt.langbutton import LanguageButton
from .qt.safe import safe

log = logging.getLogger(__name__)

EDITOR_CLASS = "TextEditor"
TOOLBAR_CLASS = "TextEditorToolbar"
MARK = "enhancedEditorAttached"

# resolve(path or None, text) -> (applied detection, auto detection)
Resolver = Callable[[str | None, str], "tuple[Detection, Detection]"]
# remember(path, language or None)
Rememberer = Callable[[str, str | None], None]


def _class(obj: QObject) -> str:
    return obj.metaObject().className()


def _color(value) -> QColor | None:
    return value if isinstance(value, QColor) and value.isValid() else None


class EditorHook(QObject):
    def __init__(self, resolve: Resolver, remember: Rememberer, theme: Callable[[], str],
                 keys: Callable[[], KeyConfig], parent: QObject | None = None):
        super().__init__(parent)
        self.resolve, self.remember, self.theme, self.keys = resolve, remember, theme, keys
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
        if isinstance(new, QPlainTextEdit) and _class(new) == EDITOR_CLASS and not new.property(MARK):
            self.attach(new)

    def scan_all(self) -> None:
        try:
            for top in QApplication.topLevelWidgets():
                if top.isVisible():
                    for editor in top.findChildren(QPlainTextEdit):
                        if _class(editor) == EDITOR_CLASS and not editor.property(MARK):
                            self.attach(editor)
        except Exception:
            log.exception("enhanced editor: scanning for MO2 editors failed")

    def attach(self, editor: QPlainTextEdit) -> None:
        editor.setProperty(MARK, True)  # set first: never try twice, even after a failure
        try:
            _Attachment(editor, self)
        except Exception:
            log.exception("enhanced editor: could not attach to an MO2 editor; it stays as it was")


class _Attachment(QObject):
    """Lives as a child of the editor, so it dies with it."""

    def __init__(self, editor: QPlainTextEdit, hook: EditorHook):
        super().__init__(editor)
        self.editor, self.hook = editor, hook
        doc = editor.document()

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
            self.highlighter = Highlighter(doc, "plain", palette)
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
            self._redetect()
        except Exception:
            for h in self._theirs:  # put MO2's highlighter back
                h.setDocument(doc)
            raise
        log.debug(f"enhanced editor: shortcuts on, find bar: {self.find_bar is not None}")
        log.debug(f"enhanced editor: attached to an MO2 editor (path field: {self.path_edit is not None}, "
                  f"button in toolbar: {self._in_toolbar})")

    # ------------------------------------------------------------------ widgets around the editor

    def _find_path_edit(self) -> QLineEdit | None:
        """The read-only field in MO2's editor toolbar that shows the file path."""
        parent = self.editor.parentWidget()
        if parent is None:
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

    def _place_button(self) -> None:
        self._in_toolbar = False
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
        """Below the editor, in the layout MO2 put the toolbar and the editor in."""
        parent = self.editor.parentWidget()
        layout = parent.layout() if parent is not None else None
        if not isinstance(layout, QBoxLayout):
            return None
        index = layout.indexOf(self.editor)
        if index < 0:
            return None
        bar = FindBar(self.editor, self.finder, parent)
        bar.hide()
        layout.insertWidget(index + 1, bar)
        return bar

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
