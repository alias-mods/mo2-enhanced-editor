"""Keyboard shortcuts for a QPlainTextEdit or QTextEdit, as an event filter on that one editor (never
application-wide).

Editing actions only run when the editor is editable; each is one undo step. Bindings come from the plugin
settings, so layouts where Ctrl+/ is awkward (AZERTY, QWERTZ) can pick something else.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

from PyQt6.QtCore import QEvent, QKeyCombination, QObject, Qt
from PyQt6.QtGui import QKeyEvent, QKeySequence, QTextBlock, QTextCursor
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit

from ..core import editops

log = logging.getLogger(__name__)

# name: (default keys, description shown in MO2's settings). Empty keys turn an action off.
EDIT_ACTIONS: dict[str, tuple[str, str]] = {
    "indent": ("Tab", "Indent the line or the selected lines"),
    "outdent": ("Shift+Tab", "Outdent the line or the selected lines"),
    "toggle_comment": ("Ctrl+/", "Comment or uncomment the line or the selected lines"),
    "duplicate": ("Ctrl+D", "Duplicate the line or the selection"),
    "move_up": ("Alt+Up", "Move the line or the selected lines up"),
    "move_down": ("Alt+Down", "Move the line or the selected lines down"),
    "delete_line": ("Ctrl+Shift+K", "Delete the line or the selected lines"),
}
NAV_ACTIONS: dict[str, tuple[str, str]] = {
    "find": ("Ctrl+F", "Open the find bar"),
    "find_next": ("F3", "Next match"),
    "find_previous": ("Shift+F3", "Previous match"),
    "go_to_line": ("Ctrl+G", "Go to line"),
}
# used by our own windows (editor, compare), never in MO2's editors, which have their own save
FILE_ACTIONS: dict[str, tuple[str, str]] = {
    "save": ("Ctrl+S", "Save (Enhanced Editor's edit and compare windows)"),
}
ACTIONS = {**EDIT_ACTIONS, **NAV_ACTIONS, **FILE_ACTIONS}



def _int(value) -> int:
    """PyQt6 hands out keys as ints in some places and enums in others."""
    return value.value if hasattr(value, "value") else int(value)


K = Qt.Key
_SHIFTED_OK = {_int(k) for k in (K.Key_Tab, K.Key_Backtab, K.Key_Up, K.Key_Down, K.Key_Left, K.Key_Right, K.Key_Home,
                                 K.Key_End, K.Key_PageUp, K.Key_PageDown, K.Key_Return, K.Key_Enter, K.Key_Delete,
                                 K.Key_Backspace, K.Key_Space)}
_MODIFIER_KEYS = {0, _int(K.Key_unknown), _int(K.Key_Shift), _int(K.Key_Control), _int(K.Key_Alt), _int(K.Key_Meta),
                  _int(K.Key_AltGr)}
_ENTER = {_int(K.Key_Return), _int(K.Key_Enter)}
_F1, _F35 = _int(K.Key_F1), _int(K.Key_F35)
SHIFT = Qt.KeyboardModifier.ShiftModifier
KEYPAD = Qt.KeyboardModifier.KeypadModifier


def parse_keys(text: str) -> QKeySequence | None:
    text = (text or "").strip()
    if not text:
        return None
    seq = QKeySequence.fromString(text, QKeySequence.SequenceFormat.PortableText)
    if seq.isEmpty() or seq.count() != 1:
        log.warning(f"enhanced editor: ignoring shortcut {text!r} (one key combination, like Ctrl+/ or Alt+Up)")
        return None
    return seq


@dataclass
class KeyConfig:
    bindings: dict[str, QKeySequence] = field(default_factory=dict)
    indent: str = "auto"          # auto / tab / 2 / 4
    auto_indent: bool = True      # Enter keeps the indentation
    smart_home: bool = True       # Home: first non-blank character, then column 0

    @classmethod
    def from_settings(cls, get: Callable[[str], object]) -> "KeyConfig":
        bindings = {}
        for name, (default, _) in ACTIONS.items():
            value = get(f"key_{name}")
            seq = parse_keys(default if value is None else str(value))
            if seq is not None:
                bindings[name] = seq
        indent = str(get("indent") or "auto").strip().lower()
        return cls(bindings, indent if indent in editops.INDENT_CHOICES else "auto",
                   bool(get("auto_indent")), bool(get("smart_home")))


def event_keys(event: QKeyEvent) -> list[QKeySequence]:
    """The sequences a key press may stand for, best first. Shift+Tab arrives as Backtab, and on many layouts
    `/` needs Shift, so Ctrl+Shift+7 also counts as Ctrl+/ on a German keyboard."""
    key = _int(event.key())
    mods = event.modifiers() & ~KEYPAD
    if key == _int(K.Key_Backtab):
        key, mods = _int(K.Key_Tab), mods | SHIFT
    if key in _MODIFIER_KEYS:
        return []
    try:
        qkey = Qt.Key(key)
    except ValueError:
        return []
    out = [QKeySequence(QKeyCombination(mods, qkey))]
    if mods & SHIFT and key not in _SHIFTED_OK and not _F1 <= key <= _F35:
        out.append(QKeySequence(QKeyCombination(mods & ~SHIFT, qkey)))
    return out


class KeyHandler(QObject):
    """`language()` gives the current language id (for the comment style); `navigate(name)` runs a navigation
    action (find bar, go to line), which the owner implements."""

    def __init__(self, editor: QPlainTextEdit | QTextEdit, config: KeyConfig, language: Callable[[], str],
                 navigate: Callable[[str], None] | None = None):
        super().__init__(editor)
        self.editor, self.config, self.language, self.navigate = editor, config, language, navigate
        self._by_keys = {seq.toString(QKeySequence.SequenceFormat.PortableText): name
                         for name, seq in config.bindings.items() if name in EDIT_ACTIONS or name in NAV_ACTIONS}
        editor.installEventFilter(self)

    # ------------------------------------------------------------------ dispatch

    def _action_for(self, event: QKeyEvent) -> str | None:
        for seq in event_keys(event):
            name = self._by_keys.get(seq.toString(QKeySequence.SequenceFormat.PortableText))
            if name is None:
                continue
            if name in EDIT_ACTIONS and self.editor.isReadOnly():
                return None
            if name in NAV_ACTIONS and self.navigate is None:
                return None
            return name
        key, mods = _int(event.key()), event.modifiers() & ~KEYPAD
        if (self.config.auto_indent and key in _ENTER and mods == Qt.KeyboardModifier.NoModifier
                and not self.editor.isReadOnly()):
            return "_enter"
        if self.config.smart_home and key == _int(K.Key_Home) and not (mods & ~SHIFT):
            return "_home"
        return None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is not self.editor:
            return False
        kind = event.type()
        if kind not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        try:
            name = self._action_for(event)
            if name is None:
                return False
            if kind == QEvent.Type.ShortcutOverride:
                event.accept()  # ours, not a window shortcut's: Qt then delivers it as a KeyPress
                return True
            self._run(name, event)
            return True
        except Exception:
            log.exception("enhanced editor: a shortcut failed")
            return False

    def _run(self, name: str, event: QKeyEvent) -> None:
        if name in NAV_ACTIONS:
            self.navigate(name)
        elif name == "_home":
            self.home(bool(event.modifiers() & SHIFT))
        elif name == "_enter":
            self.enter()
        else:
            getattr(self, name)()

    # ------------------------------------------------------------------ helpers

    def _unit(self) -> str:
        return editops.detect_indent(self.editor.toPlainText(), self.config.indent)

    def _block_range(self) -> tuple[QTextBlock, QTextBlock]:
        """First and last block touched by the selection. A selection that ends at the start of a line does
        not include that line."""
        cursor, doc = self.editor.textCursor(), self.editor.document()
        first = doc.findBlock(cursor.selectionStart())
        last = doc.findBlock(cursor.selectionEnd())
        if cursor.hasSelection() and last.blockNumber() > first.blockNumber() \
                and cursor.selectionEnd() == last.position():
            last = last.previous()
        return first, last

    @staticmethod
    def _lines(first: QTextBlock, last: QTextBlock) -> list[str]:
        lines, block = [], first
        while block.isValid():
            lines.append(block.text())
            if block == last:
                break
            block = block.next()
        return lines

    def _replace(self, first: QTextBlock, last: QTextBlock, new_lines: list[str], cursor: QTextCursor) -> int:
        """Replaces the text of blocks first..last inside the caller's edit block; returns the start position."""
        start = first.position()
        cursor.setPosition(start)
        cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText("\n".join(new_lines))
        return start

    def _select_lines(self, start: int, new_lines: list[str]) -> None:
        cursor = self.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + len("\n".join(new_lines)), QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)

    def _transform(self, op: Callable[[list[str]], list[str]]) -> None:
        """Applies a line operation to the selected lines (or the current one), as one undo step. A selection
        across lines ends up selecting the whole changed lines; a single-line cursor keeps its place."""
        before = self.editor.textCursor()
        first, last = self._block_range()
        lines = self._lines(first, last)
        new_lines = op(lines)
        if new_lines == lines:
            return
        multi = before.hasSelection() and last.blockNumber() > first.blockNumber()
        column = before.position() - first.position()
        cursor = QTextCursor(self.editor.textCursor())  # undo returns the cursor to where it was
        cursor.beginEditBlock()
        try:
            start = self._replace(first, last, new_lines, cursor)
        finally:
            cursor.endEditBlock()
        if multi:
            self._select_lines(start, new_lines)
        else:
            delta = len(new_lines[0]) - len(lines[0])
            column = max(0, min(len(new_lines[0]), column + delta))
            cursor.setPosition(start + column)
            self.editor.setTextCursor(cursor)

    # ------------------------------------------------------------------ editing actions

    def indent(self) -> None:
        cursor = self.editor.textCursor()
        first, last = self._block_range()
        if not cursor.hasSelection():
            cursor.insertText(editops.spaces_to_next_stop(cursor.positionInBlock(), self._unit()))
            self.editor.setTextCursor(cursor)
            return
        unit = self._unit()
        self._transform(lambda lines: editops.indent_lines(lines, unit))

    def outdent(self) -> None:
        unit = self._unit()
        self._transform(lambda lines: editops.outdent_lines(lines, unit))

    def toggle_comment(self) -> None:
        prefix = editops.comment_prefix(self.language(), self.editor.toPlainText())
        if prefix is None:
            return  # JSON, logs, plain text: no comment syntax we should write
        self._transform(lambda lines: editops.toggle_comment(lines, prefix))

    def duplicate(self) -> None:
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            text = cursor.selection().toPlainText()
            end = cursor.selectionEnd()
            cursor.beginEditBlock()
            cursor.setPosition(end)
            cursor.insertText(text)
            cursor.endEditBlock()
            cursor.setPosition(end)
            cursor.setPosition(end + len(text), QTextCursor.MoveMode.KeepAnchor)
            self.editor.setTextCursor(cursor)
            return
        block, column = cursor.block(), cursor.positionInBlock()
        cursor.beginEditBlock()
        cursor.setPosition(block.position() + block.length() - 1)
        cursor.insertText("\n" + block.text())
        cursor.endEditBlock()
        cursor.setPosition(block.next().position() + column)
        self.editor.setTextCursor(cursor)

    def _move(self, delta: int) -> None:
        before = self.editor.textCursor()
        first, last = self._block_range()
        doc = self.editor.document()
        lo = first.previous() if delta < 0 else first
        hi = last.next() if delta > 0 else last
        if not lo.isValid() or not hi.isValid():
            return
        lines = self._lines(lo, hi)
        n = last.blockNumber() - first.blockNumber()
        result = editops.move_lines(lines, 1 if delta < 0 else 0, (1 if delta < 0 else 0) + n, delta)
        if result is None:
            return
        new_lines, _ = result
        shift = -(len(lo.text()) + 1) if delta < 0 else len(hi.text()) + 1
        anchor, pos = before.anchor() + shift, before.position() + shift
        cursor = QTextCursor(self.editor.textCursor())  # undo returns the cursor to where it was
        cursor.beginEditBlock()
        try:
            self._replace(lo, hi, new_lines, cursor)
        finally:
            cursor.endEditBlock()
        cursor.setPosition(anchor)
        cursor.setPosition(pos, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)

    def move_up(self) -> None:
        self._move(-1)

    def move_down(self) -> None:
        self._move(1)

    def delete_line(self) -> None:
        first, last = self._block_range()
        column = self.editor.textCursor().positionInBlock()
        cursor = QTextCursor(self.editor.textCursor())  # undo returns the cursor to where it was
        cursor.beginEditBlock()
        if last.next().isValid():
            cursor.setPosition(first.position())
            cursor.setPosition(last.next().position(), QTextCursor.MoveMode.KeepAnchor)
        elif first.previous().isValid():  # last line: take the newline before it instead
            cursor.setPosition(first.previous().position() + first.previous().length() - 1)
            cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        else:  # the only line
            cursor.setPosition(first.position())
            cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        cursor.endEditBlock()
        block = cursor.block()
        cursor.setPosition(block.position() + min(column, block.length() - 1))
        self.editor.setTextCursor(cursor)

    def enter(self) -> None:
        cursor = self.editor.textCursor()
        indent = editops.enter_indent(cursor.block().text(), cursor.positionInBlock())
        cursor.insertText("\n" + indent)
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()

    def home(self, extend: bool) -> None:
        cursor = self.editor.textCursor()
        block = cursor.block()
        column = editops.smart_home(block.text(), cursor.positionInBlock())
        mode = QTextCursor.MoveMode.KeepAnchor if extend else QTextCursor.MoveMode.MoveAnchor
        cursor.setPosition(block.position() + column, mode)
        self.editor.setTextCursor(cursor)
