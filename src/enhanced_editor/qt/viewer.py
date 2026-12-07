"""The highlighted viewer: toolbar (language, wrap), code view, find bar.

Read-only in MO2's preview window. The edit window (`editor.py`) uses it with `editable=True`, which adds the
editing shortcuts and the Save / Save in new mod buttons.
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPalette, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ..core.detect import Detection
from ..core.themes import palette_for
from .codeview import CodeView
from .finder import ask_go_to_line
from .findbar import FindBar
from .highlighter import Highlighter
from .keys import KeyConfig, KeyHandler
from .langbutton import LanguageButton
from .safe import safe


class Viewer(QWidget):
    """`on_language` is called with the language the user picked, or None for "Auto".

    Buttons given as (text, callback): `compare` (other mods have this file), `edit` (open it for editing).
    With `editable`, `on_save(text) -> bool` saves where the file is (None: it cannot be saved there) and
    `on_save_new(text) -> bool` saves it in a new mod; a True result marks the text as saved.
    """

    modified_changed = pyqtSignal(bool)

    def __init__(self, text: str, detection: Detection, auto_detection: Detection, *, theme: str = "auto",
                 wrap: bool = False, note: str = "", on_language: Callable[[str | None], None] | None = None,
                 keys: KeyConfig | None = None, compare: tuple[str, Callable[[], None]] | None = None,
                 edit: tuple[str, Callable[[], None]] | None = None, editable: bool = False,
                 on_save: Callable[[str], bool] | None = None, on_save_new: Callable[[str], bool] | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._theme = theme
        self._auto = auto_detection
        self._detection = detection
        self._on_language = on_language
        self._on_save, self._on_save_new = on_save, on_save_new
        self._themed_for: str | None = None
        config = keys or KeyConfig.from_settings(lambda _k: None)

        self.view = CodeView(self)
        self.view.setPlainText(text)
        self.view.set_wrap(wrap)
        self.editable = editable
        if editable:
            self.view.setReadOnly(False)
            self.keys = KeyHandler(self.view, config, lambda: self.highlighter.language)
        else:
            self.view.setReadOnly(True)
            self.view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                              | Qt.TextInteractionFlag.TextSelectableByKeyboard)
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
        # compare: shown when other mods have this file too
        self.compare_button = self._button(compare, self.tr("Compare this file with the other mods that have it"))
        self.edit_button = self._button(edit, self.tr("Open this file for editing"))
        self.save_button = self._button((self.tr("Save"), self.save) if editable and on_save else None,
                                        self.tr("Save the file where it is"))
        self.save_new_button = self._button(
            (self.tr("Save in new mod…"), self.save_new) if editable and on_save_new else None,
            self.tr("Save a copy at the same path in a new mod (or one you name), placed to win this file"))
        self.save_button.setEnabled(False)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.note)
        bar.addStretch(1)
        for button in (self.save_button, self.save_new_button, self.edit_button, self.compare_button,
                       self.lang_button, self.wrap_button):
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.find_bar)

        # navigation shortcuts across the whole viewer (find bar too); editing ones live in the KeyHandler
        bindings = config.bindings
        slots = {"find": self.find_bar.open_bar, "find_next": lambda: self.find_bar.step(),
                 "find_previous": lambda: self.find_bar.step(backward=True), "go_to_line": self.go_to_line}
        if editable:
            slots["save"] = self.save_shortcut
        for name, slot in slots.items():
            if name in bindings:
                s = QShortcut(bindings[name], self)
                s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                s.activated.connect(slot)

        self.view.document().setModified(False)
        self.view.document().modificationChanged.connect(self._modification_changed)
        self._update_theme()

    def _button(self, spec: tuple[str, Callable[[], None]] | None, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setVisible(spec is not None)
        if spec is not None:
            button.setText(spec[0])
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False: spec[1]())
        return button

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(900, 650)

    # ------------------------------------------------------------------ text and saving

    def text(self) -> str:
        return self.view.toPlainText()

    def is_modified(self) -> bool:
        return self.view.document().isModified()

    def set_text(self, text: str) -> None:
        """Replaces the text (after a save elsewhere), keeping the scroll position."""
        bar = self.view.verticalScrollBar()
        value = bar.value()
        self.view.setPlainText(text)
        self.view.document().setModified(False)
        bar.setValue(value)

    def set_save_targets(self, on_save: Callable[[str], bool] | None) -> None:
        """After "save in new mod", Save writes the new copy."""
        self._on_save = on_save
        self.save_button.setText(self.tr("Save"))
        self.save_button.setVisible(self.editable and on_save is not None)
        self.save_button.setEnabled(self.is_modified())

    @safe
    def _modification_changed(self, modified: bool) -> None:
        self.save_button.setEnabled(modified)
        self.modified_changed.emit(modified)

    @safe
    def save(self) -> bool:
        if self._on_save is None or not self._on_save(self.text()):
            return False
        self.view.document().setModified(False)
        return True

    @safe
    def save_new(self) -> bool:
        if self._on_save_new is None or not self._on_save_new(self.text()):
            return False
        self.view.document().setModified(False)
        return True

    @safe
    def save_shortcut(self) -> None:
        """Ctrl+S: where the file is when that is allowed, else in a new mod."""
        if self._on_save is not None:
            self.save()
        else:
            self.save_new()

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
