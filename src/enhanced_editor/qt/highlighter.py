"""QSyntaxHighlighter driven by the pure lexers in core.lexers."""
from __future__ import annotations

import logging

from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from ..core.lexers import LEXERS, lex_plain
from ..core.model import to_utf16
from ..core.themes import Palette

log = logging.getLogger(__name__)


def char_formats(palette: Palette) -> dict[str, QTextCharFormat]:
    formats = {}
    for token, style in palette.tokens.items():
        f = QTextCharFormat()
        f.setForeground(QColor(style.color))
        if style.bold:
            f.setFontWeight(QFont.Weight.Bold)
        if style.italic:
            f.setFontItalic(True)
        formats[token] = f
    return formats


class Highlighter(QSyntaxHighlighter):
    """Parented to its document, so Qt deletes it with the document. Never raises into Qt: a lexer error turns
    that line plain and is logged once."""

    def __init__(self, document: QTextDocument, language: str, palette: Palette):
        super().__init__(document)
        self._language = language
        self._lexer = LEXERS.get(language, lex_plain)
        self._formats = char_formats(palette)
        self._failed = False

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> None:
        if language != self._language:
            self._language = language
            self._lexer = LEXERS.get(language, lex_plain)
            self.rehighlight()

    def set_palette(self, palette: Palette) -> None:
        self._formats = char_formats(palette)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt name)
        state = max(self.previousBlockState(), 0)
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
