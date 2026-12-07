"""A QPlainTextEdit with a line-number gutter, current-line highlight, find highlights and a wrap switch."""
from __future__ import annotations

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPaintEvent, QTextCursor, QTextDocument, QTextFormat
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ..core.themes import Palette

MAX_FIND_HIGHLIGHTS = 5000


def blend(a: QColor, b: QColor, amount: float) -> QColor:
    """a moved `amount` (0..1) towards b."""
    return QColor(round(a.red() + (b.red() - a.red()) * amount),
                  round(a.green() + (b.green() - a.green()) * amount),
                  round(a.blue() + (b.blue() - a.blue()) * amount))


class _Gutter(QWidget):
    def __init__(self, view: "CodeView"):
        super().__init__(view)
        self._view = view

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._view.gutter_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        self._view.paint_gutter(event)


class CodeView(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._gutter = _Gutter(self)
        self._find: list[QTextEdit.ExtraSelection] = []
        self._gutter_bg = QColor("#1E1E1E")
        self._gutter_fg = QColor("#858585")
        self._gutter_active = QColor("#C6C6C6")
        self._current_line = QColor("#2A2D2E")
        self._find_match = QColor("#623315")
        self._find_current = QColor("#8A5A12")

        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.set_wrap(False)

        self.blockCountChanged.connect(self._update_margins)
        self.updateRequest.connect(self._on_update_request)
        self.cursorPositionChanged.connect(self._refresh_selections)
        self._update_margins()

    # ------------------------------------------------------------------ appearance

    def apply_palette(self, palette: Palette, background: QColor, foreground: QColor) -> None:
        """Token colours come from `palette`; the gutter and current line are derived from the colours the
        active MO2 style really paints, so they match any stylesheet."""
        self._gutter_bg = background
        self._gutter_fg = QColor(palette.base["gutter_foreground"])
        self._gutter_active = foreground
        self._current_line = blend(background, foreground, 0.07)
        self._find_match = QColor(palette.base["find_match"])
        self._find_current = QColor(palette.base["find_current"])
        self._refresh_selections()
        self._gutter.update()

    def set_wrap(self, on: bool) -> None:
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if on else QPlainTextEdit.LineWrapMode.NoWrap)

    def wraps(self) -> bool:
        return self.lineWrapMode() != QPlainTextEdit.LineWrapMode.NoWrap

    # ------------------------------------------------------------------ gutter

    def gutter_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_margins(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _on_update_request(self, rect: QRect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_margins()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, event: QPaintEvent) -> None:
        painter = QPainter(self._gutter)
        try:
            painter.fillRect(event.rect(), self._gutter_bg)
            block = self.firstVisibleBlock()
            number = block.blockNumber()
            top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
            bottom = top + round(self.blockBoundingRect(block).height())
            current = self.textCursor().blockNumber()
            width = self._gutter.width() - 8
            height = self.fontMetrics().height()
            normal, bold = QFont(self.font()), QFont(self.font())
            bold.setBold(True)
            while block.isValid() and top <= event.rect().bottom():
                if block.isVisible() and bottom >= event.rect().top():
                    is_current = number == current
                    painter.setFont(bold if is_current else normal)
                    painter.setPen(self._gutter_active if is_current else self._gutter_fg)
                    # one number per real line, drawn at its first row when wrapped
                    painter.drawText(0, top, width, height, Qt.AlignmentFlag.AlignRight, str(number + 1))
                block = block.next()
                top = bottom
                bottom = top + round(self.blockBoundingRect(block).height())
                number += 1
        finally:
            painter.end()

    # ------------------------------------------------------------------ selections

    def _refresh_selections(self) -> None:
        line = QTextEdit.ExtraSelection()
        line.format.setBackground(self._current_line)
        line.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        line.cursor = self.textCursor()
        line.cursor.clearSelection()
        current = self.textCursor()
        for sel in self._find:
            same = sel.cursor.selectionStart() == current.selectionStart() and \
                sel.cursor.selectionEnd() == current.selectionEnd()
            sel.format.setBackground(self._find_current if same else self._find_match)
        self.setExtraSelections([line] + self._find)
        self._gutter.update()

    # ------------------------------------------------------------------ find

    @staticmethod
    def _flags(case_sensitive: bool, backward: bool = False) -> QTextDocument.FindFlag:
        flags = QTextDocument.FindFlag(0)
        if case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def highlight_all(self, text: str, case_sensitive: bool) -> int:
        """Marks every match (up to MAX_FIND_HIGHLIGHTS); returns how many were found."""
        self._find = []
        if text:
            doc, cursor, flags = self.document(), QTextCursor(self.document()), self._flags(case_sensitive)
            while len(self._find) < MAX_FIND_HIGHLIGHTS:
                cursor = doc.find(text, cursor, flags)
                if cursor.isNull():
                    break
                sel = QTextEdit.ExtraSelection()
                sel.cursor = QTextCursor(cursor)
                self._find.append(sel)
        self._refresh_selections()
        return len(self._find)

    def find_step(self, text: str, case_sensitive: bool, backward: bool = False) -> bool:
        """Selects the next (or previous) match, wrapping around the document."""
        if not text:
            return False
        doc, flags = self.document(), self._flags(case_sensitive, backward)
        found = doc.find(text, self.textCursor(), flags)
        if found.isNull():
            start = QTextCursor(doc)
            start.movePosition(QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start)
            found = doc.find(text, start, flags)
        if found.isNull():
            return False
        self.setTextCursor(found)
        self.centerCursor()
        return True

    def match_index(self) -> int:
        """1-based index of the selected match among the highlighted ones, 0 if none."""
        current = self.textCursor()
        for i, sel in enumerate(self._find, 1):
            if sel.cursor.selectionStart() == current.selectionStart():
                return i
        return 0

    def clear_find(self) -> None:
        self._find = []
        self._refresh_selections()

    def go_to_line(self, line: int) -> None:
        block = self.document().findBlockByNumber(max(0, min(line - 1, self.blockCount() - 1)))
        self.setTextCursor(QTextCursor(block))
        self.centerCursor()
