"""Shortcuts and find, driven through real Qt key events on a plain QPlainTextEdit (MO2's editor is one too).

Needs PyQt6 (`pip install PyQt6` in a dev environment); skipped without it. Runs offscreen.
"""
import os
import unittest

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QTextCursor
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QPlainTextEdit, QVBoxLayout, QWidget
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    from enhanced_editor.qt.finder import Finder
    from enhanced_editor.qt.keys import ACTIONS, KeyConfig, KeyHandler, parse_keys

    M = Qt.KeyboardModifier


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class KeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.editor = QPlainTextEdit(self.window)
        QVBoxLayout(self.window).addWidget(self.editor)
        self.language = "ini"
        self.navigated = []
        config = KeyConfig.from_settings(lambda key: {"auto_indent": True, "smart_home": True}.get(key))
        self.handler = KeyHandler(self.editor, config, lambda: self.language, self.navigated.append)
        self.window.show()
        self.editor.setFocus()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()

    # helpers
    def load(self, text, line=0, col=0):
        self.editor.setPlainText(text)
        self.place(line, col)

    def place(self, line, col=0):
        block = self.editor.document().findBlockByNumber(line)
        cursor = self.editor.textCursor()
        cursor.setPosition(block.position() + col)
        self.editor.setTextCursor(cursor)

    def select_lines(self, first, last, end_col=None):
        doc = self.editor.document()
        a, b = doc.findBlockByNumber(first), doc.findBlockByNumber(last)
        cursor = self.editor.textCursor()
        cursor.setPosition(a.position())
        cursor.setPosition(b.position() + (len(b.text()) if end_col is None else end_col),
                           QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)

    def key(self, key, mods=None):
        QTest.keyClick(self.editor, key, M.NoModifier if mods is None else mods)

    def text(self):
        return self.editor.toPlainText()

    def cursor_at(self):
        c = self.editor.textCursor()
        return c.blockNumber(), c.positionInBlock()

    # bindings
    def test_every_default_binding_parses(self):
        for name, (default, _) in ACTIONS.items():
            self.assertIsNotNone(parse_keys(default), name)
        self.assertIsNone(parse_keys(""))
        self.assertIsNone(parse_keys("Ctrl+K, Ctrl+C"))  # chords are not supported

    def test_rebinding_and_turning_off(self):
        config = KeyConfig.from_settings(lambda k: {"key_toggle_comment": "Ctrl+;", "key_duplicate": ""}.get(k))
        self.assertIn("toggle_comment", config.bindings)
        self.assertEqual(config.bindings["toggle_comment"].toString(), "Ctrl+;")
        self.assertNotIn("duplicate", config.bindings)

    # editing
    def test_toggle_comment_on_the_current_line_keeps_the_cursor(self):
        self.load("[General]\nbEnabled=1\nfScale=1.5", 1, 3)
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), "[General]\n;bEnabled=1\nfScale=1.5")
        self.assertEqual(self.cursor_at(), (1, 4))
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), "[General]\nbEnabled=1\nfScale=1.5")

    def test_toggle_comment_on_a_selection_is_one_undo_step(self):
        self.load("[General]\nbEnabled=1\nfScale=1.5")
        self.select_lines(1, 2)
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), "[General]\n;bEnabled=1\n;fScale=1.5")
        self.editor.undo()
        self.assertEqual(self.text(), "[General]\nbEnabled=1\nfScale=1.5")

    def test_undo_puts_the_cursor_back_where_it_was(self):
        # found in MO2: undo after Ctrl+/ jumped to the top, so the next Alt+Down moved the first line
        for keys in ((Qt.Key.Key_Slash, M.ControlModifier), (Qt.Key.Key_Down, M.AltModifier),
                     (Qt.Key.Key_K, M.ControlModifier | M.ShiftModifier), (Qt.Key.Key_Backtab, M.ShiftModifier)):
            self.load("[S]\n\n;c\n    k=1\nx=2", 2, 1)
            self.key(*keys)
            self.editor.undo()
            self.assertEqual(self.cursor_at()[0], 2, keys)

    def test_selection_ending_at_column_zero_leaves_that_line(self):
        self.load("a=1\nb=2\nc=3")
        self.select_lines(0, 1, end_col=0)
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), ";a=1\nb=2\nc=3")

    def test_toml_and_json_comments(self):
        self.language = "toml"
        self.load("a = 1")
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), "# a = 1")
        self.language = "json"
        self.load('{"a": 1}')
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(self.text(), '{"a": 1}')  # JSON has no comments to write

    def test_tab_and_shift_tab(self):
        self.load("[S]\na=1\nb=2", 1, 0)
        self.key(Qt.Key.Key_Tab)
        self.assertEqual(self.text(), "[S]\n    a=1\nb=2")
        self.select_lines(1, 2)
        self.key(Qt.Key.Key_Tab)
        self.assertEqual(self.text(), "[S]\n        a=1\n    b=2")
        self.key(Qt.Key.Key_Backtab, M.ShiftModifier)
        self.assertEqual(self.text(), "[S]\n    a=1\nb=2")
        self.assertTrue(self.editor.textCursor().hasSelection())

    def test_tab_follows_the_file_indent(self):
        self.load("{\n\t\"a\": 1\n}", 1, 0)
        self.key(Qt.Key.Key_Tab)
        self.assertEqual(self.text(), "{\n\t\t\"a\": 1\n}")

    def test_duplicate(self):
        self.load("a=1\nb=2", 0, 2)
        self.key(Qt.Key.Key_D, M.ControlModifier)
        self.assertEqual(self.text(), "a=1\na=1\nb=2")
        self.assertEqual(self.cursor_at(), (1, 2))

    def test_duplicate_selection(self):
        self.load("abc")
        cursor = self.editor.textCursor()
        cursor.setPosition(1)
        cursor.setPosition(2, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.key(Qt.Key.Key_D, M.ControlModifier)
        self.assertEqual(self.text(), "abbc")
        self.assertEqual(self.editor.textCursor().selectedText(), "b")

    def test_move_lines(self):
        self.load("a\nb\nc\nd", 1, 0)
        self.key(Qt.Key.Key_Down, M.AltModifier)
        self.assertEqual(self.text(), "a\nc\nb\nd")
        self.assertEqual(self.cursor_at(), (2, 0))
        self.select_lines(1, 2)
        self.key(Qt.Key.Key_Up, M.AltModifier)
        self.assertEqual(self.text(), "c\nb\na\nd")
        self.key(Qt.Key.Key_Up, M.AltModifier)  # already at the top: nothing happens
        self.assertEqual(self.text(), "c\nb\na\nd")

    def test_move_last_line_up(self):
        self.load("a\nb", 1, 1)
        self.key(Qt.Key.Key_Up, M.AltModifier)
        self.assertEqual(self.text(), "b\na")
        self.assertEqual(self.cursor_at(), (0, 1))

    def test_delete_line(self):
        self.load("a\nb\nc", 1, 0)
        self.key(Qt.Key.Key_K, M.ControlModifier | M.ShiftModifier)
        self.assertEqual(self.text(), "a\nc")
        self.place(1)
        self.key(Qt.Key.Key_K, M.ControlModifier | M.ShiftModifier)
        self.assertEqual(self.text(), "a")
        self.key(Qt.Key.Key_K, M.ControlModifier | M.ShiftModifier)
        self.assertEqual(self.text(), "")

    def test_enter_keeps_indentation(self):
        self.load("[S]\n    a=1", 1, 7)
        self.key(Qt.Key.Key_Return)
        self.assertEqual(self.text(), "[S]\n    a=1\n    ")

    def test_smart_home(self):
        self.load("    key=1", 0, 8)
        self.key(Qt.Key.Key_Home)
        self.assertEqual(self.cursor_at(), (0, 4))
        self.key(Qt.Key.Key_Home)
        self.assertEqual(self.cursor_at(), (0, 0))

    def test_read_only_editor_is_left_alone(self):
        self.load("a=1")
        self.editor.setReadOnly(True)
        self.key(Qt.Key.Key_Slash, M.ControlModifier)
        self.key(Qt.Key.Key_D, M.ControlModifier)
        self.assertEqual(self.text(), "a=1")

    def test_navigation_goes_to_the_owner(self):
        self.load("a=1")
        self.key(Qt.Key.Key_F, M.ControlModifier)
        self.key(Qt.Key.Key_G, M.ControlModifier)
        self.key(Qt.Key.Key_F3)
        self.key(Qt.Key.Key_F3, M.ShiftModifier)
        self.assertEqual(self.navigated, ["find", "go_to_line", "find_next", "find_previous"])

    def test_typing_still_works(self):
        self.load("")
        QTest.keyClicks(self.editor, "bA=1")
        self.assertEqual(self.text(), "bA=1")


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class FinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_keeps_other_extra_selections(self):
        from PyQt6.QtWidgets import QTextEdit
        editor = QPlainTextEdit()
        editor.setPlainText("foo bar foo")
        theirs = QTextEdit.ExtraSelection()
        theirs.cursor = editor.textCursor()
        editor.setExtraSelections([theirs])  # like MO2's current-line highlight
        finder = Finder(editor)
        self.assertEqual(finder.highlight_all("foo", False), 2)
        self.assertEqual(len(editor.extraSelections()), 3)
        self.assertTrue(finder.find_step("foo", False))
        self.assertEqual(finder.match_index(), 1)
        self.assertTrue(finder.find_step("foo", False))
        self.assertEqual(finder.match_index(), 2)
        self.assertTrue(finder.find_step("foo", False))  # wraps around
        self.assertEqual(finder.match_index(), 1)
        finder.clear()
        self.assertEqual(len(editor.extraSelections()), 1)


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_preview_find_and_rebinding(self):
        from enhanced_editor.core.detect import Detection
        from enhanced_editor.qt.viewer import Viewer
        det = Detection("ini", "extension")
        keys = KeyConfig.from_settings(lambda k: {"key_find": "Ctrl+Shift+F"}.get(k))
        text = "[S]\nk=v\nk=w\n"
        viewer = Viewer(text, det, det, keys=keys)
        viewer.show()
        QApplication.processEvents()
        QTest.keyClick(viewer.view, Qt.Key.Key_F, M.ControlModifier)
        self.assertFalse(viewer.find_bar.isVisible())  # Ctrl+F was rebound
        QTest.keyClick(viewer.view, Qt.Key.Key_F, M.ControlModifier | M.ShiftModifier)
        self.assertTrue(viewer.find_bar.isVisible())
        QTest.keyClicks(viewer.find_bar.edit, "k=")
        self.assertEqual(viewer.find_bar.status.text(), "1 / 2")
        QTest.keyClick(viewer.find_bar.edit, Qt.Key.Key_Return)
        self.assertEqual(viewer.find_bar.status.text(), "2 / 2")
        QTest.keyClick(viewer.view, Qt.Key.Key_Slash, M.ControlModifier)
        self.assertEqual(viewer.view.toPlainText(), text)  # read-only
        viewer.close()


if __name__ == "__main__":
    unittest.main()
