"""The editor hook against a stand-in for MO2's Mod Info editor (same class names and layout as MO2 2.5.2:
QWidget > TextEditorToolbar (tool buttons, path QLineEdit) + TextEditor). Needs PyQt6; skipped without it."""
import os
import unittest

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QSyntaxHighlighter
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLineEdit, QPlainTextEdit, QToolButton, QVBoxLayout,
                                 QWidget)
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    from enhanced_editor.core.detect import Detection, detect
    from enhanced_editor.hook import EditorHook, _Attachment
    from enhanced_editor.qt.findbar import FindBar
    from enhanced_editor.qt.highlighter import Highlighter
    from enhanced_editor.qt.keys import KeyConfig
    from enhanced_editor.qt.langbutton import LanguageButton

    class TextEditor(QPlainTextEdit):  # className() == "TextEditor", like MO2's
        pass

    class TextEditorToolbar(QWidget):
        pass

    class TextEditorHighlighter(QSyntaxHighlighter):
        def highlightBlock(self, text):  # noqa: N802
            pass


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class HookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.toolbar = TextEditorToolbar(self.window)
        bar = QHBoxLayout(self.toolbar)
        for _ in range(3):
            bar.addWidget(QToolButton(self.toolbar))
        self.path = QLineEdit(self.toolbar)
        self.path.setReadOnly(True)
        bar.addWidget(self.path)
        self.editor = TextEditor(self.window)
        self.theirs = TextEditorHighlighter(self.editor.document())
        layout = QVBoxLayout(self.window)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.editor)

        self.remembered = {}
        self.calls = []

        def resolve(path, text):
            self.calls.append(path)
            manual = self.remembered.get(path)
            auto = detect(text, path or "")
            return (Detection(manual, "manual") if manual else auto), auto

        def remember(path, language):
            self.remembered[path] = language

        self.hook = EditorHook(resolve, remember, lambda: "dark",
                               lambda: KeyConfig.from_settings(lambda k: {"auto_indent": True}.get(k)))
        self.window.show()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()

    def load(self, path, text):
        """What MO2 does when a file is picked: path field, then setPlainText."""
        self.path.setText(path)
        self.editor.setPlainText(text)
        QApplication.processEvents()

    def attached(self):
        self.hook.scan_all()
        QApplication.processEvents()
        return self.editor.document().findChildren(Highlighter)[0]

    def test_swaps_the_highlighter_and_adds_the_button_and_find_bar(self):
        self.load(r"C:\mods\X\SKSE\Plugins\x.ini", "[General]\nbEnabled=1\n")
        ours = self.attached()
        self.assertIsNone(self.theirs.document())  # MO2's highlighter detached
        self.assertEqual(ours.language, "ini")
        buttons = self.toolbar.findChildren(LanguageButton)
        self.assertEqual(len(buttons), 1)
        self.assertEqual(self.window.layout().indexOf(self.window.findChildren(FindBar)[0]), 2)
        self.assertFalse(self.editor.document().isModified())

    def test_attaches_once(self):
        self.load("a.ini", "[S]\n")
        self.attached()
        self.hook.scan_all()
        self.assertEqual(len(self.editor.document().findChildren(Highlighter)), 1)
        self.assertEqual(len(self.toolbar.findChildren(LanguageButton)), 1)

    def test_redetects_when_another_file_is_loaded(self):
        self.load("a.ini", "[S]\nk=v\n")
        ours = self.attached()
        self.load("b.json", '{"a": 1}')
        QApplication.processEvents()
        self.assertEqual(ours.language, "json")
        self.assertEqual(self.calls[-1], "b.json")

    def test_typing_does_not_redetect(self):
        self.load("a.ini", "[S]\nk=v\n")
        self.attached()
        before = len(self.calls)
        self.editor.setFocus()
        QTest.keyClicks(self.editor, "x")
        QApplication.processEvents()
        self.assertEqual(len(self.calls), before)

    def test_picking_a_language_is_remembered_per_path(self):
        self.load("a.txt", "hello")
        ours = self.attached()
        attachment = self.editor.findChildren(_Attachment)[0]
        attachment._picked("toml")
        self.assertEqual(self.remembered["a.txt"], "toml")
        self.assertEqual(ours.language, "toml")

    def test_shortcuts_work_in_the_mo2_editor(self):
        self.load("a.ini", "[S]\nk=v")
        self.attached()
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.setPosition(5)
        self.editor.setTextCursor(cursor)
        QTest.keyClick(self.editor, Qt.Key.Key_Slash, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.editor.toPlainText(), "[S]\n;k=v")
        self.assertTrue(self.editor.document().isModified())  # so MO2 offers to save
        QTest.keyClick(self.editor, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(self.window.findChildren(FindBar)[0].isVisible())


if __name__ == "__main__":
    unittest.main()
