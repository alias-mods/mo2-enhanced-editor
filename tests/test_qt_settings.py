"""The font setting (applied over a style's own font rules, live) and the settings dialog. Offscreen; needs PyQt6,
skipped without it."""
from __future__ import annotations

import os
import unittest

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QFontDatabase
    from PyQt6.QtWidgets import QApplication, QPlainTextEdit, QVBoxLayout, QWidget
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    from enhanced_editor.qt.codeview import CodeView
    from enhanced_editor.qt.fonts import BASE_PROPERTY, FontSpec, apply_font, font_rule, manager
    from enhanced_editor.qt.langbutton import LanguageButton
    from enhanced_editor.qt.settings_dialog import DEFAULTS, SettingsDialog


def _mono() -> str:
    families = [f for f in QFontDatabase.families() if QFontDatabase.isFixedPitch(f)]
    return "Courier New" if "Courier New" in families else families[0]


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class FontSpecTest(unittest.TestCase):
    def test_reads_and_clamps_the_settings(self):
        get = {"font_family": "  Consolas ", "font_size": "13"}.get
        self.assertEqual(FontSpec.from_settings(get), FontSpec("Consolas", 13))
        self.assertEqual(FontSpec.from_settings({"font_size": 2}.get), FontSpec("", 6))
        self.assertEqual(FontSpec.from_settings({"font_size": 99}.get), FontSpec("", 40))
        self.assertEqual(FontSpec.from_settings({"font_size": "big"}.get), FontSpec())
        self.assertTrue(FontSpec.from_settings({}.get).is_default())


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class FontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        manager().set_spec(FontSpec())
        self.window = QWidget()
        QVBoxLayout(self.window)

    def tearDown(self):
        manager().set_spec(FontSpec())
        self.app.setStyleSheet("")
        self.window.close()
        self.window.deleteLater()
        QApplication.processEvents()

    def view(self) -> CodeView:
        view = CodeView(self.window)
        self.window.layout().addWidget(view)
        self.window.show()
        view.ensurePolished()
        return view

    def test_defaults_leave_the_view_alone(self):
        view = self.view()
        self.assertEqual(view.styleSheet(), "")
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        self.assertEqual(view.font().family(), fixed)

    def test_the_font_wins_over_the_style_and_follows_changes(self):
        # MO2 styles often set a font for every widget
        self.app.setStyleSheet("* { font-family: Arial; font-size: 9px; }")
        view = self.view()
        self.assertNotEqual(view.font().pointSize(), 15)
        manager().set_spec(FontSpec(_mono(), 15))
        view.ensurePolished()
        QApplication.processEvents()
        self.assertEqual(view.font().family(), _mono())
        self.assertEqual(view.font().pointSize(), 15)
        self.assertAlmostEqual(view.tabStopDistance(), 4 * view.fontMetrics().horizontalAdvance(" "), places=3)
        # size alone keeps the family the view had
        manager().set_spec(FontSpec("", 11))
        QApplication.processEvents()
        self.assertEqual(view.font().pointSize(), 11)

    def test_back_to_defaults_restores_the_widgets_own_stylesheet(self):
        editor = QPlainTextEdit(self.window)
        editor.setStyleSheet("QPlainTextEdit { border: none; }")
        apply_font(editor, FontSpec("Consolas", 12))
        self.assertIn('font-family: "Consolas";', editor.styleSheet())
        self.assertIn("border: none", editor.styleSheet())
        apply_font(editor, FontSpec("", 14))   # replaces our rule, does not add a second
        self.assertEqual(editor.styleSheet().count("font-size"), 1)
        self.assertNotIn("Consolas", editor.styleSheet())
        apply_font(editor, FontSpec())
        self.assertEqual(editor.styleSheet(), "QPlainTextEdit { border: none; }")
        self.assertEqual(editor.property(BASE_PROPERTY), "QPlainTextEdit { border: none; }")

    def test_quotes_cannot_break_the_rule(self):
        rule = font_rule(QPlainTextEdit(), FontSpec('Evil"; color: red; x: "', 0))
        self.assertEqual(rule.count('"'), 2)

    def test_closed_views_are_forgotten(self):
        view = self.view()
        self.assertIn(view, manager().tracked())
        view.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        self.assertNotIn(id(view), manager()._tracked)   # dropped when it was destroyed
        manager().set_spec(FontSpec("", 12))   # must not touch the deleted view

    def test_mo2_editors_get_the_font_too(self):
        from enhanced_editor.core.detect import detect
        from enhanced_editor.hook import EditorHook
        from enhanced_editor.qt.keys import KeyConfig

        class TextEditor(QPlainTextEdit):
            pass

        editor = TextEditor(self.window)
        self.window.layout().addWidget(editor)
        self.window.show()
        hook = EditorHook(lambda p, t: (detect(t, p or ""),) * 2, lambda p, lang: None, lambda: "dark",
                          lambda: KeyConfig.from_settings(lambda k: None))
        hook.scan_all()
        QApplication.processEvents()
        self.assertEqual(editor.styleSheet(), "")          # defaults: MO2's font stays
        manager().set_spec(FontSpec("", 13))
        editor.ensurePolished()
        self.assertEqual(editor.font().pointSize(), 13)


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.stored = {"font_family": "", "font_size": 0, "theme": "dark", "wrap_lines": "true"}
        self.written = {}
        self.dialog = SettingsDialog(self.stored.get, self.written.__setitem__)

    def tearDown(self):
        self.dialog.deleteLater()
        QApplication.processEvents()

    def test_shows_the_current_settings(self):
        d = self.dialog
        self.assertEqual(d.family.currentData(), "")
        self.assertEqual(d.size.text(), "Default")
        self.assertEqual(d.theme.currentData(), "dark")
        self.assertTrue(d.wrap.isChecked())               # "true" from MO2's ini reads as on
        self.assertTrue(d.auto_indent.isChecked())         # not stored: the default
        self.assertEqual(d.changed(), {})

    def test_ok_writes_only_what_changed(self):
        d = self.dialog
        d.family.setCurrentIndex(d.family.findData(_mono()))
        d.size.stepUp()
        d.accept()
        self.assertEqual(self.written, {"font_family": _mono(), "font_size": 6})

    def test_cancel_writes_nothing(self):
        self.dialog.size.setValue(12)
        self.dialog.reject()
        self.assertEqual(self.written, {})

    def test_size_steps_skip_the_tiny_sizes(self):
        d = self.dialog
        d.size.stepUp()
        self.assertEqual(d.size.value(), 6)
        d.size.stepDown()
        self.assertEqual(d.size.value(), 0)

    def test_typing_a_size_is_taken_whole(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        d = self.dialog
        d.show()
        d.size.setFocus()
        d.size.selectAll()
        QTest.keyClicks(d.size, "14")
        QTest.keyClick(d.size, Qt.Key.Key_Return)
        self.assertEqual(d.size.value(), 14)
        d.size.selectAll()
        QTest.keyClicks(d.size, "3")
        QTest.keyClick(d.size, Qt.Key.Key_Return)
        self.assertEqual(d.size.value(), 6)    # too small: the smallest size
        d.close()

    def test_the_sample_shows_the_picked_font(self):
        d = self.dialog
        d.family.setCurrentIndex(d.family.findData(_mono()))
        d.size.setValue(17)
        d.sample.ensurePolished()
        self.assertEqual(d.sample.font().family(), _mono())
        self.assertEqual(d.sample.font().pointSize(), 17)
        self.assertNotIn(d.sample, manager().tracked())     # the sample follows the dialog, not the setting

    def test_a_font_that_is_not_installed_is_kept(self):
        dialog = SettingsDialog({"font_family": "No Such Font 123"}.get, self.written.__setitem__)
        self.assertEqual(dialog.family.currentData(), "No Such Font 123")
        self.assertIn("not installed", dialog.family.currentText())
        self.assertEqual(dialog.changed(), {})
        dialog.deleteLater()

    def test_all_fonts_lists_proportional_ones(self):
        d = self.dialog
        mono_count = d.family.count()
        d.all_fonts.setChecked(True)
        self.assertGreater(d.family.count(), mono_count)

    def test_restore_defaults_resets_the_current_tab_only(self):
        d = self.dialog
        d.size.setValue(20)
        d.auto_indent.setChecked(False)
        d.tabs.setCurrentIndex(0)
        d.defaults_button.click()
        self.assertEqual(d.size.value(), 0)
        self.assertEqual(d.theme.currentData(), "auto")
        self.assertFalse(d.auto_indent.isChecked())       # Editing tab: untouched
        d.tabs.setCurrentIndex(1)
        d.defaults_button.click()
        self.assertEqual(d.values(), DEFAULTS)

    def test_editor_switches_are_four_equal_checkboxes(self):
        d = SettingsDialog({"highlight_ini_editor": False}.get, self.written.__setitem__)
        boxes = d.editors
        self.assertEqual(list(boxes), ["highlight_preview", "highlight_mod_info_text", "highlight_mod_info_ini",
                                       "highlight_ini_editor"])
        self.assertTrue(all(box.isEnabled() for box in boxes.values()))
        self.assertFalse(boxes["highlight_ini_editor"].isChecked())
        self.assertTrue(boxes["highlight_preview"].isChecked())
        boxes["highlight_preview"].setChecked(False)
        boxes["highlight_mod_info_ini"].setChecked(False)
        d.accept()
        self.assertEqual(self.written, {"highlight_preview": False, "highlight_mod_info_ini": False})
        d.deleteLater()

    def test_plain_preview_is_read_only_text(self):
        from enhanced_editor.qt.preview import plain_preview
        view = plain_preview("[General]\nsLanguage=ENGLISH\n")
        self.assertTrue(view.isReadOnly())
        self.assertEqual(view.toPlainText(), "[General]\nsLanguage=ENGLISH\n")
        from enhanced_editor.qt.highlighter import Highlighter
        self.assertEqual(view.document().findChildren(Highlighter), [])
        view.deleteLater()

    def test_every_setting_is_on_the_page(self):
        from enhanced_editor.qt.keys import ACTIONS
        from enhanced_editor.qt.settings_dialog import DESCRIPTIONS
        self.assertEqual(set(self.dialog.values()), set(DEFAULTS))
        self.assertEqual(set(DESCRIPTIONS), set(DEFAULTS))
        self.assertTrue({f"key_{name}" for name in ACTIONS} <= set(DEFAULTS))
        for name, (default, _) in ACTIONS.items():
            self.assertEqual(DEFAULTS[f"key_{name}"], default)


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class ShortcutAndFileTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, stored):
        self.written = {}
        self.dialog = SettingsDialog(stored.get, self.written.__setitem__)
        return self.dialog

    def tearDown(self):
        self.dialog.deleteLater()
        QApplication.processEvents()

    def test_shortcuts_show_and_save(self):
        from PyQt6.QtGui import QKeySequence
        d = self.make({"key_duplicate": "Ctrl+Shift+D", "key_find": ""})
        self.assertEqual(d.shortcuts["key_duplicate"].text(), "Ctrl+Shift+D")
        self.assertEqual(d.shortcuts["key_find"].text(), "")          # turned off stays off
        self.assertEqual(d.shortcuts["key_indent"].text(), "Tab")     # not stored: the default
        d.shortcuts["key_go_to_line"].edit.setKeySequence(QKeySequence("Ctrl+L"))
        d.shortcuts["key_duplicate"].clear_button.click()
        d.accept()
        self.assertEqual(self.written, {"key_go_to_line": "Ctrl+L", "key_duplicate": ""})

    def test_keys_are_recorded_as_pressed_tab_included(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        d = self.make({})
        d.show()
        d.tabs.setCurrentIndex(2)
        for key, mods, name, expected in (
                (Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier, "key_indent", "Tab"),
                (Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier, "key_outdent", "Shift+Tab"),
                (Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier, "key_go_to_line", "Ctrl+L")):
            edit = d.shortcuts[name]
            edit.edit.clear()
            edit.edit.setFocus()
            QTest.keyClick(edit.edit, key, mods)
            self.assertEqual(edit.text(), expected)
            self.assertTrue(edit.edit.hasFocus() or not d.isActiveWindow())   # Tab did not move the focus
        QTest.keyClick(d.shortcuts["key_go_to_line"].edit, Qt.Key.Key_Backspace)
        self.assertEqual(d.shortcuts["key_go_to_line"].text(), "")
        QTest.keyClick(d.shortcuts["key_find"].edit, Qt.Key.Key_Control)   # a modifier alone records nothing
        self.assertEqual(d.shortcuts["key_find"].text(), "Ctrl+F")
        d.close()

    def test_a_shortcut_written_differently_is_not_rewritten(self):
        d = self.make({"key_duplicate": "ctrl+d"})
        self.assertEqual(d.changed(), {})

    def test_a_shortcut_used_twice_is_flagged(self):
        from PyQt6.QtGui import QKeySequence
        d = self.make({})
        self.assertFalse(d.shortcut_clashes())
        d.shortcuts["key_go_to_line"].edit.setKeySequence(QKeySequence("Ctrl+D"))
        self.assertTrue(d.shortcut_clashes())
        self.assertIn("Ctrl+D", d.shortcut_warning.text())
        d.shortcuts["key_go_to_line"].clear_button.click()
        self.assertFalse(d.shortcut_clashes())

    def test_pattern_rules_as_a_table(self):
        d = self.make({"pattern_rules": "*_DISTR.ini = spid ; *.cfg=ini"})
        self.assertEqual(d.rules.rules(), [("*_DISTR.ini", "spid"), ("*.cfg", "ini")])
        self.assertEqual(d.changed(), {})            # spaces only: not rewritten
        d.rules.add_row("*_FLM.ini", "spid")
        d.rules.add_row("", "ini")                   # an empty row is dropped
        d.rules.table.selectRow(1)
        d.rules.remove_selected()
        d.accept()
        self.assertEqual(self.written, {"pattern_rules": "*_DISTR.ini=spid;*_FLM.ini=spid"})

    def test_size_limit(self):
        d = self.make({"max_highlight_kb": 1024})
        d.max_kb.setValue(0)
        self.assertEqual(d.max_kb.text(), "No limit")
        d.accept()
        self.assertEqual(self.written, {"max_highlight_kb": 0})

    def test_file_types(self):
        d = self.make({})
        self.assertTrue(all(box.isChecked() for box in d.types.values()))   # all on by default
        d.types["txt"].setChecked(False)
        d.types["json"].setChecked(False)
        d.accept()
        self.assertEqual(self.written, {"preview_types_off": "txt,json"})
        d.deleteLater()
        d = self.make({"preview_types_off": " LOG , txt"})
        self.assertEqual([n for n, box in d.types.items() if not box.isChecked()], ["txt", "log"])
        self.assertEqual(d.changed(), {})            # written differently: not rewritten
        d.tabs.setCurrentIndex(3)
        d.restore_tab_defaults()
        self.assertEqual(d.changed(), {"preview_types_off": ""})


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class SettingsMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        LanguageButton.settings_opener = None

    def test_language_menu_opens_the_settings(self):
        self.assertIsNone(LanguageButton().settings_action)   # nothing to open without the plugin
        opened = []
        LanguageButton.settings_opener = opened.append
        window = QWidget()
        button = LanguageButton(window)
        button.settings_action.trigger()
        self.assertEqual(opened, [window])
        window.deleteLater()


if __name__ == "__main__":
    unittest.main()
