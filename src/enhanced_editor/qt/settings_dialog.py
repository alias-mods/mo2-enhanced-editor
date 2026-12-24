"""The settings page: every setting of the plugin in one dialog, on four tabs (Appearance with a live sample,
Editing, Shortcuts, Files).

It reads and writes the plugin settings MO2 keeps (Settings > Plugins > Enhanced Editor shows the same values).
`get(key)` reads a setting, `put(key, value)` writes one; only changed values are written, and a value that only
reads differently ("ctrl+d" for "Ctrl+D", spaces in the pattern rules) is not rewritten. No mobase here, so it can
be tested without MO2.
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QKeySequence, QPalette
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                             QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QSpinBox, QTableWidget,
                             QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from ..core.detect import DEFAULT_RULES_TEXT, parse_rules
from ..core.filetypes import FILE_TYPES, types_off
from ..core.model import LANGUAGES
from ..core.themes import palette_for
from .codeview import CodeView
from .fonts import SIZE_RANGE, FontSpec, all_families, apply_font, default_family, monospace_families
from .highlighter import Highlighter
from .keys import EDIT_ACTIONS, FILE_ACTIONS, NAV_ACTIONS, event_keys, parse_keys
from .safe import safe

SAMPLE = """; Enhanced Editor sample
[Display]
fShadowDistance=8000.0   ; metres
bEnableImprovedSnow=0
sName="Lydia"

[Distribution]
Spell = 0x12FCD~Skyrim.esm|ActorTypeNPC
"""

THEMES = [("auto", "Auto (follow the MO2 style)"), ("dark", "Dark"), ("light", "Light")]
INDENTS = [("auto", "Auto (what the file uses)"), ("tab", "Tab"), ("2", "2 spaces"), ("4", "4 spaces")]
SHORTCUT_GROUPS = [("Editing", EDIT_ACTIONS), ("Find and go to", NAV_ACTIONS), ("Files", FILE_ACTIONS)]
KB_MAX = 1024 * 1024

# every setting, its default and its text in MO2's own list (Settings > Plugins); plugin.py builds that list here
DEFAULTS: dict[str, object] = {
    "font_family": "",
    "font_size": 0,
    "theme": "auto",
    "wrap_lines": False,
    "indent": "auto",
    "auto_indent": True,
    "smart_home": True,
    "backup_on_save": False,
    "highlight_preview": True,
    "highlight_mod_info_text": True,
    "highlight_mod_info_ini": True,
    "highlight_ini_editor": True,
    **{f"key_{name}": default for groups in SHORTCUT_GROUPS for name, (default, _) in groups[1].items()},
    "max_highlight_kb": 1024,
    "pattern_rules": DEFAULT_RULES_TEXT,
    "preview_types_off": "",
}
DESCRIPTIONS: dict[str, str] = {
    "font_family": "Editor font (empty: the system's monospace font in the preview, MO2's own font in its "
                   "editors).",
    "font_size": "Editor font size in points (0: the default).",
    "theme": "Colours: auto (follow the MO2 style), light or dark.",
    "wrap_lines": "Wrap long lines by default.",
    "indent": "Indent with: auto (what the file already uses), tab, 2 or 4 (spaces).",
    "auto_indent": "Enter keeps the current line's indentation.",
    "smart_home": "Home goes to the first non-blank character, then to column 0.",
    "backup_on_save": "When saving a file where it is, keep the old one as <name>.bak next to it.",
    "highlight_preview": "Work in the preview window (Data tab, Conflicts tab, archives). Off: a plain text view.",
    "highlight_mod_info_text": "Work in the Mod Info dialog's Text Files tab. Off: MO2's own editor.",
    "highlight_mod_info_ini": "Work in the Mod Info dialog's INI Files tab. Off: MO2's own editor.",
    "highlight_ini_editor": "Work in Tools > INI Editor (when its own 'external' setting is off). Off: MO2's own "
                            "editor.",
    **{f"key_{name}": f"Shortcut: {label}. Empty turns it off."
       for groups in SHORTCUT_GROUPS for name, (_, label) in groups[1].items()},
    "max_highlight_kb": "Files larger than this (KB) open as plain text, unless you pick a language for them. "
                        "0: no limit.",
    "pattern_rules": "File name patterns that force a language, as pattern=language separated by ; (languages: "
                     "json, toml, ini, spid, papyrus, log, plain).",
    "preview_types_off": "File types the preview window leaves to MO2, separated by commas (types: "
                         f"{', '.join(FILE_TYPES)}). Empty: Enhanced Editor opens them all.",
}
assert DEFAULTS.keys() == DESCRIPTIONS.keys()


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


class KeyRecorder(QLineEdit):
    """Records one key combination as it is pressed, Tab and Shift+Tab included (Qt's QKeySequenceEdit lets plain
    Tab move the focus, and Tab is the indent key). Backspace or Delete alone empties it; Esc is left to the
    dialog."""

    keySequenceChanged = pyqtSignal(QKeySequence)  # noqa: N815 (QKeySequenceEdit's name)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setPlaceholderText(self.tr("Press keys"))
        self._seq = QKeySequence()

    def keySequence(self) -> QKeySequence:  # noqa: N802
        return self._seq

    def setKeySequence(self, seq: QKeySequence) -> None:  # noqa: N802
        self._seq = QKeySequence(seq)
        self.setText(self._seq.toString(QKeySequence.SequenceFormat.NativeText))
        self.keySequenceChanged.emit(self._seq)

    def clear(self) -> None:
        self.setKeySequence(QKeySequence())

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride:   # MO2's and the dialog's shortcuts must not fire
            if event.key() != Qt.Key.Key_Escape:
                event.accept()
                return True
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.keyPressEvent(event)   # not focus navigation: Tab is a key worth binding
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key, mods = event.key(), event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key == Qt.Key.Key_Escape:
            event.ignore()
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not mods:
            self.clear()
            return
        found = event_keys(event)
        if found:
            self.setKeySequence(found[0])


class ShortcutEdit(QWidget):
    """One key combination (MO2's editors read one, no chords), with a button that clears it (turns it off)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.edit = KeyRecorder(self)
        self.clear_button = QToolButton(self)
        self.clear_button.setText("×")
        self.clear_button.setToolTip(self.tr("No shortcut (turns this action off)"))
        self.clear_button.clicked.connect(lambda _c=False: self.edit.clear())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.clear_button)

    def text(self) -> str:
        seq = self.edit.keySequence()
        if seq.isEmpty():
            return ""
        return QKeySequence(seq[0]).toString(QKeySequence.SequenceFormat.PortableText)

    def set_text(self, text: str) -> None:
        seq = parse_keys(text)
        self.edit.setKeySequence(seq if seq is not None else QKeySequence())


