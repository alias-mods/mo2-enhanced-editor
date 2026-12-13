"""What our preview plugin puts in MO2's preview window: the viewer, and the compare view in its place.

Everything happens inside that one window: Edit unlocks the viewer, Compare swaps it for the two panes (Back
returns). Unsaved text moves with the file between the two, so there is one copy of each edit.

MO2's preview window keeps one page per mod that has the file (Next / Previous flip between them and destroy
nothing), and closes through its Close button, Esc or the title bar. A `PreviewGuard` on the window catches
those three and asks before anything unsaved, on any page, is lost.

`saver` does the writing (the plugin's `Mo2Saver`, a stand-in in tests):
    save_in_place(target, text, parent) -> bool
    save_in_new_mod(target, text, parent) -> FileTarget | None
"""
from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PyQt6.QtWidgets import QAbstractButton, QMessageBox, QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget

from ..core.detect import Detection
from ..core.saving import FileTarget
from .diffview import DiffView
from .keys import KeyConfig
from .safe import safe
from .viewer import Viewer

log = logging.getLogger(__name__)
GUARD_NAME = "enhanced_editor_guard"
_CLICK_KEYS = {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter}


def plain_preview(text: str, parent: QWidget | None = None) -> QPlainTextEdit:
    """What the preview shows with the plugin's preview turned off (setting `highlight_preview`): the text as it
    is, read-only, like MO2's own Preview Base. No highlighting, Compare or Edit."""
    view = QPlainTextEdit(parent)
    view.setPlainText(text)
    view.setReadOnly(True)
    return view


class PreviewPanel(QWidget):
    """`compare` is (button text, factory): the factory builds the DiffView for this panel when first needed."""

    def __init__(self, text: str, detection: Detection, auto: Detection, *, target: FileTarget | None = None,
                 saver=None, theme: str = "auto", wrap: bool = False, note: str = "",
                 on_language: Callable[[str | None], None] | None = None, keys: KeyConfig | None = None,
                 compare: tuple[str, Callable[["PreviewPanel"], DiffView]] | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.target, self.saver = target, saver
        self._make_compare = compare[1] if compare else None
        self.diff: DiffView | None = None
        editable = target is not None and saver is not None
        self.viewer = Viewer(text, detection, auto, theme=theme, wrap=wrap, note=note, on_language=on_language,
                             keys=keys, compare=(compare[0], self.show_compare) if compare else None,
                             can_edit=editable and (target.writable or bool(target.relative)),
                             on_save=self._save if editable and target.writable else None,
                             on_save_new=self._save_new if editable and target.relative else None, parent=self)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.viewer)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.stack.currentWidget().sizeHint()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            PreviewGuard.attach(self.window(), self)
        except Exception:
            log.exception("enhanced editor: could not guard the preview window")

    # ------------------------------------------------------------------ switching

    def comparing(self) -> bool:
        return self.diff is not None and self.stack.currentWidget() is self.diff

    @safe
    def show_compare(self) -> None:
        if self._make_compare is None:
            return
        if self.diff is None:
            self.diff = self._make_compare(self)
            self.diff.saved.connect(self._diff_saved)
            self.stack.addWidget(self.diff)
        path = self.target.path if self.target else None
        if path and self.viewer.is_modified():
            self.diff.adopt(path, self.viewer.saved_text(), self.viewer.text())
            self.viewer.discard()   # the compare view holds the edit now
        self.stack.setCurrentWidget(self.diff)
        self._grow()
        self.diff.left.view.setFocus()

    @safe
    def show_view(self) -> None:
        if self.diff is not None and self.target is not None and self.target.path:
            back = self.diff.release(self.target.path)
            if back is not None:
                saved, current, dirty = back
                if dirty:
                    self.viewer.set_text(current, saved=saved)
                    self.viewer.set_editing(True)
                elif saved != self.viewer.text():
                    self.viewer.set_text(saved)
        self.stack.setCurrentWidget(self.viewer)
        self.viewer.view.setFocus()

    def _grow(self) -> None:
        """Two panes need room: makes a small preview window bigger (never smaller)."""
        window = self.window()
        screen = window.screen().availableGeometry() if window.screen() else None
        width, height = max(window.width(), 1300), max(window.height(), 800)
        if screen is not None:
            width, height = min(width, int(screen.width() * 0.95)), min(height, int(screen.height() * 0.9))
        if (width, height) != (window.width(), window.height()):
            window.resize(max(width, window.width()), max(height, window.height()))

    # ------------------------------------------------------------------ saving

    def _save(self, text: str) -> bool:
        if not self.saver.save_in_place(self.target, text, self):
            return False
        if self.diff is not None and self.target.path:
            self.diff.adopt(self.target.path, text, text)   # the compare view's copy is the saved one too
        return True

    def _save_new(self, text: str) -> bool:
        target = self.saver.save_in_new_mod(self.target, text, self)
        if target is None:
            return False
        self.target = target   # from now on Save writes the new copy
        self.viewer.set_save_targets(self._save)
        self.viewer.note.setText(self.tr("Saving to {0}").format(target.owner))
        self.viewer.note.show()
        return True

    @safe
    def _diff_saved(self, path: str, text: str) -> None:
        if self.target is not None and self.target.path and self.diff is not None \
                and self.diff.contender_for(path) is self.diff.contender_for(self.target.path):
            self.viewer.set_text(text)

    # ------------------------------------------------------------------ what the guard asks

    def unsaved(self) -> list[str]:
        names = []
        if self.viewer.is_modified():
            names.append(self.target.owner if self.target and self.target.owner else self.tr("this file"))
        if self.diff is not None:
            names += [c.name for c in self.diff.dirty() if c.name not in names]
        return names

    def save_all(self) -> bool:
        if self.viewer.is_modified() and not self.viewer.save_shortcut():
            return False
        return self.diff.save_dirty() if self.diff is not None else True

    def discard_all(self) -> None:
        if self.viewer.is_modified():
            self.viewer.discard()
        if self.diff is not None:
            self.diff.discard()


