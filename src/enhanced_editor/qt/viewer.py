"""The read-only highlighted viewer used for previews: toolbar (language, wrap), code view, find bar."""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QColor, QPalette, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ..core.detect import Detection
from ..core.themes import palette_for
from .codeview import CodeView
from .finder import ask_go_to_line
from .findbar import FindBar
from .highlighter import Highlighter
from .keys import KeyConfig
from .langbutton import LanguageButton
from .safe import safe


class Viewer(QWidget):
    """`on_language` is called with the language the user picked, or None for "Auto"."""

    def __init__(self, text: str, detection: Detection, auto_detection: Detection, *, theme: str = "auto",
                 wrap: bool = False, note: str = "", on_language: Callable[[str | None], None] | None = None,
                 keys: KeyConfig | None = None, compare: tuple[str, Callable[[], None]] | None = None,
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
        self.find_bar = FindBar(self.view, self.view.finder, self)
        self.find_bar.hide()

        self.note = QLabel(note, self)
        self.note.setVisible(bool(note))
        self.lang_button = LanguageButton(self)
        self.lang_button.show_state(detection, auto_detection)
        self.lang_button.picked.connect(self._picked)
        self.wrap_button = QToolButton(self)
        self.wrap_button.setText(self.tr("Wrap"))
        self.wrap_button.setCheckable(True)
        self.wrap_button.setChecked(wrap)
        self.wrap_button.setToolTip(self.tr("Wrap long lines"))
        self.wrap_button.toggled.connect(self.view.set_wrap)
        # compare: (button text, what clicking it does). Shown when other mods have this file too.
        self.compare_button = QToolButton(self)
        self.compare_button.setVisible(compare is not None)
        if compare is not None:
            self.compare_button.setText(compare[0])
            self.compare_button.setToolTip(self.tr("Compare this file with the other mods that have it"))
            self.compare_button.clicked.connect(compare[1])

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.note)
        bar.addStretch(1)
        bar.addWidget(self.compare_button)
        bar.addWidget(self.lang_button)
        bar.addWidget(self.wrap_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.find_bar)

        # the viewer is read-only: only the navigation shortcuts apply, across the whole viewer (find bar too)
        bindings = (keys or KeyConfig.from_settings(lambda _k: None)).bindings
        slots = {"find": self.find_bar.open_bar, "find_next": lambda: self.find_bar.step(),
                 "find_previous": lambda: self.find_bar.step(backward=True), "go_to_line": self.go_to_line}
        for name, slot in slots.items():
            if name in bindings:
                s = QShortcut(bindings[name], self)
                s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                s.activated.connect(slot)

        self._update_theme()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(900, 650)

    # ------------------------------------------------------------------ language

    @safe
    def _picked(self, lang: str | None) -> None:
        self._detection = Detection(lang, "manual") if lang else self._auto
        self.highlighter.set_language(self._detection.language)
        self.lang_button.show_state(self._detection, self._auto)
        if self._on_language:
            self._on_language(lang)

    # ------------------------------------------------------------------ theme

    @safe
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

    @safe
    def go_to_line(self) -> None:
        ask_go_to_line(self.view, self)
