"""The settings page: font, colours and editing options in one dialog, with a sample that shows the result.

It writes the same plugin settings as Settings > Plugins > Enhanced Editor (where the shortcuts and the other
settings stay). `get(key)` reads a setting, `put(key, value)` writes one; only changed values are written.
No mobase here, so it can be tested without MO2.
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
                             QLabel, QSpinBox, QVBoxLayout, QWidget)

from ..core.themes import palette_for
from .codeview import CodeView
from .fonts import SIZE_RANGE, FontSpec, all_families, apply_font, default_family, monospace_families
from .highlighter import Highlighter
from .safe import safe

SAMPLE = """; Enhanced Editor sample
[Display]
fShadowDistance=8000.0   ; metres
bEnableImprovedSnow=0
sName="Lydia"

[Distribution]
Spell = 0x12FCD~Skyrim.esm|ActorTypeNPC
"""

class SizeBox(QSpinBox):
    """Points, 0 showing as "Default". The arrows step from Default straight to the smallest size and back, and
    a typed size counts once it is complete (Enter or leaving the field), so "14" never passes through 1."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setRange(0, SIZE_RANGE[1])
        self.setKeyboardTracking(False)

    def stepBy(self, steps: int) -> None:  # noqa: N802
        value = self.value()
        if value == 0 and steps > 0:
            self.setValue(SIZE_RANGE[0])
        elif value > 0 and value + steps < SIZE_RANGE[0]:
            self.setValue(0)
        else:
            super().stepBy(steps)


THEMES = [("auto", "Auto (follow the MO2 style)"), ("dark", "Dark"), ("light", "Light")]
INDENTS = [("auto", "Auto (what the file uses)"), ("tab", "Tab"), ("2", "2 spaces"), ("4", "4 spaces")]

# every setting this page edits, and its default (the same as the plugin's)
DEFAULTS: dict[str, object] = {
    "font_family": "",
    "font_size": 0,
    "theme": "auto",
    "wrap_lines": False,
    "indent": "auto",
    "auto_indent": True,
    "smart_home": True,
    "backup_on_save": False,
    "highlight_mo2_editors": True,
}