class PreviewGuard(QObject):
    """One per preview window: asks before it closes with unsaved edits in any of its panels."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setObjectName(GUARD_NAME)
        self.window = window
        self.panels: list[PreviewPanel] = []
        self.buttons: list[QAbstractButton] = []
        window.installEventFilter(self)
        for button in window.findChildren(QAbstractButton):
            text = button.text().replace("&", "").strip().lower()
            if button.objectName() == "closeButton" or text in ("close", "ok", "cancel"):
                button.installEventFilter(self)
                self.buttons.append(button)

    @classmethod
    def attach(cls, window: QWidget, panel: PreviewPanel) -> "PreviewGuard":
        guard = next((g for g in window.findChildren(QObject, GUARD_NAME) if isinstance(g, PreviewGuard)), None)
        if guard is None:
            guard = cls(window)
        if panel not in guard.panels:
            guard.panels.append(panel)
            panel.destroyed.connect(lambda _o=None, p=panel: guard._forget(p))
        return guard

    def _forget(self, panel: PreviewPanel) -> None:
        self.panels = [p for p in self.panels if p is not panel]

    def _live(self) -> list[PreviewPanel]:
        live = []
        for p in self.panels:
            try:
                p.objectName()
                live.append(p)
            except RuntimeError:   # deleted on the C++ side
                pass
        return live

    def unsaved(self) -> list[str]:
        names = []
        for p in self._live():
            names += p.unsaved()
        return names

    def may_close(self, can_cancel: bool = True) -> bool:
        names = self.unsaved()
        if not names:
            return True
        buttons = QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
        if can_cancel:
            buttons |= QMessageBox.StandardButton.Cancel
        answer = QMessageBox.question(
            self.window, self.tr("Unsaved changes"),
            self.tr("Save your changes before closing?\n\n{0}").format("\n".join(f"  {n}" for n in names)),
            buttons, QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            return all(p.save_all() for p in self._live())
        if answer == QMessageBox.StandardButton.Discard:
            for p in self._live():
                p.discard_all()
            return True
        return False

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        try:
            kind = event.type()
            if obj is self.window:
                if kind == QEvent.Type.Close and not self.may_close():
                    event.ignore()
                    return True
                if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape and not self.may_close():
                    return True
                if kind == QEvent.Type.Hide and not event.spontaneous() and self.unsaved():
                    self.may_close(can_cancel=False)   # some way out we did not catch: still offer to save
                return False
            if obj in self.buttons and self.unsaved():
                pressed = kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton
                keyed = kind == QEvent.Type.KeyPress and event.key() in _CLICK_KEYS
                if pressed or keyed:
                    if self.may_close():
                        QTimer.singleShot(0, obj.click)
                    return True
        except Exception:
            log.exception("enhanced editor: the unsaved-changes guard failed")
        return False
