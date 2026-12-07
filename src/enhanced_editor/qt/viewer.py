"""The highlighted viewer: toolbar (language, wrap), code view, find bar.

Read-only until the Edit toggle (shown with `can_edit`) unlocks it in place: the editing shortcuts apply and
the Save / Save in new mod buttons appear. The preview panel (`preview.py`) guards closing with unsaved edits.
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPalette, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QToolButton, QVBoxLayout, QWidget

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

    `compare` is a (text, callback) button (other mods have this file). With `can_edit`, an Edit toggle unlocks
    the text: `on_save(text) -> bool` saves where the file is (None: it cannot be saved there) and
    `on_save_new(text) -> bool` saves it in a new mod; a True result marks the text as saved.
    """

    modified_changed = pyqtSignal(bool)

    def __init__(self, text: str, detection: Detection, auto_detection: Detection, *, theme: str = "auto",
                 wrap: bool = False, note: str = "", on_language: Callable[[str | None], None] | None = None,
                 keys: KeyConfig | None = None, compare: tuple[str, Callable[[], None]] | None = None,
                 can_edit: bool = False, on_save: Callable[[str], bool] | None = None,
                 on_save_new: Callable[[str], bool] | None = None, parent: QWidget | None = None):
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
        self._saved_text = self.view.toPlainText()
        self.editing = False
        self.keys = KeyHandler(self.view, config, lambda: self.highlighter.language)  # edit keys skip read-only
        self._set_read_only(True)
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
        self.edit_button = QToolButton(self)
        self.edit_button.setText(self.tr("Edit"))
        self.edit_button.setCheckable(True)
        self.edit_button.setToolTip(self.tr("Edit this file here"))
        self.edit_button.setVisible(can_edit)
        self.edit_button.toggled.connect(self._edit_toggled)
        self.save_button = self._button((self.tr("Save"), self.save), self.tr("Save the file where it is (Ctrl+S)"))
        self.save_new_button = self._button(
            (self.tr("Save in new mod…"), self.save_new),
            self.tr("Save a copy at the same path in a new mod (or one you name), placed to win this file"))
        self._update_save_buttons()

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
        if can_edit:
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

    # ------------------------------------------------------------------ editing

    def _set_read_only(self, on: bool) -> None:
        self.view.setReadOnly(on)
        self.view.setTextInteractionFlags(
            (Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard) if on
            else Qt.TextInteractionFlag.TextEditorInteraction)

    def _update_save_buttons(self) -> None:
        self.save_button.setVisible(self.editing and self._on_save is not None)
        self.save_new_button.setVisible(self.editing and self._on_save_new is not None)
        self.save_button.setEnabled(self.is_modified())

    def set_editing(self, on: bool) -> None:
        if self.edit_button.isChecked() != on:
            self.edit_button.setChecked(on)   # runs _edit_toggled
        else:
            self._apply_editing(on)

    def _apply_editing(self, on: bool) -> None:
        self.editing = on
        self._set_read_only(not on)
        self._update_save_buttons()
        if on:
            self.view.setFocus()

    @safe
    def _edit_toggled(self, on: bool) -> None:
        if not on and self.is_modified() and not self.confirm_discard():
            self.edit_button.blockSignals(True)
            self.edit_button.setChecked(True)
            self.edit_button.blockSignals(False)
            return
        self._apply_editing(on)

    def confirm_discard(self) -> bool:
        """Asks about unsaved changes. True when they were saved or thrown away (the text is then the saved one)."""
        answer = QMessageBox.question(
            self, self.tr("Unsaved changes"), self.tr("Save your changes to this file?"),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            return bool(self.save_shortcut())
        if answer == QMessageBox.StandardButton.Discard:
            self.discard()
            return True
        return False

    def discard(self) -> None:
        self.set_text(self._saved_text)

    # ------------------------------------------------------------------ text and saving

    def text(self) -> str:
        return self.view.toPlainText()

    def saved_text(self) -> str:
        return self._saved_text

    def is_modified(self) -> bool:
        return self.view.document().isModified()

    def set_text(self, text: str, saved: str | None = None) -> None:
        """Replaces the text, keeping the scroll position. `saved` is what is on disk when that differs (the
        text then counts as unsaved)."""
        bar = self.view.verticalScrollBar()
        value = bar.value()
        self.view.setPlainText(text)
        self._saved_text = self.view.toPlainText() if saved is None else saved
        self.view.document().setModified(saved is not None and text != saved)
        bar.setValue(value)

    def set_save_targets(self, on_save: Callable[[str], bool] | None) -> None:
        """After "save in new mod", Save writes the new copy."""
        self._on_save = on_save
        self._update_save_buttons()

    @safe
    def _modification_changed(self, modified: bool) -> None:
        self.save_button.setEnabled(modified)
        self.modified_changed.emit(modified)

    def _saved(self) -> bool:
        self._saved_text = self.text()
        self.view.document().setModified(False)
        return True

    @safe
    def save(self) -> bool:
        ok = self._on_save is not None and self._on_save(self.text())
        self.view.setFocus()   # back to the text, not the button or a closed dialog
        return self._saved() if ok else False

    @safe
    def save_new(self) -> bool:
        ok = self._on_save_new is not None and self._on_save_new(self.text())
        self.view.setFocus()
        return self._saved() if ok else False

    @safe
    def save_shortcut(self) -> bool:
        """Ctrl+S: where the file is when that is allowed, else in a new mod."""
        if not self.editing:
            return False
        return bool(self.save() if self._on_save is not None else self.save_new())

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
