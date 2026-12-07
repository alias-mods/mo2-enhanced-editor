"""Compare window: the same file from two mods side by side, highlighted, with the differences marked.

Rows are aligned (a line missing on one side gets a hatched filler there), so both panes scroll together line
for line. Read-only: MO2 (or the Mod Info editor) stays the place to edit.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QKeySequence, QPalette, QShortcut, QTextCursor, QTextFormat
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QSplitter, QTextEdit, QToolButton,
                             QVBoxLayout, QWidget)

from ..core.detect import Detection
from ..core.diff import ADDED, CHANGED, REMOVED, Row, change_starts, diff_lines, split_lines, summarize
from ..core.textio import read_text
from ..core.themes import Palette, palette_for
from .codeview import CodeView, blend
from .highlighter import Highlighter
from .langbutton import LanguageButton
from .safe import safe


@dataclass
class Contender:
    name: str          # the mod (or "Overwrite", "Game Data") the file comes from
    path: str          # the real file on disk
    winner: bool = False

    def label(self) -> str:
        return f"{self.name}  (wins)" if self.winner else self.name


def _utf16(text: str, index: int) -> int:
    return len(text[:index].encode("utf-16-le")) // 2


class _Pane(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.combo = QComboBox(self)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.view = CodeView(self)
        self.view.setReadOnly(True)
        self.view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.view.set_wrap(False)  # wrapped rows would break the line-for-line alignment
        self.highlighter = Highlighter(self.view.document(), "plain", palette_for("dark"))
        self.note = QLabel(self)
        self.note.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.combo)
        layout.addWidget(self.note)
        layout.addWidget(self.view, 1)


class DiffDialog(QDialog):
    """`on_language` is called with the language the user picked (None for Auto), to remember it per file."""

    def __init__(self, relative: str, contenders: list[Contender], detection: Detection, auto: Detection, *,
                 theme: str = "auto", on_language: Callable[[str | None], None] | None = None,
                 left: int = 0, right: int = 1, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Compare {0}").format(relative.replace("\\", "/")))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.contenders = contenders
        self._theme = theme
        self._detection, self._auto = detection, auto
        self._on_language = on_language
        self._texts: dict[str, tuple[list[str], str]] = {}
        self._rows: list[Row] = []
        self._starts: list[int] = []
        self._palette: Palette = palette_for(theme)
        self._bg, self._fg = QColor("#1E1E1E"), QColor("#D4D4D4")
        self._themed_for: str | None = None
        self._syncing = False

        self.left, self.right = _Pane(self), _Pane(self)
        for pane, index in ((self.left, left), (self.right, right)):
            for c in contenders:
                pane.combo.addItem(c.label())
            pane.combo.setCurrentIndex(max(0, min(index, len(contenders) - 1)))
            pane.highlighter.set_language(detection.language)

        swap = QToolButton(self)
        swap.setText("⇄")
        swap.setToolTip(self.tr("Swap sides"))
        swap.clicked.connect(self.swap)
        prev_btn, next_btn = QToolButton(self), QToolButton(self)
        prev_btn.setText("↑")
        prev_btn.setToolTip(self.tr("Previous difference (Shift+F7)"))
        prev_btn.clicked.connect(lambda: self.step(-1))
        next_btn.setText("↓")
        next_btn.setToolTip(self.tr("Next difference (F7)"))
        next_btn.clicked.connect(lambda: self.step(1))
        self.status = QLabel(self)
        self.ignore_ws = QCheckBox(self.tr("Ignore whitespace"), self)
        self.ignore_ws.toggled.connect(self.refresh)
        self.lang_button = LanguageButton(self)
        self.lang_button.show_state(detection, auto)
        self.lang_button.picked.connect(self._picked)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(prev_btn)
        bar.addWidget(next_btn)
        bar.addWidget(self.status, 1)
        bar.addWidget(self.ignore_ws)
        bar.addWidget(swap)
        bar.addWidget(self.lang_button)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.right)
        self.splitter.setChildrenCollapsible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(bar)
        layout.addWidget(self.splitter, 1)

        for a, b in ((self.left.view, self.right.view), (self.right.view, self.left.view)):
            a.verticalScrollBar().valueChanged.connect(lambda v, b=b: self._sync_scroll(b, v, True))
            a.horizontalScrollBar().valueChanged.connect(lambda v, b=b: self._sync_scroll(b, v, False))
            a.cursorPositionChanged.connect(lambda a=a, b=b: self._sync_cursor(a, b))
        for keys, slot in (("F7", lambda: self.step(1)), ("Shift+F7", lambda: self.step(-1))):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(slot)
        # connected last: everything refresh() touches exists by now
        self.left.combo.currentIndexChanged.connect(self.refresh)
        self.right.combo.currentIndexChanged.connect(self.refresh)

        self.refresh()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1300, 800)

    # ------------------------------------------------------------------ content

    def _text(self, contender: Contender) -> tuple[list[str], str]:
        """(lines, note) for a contender, read once."""
        if contender.path not in self._texts:
            try:
                text, encoding, truncated = read_text(contender.path)
                note = []
                if encoding != "UTF-8":
                    note.append(encoding)
                if truncated:
                    note.append(self.tr("only the start of this file is compared"))
                self._texts[contender.path] = (split_lines(text), " · ".join(note))
            except OSError as e:
                self._texts[contender.path] = ([], self.tr("Could not read this file: {0}").format(e))
        return self._texts[contender.path]

    @safe
    def refresh(self) -> None:
        left_c = self.contenders[self.left.combo.currentIndex()]
        right_c = self.contenders[self.right.combo.currentIndex()]
        a, note_a = self._text(left_c)
        b, note_b = self._text(right_c)
        self._rows = diff_lines(a, b, self.ignore_ws.isChecked())
        self._starts = change_starts(self._rows)
        # Both notes show or neither, so the two views start at the same height
        # and their rows stay level.
        any_note = bool(note_a or note_b)
        for pane, note in ((self.left, note_a), (self.right, note_b)):
            pane.note.setText(note or " ")
            pane.note.setVisible(any_note)

        left_lines = [a[r.left] if r.left is not None else "" for r in self._rows]
        right_lines = [b[r.right] if r.right is not None else "" for r in self._rows]
        for pane, lines, numbers in ((self.left, left_lines, [r.left for r in self._rows]),
                                     (self.right, right_lines, [r.right for r in self._rows])):
            pane.view.setPlainText("\n".join(lines))
            pane.view.set_number_map(numbers)
        self._paint_marks()

        s = summarize(self._rows)
        if left_c.path == right_c.path:
            self.status.setText(self.tr("Same file on both sides"))
        elif s.identical:
            self.status.setText(self.tr("Identical") + (self.tr(" (ignoring whitespace)")
                                                        if self.ignore_ws.isChecked() else ""))
        else:
            parts = []
            if s.changed:
                parts.append(self.tr("{0} changed").format(s.changed))
            if s.removed:
                parts.append(self.tr("{0} only on the left").format(s.removed))
            if s.added:
                parts.append(self.tr("{0} only on the right").format(s.added))
            self.status.setText(self.tr("{0} differences: ").format(s.blocks) + ", ".join(parts))
        if self._starts:
            self._go_to_row(self._starts[0])

    def _paint_marks(self) -> None:
        base = self._palette.base
        tint = {REMOVED: QColor(base["diff_removed"]), ADDED: QColor(base["diff_added"]),
                CHANGED: QColor(base["diff_changed"])}
        char = QColor(base["diff_char"])
        filler = QBrush(blend(self._bg, self._fg, 0.22), Qt.BrushStyle.BDiagPattern)
        for pane, side in ((self.left, "left"), (self.right, "right")):
            doc, marks = pane.view.document(), []
            for i, row in enumerate(self._rows):
                if row.kind == "equal":
                    continue
                block = doc.findBlockByNumber(i)
                line_index = row.left if side == "left" else row.right
                sel = QTextEdit.ExtraSelection()
                sel.cursor = QTextCursor(block)
                sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                if line_index is None:
                    sel.format.setBackground(filler)
                else:
                    sel.format.setBackground(tint[row.kind])
                marks.append(sel)
                spans = row.left_spans if side == "left" else row.right_spans
                text = block.text()
                for start, length in spans:
                    mark = QTextEdit.ExtraSelection()
                    cursor = QTextCursor(block)
                    cursor.setPosition(block.position() + _utf16(text, start))
                    cursor.setPosition(block.position() + _utf16(text, start + length),
                                       QTextCursor.MoveMode.KeepAnchor)
                    mark.cursor = cursor
                    mark.format.setBackground(char)
                    marks.append(mark)
            pane.view.set_marks(marks)

    # ------------------------------------------------------------------ navigation

    def _current_row(self) -> int:
        view = self.right.view if self.right.view.hasFocus() else self.left.view
        return view.textCursor().blockNumber()

    def _go_to_row(self, row: int) -> None:
        for view in (self.left.view, self.right.view):
            cursor = QTextCursor(view.document().findBlockByNumber(row))
            view.setTextCursor(cursor)
            view.centerCursor()

    @safe
    def step(self, direction: int) -> None:
        if not self._starts:
            return
        row = self._current_row()
        if direction > 0:
            target = next((s for s in self._starts if s > row), self._starts[0])
        else:
            target = next((s for s in reversed(self._starts) if s < row), self._starts[-1])
        self._go_to_row(target)

    @safe
    def swap(self) -> None:
        a, b = self.left.combo.currentIndex(), self.right.combo.currentIndex()
        for combo in (self.left.combo, self.right.combo):
            combo.blockSignals(True)
        self.left.combo.setCurrentIndex(b)
        self.right.combo.setCurrentIndex(a)
        for combo in (self.left.combo, self.right.combo):
            combo.blockSignals(False)
        self.refresh()

    @safe
    def _sync_scroll(self, other: CodeView, value: int, vertical: bool) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            (other.verticalScrollBar() if vertical else other.horizontalScrollBar()).setValue(value)
        finally:
            self._syncing = False

    @safe
    def _sync_cursor(self, source: CodeView, other: CodeView) -> None:
        if self._syncing or not source.hasFocus():
            return
        self._syncing = True
        try:
            row = source.textCursor().blockNumber()
            if other.textCursor().blockNumber() != row:
                other.setTextCursor(QTextCursor(other.document().findBlockByNumber(row)))
        finally:
            self._syncing = False

    # ------------------------------------------------------------------ language and theme

    @safe
    def _picked(self, lang: str | None) -> None:
        self._detection = Detection(lang, "manual") if lang else self._auto
        for pane in (self.left, self.right):
            pane.highlighter.set_language(self._detection.language)
        self.lang_button.show_state(self._detection, self._auto)
        if self._on_language:
            self._on_language(lang)

    @safe
    def _update_theme(self) -> None:
        view = self.left.view
        view.ensurePolished()
        pal = view.palette()
        bg, fg = pal.color(QPalette.ColorRole.Base), pal.color(QPalette.ColorRole.Text)
        key = f"{bg.name()}/{fg.name()}"
        if key == self._themed_for:
            return
        self._themed_for = key
        self._bg, self._fg = QColor(bg), QColor(fg)
        self._palette = palette_for(self._theme, (bg.red(), bg.green(), bg.blue()))
        for pane in (self.left, self.right):
            pane.highlighter.set_palette(self._palette)
            pane.view.apply_palette(self._palette, QColor(bg), QColor(fg))
        self._paint_marks()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_theme()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange) and self.isVisible():
            self._update_theme()
