"""A QPlainTextEdit with a line-number gutter, current-line highlight, find highlights (Finder) and a wrap switch."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPaintEvent, QTextFormat
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ..core.themes import Palette
from .finder import Finder, go_to_line
from .fonts import manager as font_manager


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
    """`track_font`: follow the font setting (off for the sample in the settings dialog, which sets its own)."""

    def __init__(self, parent: QWidget | None = None, track_font: bool = True):
        super().__init__(parent)
        self._gutter = _Gutter(self)
        self._gutter_bg = QColor("#1E1E1E")
        self._gutter_fg = QColor("#858585")
        self._gutter_active = QColor("#C6C6C6")
        self._current_line = QColor("#2A2D2E")
        self._number_map: list[int | None] | None = None  # compare window: real line numbers, None for fillers
        self._marks: list[QTextEdit.ExtraSelection] = []  # compare window: diff tints, under the find matches

        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self._update_tab_stops()
        self.set_wrap(False)

        self.blockCountChanged.connect(self._update_margins)
        self.updateRequest.connect(self._on_update_request)
        self.finder = Finder(self, track_cursor=False)  # _refresh_selections calls finder.apply()
        self.cursorPositionChanged.connect(self._refresh_selections)
        self._update_margins()
        if track_font:
            font_manager().track(self)

    # ------------------------------------------------------------------ appearance

    def _update_tab_stops(self) -> None:
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:   # the font setting, or the style's font
            self._update_tab_stops()
            self._update_margins()
            self._place_gutter()

    def apply_palette(self, palette: Palette, background: QColor, foreground: QColor) -> None:
        """Token colours come from `palette`; the gutter and current line are derived from the colours the
        active MO2 style really paints, so they match any stylesheet."""
        self._gutter_bg = background
        self._gutter_fg = QColor(palette.base["gutter_foreground"])
        self._gutter_active = foreground
        self._current_line = blend(background, foreground, 0.07)
        self.finder.match_color = QColor(palette.base["find_match"])
        self.finder.current_color = QColor(palette.base["find_current"])
        self._refresh_selections()
        self._gutter.update()

    def set_wrap(self, on: bool) -> None:
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if on else QPlainTextEdit.LineWrapMode.NoWrap)

    def wraps(self) -> bool:
        return self.lineWrapMode() != QPlainTextEdit.LineWrapMode.NoWrap

    # ------------------------------------------------------------------ gutter

    def set_number_map(self, numbers: list[int | None] | None) -> None:
        """Gutter numbers per block (0-based line numbers, None for no number). None: number the blocks."""
        self._number_map = numbers
        self._update_margins()
        self._gutter.update()

    def set_marks(self, marks: list[QTextEdit.ExtraSelection]) -> None:
        self._marks = marks
        self._refresh_selections()

    def _number(self, block_number: int) -> int | None:
        if self._number_map is None:
            return block_number
        return self._number_map[block_number] if block_number < len(self._number_map) else None

    def gutter_width(self) -> int:
        if self._number_map is not None:
            highest = max((n for n in self._number_map if n is not None), default=0) + 1
        else:
            highest = self.blockCount()
        digits = max(2, len(str(max(1, highest))))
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
        self._place_gutter()

    def _place_gutter(self) -> None:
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
                    shown = self._number(number)
                    if shown is not None:
                        painter.drawText(0, top, width, height, Qt.AlignmentFlag.AlignRight, str(shown + 1))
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
        self.setExtraSelections([line] + self._marks)  # diff tints win over the current-line tint
        self.finder.apply()  # adds the find matches after the current line
        self._gutter.update()

    def go_to_line(self, line: int) -> None:
        go_to_line(self, line)
