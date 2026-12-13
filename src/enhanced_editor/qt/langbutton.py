"""The language button: shows the current mode ("INI (auto)") and opens a menu to override it. The menu ends
with "Enhanced Editor settings…" when the plugin has set `LanguageButton.settings_opener`."""
from __future__ import annotations

from typing import Callable, ClassVar

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QMenu, QToolButton, QWidget

from ..core.detect import Detection
from ..core.model import LANGUAGES
from .safe import safe

REASON_TEXT = {
    "manual": "",            # the user's own pick: no suffix
    "rule": " (rule)",
    "extension": " (auto)",
    "content": " (auto)",
    "default": " (auto)",
    "size": " (file too large)",
}


class LanguageButton(QToolButton):
    """Emits `picked` with the chosen language id, or None for "Auto"."""
    picked = pyqtSignal(object)
    # opens the settings dialog over the given window (set by the plugin; None in tests and stand-alone use)
    settings_opener: ClassVar[Callable[[QWidget], None] | None] = None

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolTip("Highlighting language. Pick one if the guess is wrong; it is remembered for this file.")
        self._menu = QMenu(self)
        self._group = QActionGroup(self._menu)
        self._group.setExclusive(True)
        self._auto = self._menu.addAction("Auto")
        self._auto.setCheckable(True)
        self._auto.setData(None)
        self._group.addAction(self._auto)
        self._menu.addSeparator()
        for lang, title in LANGUAGES.items():
            action = self._menu.addAction(title)
            action.setCheckable(True)
            action.setData(lang)
            self._group.addAction(action)
        self._group.triggered.connect(lambda action: self.picked.emit(action.data()))
        self.settings_action = None
        if LanguageButton.settings_opener is not None:
            self._menu.addSeparator()
            self.settings_action = self._menu.addAction("Enhanced Editor settings…")
            self.settings_action.triggered.connect(self._open_settings)
        self.setMenu(self._menu)

    @safe
    def _open_settings(self, _checked: bool = False) -> None:
        opener = LanguageButton.settings_opener
        if opener is not None:
            opener(self.window())

    def show_state(self, current: Detection, auto: Detection) -> None:
        """`current` is what is applied, `auto` what detection alone would pick."""
        self._auto.setText(f"Auto ({LANGUAGES[auto.language]})")
        wanted = current.language if current.reason == "manual" else None
        for action in self._group.actions():
            action.setChecked(action.data() == wanted)
        self.setText(LANGUAGES[current.language] + REASON_TEXT.get(current.reason, ""))
