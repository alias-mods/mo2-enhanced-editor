"""The editor font the user picked (settings `font_family`, `font_size`), applied to every view we draw and to
MO2's own editors we attach to.

MO2 styles set fonts in their stylesheet (`* { font-size: 12px; }` is common), and a stylesheet rule beats
`setFont`. A widget's own stylesheet beats the application's, so the font goes in as a rule on the widget itself,
after whatever stylesheet the widget already had. Only what the user set is written: with both settings at their
defaults nothing is touched, and our views keep the system's monospace font as before.

One `FontManager` per process (`manager()`): views register with `track`, and `set_spec` re-applies the font to
every view still open, so a change in the settings shows at once.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PyQt6 import sip
from PyQt6.QtCore import QObject
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

BASE_PROPERTY = "enhancedEditorBaseStyleSheet"   # the widget's stylesheet before we added the font rule
SIZE_RANGE = (6, 40)                              # points; 0 means the default


@dataclass(frozen=True)
class FontSpec:
    family: str = ""   # "" = the default (the system's monospace font in our views, MO2's in its editors)
    size: int = 0      # points, 0 = the default

    @classmethod
    def from_settings(cls, get: Callable[[str], object]) -> "FontSpec":
        family = str(get("font_family") or "").strip()
        try:
            size = int(float(get("font_size") or 0))
        except (TypeError, ValueError):
            size = 0
        if size:
            size = max(SIZE_RANGE[0], min(SIZE_RANGE[1], size))
        return cls(family, size)

    def is_default(self) -> bool:
        return not self.family and not self.size


def default_family() -> str:
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()


def monospace_families() -> list[str]:
    return [f for f in QFontDatabase.families() if QFontDatabase.isFixedPitch(f) and not f.startswith("@")]


def all_families() -> list[str]:
    return [f for f in QFontDatabase.families() if not f.startswith("@")]   # "@Name": vertical CJK variants


def font_rule(widget: QWidget, spec: FontSpec) -> str:
    """The stylesheet rule for `spec` ("" for the defaults)."""
    parts = []
    if spec.family:
        family = spec.family.replace("\\", "").replace('"', "")
        parts.append(f'font-family: "{family}";')
    if spec.size:
        parts.append(f"font-size: {spec.size}pt;")
    if not parts:
        return ""
    kind = "QPlainTextEdit" if isinstance(widget, QPlainTextEdit) else "QTextEdit"
    return f"{kind} {{ {' '.join(parts)} }}"


def apply_font(widget: QWidget, spec: FontSpec) -> None:
    """Puts `spec` on `widget`, replacing an earlier rule of ours and keeping the widget's own stylesheet."""
    base = widget.property(BASE_PROPERTY)
    if base is None:
        base = widget.styleSheet()
        widget.setProperty(BASE_PROPERTY, base)
    rule = font_rule(widget, spec)
    wanted = f"{base}\n{rule}".strip() if rule else base
    if widget.styleSheet() != wanted:
        widget.setStyleSheet(wanted)


class FontManager(QObject):
    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.spec = FontSpec()
        self._tracked: dict[int, QWidget] = {}

    def track(self, widget: QPlainTextEdit | QTextEdit) -> None:
        key = id(widget)
        if key in self._tracked:
            return
        self._tracked[key] = widget
        widget.destroyed.connect(lambda _obj=None, k=key: self._tracked.pop(k, None))
        apply_font(widget, self.spec)

    def untrack(self, widget: QWidget) -> None:
        self._tracked.pop(id(widget), None)

    def set_spec(self, spec: FontSpec) -> None:
        if spec == self.spec:
            return
        self.spec = spec
        for key, widget in list(self._tracked.items()):
            if sip.isdeleted(widget):
                self._tracked.pop(key, None)
                continue
            apply_font(widget, spec)

    def tracked(self) -> list[QWidget]:
        return [w for w in self._tracked.values() if not sip.isdeleted(w)]


_manager: FontManager | None = None


def manager() -> FontManager:
    global _manager
    if _manager is None or sip.isdeleted(_manager):
        _manager = FontManager()
    return _manager
