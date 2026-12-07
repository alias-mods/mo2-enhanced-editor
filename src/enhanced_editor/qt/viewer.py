"""The read-only highlighted viewer used for previews: toolbar (language, wrap), code view, find bar."""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QActionGroup, QColor, QKeySequence, QPalette, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QInputDialog, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget

from ..core.detect import Detection
from ..core.model import LANGUAGES
from ..core.themes import palette_for
from .codeview import CodeView
from .findbar import FindBar
from .highlighter import Highlighter

REASON_TEXT = {
    "manual": "",            # the user's own pick: no suffix
    "rule": " (rule)",
    "extension": " (auto)",
    "content": " (auto)",
    "default": " (auto)",
    "size": " (file too large)",
}


class Viewer(QWidget):
    """`on_language` is called with the language the user picked, or None for "Auto"."""

    def __init__(self, text: str, detection: Detection, auto_detection: Detection, *, theme: str = "auto",
                 wrap: bool = False, note: str = "", on_language: Callable[[str | None], None] | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._theme = theme
        self._auto = auto_detection
        self._detection = detection
        self._on_language = on_language
        self._themed_for: str | None = None

        self.view = CodeView(self)
        self.view.setReadOnly(True)
        self.view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.view.setPlainText(text)
        self.view.set_wrap(wrap)
        self.highlighter = Highlighter(self.view.document(), detection.language, palette_for(theme))
        self.find_bar = FindBar(self.view, self)
        self.find_bar.hide()

        self.note = QLabel(note, self)
        self.note.setVisible(bool(note))
        self.lang_button = QToolButton(self)
        self.lang_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.lang_button.setToolTip(self.tr("Highlighting language. Pick one if the guess is wrong; "
                                            "it is remembered for this file."))
        self.wrap_button = QToolButton(self)
        self.wrap_button.setText(self.tr("Wrap"))
        self.wrap_button.setCheckable(True)
        self.wrap_button.setChecked(wrap)
        self.wrap_button.setToolTip(self.tr("Wrap long lines"))
        self.wrap_button.toggled.connect(self.view.set_wrap)
        self._build_menu()

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.note)
        bar.addStretch(1)
        bar.addWidget(self.lang_button)
        bar.addWidget(self.wrap_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.find_bar)

        def shortcut(keys, slot):
            s = QShortcut(keys, self)
            s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            s.activated.connect(slot)
        shortcut(QKeySequence(QKeySequence.StandardKey.Find), self.find_bar.open_bar)
        shortcut(QKeySequence("F3"), lambda: self.find_bar.step())
        shortcut(QKeySequence("Shift+F3"), lambda: self.find_bar.step(backward=True))
        shortcut(QKeySequence("Ctrl+G"), self.go_to_line)

        self._update_theme()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(900, 650)

    # ------------------------------------------------------------------ language menu

    def _build_menu(self) -> None:
        menu = QMenu(self)
        group = QActionGroup(menu)
        group.setExclusive(True)
        auto = menu.addAction(self.tr("Auto ({0})").format(LANGUAGES[self._auto.language]))
        auto.setCheckable(True)
        auto.setData(None)
        group.addAction(auto)
        menu.addSeparator()
        for lang, title in LANGUAGES.items():
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setData(lang)
            group.addAction(action)
        for action in group.actions():
            manual = self._detection.reason == "manual"
            action.setChecked(action.data() == (self._detection.language if manual else None))
        group.triggered.connect(self._picked)
        self.lang_button.setMenu(menu)
        self._update_button()

    def _update_button(self) -> None:
        d = self._detection
        self.lang_button.setText(LANGUAGES[d.language] + REASON_TEXT.get(d.reason, ""))

    def _picked(self, action) -> None:
        lang = action.data()
        self._detection = Detection(lang, "manual") if lang else self._auto
        self.highlighter.set_language(self._detection.language)
        self._update_button()
        if self._on_language:
            self._on_language(lang)

    # ------------------------------------------------------------------ theme

    def _update_theme(self) -> None:
        """Picks the palette from the colours the active style really uses for this view."""
        self.view.ensurePolished()
        pal = self.view.palette()
        bg, fg = pal.color(QPalette.ColorRole.Base), pal.color(QPalette.ColorRole.Text)
        key = f"{bg.name()}/{fg.name()}"
        if key == self._themed_for:
            return
        self._themed_for = key
        palette = palette_for(self._theme, (bg.red(), bg.green(), bg.blue()))
        self.highlighter.set_palette(palette)
        self.view.apply_palette(palette, QColor(bg), QColor(fg))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_theme()  # the dialog's stylesheet applies once we are inside it
        self.view.setFocus()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange) and self.isVisible():
            self._update_theme()

    # ------------------------------------------------------------------ actions

    def go_to_line(self) -> None:
        current = self.view.textCursor().blockNumber() + 1
        line, ok = QInputDialog.getInt(self, self.tr("Go to line"), self.tr("Line (1 - {0}):")
                                       .format(self.view.blockCount()), current, 1, self.view.blockCount())
        if ok:
            self.view.go_to_line(line)