class SettingsDialog(QDialog):
    def __init__(self, get: Callable[[str], object], put: Callable[[str, object], None],
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Enhanced Editor settings"))
        self._put = put
        self._initial = {key: self._read(get, key) for key in DEFAULTS}

        # ---- font
        self.family = QComboBox(self)
        self.family.setMinimumContentsLength(24)
        self.all_fonts = QCheckBox(self.tr("Show all fonts"), self)
        self.all_fonts.setToolTip(self.tr("Not only the monospaced ones"))
        self.size = SizeBox(self)
        self.size.setSpecialValueText(self.tr("Default"))
        self.size.setSuffix(" pt")
        family_row = QHBoxLayout()
        family_row.addWidget(self.family, 1)
        family_row.addWidget(self.all_fonts)
        font_box = QGroupBox(self.tr("Font"), self)
        font_form = QFormLayout(font_box)
        font_form.addRow(self.tr("Family:"), family_row)
        font_form.addRow(self.tr("Size:"), self.size)
        font_note = QLabel(self.tr("Used in the preview, the compare view and MO2's own editors. Default keeps the "
                                   "font those views have now."), font_box)
        font_note.setWordWrap(True)
        font_form.addRow(font_note)

        # ---- colours and view
        self.theme = QComboBox(self)
        for value, label in THEMES:
            self.theme.addItem(self.tr(label), value)
        self.wrap = QCheckBox(self.tr("Wrap long lines by default"), self)
        look_box = QGroupBox(self.tr("Colours and view"), self)
        look_form = QFormLayout(look_box)
        look_form.addRow(self.tr("Colours:"), self.theme)
        look_form.addRow(self.wrap)

        # ---- editing
        self.indent = QComboBox(self)
        for value, label in INDENTS:
            self.indent.addItem(self.tr(label), value)
        self.auto_indent = QCheckBox(self.tr("Enter keeps the current line's indentation"), self)
        self.smart_home = QCheckBox(self.tr("Home goes to the first non-blank character, then to column 0"), self)
        self.backup = QCheckBox(self.tr("Keep the old file as <name>.bak when saving where it is"), self)
        self.mo2_editors = QCheckBox(self.tr("Also highlight MO2's own editors (Mod Info dialog, INI Editor; "
                                             "after a restart)"), self)
        edit_box = QGroupBox(self.tr("Editing"), self)
        edit_form = QFormLayout(edit_box)
        edit_form.addRow(self.tr("Indent with:"), self.indent)
        for box in (self.auto_indent, self.smart_home, self.backup, self.mo2_editors):
            edit_form.addRow(box)

        # ---- sample
        self.sample = CodeView(self, track_font=False)
        self.sample.setPlainText(SAMPLE)
        self.sample.setReadOnly(True)
        self.sample.setMinimumHeight(170)
        self.sample_highlighter = Highlighter(self.sample.document(), "ini", palette_for("dark"))

        more = QLabel(self.tr("Shortcuts and the other settings: Settings > Plugins > Enhanced Editor."), self)
        more.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.RestoreDefaults, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.defaults_button = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        self.defaults_button.clicked.connect(lambda _c=False: self.load(DEFAULTS))

        left = QVBoxLayout()
        left.addWidget(font_box)
        left.addWidget(look_box)
        left.addWidget(edit_box)
        left.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(left)
        layout.addWidget(QLabel(self.tr("Sample:"), self))
        layout.addWidget(self.sample, 1)
        layout.addWidget(more)
        layout.addWidget(buttons)

        self.load(self._initial)
        self.all_fonts.toggled.connect(self._fill_families)
        self.family.currentIndexChanged.connect(self._update_sample)
        self.size.valueChanged.connect(self._size_changed)
        self.theme.currentIndexChanged.connect(self._update_sample)
        self._update_sample()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(620, 720)

    @staticmethod
    def _read(get: Callable[[str], object], key: str) -> object:
        default = DEFAULTS[key]
        value = get(key)
        if value is None:
            return default
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "on")
        if isinstance(default, int):
            try:
                return int(float(value))
            except (TypeError, ValueError):
                return default
        return str(value)

    # ------------------------------------------------------------------ fields

    def load(self, values: dict[str, object]) -> None:
        """Shows `values` (the current settings, or the defaults) in the fields."""
        family = str(values["font_family"] or "")
        self.all_fonts.blockSignals(True)
        self.all_fonts.setChecked(bool(family) and family not in monospace_families())
        self.all_fonts.blockSignals(False)
        self._fill_families(selected=family)
        size = int(values["font_size"] or 0)
        self.size.setValue(size if size == 0 else max(SIZE_RANGE[0], size))
        self._pick(self.theme, str(values["theme"]))
        self.wrap.setChecked(bool(values["wrap_lines"]))
        self._pick(self.indent, str(values["indent"]))
        self.auto_indent.setChecked(bool(values["auto_indent"]))
        self.smart_home.setChecked(bool(values["smart_home"]))
        self.backup.setChecked(bool(values["backup_on_save"]))
        self.mo2_editors.setChecked(bool(values["highlight_mo2_editors"]))
        self._update_sample()

    @staticmethod
    def _pick(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def _fill_families(self, _checked: bool = False, selected: str | None = None) -> None:
        if selected is None:
            selected = self.family.currentData() or ""
        families = all_families() if self.all_fonts.isChecked() else monospace_families()
        self.family.blockSignals(True)
        self.family.clear()
        self.family.addItem(self.tr("Default ({0})").format(default_family()), "")
        for name in families:
            self.family.addItem(name, name)
        if selected and self.family.findData(selected) < 0:   # set on another PC, or the font was removed
            self.family.addItem(self.tr("{0} (not installed)").format(selected), selected)
        self._pick(self.family, selected)
        self.family.blockSignals(False)
        self._update_sample()

    @safe
    def _size_changed(self, value: int) -> None:
        if 0 < value < SIZE_RANGE[0]:   # typed 1 to 5: the smallest size
            self.size.setValue(SIZE_RANGE[0])   # comes back here with that
            return
        self._update_sample()

    def values(self) -> dict[str, object]:
        return {
            "font_family": self.family.currentData() or "",
            "font_size": self.size.value(),
            "theme": self.theme.currentData(),
            "wrap_lines": self.wrap.isChecked(),
            "indent": self.indent.currentData(),
            "auto_indent": self.auto_indent.isChecked(),
            "smart_home": self.smart_home.isChecked(),
            "backup_on_save": self.backup.isChecked(),
            "highlight_mo2_editors": self.mo2_editors.isChecked(),
        }

    def font_spec(self) -> FontSpec:
        v = self.values()
        return FontSpec(str(v["font_family"]), int(v["font_size"]))

    # ------------------------------------------------------------------ sample

    @safe
    def _update_sample(self, *_args) -> None:
        if not hasattr(self, "sample"):
            return
        apply_font(self.sample, self.font_spec())
        self.sample.ensurePolished()
        pal = self.sample.palette()
        bg, fg = pal.color(QPalette.ColorRole.Base), pal.color(QPalette.ColorRole.Text)
        palette = palette_for(str(self.theme.currentData() or "auto"), (bg.red(), bg.green(), bg.blue()))
        self.sample_highlighter.set_palette(palette)
        self.sample.apply_palette(palette, QColor(bg), QColor(fg))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_sample()   # the style's colours apply once shown

    # ------------------------------------------------------------------ saving

    def changed(self) -> dict[str, object]:
        return {k: v for k, v in self.values().items() if v != self._initial[k]}

    def accept(self) -> None:
        for key, value in self.changed().items():
            self._put(key, value)
        super().accept()


def open_settings(get: Callable[[str], object], put: Callable[[str, object], None],
                  parent: QWidget | None = None) -> bool:
    """Shows the dialog; True when the user pressed OK."""
    dialog = SettingsDialog(get, put, parent)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()
