"""Compare view: the same file from two mods side by side, highlighted, with the differences marked. It lives
inside MO2's preview window (the preview panel switches between it and the single-file view).

Rows are aligned (a line missing on one side gets a hatched filler there), so both panes scroll together line
for line. With a `saver` both sides can be edited: by typing, by the » / « arrows between the panes (copy one
change across), or by the merge wand (INI / TOML: one side's layout with the other side's values). Each side
saves where its file is, or in a new mod.

The text of each file is kept as a list of lines; the views are rebuilt from it after every change (typing is
taken in after a short pause), so the alignment always holds. Qt's own undo would not survive those rebuilds,
so the view keeps its own: Ctrl+Z / Ctrl+Y step through changes of either side.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QFont, QKeySequence, QPainter, QPalette, QShortcut, QTextBlockUserData,
                         QTextCursor, QTextFormat)
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QMenu, QMessageBox, QSplitter,
                             QTextEdit, QToolButton, QToolTip, QVBoxLayout, QWidget)

from ..core.detect import Detection
from ..core.diff import (ADDED, CHANGED, REMOVED, Row, block_at, block_end, change_starts, diff_lines, split_lines,
                         summarize, take_block)
from ..core.merge import LANGUAGES, MergeResult, merge_values
from ..core.saving import FileTarget, TextFormat, join_lines, text_format
from ..core.textio import read_text
from ..core.themes import Palette, palette_for
from .codeview import CodeView, blend
from .highlighter import Highlighter
from .keys import KeyConfig, KeyHandler
from .langbutton import LanguageButton
from .safe import safe

TYPING_PAUSE_MS = 450


@dataclass
class Contender:
    name: str              # the mod (or "Overwrite", "Game Data") the file comes from
    path: str              # the real file on disk
    winner: bool = False
    writable: bool = True  # may be saved where it is (the game's own folder may not)

    def label(self) -> str:
        return f"{self.name}  (wins)" if self.winner else self.name


@dataclass
class _Source:
    lines: list[str]       # as on disk (updated after a save)
    note: str
    fmt: TextFormat
    ok: bool               # read completely: may be edited


class _Filler(QTextBlockUserData):
    """Marks a block the alignment added; still empty when the text is read back, it is not a line."""


def _utf16(text: str, index: int) -> int:
    return len(text[:index].encode("utf-16-le")) // 2


class _Pane(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.shown: Contender | None = None   # what the view holds (the combo may already point elsewhere)
        self.combo = QComboBox(self)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.save_button = QToolButton(self)
        self.save_button.setText(self.tr("Save"))
        self.save_button.setToolTip(self.tr("Save this side where its file is (Ctrl+S)"))
        self.save_new_button = QToolButton(self)
        self.save_new_button.setText(self.tr("Save in new mod…"))
        self.save_new_button.setToolTip(self.tr("Save this side at the same path in a new mod (or one you name), "
                                                "placed to win the file"))
        self.view = CodeView(self)
        self.view.setReadOnly(True)
        self.view.setUndoRedoEnabled(False)       # the dialog keeps its own undo
        self.view.set_wrap(False)  # wrapped rows would break the line-for-line alignment
        self.highlighter = Highlighter(self.view.document(), "plain", palette_for("dark"))
        self.note = QLabel(self)
        self.note.hide()
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self.combo, 1)
        head.addWidget(self.save_button)
        head.addWidget(self.save_new_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(head)
        layout.addWidget(self.note)
        layout.addWidget(self.view, 1)

    def set_editable(self, on: bool) -> None:
        self.view.setReadOnly(not on)
        flags = Qt.TextInteractionFlag.TextEditorInteraction if on else (
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.view.setTextInteractionFlags(flags)


class _Bridge(QWidget):
    """The strip between the panes: » copies a change to the right, « to the left."""

    def __init__(self, dialog: "DiffView"):
        super().__init__(dialog)
        self.dialog = dialog
        self.setFixedWidth(34)
        self.setMouseTracking(True)
        self.hits: list[tuple[QRect, int, str]] = []

    def _layout(self) -> list[tuple[QRect, int, str]]:
        d, view = self.dialog, self.dialog.left.view
        hits = []
        height = view.fontMetrics().height() + 2
        half = self.width() // 2
        for start in d._starts:
            block = view.document().findBlockByNumber(start)
            if not block.isValid():
                continue
            top = int(view.blockBoundingGeometry(block).translated(view.contentOffset()).top())
            y = self.mapFromGlobal(view.viewport().mapToGlobal(QPoint(0, top))).y()
            if y + height < 0 or y > self.height():
                continue
            if d.can_take("right"):
                hits.append((QRect(0, y, half, height), start, "right"))
            if d.can_take("left"):
                hits.append((QRect(half, y, self.width() - half, height), start, "left"))
        return hits

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(self.dialog._fg)
        self.hits = self._layout()
        for rect, _start, into in self.hits:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "»" if into == "right" else "«")

    def _hit(self, pos: QPoint) -> tuple[QRect, int, str] | None:
        return next((h for h in self._layout() if h[0].contains(pos)), None)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        hit = self._hit(event.position().toPoint())
        if hit is not None:
            self.dialog.take(hit[1], hit[2])

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        over = self._hit(event.position().toPoint()) is not None
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            hit = self._hit(event.pos())
            if hit is not None:
                QToolTip.showText(event.globalPos(), self.tr("Copy this change to the right (Alt+Right)")
                                  if hit[2] == "right" else self.tr("Copy this change to the left (Alt+Left)"), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class DiffView(QWidget):
    """`on_language` is called with the language the user picked (None for Auto), to remember it per file.
    `saver` turns on editing and saving (see `preview.py`); without it the view is read-only. `on_back` adds a
    Back button. `saved(path, text)` is sent after a side is saved where its file is."""

    saved = pyqtSignal(str, str)

    def __init__(self, relative: str, contenders: list[Contender], detection: Detection, auto: Detection, *,
                 theme: str = "auto", on_language: Callable[[str | None], None] | None = None,
                 left: int = 0, right: int = 1, saver=None, keys: KeyConfig | None = None,
                 on_back: Callable[[], None] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.relative = relative
        self.contenders = contenders
        self.saver = saver
        self._theme = theme
        self._detection, self._auto = detection, auto
        self._on_language = on_language
        self._texts: dict[str, _Source] = {}
        self._edits: dict[str, list[str]] = {}            # contender path -> lines, when edited
        self._undo: list[tuple[str, list[str] | None]] = []
        self._redo: list[tuple[str, list[str] | None]] = []
        self._rows: list[Row] = []
        self._starts: list[int] = []
        self._palette: Palette = palette_for(theme)
        self._bg, self._fg = QColor("#1E1E1E"), QColor("#D4D4D4")
        self._themed_for: str | None = None
        self._syncing = False
        self._rebuilding = False
        self._pending: _Pane | None = None
        self.last_merge: MergeResult | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(TYPING_PAUSE_MS)
        self._timer.timeout.connect(self.commit_typing)

        self.left, self.right = _Pane(self), _Pane(self)
        config = keys or KeyConfig.from_settings(lambda _k: None)
        for pane, index in ((self.left, left), (self.right, right)):
            for c in contenders:
                pane.combo.addItem(c.label())
            pane.combo.setCurrentIndex(max(0, min(index, len(contenders) - 1)))
            pane.highlighter.set_language(detection.language)
            pane.save_button.setVisible(saver is not None)
            pane.save_new_button.setVisible(saver is not None)
            pane.save_button.clicked.connect(lambda _c=False, p=pane: self.save(p))
            pane.save_new_button.clicked.connect(lambda _c=False, p=pane: self.save_new(p))
            if saver is not None:
                pane.keys = KeyHandler(pane.view, config, lambda: self._detection.language)
            pane.view.installEventFilter(self)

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
        self.ignore_ws.toggled.connect(self._on_choice)
        self.merge_button = QToolButton(self)
        self.merge_button.setText(self.tr("Merge"))
        self.merge_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.merge_button)
        self.merge_into_left = menu.addAction(self.tr("Left: right's layout, keep left's values"),
                                              lambda: self.merge("left"))
        self.merge_into_right = menu.addAction(self.tr("Right: left's layout, keep right's values"),
                                               lambda: self.merge("right"))
        self.merge_button.setMenu(menu)
        self.merge_button.setVisible(saver is not None)
        self.lang_button = LanguageButton(self)
        self.lang_button.show_state(detection, auto)
        self.lang_button.picked.connect(self._picked)

        self.back_button = QToolButton(self)
        self.back_button.setText(self.tr("← Back"))
        self.back_button.setToolTip(self.tr("Back to this file alone"))
        self.back_button.setVisible(on_back is not None)
        if on_back is not None:
            self.back_button.clicked.connect(lambda _c=False: on_back())

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.back_button)
        bar.addWidget(prev_btn)
        bar.addWidget(next_btn)
        bar.addWidget(self.status, 1)
        bar.addWidget(self.ignore_ws)
        bar.addWidget(self.merge_button)
        bar.addWidget(swap)
        bar.addWidget(self.lang_button)
        self.bridge = _Bridge(self)
        self.bridge.setVisible(saver is not None)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.left)
        self.splitter.addWidget(self.bridge)
        self.splitter.addWidget(self.right)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(2, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(self.splitter, 1)

        for a, b in ((self.left.view, self.right.view), (self.right.view, self.left.view)):
            a.verticalScrollBar().valueChanged.connect(lambda v, b=b: self._sync_scroll(b, v, True))
            a.horizontalScrollBar().valueChanged.connect(lambda v, b=b: self._sync_scroll(b, v, False))
            a.cursorPositionChanged.connect(lambda a=a, b=b: self._sync_cursor(a, b))
        self.left.view.verticalScrollBar().valueChanged.connect(lambda _v: self.bridge.update())
        for pane in (self.left, self.right):
            pane.view.document().contentsChange.connect(lambda *_a, p=pane: self._typed(p))
        shortcuts = [("F7", lambda: self.step(1)), ("Shift+F7", lambda: self.step(-1))]
        if saver is not None:
            shortcuts += [("Alt+Right", lambda: self.take_at_cursor("right")),
                          ("Alt+Left", lambda: self.take_at_cursor("left"))]
            if "save" in config.bindings:
                shortcuts.append((config.bindings["save"], lambda: self.save(self._focused_pane())))
        for keys_, slot in shortcuts:
            shortcut = QShortcut(QKeySequence(keys_), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)
        # connected last: everything a rebuild touches exists by now
        self.left.combo.currentIndexChanged.connect(self._on_choice)
        self.right.combo.currentIndexChanged.connect(self._on_choice)

        self.refresh()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1300, 800)

    # ------------------------------------------------------------------ content

    def _source(self, contender: Contender) -> _Source:
        """The file as on disk, read once."""
        if contender.path not in self._texts:
            try:
                text, encoding, truncated = read_text(contender.path)
                note = []
                if encoding != "UTF-8":
                    note.append(encoding)
                if truncated:
                    note.append(self.tr("only the start of this file is compared"))
                self._texts[contender.path] = _Source(split_lines(text), " · ".join(note),
                                                      text_format(text, encoding), not truncated)
            except OSError as e:
                self._texts[contender.path] = _Source([], self.tr("Could not read this file: {0}").format(e),
                                                      TextFormat(), False)
        return self._texts[contender.path]

    def lines(self, contender: Contender) -> list[str]:
        return self._edits.get(contender.path, self._source(contender).lines)

    def is_dirty(self, contender: Contender) -> bool:
        return contender.path in self._edits and self._edits[contender.path] != self._source(contender).lines

    def editable(self, contender: Contender) -> bool:
        return self.saver is not None and self._source(contender).ok

    def current(self, pane: _Pane) -> Contender:
        return self.contenders[pane.combo.currentIndex()]

    def can_take(self, into: str) -> bool:
        target, other = (self.left, self.right) if into == "left" else (self.right, self.left)
        a, b = self.current(target), self.current(other)
        return a.path != b.path and self.editable(a)

    def set_lines(self, contender: Contender, lines: list[str], cursor: tuple[_Pane, int, int] | None = None) -> None:
        """Changes one file's text (undoable) and rebuilds the views."""
        if lines == self.lines(contender):
            if cursor is None:
                return
        else:
            self._undo.append((contender.path, self._edits.get(contender.path)))
            self._redo.clear()
            self._store(contender.path, lines)
        self.refresh(keep=True, cursor=cursor)

    def _store(self, path: str, lines: list[str] | None) -> None:
        source = self._texts.get(path)
        if lines is None or (source is not None and lines == source.lines):
            self._edits.pop(path, None)
        else:
            self._edits[path] = list(lines)

    def _restore(self, from_stack: list, to_stack: list) -> None:
        self.commit_typing()
        if not from_stack:
            return
        path, lines = from_stack.pop()
        to_stack.append((path, self._edits.get(path)))
        self._store(path, lines)
        self.refresh(keep=True)

    @safe
    def undo(self) -> None:
        self._restore(self._undo, self._redo)

    @safe
    def redo(self) -> None:
        self._restore(self._redo, self._undo)

    # ------------------------------------------------------------------ building the views

    @safe
    def _on_choice(self) -> None:
        self.commit_typing()
        self.refresh(keep=self.sender() is self.ignore_ws)

    @safe
    def refresh(self, keep: bool = False, cursor: tuple[_Pane, int, int] | None = None) -> None:
        left_c, right_c = self.current(self.left), self.current(self.right)
        a, b = self.lines(left_c), self.lines(right_c)
        sa, sb = self._source(left_c), self._source(right_c)
        self._rows = diff_lines(a, b, self.ignore_ws.isChecked())
        self._starts = change_starts(self._rows)
        # Both notes show or neither, so the two views start at the same height
        # and their rows stay level.
        any_note = bool(sa.note or sb.note)
        for pane, note in ((self.left, sa.note), (self.right, sb.note)):
            pane.note.setText(note or " ")
            pane.note.setVisible(any_note)

        scroll = (self.left.view.verticalScrollBar().value(), self.left.view.horizontalScrollBar().value())
        self._rebuilding = True
        try:
            for pane, contender, lines, side in ((self.left, left_c, a, "left"), (self.right, right_c, b, "right")):
                index = [r.left if side == "left" else r.right for r in self._rows]
                pane.view.setPlainText("\n".join(lines[i] if i is not None else "" for i in index))
                pane.view.set_number_map(index)
                block = pane.view.document().begin()
                for i in index:
                    if i is None:
                        block.setUserData(_Filler())
                    block = block.next()
                pane.shown = contender
                pane.set_editable(self.editable(contender))
        finally:
            self._rebuilding = False
        self._paint_marks()
        self._update_labels()
        self._update_status(left_c, right_c)

        if keep:
            self._syncing = True
            try:
                for view in (self.left.view, self.right.view):
                    view.verticalScrollBar().setValue(scroll[0])
                    view.horizontalScrollBar().setValue(scroll[1])
            finally:
                self._syncing = False
            if cursor is not None:
                self._place_cursor(*cursor)
        elif self._starts:
            self._go_to_row(self._starts[0])
        self.bridge.update()

    def _place_cursor(self, pane: _Pane, line: int, column: int) -> None:
        side = "left" if pane is self.left else "right"
        rows = [i for i, r in enumerate(self._rows) if (r.left if side == "left" else r.right) is not None]
        if not rows:
            return
        target = rows[min(line, len(rows) - 1)]
        block = pane.view.document().findBlockByNumber(target)
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + min(column, block.length() - 1))
        self._syncing = True
        try:
            pane.view.setTextCursor(cursor)
            other = self.right if pane is self.left else self.left
            other.view.setTextCursor(QTextCursor(other.view.document().findBlockByNumber(target)))
        finally:
            self._syncing = False
        pane.view.ensureCursorVisible()

    def _update_labels(self) -> None:
        for pane in (self.left, self.right):
            for i, c in enumerate(self.contenders):
                pane.combo.setItemText(i, c.label() + ("  ●" if self.is_dirty(c) else ""))
            c = self.current(pane)
            pane.save_button.setEnabled(self.is_dirty(c) and c.writable)
            pane.save_new_button.setEnabled(self.editable(c))
        language = self._detection.language in LANGUAGES
        self.merge_button.setEnabled(language)
        self.merge_button.setToolTip(
            self.tr("The wand: update one side to the other's layout (new keys, comments, order) while keeping "
                    "its own values") if language else self.tr("Merging by key works on INI and TOML files"))
        self.merge_into_left.setEnabled(language and self.can_take("left"))
        self.merge_into_right.setEnabled(language and self.can_take("right"))

    def _update_status(self, left_c: Contender, right_c: Contender) -> None:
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

    # ------------------------------------------------------------------ typing

    @safe
    def _typed(self, pane: _Pane) -> None:
        if self._rebuilding or pane.view.isReadOnly():
            return
        self._pending = pane
        self._timer.start()

    @safe
    def commit_typing(self) -> None:
        """Takes in what was typed since the last rebuild."""
        pane, self._pending = self._pending, None
        self._timer.stop()
        if pane is None or pane.shown is None:
            return
        lines, line_of = [], {}
        block = pane.view.document().begin()
        while block.isValid():
            if not (isinstance(block.userData(), _Filler) and block.text() == ""):
                line_of[block.blockNumber()] = len(lines)
                lines.append(block.text())
            block = block.next()
        cursor = pane.view.textCursor()
        number = cursor.blockNumber()
        line = line_of.get(number, next((v for k, v in sorted(line_of.items()) if k > number), len(lines)))
        self.set_lines(pane.shown, lines, cursor=(pane, line, cursor.positionInBlock()))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        """Ctrl+Z / Ctrl+Y in either view go to the window's undo."""
        if obj not in (self.left.view, self.right.view) or self.saver is None:
            return False
        if event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            for key, slot in ((QKeySequence.StandardKey.Undo, self.undo), (QKeySequence.StandardKey.Redo, self.redo)):
                if event.matches(key):
                    event.accept()
                    if event.type() == QEvent.Type.KeyPress:
                        slot()
                    return True
        return False

    # ------------------------------------------------------------------ copying and merging

    @safe
    def take(self, start: int, into: str) -> None:
        """Copies the change starting at row `start` from the other side over side `into`."""
        self.commit_typing()
        if not self.can_take(into) or start not in self._starts:
            return
        end = block_end(self._rows, start)
        left_c, right_c = self.current(self.left), self.current(self.right)
        new = take_block(self._rows, start, end, self.lines(left_c), self.lines(right_c), into)
        self.set_lines(left_c if into == "left" else right_c, new)

    @safe
    def take_at_cursor(self, into: str) -> None:
        self.commit_typing()
        found = block_at(self._rows, self._current_row())
        if found is not None:
            self.take(found[0], into)

    @safe
    def merge(self, into: str) -> None:
        """The wand: side `into` gets the other side's layout with its own values."""
        self.commit_typing()
        if self._detection.language not in LANGUAGES or not self.can_take(into):
            return
        target = self.current(self.left if into == "left" else self.right)
        other = self.current(self.right if into == "left" else self.left)
        result = merge_values("\n".join(self.lines(other)), "\n".join(self.lines(target)), self._detection.language)
        self.last_merge = result
        self.set_lines(target, split_lines(result.text) if result.text else [])
        self._show_report(result, target)

    def _show_report(self, result: MergeResult, target: Contender) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, self.tr("Merged"),
                          self.tr("{0}: {1}\n\nCtrl+Z undoes it. Nothing is saved until you press Save.")
                          .format(target.name, result.summary()), QMessageBox.StandardButton.Ok, self)
        details = []
        for title, names in ((self.tr("Your values kept"), result.kept), (self.tr("New keys"), result.new),
                             (self.tr("Your keys left out (not in the other file)"), result.dropped)):
            if names:
                details.append(f"{title}:\n" + "\n".join(f"  {n}" for n in names))
        if details:
            box.setDetailedText("\n\n".join(details))
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box.open()

    # ------------------------------------------------------------------ saving

    def _focused_pane(self) -> _Pane:
        return self.right if self.right.view.hasFocus() else self.left

    def _target(self, c: Contender) -> FileTarget:
        return FileTarget(c.path, self.relative, self._source(c).fmt, c.writable, c.name)

    def _save_contender(self, c: Contender) -> bool:
        lines = list(self.lines(c))
        text = join_lines(lines, self._source(c).fmt)
        if not self.saver.save_in_place(self._target(c), text, self):
            return False
        self._source(c).lines = lines
        self._edits.pop(c.path, None)
        self.saved.emit(c.path, text)
        return True

    @safe
    def save(self, pane: _Pane) -> bool:
        self.commit_typing()
        pane.view.setFocus()   # back to the text once a button or a dialog had it
        c = self.current(pane)
        if self.saver is None or not self.is_dirty(c):
            return False
        if not c.writable:
            return bool(self.save_new(pane))
        ok = self._save_contender(c)
        self._update_labels()
        return ok

    @safe
    def save_new(self, pane: _Pane) -> bool:
        self.commit_typing()
        c = self.current(pane)
        if self.saver is None or not self.editable(c):
            return False
        lines = list(self.lines(c))
        fmt = self._source(c).fmt
        target = self.saver.save_in_new_mod(self._target(c), join_lines(lines, fmt), self)
        pane.view.setFocus()
        if target is None:
            return False
        norm = os.path.normcase(os.path.normpath(target.path))
        index = next((i for i, x in enumerate(self.contenders)
                      if os.path.normcase(os.path.normpath(x.path)) == norm), None)
        if index is None:
            self.contenders.append(Contender(target.owner, target.path, writable=True))
            index = len(self.contenders) - 1
            for p in (self.left, self.right):
                p.combo.blockSignals(True)
                p.combo.addItem(self.contenders[index].label())
                p.combo.blockSignals(False)
        self._texts[target.path] = _Source(lines, "", target.fmt, True)
        self._edits.pop(target.path, None)
        self._edits.pop(c.path, None)   # the edits now live in the new copy
        pane.combo.blockSignals(True)
        pane.combo.setCurrentIndex(index)
        pane.combo.blockSignals(False)
        self.refresh(keep=True)
        return True

    def dirty(self) -> list[Contender]:
        self.commit_typing()
        return [c for c in self.contenders if self.is_dirty(c)]

    def save_dirty(self) -> bool:
        """Saves every unsaved side where its file is. False (nothing more saved) when one cannot be."""
        dirty = self.dirty()
        stuck = [c.name for c in dirty if not c.writable]
        if stuck:
            QMessageBox.warning(self, self.tr("Unsaved changes"),
                                self.tr("These cannot be saved where they are: {0}. Use Save in new mod.")
                                .format(", ".join(stuck)))
            return False
        ok = all(self._save_contender(c) for c in dirty)
        self._update_labels()
        return ok

    def discard(self) -> None:
        self._pending = None
        self._timer.stop()
        self._edits.clear()
        self._undo.clear()
        self._redo.clear()
        self.refresh(keep=True)

    # ------------------------------------------------------------------ handing one file to and from the viewer

    def contender_for(self, path: str) -> Contender | None:
        norm = os.path.normcase(os.path.normpath(path))
        return next((c for c in self.contenders if os.path.normcase(os.path.normpath(c.path)) == norm), None)

    def adopt(self, path: str, saved: str, current: str) -> None:
        """The viewer's unsaved text for `path` becomes this view's edit of it."""
        c = self.contender_for(path)
        if c is None:
            return
        source = self._source(c)
        source.lines = split_lines(saved)
        self._store(c.path, split_lines(current))
        self.refresh(keep=True)

    def release(self, path: str) -> tuple[str, str, bool] | None:
        """(saved text, current text, unsaved) for `path`, handed back to the viewer: this view forgets the edit."""
        self.commit_typing()
        c = self.contender_for(path)
        if c is None:
            return None
        source = self._source(c)
        saved = join_lines(source.lines, source.fmt)
        current = join_lines(self.lines(c), source.fmt)
        dirty = self.is_dirty(c)
        self._edits.pop(c.path, None)
        self._undo = [u for u in self._undo if u[0] != c.path]
        self._redo = [u for u in self._redo if u[0] != c.path]
        self.refresh(keep=True)
        return saved, current, dirty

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
        self.commit_typing()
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
        self.commit_typing()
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
        if self._syncing or self._rebuilding or not source.hasFocus():
            return
        self._syncing = True
        try:
            row = source.textCursor().blockNumber()
            if other.textCursor().blockNumber() != row and row < other.document().blockCount():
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
        self._update_labels()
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
        self.bridge.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_theme()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange) and self.isVisible():
            self._update_theme()
