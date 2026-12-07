"""Find highlights and go to line for any QPlainTextEdit or QTextEdit: our preview view, MO2's own editor and
the INI Editor's QTextEdit alike.

Find matches are extra selections tagged with a private format property. MO2's editor sets its own extra
selections (the current line), so we never replace those: we keep whatever is not ours and add ours after it.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject
from PyQt6.QtGui import QColor, QTextCursor, QTextDocument, QTextFormat
from PyQt6.QtWidgets import QInputDialog, QPlainTextEdit, QTextEdit, QWidget

MAX_FIND_HIGHLIGHTS = 5000
FIND_MARK = QTextFormat.Property.UserProperty.value + 0x4545  # "EE"


def center_cursor(editor: QPlainTextEdit | QTextEdit) -> None:
    """Scrolls the cursor to the middle where the widget can (QPlainTextEdit), else just into view."""
    if isinstance(editor, QPlainTextEdit):
        editor.centerCursor()
    else:
        editor.ensureCursorVisible()


def _flags(case_sensitive: bool, backward: bool = False) -> QTextDocument.FindFlag:
    flags = QTextDocument.FindFlag(0)
    if case_sensitive:
        flags |= QTextDocument.FindFlag.FindCaseSensitively
    if backward:
        flags |= QTextDocument.FindFlag.FindBackward
    return flags


class Finder(QObject):
    """`track_cursor`: recolour the current match when the cursor moves. Off for a view that calls `apply()`
    itself whenever it refreshes its own selections."""

    def __init__(self, editor: QPlainTextEdit | QTextEdit, track_cursor: bool = True):
        super().__init__(editor)
        self.editor = editor
        self._matches: list[QTextEdit.ExtraSelection] = []
        self.match_color = QColor("#623315")
        self.current_color = QColor("#8A5A12")
        if track_cursor:
            editor.cursorPositionChanged.connect(self._on_cursor)

    def set_colors(self, match: QColor, current: QColor) -> None:
        self.match_color, self.current_color = QColor(match), QColor(current)
        self.apply()

    def _on_cursor(self) -> None:
        if self._matches:
            self.apply()

    def apply(self) -> None:
        current = self.editor.textCursor()
        for sel in self._matches:
            same = sel.cursor.selectionStart() == current.selectionStart() and \
                sel.cursor.selectionEnd() == current.selectionEnd()
            sel.format.setBackground(self.current_color if same else self.match_color)
        theirs = [s for s in self.editor.extraSelections() if not s.format.hasProperty(FIND_MARK)]
        self.editor.setExtraSelections(theirs + self._matches)

    def highlight_all(self, text: str, case_sensitive: bool) -> int:
        """Marks every match (up to MAX_FIND_HIGHLIGHTS); returns how many were found."""
        self._matches = []
        if text:
            doc = self.editor.document()
            cursor, flags = QTextCursor(doc), _flags(case_sensitive)
            while len(self._matches) < MAX_FIND_HIGHLIGHTS:
                cursor = doc.find(text, cursor, flags)
                if cursor.isNull():
                    break
                sel = QTextEdit.ExtraSelection()
                sel.cursor = QTextCursor(cursor)
                sel.format.setProperty(FIND_MARK, True)
                self._matches.append(sel)
        self.apply()
        return len(self._matches)

    def find_step(self, text: str, case_sensitive: bool, backward: bool = False) -> bool:
        """Selects the next (or previous) match, wrapping around the document."""
        if not text:
            return False
        doc, flags = self.editor.document(), _flags(case_sensitive, backward)
        found = doc.find(text, self.editor.textCursor(), flags)
        if found.isNull():
            start = QTextCursor(doc)
            start.movePosition(QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start)
            found = doc.find(text, start, flags)
        if found.isNull():
            return False
        self.editor.setTextCursor(found)
        center_cursor(self.editor)
        return True

    def match_index(self) -> int:
        """1-based index of the selected match among the highlighted ones, 0 if none."""
        start = self.editor.textCursor().selectionStart()
        for i, sel in enumerate(self._matches, 1):
            if sel.cursor.selectionStart() == start:
                return i
        return 0

    def clear(self) -> None:
        self._matches = []
        self.apply()


def go_to_line(editor: QPlainTextEdit | QTextEdit, line: int) -> None:
    doc = editor.document()
    block = doc.findBlockByNumber(max(0, min(line - 1, doc.blockCount() - 1)))
    editor.setTextCursor(QTextCursor(block))
    center_cursor(editor)


def ask_go_to_line(editor: QPlainTextEdit | QTextEdit, parent: QWidget | None = None) -> None:
    count = editor.document().blockCount()
    current = editor.textCursor().blockNumber() + 1
    line, ok = QInputDialog.getInt(parent or editor, editor.tr("Go to line"),
                                   editor.tr("Line (1 - {0}):").format(count), current, 1, count)
    if ok:
        go_to_line(editor, line)
