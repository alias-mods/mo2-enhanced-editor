"""The editor hook against a stand-in for MO2's Mod Info editor (same class names and layout as MO2 2.5.2:
QWidget > TextEditorToolbar (tool buttons, path QLineEdit) + TextEditor). Needs PyQt6; skipped without it."""
import os
import unittest

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QSyntaxHighlighter
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                                 QTabWidget, QTextEdit, QToolButton, QVBoxLayout, QWidget)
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


if QApplication is not None:
    class TextViewer(QDialog):  # className() == "TextViewer", like uibase's MOBase::TextViewer
        """The INI Editor's dialog as uibase builds it: description, tabs of QTextEdit, Show Whitespace; Ctrl+S
        on an editor saves through the dialog's own event filter."""

        def __init__(self, files):
            super().__init__()
            self.saved = []
            layout = QVBoxLayout(self)
            layout.addWidget(QLabel("Editing profile-specific INIs.", self))
            self.tabs = QTabWidget(self)
            self.tabs.setObjectName("editorTabs")
            layout.addWidget(self.tabs)
            layout.addWidget(QCheckBox("Show Whitespace", self))
            self.editors = []
            for name, text in files:
                editor = QTextEdit(self.tabs)
                editor.setAcceptRichText(False)
                editor.setPlainText(text)
                editor.installEventFilter(self)
                self.tabs.addTab(editor, name)
                self.editors.append(editor)

        def eventFilter(self, obj, event):  # noqa: N802
            if isinstance(obj, QTextEdit) and event.type() == QEvent.Type.KeyPress \
                    and event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_S:
                self.saved.append(obj.toPlainText())
                return True
            return super().eventFilter(obj, event)


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class IniEditorHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dialog = TextViewer([("Skyrim.ini", "[General]\nsLanguage=ENGLISH\n"),
                                  ("SkyrimPrefs.ini", "[Display]\niSize W=2560\n")])
        self.remembered = {}
        self.hook = EditorHook(lambda path, text: (self.remembered.get(path) and
                                                   Detection(self.remembered[path], "manual")
                                                   or detect(text, path or ""), detect(text, path or "")),
                               lambda path, language: self.remembered.__setitem__(path, language),
                               lambda: "dark", lambda: KeyConfig.from_settings(lambda k: None))
        self.dialog.show()
        self.hook.scan_all()
        QApplication.processEvents()

    def tearDown(self):
        self.dialog.close()
        self.dialog.deleteLater()

    def test_every_tab_gets_highlighting_from_its_file_name(self):
        for editor in self.dialog.editors:
            ours = editor.document().findChildren(Highlighter)
            self.assertEqual(len(ours), 1)
            self.assertEqual(ours[0].language, "ini")
            self.assertFalse(editor.document().isModified())   # no "*" on the tab for nothing
        self.assertEqual(self.dialog.tabs.tabText(0), "Skyrim.ini")

    def test_one_button_per_tab_in_the_corner_only_the_current_one_shown(self):
        corner = self.dialog.tabs.cornerWidget(Qt.Corner.TopRightCorner)
        self.assertEqual(len(corner.findChildren(LanguageButton)), 2)
        buttons = [e.findChildren(_Attachment)[0].button for e in self.dialog.editors]
        self.assertTrue(all(b.parentWidget() is corner for b in buttons))
        self.assertEqual([b.isVisible() for b in buttons], [True, False])
        self.dialog.tabs.setCurrentIndex(1)
        self.assertEqual([b.isVisible() for b in buttons], [False, True])

    def test_find_bar_below_the_tabs_and_closed_on_tab_switch(self):
        editor = self.dialog.editors[0]
        editor.setFocus()
        QTest.keyClick(editor, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        bars = self.dialog.findChildren(FindBar)
        self.assertEqual(len(bars), 2)
        layout = self.dialog.layout()
        self.assertTrue(all(layout.indexOf(b) in (2, 3) for b in bars))   # right after the tabs
        open_bars = [b for b in bars if b.isVisible()]
        self.assertEqual(len(open_bars), 1)
        QTest.keyClicks(open_bars[0].edit, "ENGLISH")
        self.assertEqual(editor.textCursor().selectedText(), "ENGLISH")
        self.dialog.tabs.setCurrentIndex(1)
        self.assertFalse(any(b.isVisible() for b in bars))

    def test_shortcuts_edit_and_ctrl_s_still_saves_through_the_dialog(self):
        editor = self.dialog.editors[0]
        editor.setFocus()
        cursor = editor.textCursor()
        cursor.setPosition(12)   # on sLanguage=ENGLISH
        editor.setTextCursor(cursor)
        QTest.keyClick(editor, Qt.Key.Key_Slash, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(editor.toPlainText(), "[General]\n;sLanguage=ENGLISH\n")
        QTest.keyClick(editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.dialog.saved, ["[General]\n;sLanguage=ENGLISH\n"])

    def test_go_to_line_and_language_pick_by_file_name(self):
        from enhanced_editor.qt.finder import go_to_line
        editor = self.dialog.editors[1]
        go_to_line(editor, 2)
        self.assertEqual(editor.textCursor().blockNumber(), 1)
        attachment = editor.findChildren(_Attachment)[0]
        attachment._picked("toml")
        self.assertEqual(self.remembered["SkyrimPrefs.ini"], "toml")
        self.assertEqual(editor.document().findChildren(Highlighter)[0].language, "toml")

    def test_highlighting_is_not_reported_as_an_edit(self):
        """The INI Editor marks a tab unsaved on textChanged, which a QTextEdit also emits for format changes."""
        dialog = TextViewer([("Skyrim.ini", "[General]\nsLanguage=ENGLISH\n")])
        editor = dialog.editors[0]
        changes = []
        editor.textChanged.connect(lambda: changes.append(1))
        dialog.show()
        self.hook.scan_all()
        QApplication.processEvents()
        QTest.qWait(10)
        ours = editor.document().findChildren(Highlighter)[0]
        self.assertTrue(editor.document().firstBlock().layout().formats())   # it is highlighted
        editor.findChildren(_Attachment)[0]._picked("toml")
        self.assertEqual(ours.language, "toml")
        self.assertEqual(changes, [])
        editor.setFocus()
        QTest.keyClicks(editor, "x")
        self.assertTrue(changes)   # typing still counts
        dialog.close()

    def test_a_text_edit_elsewhere_is_left_alone(self):
        other = QDialog()
        edit = QTextEdit(other)
        other.show()
        self.hook.scan_all()
        self.assertFalse(edit.document().findChildren(Highlighter))
        other.close()


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class EditorKindTests(unittest.TestCase):
    """Each kind of MO2 editor can be turned off; a kind turned off is left as MO2 made it."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from enhanced_editor.hook import INI_EDITOR, MOD_INFO_INI, MOD_INFO_TEXT
        self.kinds = (MOD_INFO_TEXT, MOD_INFO_INI, INI_EDITOR)
        self.on = {kind: True for kind in self.kinds}
        self.window = QWidget()
        layout = QVBoxLayout(self.window)
        self.text_editor = TextEditor(self.window)
        self.text_editor.setObjectName("textFileEditor")
        self.ini_editor = TextEditor(self.window)
        self.ini_editor.setObjectName("iniFileEditor")
        layout.addWidget(self.text_editor)
        layout.addWidget(self.ini_editor)
        self.window.show()
        self.viewer = TextViewer([("Skyrim.ini", "[General]\n")])
        self.viewer.show()
        self.hook = EditorHook(lambda path, text: (detect(text, path or ""),) * 2, lambda path, language: None,
                               lambda: "dark", lambda: KeyConfig.from_settings(lambda k: None),
                               enabled=lambda kind: self.on[kind])

    def tearDown(self):
        for w in (self.window, self.viewer):
            w.close()
            w.deleteLater()
        QApplication.processEvents()

    def attached(self):
        return [bool(e.document().findChildren(Highlighter))
                for e in (self.text_editor, self.ini_editor, self.viewer.editors[0])]

    def test_kinds_are_told_apart(self):
        from enhanced_editor.hook import editor_kind
        self.assertEqual([editor_kind(e) for e in (self.text_editor, self.ini_editor, self.viewer.editors[0])],
                         list(self.kinds))

    def test_a_kind_turned_off_is_left_alone(self):
        self.on[self.kinds[1]] = False          # the Mod Info dialog's INI Files tab
        self.hook.scan_all()
        self.assertEqual(self.attached(), [True, False, True])
        self.assertFalse(self.ini_editor.property("enhancedEditorAttached"))

    def test_turning_a_kind_back_on_needs_no_restart(self):
        self.on = {kind: False for kind in self.kinds}
        self.hook.scan_all()
        self.assertEqual(self.attached(), [False, False, False])
        self.on[self.kinds[2]] = True
        self.hook.scan_all()                    # what focusing a window does
        self.assertEqual(self.attached(), [False, False, True])

    def test_a_failing_setting_read_leaves_the_editor_alone(self):
        self.hook.enabled = lambda kind: 1 / 0
        self.hook.scan_all()
        self.assertEqual(self.attached(), [False, False, False])