class RulesTable(QWidget):
    """The pattern rules as rows of (file name pattern, language)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.table = QTableWidget(0, 2, self)
        self.table.setHorizontalHeaderLabels([self.tr("File name pattern"), self.tr("Language")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.add_button = QToolButton(self)
        self.add_button.setText(self.tr("Add"))
        self.add_button.clicked.connect(lambda _c=False: self.add_row("", "ini", edit=True))
        self.remove_button = QToolButton(self)
        self.remove_button.setText(self.tr("Remove"))
        self.remove_button.clicked.connect(lambda _c=False: self.remove_selected())
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

    def add_row(self, pattern: str, language: str, edit: bool = False) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(pattern))
        combo = QComboBox(self.table)
        for lang, title in LANGUAGES.items():
            combo.addItem(title, lang)
        combo.setCurrentIndex(max(0, combo.findData(language)))
        self.table.setCellWidget(row, 1, combo)
        if edit:
            self.table.setCurrentCell(row, 0)
            self.table.editItem(self.table.item(row, 0))

    def remove_selected(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()} or {self.table.currentRow()},
                          reverse=True):
            if row >= 0:
                self.table.removeRow(row)

    def set_rules(self, text: str) -> None:
        self.table.setRowCount(0)
        for pattern, language in parse_rules(text):
            self.add_row(pattern, language)

    def rules(self) -> list[tuple[str, str]]:
        out = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            pattern = item.text().strip() if item is not None else ""
            if pattern and "=" not in pattern and ";" not in pattern:   # those would break the stored form
                out.append((pattern, self.table.cellWidget(row, 1).currentData()))
        return out


class SettingsDialog(QDialog):
    def __init__(self, get: Callable[[str], object], put: Callable[[str, object], None],
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Enhanced Editor settings"))
        self._put = put
        self._initial = {key: self._read(get, key) for key in DEFAULTS}

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._appearance_tab(), self.tr("Appearance"))
        self.tabs.addTab(self._editing_tab(), self.tr("Editing"))
        self.tabs.addTab(self._shortcuts_tab(), self.tr("Shortcuts"))
        self.tabs.addTab(self._files_tab(), self.tr("Files"))

        more = QLabel(self.tr("The same settings are listed in Settings > Plugins > Enhanced Editor."), self)
        more.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.RestoreDefaults, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.defaults_button = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        self.defaults_button.setToolTip(self.tr("Puts the settings on this tab back to their defaults"))
        self.defaults_button.clicked.connect(lambda _c=False: self.restore_tab_defaults())

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(more)
        layout.addWidget(buttons)

        self.load(self._initial)
        self.all_fonts.toggled.connect(self._fill_families)
        self.family.currentIndexChanged.connect(self._update_sample)
        self.size.valueChanged.connect(self._size_changed)
        self.theme.currentIndexChanged.connect(self._update_sample)
        for edit in self.shortcuts.values():
            edit.edit.keySequenceChanged.connect(self._check_shortcuts)
            edit.clear_button.clicked.connect(self._check_shortcuts)
        self._update_sample()
        self._check_shortcuts()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(640, 660)

    # ------------------------------------------------------------------ tabs

    def _appearance_tab(self) -> QWidget:
        page = QWidget(self)
        self.family = QComboBox(page)
        self.family.setMinimumContentsLength(24)
        self.all_fonts = QCheckBox(self.tr("Show all fonts"), page)
        self.all_fonts.setToolTip(self.tr("Not only the monospaced ones"))
        self.size = SizeBox(page)
        self.size.setSpecialValueText(self.tr("Default"))
        self.size.setSuffix(" pt")
        family_row = QHBoxLayout()
        family_row.addWidget(self.family, 1)
        family_row.addWidget(self.all_fonts)
        font_box = QGroupBox(self.tr("Font"), page)
        font_form = QFormLayout(font_box)
        font_form.addRow(self.tr("Family:"), family_row)
        font_form.addRow(self.tr("Size:"), self.size)
        font_note = QLabel(self.tr("Used in the preview, the compare view and MO2's own editors. Default keeps the "
                                   "font those views have now."), font_box)
        font_note.setWordWrap(True)
        font_form.addRow(font_note)

        self.theme = QComboBox(page)
        for value, label in THEMES:
            self.theme.addItem(self.tr(label), value)
        self.wrap = QCheckBox(self.tr("Wrap long lines by default"), page)
        look_box = QGroupBox(self.tr("Colours and view"), page)
        look_form = QFormLayout(look_box)
        look_form.addRow(self.tr("Colours:"), self.theme)
        look_form.addRow(self.wrap)

        self.sample = CodeView(page, track_font=False)
        self.sample.setPlainText(SAMPLE)
        self.sample.setReadOnly(True)
        self.sample.setMinimumHeight(150)
        self.sample_highlighter = Highlighter(self.sample.document(), "ini", palette_for("dark"))

        layout = QVBoxLayout(page)
        layout.addWidget(font_box)
        layout.addWidget(look_box)
        layout.addWidget(QLabel(self.tr("Sample:"), page))
        layout.addWidget(self.sample, 1)
        return page

    def _editing_tab(self) -> QWidget:
        page = QWidget(self)
        self.indent = QComboBox(page)
        for value, label in INDENTS:
            self.indent.addItem(self.tr(label), value)
        self.auto_indent = QCheckBox(self.tr("Enter keeps the current line's indentation"), page)
        self.smart_home = QCheckBox(self.tr("Home goes to the first non-blank character, then to column 0"), page)
        typing = QGroupBox(self.tr("Typing"), page)
        typing_form = QFormLayout(typing)
        typing_form.addRow(self.tr("Indent with:"), self.indent)
        typing_form.addRow(self.auto_indent)
        typing_form.addRow(self.smart_home)

        self.backup = QCheckBox(self.tr("Keep the old file as <name>.bak when saving where it is"), page)
        saving = QGroupBox(self.tr("Saving"), page)
        QVBoxLayout(saving).addWidget(self.backup)

        self.editors = {
            "highlight_preview": QCheckBox(self.tr("Preview window (Data tab, Conflicts tab, archives)"), page),
            "highlight_mod_info_text": QCheckBox(self.tr("Mod Info dialog: Text Files tab"), page),
            "highlight_mod_info_ini": QCheckBox(self.tr("Mod Info dialog: INI Files tab"), page),
            "highlight_ini_editor": QCheckBox(self.tr("Tools > INI Editor"), page),
        }
        self.editors["highlight_preview"].setToolTip(self.tr(
            "Off: the preview shows the file as plain text, without Compare and Edit"))
        self.editors["highlight_ini_editor"].setToolTip(self.tr(
            "Only when the INI Editor's own setting to open files in an external editor is off"))
        editors_note = QLabel(self.tr("Turned off, the preview shows plain text and MO2's editors stay as MO2 made "
                                      "them. Applies to what you open from now on."), page)
        editors_note.setWordWrap(True)
        editors = QGroupBox(self.tr("Editors"), page)
        editors_layout = QVBoxLayout(editors)
        for box in self.editors.values():
            editors_layout.addWidget(box)
        editors_layout.addWidget(editors_note)

        layout = QVBoxLayout(page)
        layout.addWidget(typing)
        layout.addWidget(saving)
        layout.addWidget(editors)
        layout.addStretch(1)
        return page

    def _shortcuts_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self.shortcuts: dict[str, ShortcutEdit] = {}
        for title, actions in SHORTCUT_GROUPS:
            box = QGroupBox(self.tr(title), page)
            form = QFormLayout(box)
            for name, (_, label) in actions.items():
                edit = ShortcutEdit(box)
                self.shortcuts[f"key_{name}"] = edit
                form.addRow(self.tr(label) + ":", edit)
            layout.addWidget(box)
        self.shortcut_warning = QLabel(page)
        self.shortcut_warning.setWordWrap(True)
        self.shortcut_warning.setStyleSheet("color: #E5A50A;")
        self.shortcut_warning.hide()
        note = QLabel(self.tr("Click a field and press the keys; Backspace empties it. On layouts where / needs "
                              "Shift (QWERTZ), Ctrl+Shift+7 also counts as Ctrl+/."), page)
        note.setWordWrap(True)
        layout.addWidget(self.shortcut_warning)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _files_tab(self) -> QWidget:
        page = QWidget(self)
        self.max_kb = QSpinBox(page)
        self.max_kb.setRange(0, KB_MAX)
        self.max_kb.setSingleStep(256)
        self.max_kb.setSuffix(" KB")
        self.max_kb.setSpecialValueText(self.tr("No limit"))
        self.max_kb.setKeyboardTracking(False)
        size_box = QGroupBox(self.tr("Large files"), page)
        size_form = QFormLayout(size_box)
        size_form.addRow(self.tr("Highlight files up to:"), self.max_kb)
        size_note = QLabel(self.tr("Larger files open as plain text, unless you pick a language for them."), page)
        size_note.setWordWrap(True)
        size_form.addRow(size_note)

        self.rules = RulesTable(page)
        rules_box = QGroupBox(self.tr("Language by file name"), page)
        rules_layout = QVBoxLayout(rules_box)
        rules_note = QLabel(self.tr("These patterns win over detection. * matches anything, ? one character."), page)
        rules_note.setWordWrap(True)
        rules_layout.addWidget(rules_note)
        rules_layout.addWidget(self.rules, 1)

        self.types = {name: QCheckBox("." + name, page) for name in FILE_TYPES}
        types_box = QGroupBox(self.tr("File types in the preview window"), page)
        types_layout = QVBoxLayout(types_box)
        types_row = QHBoxLayout()
        for name, box in self.types.items():
            if len(FILE_TYPES[name]) > 1:
                box.setToolTip(", ".join("." + e for e in FILE_TYPES[name]))
            types_row.addWidget(box)
        types_row.addStretch(1)
        types_layout.addLayout(types_row)
        types_note = QLabel(self.tr("Enhanced Editor opens the ticked types. The others are left to MO2's own "
                                    "preview, which has none for .toml and may need a restart to pick them up."), page)
        types_note.setWordWrap(True)
        types_layout.addWidget(types_note)

        layout = QVBoxLayout(page)
        layout.addWidget(types_box)
        layout.addWidget(size_box)
        layout.addWidget(rules_box, 1)
        return page

    # ------------------------------------------------------------------ reading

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

    def load(self, values: dict[str, object], keys=None) -> None:
        """Shows `values` (the current settings, or the defaults) in the fields; only `keys` when given."""
        def want(key: str) -> bool:
            return keys is None or key in keys

        if want("font_family"):
            family = str(values["font_family"] or "")
            self.all_fonts.blockSignals(True)
            self.all_fonts.setChecked(bool(family) and family not in monospace_families())
            self.all_fonts.blockSignals(False)
            self._fill_families(selected=family)
        if want("font_size"):
            size = int(values["font_size"] or 0)
            self.size.setValue(size if size == 0 else max(SIZE_RANGE[0], size))
        if want("theme"):
            self._pick(self.theme, str(values["theme"]))
        if want("wrap_lines"):
            self.wrap.setChecked(bool(values["wrap_lines"]))
        if want("indent"):
            self._pick(self.indent, str(values["indent"]))
        for key, box in (("auto_indent", self.auto_indent), ("smart_home", self.smart_home),
                         ("backup_on_save", self.backup),
                         *self.editors.items()):
            if want(key):
                box.setChecked(bool(values[key]))
        for key, edit in self.shortcuts.items():
            if want(key):
                edit.set_text(str(values[key]))
        if want("max_highlight_kb"):
            self.max_kb.setValue(max(0, min(KB_MAX, int(values["max_highlight_kb"] or 0))))
        if want("preview_types_off"):
            off = types_off(str(values["preview_types_off"]))
            for name, box in self.types.items():
                box.setChecked(name not in off)
        if want("pattern_rules"):
            self.rules.set_rules(str(values["pattern_rules"]))
        self._update_sample()
        self._check_shortcuts()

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

    # ------------------------------------------------------------------ values

    def values(self) -> dict[str, object]:
        out: dict[str, object] = {
            "font_family": self.family.currentData() or "",
            "font_size": self.size.value(),
            "theme": self.theme.currentData(),
            "wrap_lines": self.wrap.isChecked(),
            "indent": self.indent.currentData(),
            "auto_indent": self.auto_indent.isChecked(),
            "smart_home": self.smart_home.isChecked(),
            "backup_on_save": self.backup.isChecked(),
            **{key: box.isChecked() for key, box in self.editors.items()},
            "max_highlight_kb": self.max_kb.value(),
        }
        for key, edit in self.shortcuts.items():
            text = edit.text()
            before = str(self._initial[key])
            same = (parse_keys(before) or QKeySequence()) == (parse_keys(text) or QKeySequence())
            out[key] = before if same else text      # "ctrl+d" stays as written when it still means Ctrl+D
        off = [name for name, box in self.types.items() if not box.isChecked()]
        before = str(self._initial["preview_types_off"])
        out["preview_types_off"] = before if types_off(before) == off else ",".join(off)
        rules = self.rules.rules()
        before = str(self._initial["pattern_rules"])
        out["pattern_rules"] = before if parse_rules(before) == rules else ";".join(f"{p}={lang}"
                                                                                    for p, lang in rules)
        return {key: out[key] for key in DEFAULTS}

    def font_spec(self) -> FontSpec:
        return FontSpec(str(self.family.currentData() or ""), self.size.value())

    def changed(self) -> dict[str, object]:
        return {k: v for k, v in self.values().items() if v != self._initial[k]}

    def restore_tab_defaults(self) -> None:
        page = self.tabs.currentIndex()
        keys = {
            0: {"font_family", "font_size", "theme", "wrap_lines"},
            1: {"indent", "auto_indent", "smart_home", "backup_on_save", *self.editors},
            2: set(self.shortcuts),
            3: {"max_highlight_kb", "pattern_rules", "preview_types_off"},
        }[page]
        self.load(DEFAULTS, keys)

    # ------------------------------------------------------------------ shortcuts

    @safe
    def _check_shortcuts(self, *_args) -> None:
        if not hasattr(self, "shortcut_warning"):
            return
        labels = {f"key_{n}": label for _, actions in SHORTCUT_GROUPS for n, (_, label) in actions.items()}
        used: dict[str, list[str]] = {}
        for key, edit in self.shortcuts.items():
            if edit.text():
                used.setdefault(edit.text(), []).append(labels[key])
        clashes = [f"{keys}: {', '.join(names)}" for keys, names in used.items() if len(names) > 1]
        self.shortcut_warning.setText(self.tr("Used twice: ") + "; ".join(clashes))
        self.shortcut_warning.setVisible(bool(clashes))

    def shortcut_clashes(self) -> bool:
        return not self.shortcut_warning.isHidden()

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
