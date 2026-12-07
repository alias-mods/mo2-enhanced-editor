"""QSyntaxHighlighter driven by the pure lexers in core.lexers."""
from __future__ import annotations

import logging

from PyQt6.QtCore import QCoreApplication, QEvent, QObject
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument, QTextFormat

from ..core.lexers import LEXERS, lex_plain
from ..core.model import to_utf16
from ..core.themes import Palette

log = logging.getLogger(__name__)


def char_formats(palette: Palette, base: QTextCharFormat | None = None) -> dict[str, QTextCharFormat]:
    """One format per token. With `base`, each starts from it (setFormat replaces, it does not merge, so a
    token keeps the base background only if its own format carries it)."""
    formats = {}
    for token, style in palette.tokens.items():
        f = QTextCharFormat(base) if base is not None else QTextCharFormat()
        f.setForeground(QColor(style.color))
        if style.bold:
            f.setFontWeight(QFont.Weight.Bold)
        if style.italic:
            f.setFontItalic(True)
        formats[token] = f
    return formats


def _utf16_len(text: str) -> int:
    return len(text) if text.isascii() else len(text.encode("utf-16-le")) // 2


class Highlighter(QSyntaxHighlighter):
    """Parented to its document, so Qt deletes it with the document. Never raises into Qt: a lexer error turns
    that line plain and is logged once.

    `set_base` gives every character a foreground/background first: used in MO2's own editor, whose stylesheet
    colours reach the text only through the highlighter we replace.

    `quiet`: a widget whose signals are held back while the whole document is re-highlighted. A QTextEdit emits
    textChanged when only formats change, and MO2's INI Editor counts that as an edit (tab marked unsaved, save
    prompt on close). Typing still emits it as usual."""

    def __init__(self, document: QTextDocument, language: str, palette: Palette, quiet: QObject | None = None):
        super().__init__(document)
        self._quiet = quiet
        self._language = language
        self._lexer = LEXERS.get(language, lex_plain)
        self._palette = palette
        self._base: QTextCharFormat | None = None
        self._formats = char_formats(palette)
        self._failed = False

    @property
    def language(self) -> str:
        return self._language

    def rehighlight(self) -> None:
        if self._quiet is None:
            super().rehighlight()
            return
        held = self._quiet.blockSignals(True)
        try:
            super().rehighlight()
        finally:
            self._quiet.blockSignals(held)

    def settle(self) -> None:
        """Runs the first highlighting pass now (Qt queues it when a document is set), so `quiet` covers it."""
        if self._quiet is None:
            return
        held = self._quiet.blockSignals(True)
        try:
            QCoreApplication.sendPostedEvents(self, QEvent.Type.MetaCall.value)
        finally:
            self._quiet.blockSignals(held)

    def set_language(self, language: str) -> None:
        if language != self._language:
            self._language = language
            self._lexer = LEXERS.get(language, lex_plain)
            self.rehighlight()

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self._formats = char_formats(palette, self._base)
        self.rehighlight()

    def set_base(self, foreground: QColor | None, background: QColor | None) -> None:
        base = QTextCharFormat()
        if foreground is not None and foreground.isValid():
            base.setForeground(foreground)
        if background is not None and background.isValid():
            base.setBackground(background)
        self._base = base if (base.hasProperty(QTextFormat.Property.ForegroundBrush)
                              or base.hasProperty(QTextFormat.Property.BackgroundBrush)) else None
        self._formats = char_formats(self._palette, self._base)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt name)
        state = max(self.previousBlockState(), 0)
        if self._base is not None and text:
            self.setFormat(0, _utf16_len(text), self._base)
        try:
            spans, end_state = self._lexer(text, state)
        except Exception:  # a lexer bug must not take MO2 down
            if not self._failed:
                self._failed = True
                log.exception(f"enhanced editor: {self._language} lexer failed on a line; showing it plain")
            spans, end_state = [], 0
        formats = self._formats
        for s in to_utf16(text, spans):
            f = formats.get(s.token)
            if f is not None:
                self.setFormat(s.start, s.length, f)
        self.setCurrentBlockState(end_state)
