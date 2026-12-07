"""The edit window: the viewer made editable, over MO2's preview window.

A window of our own rather than editing inside the preview: MO2 closes or replaces the preview (Close,
Next / Previous) without asking, so unsaved edits would be lost there. Here closing asks first.

`saver` does the writing (the plugin's `Mo2Saver`, a fake in tests):
    save_in_place(target, text, parent) -> bool
    save_in_new_mod(target, text, parent) -> FileTarget | None
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QMessageBox, QVBoxLayout, QWidget

from ..core.detect import Detection
from ..core.saving import FileTarget
from .keys import KeyConfig
from .safe import safe
from .viewer import Viewer


class EditorDialog(QDialog):
    saved = pyqtSignal(str, str)   # (path, text now on disk) after a save where the file is

    def __init__(self, target: FileTarget, text: str, detection: Detection, auto: Detection, *, saver,
                 theme: str = "auto", wrap: bool = False, note: str = "", keys: KeyConfig | None = None,
                 on_language: Callable[[str | None], None] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.target, self.saver = target, saver
        self.viewer = Viewer(text, detection, auto, theme=theme, wrap=wrap, note=note, on_language=on_language,
                             keys=keys, editable=True,
                             on_save=self._save if target.writable else None,
                             on_save_new=self._save_new if target.relative else None, parent=self)
        self.viewer.modified_changed.connect(self.setWindowModified)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.viewer)
        self._update_title()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1000, 750)

    def _update_title(self) -> None:
        name = (self.target.relative or self.target.path or "").replace("\\", "/")
        where = f" — {self.target.owner}" if self.target.owner else ""
        lock = "" if self.target.writable else self.tr("  (read-only here: use Save in new mod)")
        self.setWindowTitle(self.tr("Edit {0}").format(name) + where + lock + " [*]")

    # ------------------------------------------------------------------ saving

    def _save(self, text: str) -> bool:
        if not self.saver.save_in_place(self.target, text, self):
            return False
        self.saved.emit(self.target.path or "", text)
        return True

    def _save_new(self, text: str) -> bool:
        target = self.saver.save_in_new_mod(self.target, text, self)
        if target is None:
            return False
        self.target = target   # from now on Save writes the new copy
        self.viewer.set_save_targets(self._save)
        self._update_title()
        return True

    def confirm_close(self) -> bool:
        """True when the window may close: nothing unsaved, or the user saved or discarded it."""
        if not self.viewer.is_modified():
            return True
        answer = QMessageBox.question(
            self, self.tr("Unsaved changes"),
            self.tr("Save your changes to {0}?").format((self.target.relative or "this file").replace("\\", "/")),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Discard:
            return True
        if answer == QMessageBox.StandardButton.Save:
            return bool(self.viewer.save() if self.target.writable else self.viewer.save_new())
        return False

    @safe
    def reject(self) -> None:  # Esc
        if self.confirm_close():
            self.viewer.view.document().setModified(False)
            super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            ok = self.confirm_close()
        except Exception:  # never trap the user in the window
            ok = True
        if ok:
            self.viewer.view.document().setModified(False)
            event.accept()
        else:
            event.ignore()
