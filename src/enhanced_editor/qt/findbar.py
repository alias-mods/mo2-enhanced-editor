"""Find bar: Enter / Shift+Enter for next / previous, Esc to close, all matches highlighted."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QTextEdit, QToolButton, QWidget

from .finder import MAX_FIND_HIGHLIGHTS, Finder
from .safe import safe


class FindBar(QWidget):
    closed = pyqtSignal()

    def __init__(self, view: QPlainTextEdit | QTextEdit, finder: Finder, parent: QWidget | None = None):
        super().__init__(parent)
        self._view = view
        self._finder = finder
        self._count = 0

        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(self.tr("Find"))
        self.edit.setClearButtonEnabled(True)
        self.edit.installEventFilter(self)
        self.status = QLabel(self)
        self.status.setMinimumWidth(80)
        self.case = QToolButton(self)
        self.case.setText("Aa")
        self.case.setCheckable(True)
        self.case.setToolTip(self.tr("Match case"))
        prev_btn, next_btn, close_btn = QToolButton(self), QToolButton(self), QToolButton(self)
        prev_btn.setText("↑")
        prev_btn.setToolTip(self.tr("Previous match (Shift+Enter, Shift+F3)"))
        next_btn.setText("↓")
        next_btn.setToolTip(self.tr("Next match (Enter, F3)"))
        close_btn.setText("✕")
        close_btn.setToolTip(self.tr("Close (Esc)"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.case)
        layout.addWidget(prev_btn)
        layout.addWidget(next_btn)
        layout.addWidget(self.status)
        layout.addWidget(close_btn)

        self.edit.textChanged.connect(self._refresh)
        self.case.toggled.connect(self._refresh)
        prev_btn.clicked.connect(lambda: self.step(backward=True))
        next_btn.clicked.connect(lambda: self.step())
        close_btn.clicked.connect(self.close_bar)

    @safe
    def open_bar(self) -> None:
        selected = self._view.textCursor().selectedText()
        if selected and " " not in selected:  # a selection within one line seeds the search
            self.edit.setText(selected)
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()
        self._refresh()

    @safe
    def close_bar(self) -> None:
        self.hide()
        self._finder.clear()
        self._view.setFocus()
        self.closed.emit()

    @safe
    def step(self, backward: bool = False) -> None:
        if not self.isVisible():
            self.open_bar()
            return
        self._finder.find_step(self.edit.text(), self.case.isChecked(), backward)
        self._show_status()

    @safe
    def _refresh(self) -> None:
        text = self.edit.text()
        self._count = self._finder.highlight_all(text, self.case.isChecked())
        if text and self._count:
            # jump to the first match at or after the cursor, like browsers do
            cursor = self._view.textCursor()
            cursor.setPosition(cursor.selectionStart())
            self._view.setTextCursor(cursor)
            self._finder.find_step(text, self.case.isChecked())
        self._show_status()

    def _show_status(self) -> None:
        text = self.edit.text()
        if not text:
            self.status.setText("")
        elif not self._count:
            self.status.setText(self.tr("No results"))
        else:
            more = "+" if self._count >= MAX_FIND_HIGHLIGHTS else ""
            self.status.setText(f"{self._finder.match_index()} / {self._count}{more}")

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is self.edit and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.step(backward=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.close_bar()
                return True
        return super().eventFilter(obj, event)
