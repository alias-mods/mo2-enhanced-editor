"""Editing: the preview panel (edit in place, compare in place, the close guard), editing and merging in the
compare view, and the MO2 saver (with stand-ins for MO2's organizer). Offscreen; needs PyQt6, skipped without
it."""
import os
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import (QApplication, QDialog, QMessageBox, QPushButton, QStackedWidget,
                                 QVBoxLayout)
except ImportError:  # pragma: no cover
    QApplication = None

from enhanced_editor.core.detect import Detection  # noqa: E402  (pure Python)
from enhanced_editor.core.saving import FileTarget, TextFormat, encode_text, write_atomic  # noqa: E402

if QApplication is not None:
    from enhanced_editor.qt.diffview import Contender, DiffView
    from enhanced_editor.qt.preview import PreviewGuard, PreviewPanel
    from enhanced_editor.saver import Mo2Saver

INI = Detection("ini", "extension")
MINE = "[Settings]\r\niPlaybackMode=1\r\nbOld=1\r\n"
NEW = "; v2\n[Settings]\niPlaybackMode = 0\nbShowStats = false\n"


class FakeSaver:
    """Writes like the real one, without MO2."""

    def __init__(self, folder):
        self.folder = folder
        self.calls = []

    def save_in_place(self, target, text, parent=None):
        self.calls.append(("place", target.path, text))
        write_atomic(target.path, encode_text(text, target.fmt)[0])
        return True

    def save_in_new_mod(self, target, text, parent=None):
        path = os.path.join(self.folder, "New Mod", target.relative)
        self.calls.append(("new", path, text))
        write_atomic(path, encode_text(text, target.fmt)[0])
        return FileTarget(path, target.relative, target.fmt, True, "New Mod")


def read(path):
    with open(path, "rb") as f:
        return f.read()


class FakePreviewDialog(QDialog if QApplication is not None else object):
    """Like MO2's preview window: a stack of pages (one per mod), Next, and a Close button that accepts."""

    def __init__(self, *pages):
        super().__init__()
        self.stack = QStackedWidget(self)
        for page in pages:
            self.stack.addWidget(page)
        self.next_button = QPushButton("Next", self)
        self.next_button.clicked.connect(lambda: self.stack.setCurrentIndex((self.stack.currentIndex() + 1)
                                                                            % self.stack.count()))
        self.close_button = QPushButton("Close", self)
        self.close_button.setObjectName("closeButton")
        self.close_button.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.addWidget(self.next_button)
        layout.addWidget(self.stack)
        layout.addWidget(self.close_button)


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class PreviewPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "z", "x.ini")
        self.other = os.path.join(self.tmp.name, "x2", "x.ini")
        write_atomic(self.path, MINE.encode())
        write_atomic(self.other, NEW.encode())
        self.saver = FakeSaver(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def window(self, writable=True, compare=True):
        target = FileTarget(self.path, r"SKSE\x.ini", TextFormat("UTF-8", "\r\n"), writable, "Mod Z")
        contenders = [Contender("Mod Z", self.path, winner=True, writable=writable), Contender("Mod X", self.other)]

        def make(panel):
            return DiffView(r"SKSE\x.ini", contenders, INI, INI, saver=self.saver, on_back=panel.show_view,
                            parent=panel)

        panel = PreviewPanel(MINE, INI, INI, target=target, saver=self.saver,
                             compare=("Compare (2)", make) if compare else None)
        d = FakePreviewDialog(panel)
        d.resize(700, 500)
        d.show()
        QApplication.processEvents()

        def cleanup():
            for p in (panel,):
                p.discard_all()
            d.close()
        self.addCleanup(cleanup)
        return d, panel

    def type_at_end(self, panel, text):
        view = panel.viewer.view
        cursor = view.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        view.setTextCursor(cursor)
        QTest.keyClicks(view, text)

    def test_read_only_until_edit(self):
        _d, panel = self.window()
        v = panel.viewer
        self.assertTrue(v.view.isReadOnly())
        self.assertFalse(v.save_button.isVisible())
        v.edit_button.click()
        self.assertFalse(v.view.isReadOnly())
        self.assertTrue(v.save_button.isVisible())
        self.assertFalse(v.save_button.isEnabled())

    def test_typing_and_ctrl_s_saves_with_crlf(self):
        _d, panel = self.window()
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "fNew=2")
        self.assertTrue(panel.viewer.save_button.isEnabled())
        QTest.keyClick(panel.viewer.view, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(read(self.path), (MINE + "fNew=2").encode())
        self.assertFalse(panel.viewer.is_modified())

    def test_edit_shortcuts_only_while_editing(self):
        _d, panel = self.window()
        view = panel.viewer.view
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(panel.viewer.text(), MINE.replace("\r\n", "\n"))
        panel.viewer.edit_button.click()
        QTest.keyClick(view, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)  # duplicate line 1
        self.assertTrue(panel.viewer.text().startswith("[Settings]\n[Settings]\n"))

    def test_leaving_edit_mode_with_changes_asks(self):
        _d, panel = self.window()
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "x")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            panel.viewer.edit_button.click()
        self.assertTrue(panel.viewer.editing)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            panel.viewer.edit_button.click()
        self.assertFalse(panel.viewer.editing)
        self.assertEqual(panel.viewer.text(), MINE.replace("\r\n", "\n"))

    def test_not_writable_saves_in_a_new_mod_and_then_there(self):
        _d, panel = self.window(writable=False)
        panel.viewer.edit_button.click()
        self.assertFalse(panel.viewer.save_button.isVisible())
        self.type_at_end(panel, "a=1")
        QTest.keyClick(panel.viewer.view, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        new_path = os.path.join(self.tmp.name, "New Mod", "SKSE", "x.ini")
        self.assertEqual(self.saver.calls[-1][:2], ("new", new_path))
        self.assertEqual(read(self.path), MINE.encode())          # the original is untouched
        self.assertTrue(panel.viewer.save_button.isVisible())      # Save now writes the new copy
        self.assertIn("New Mod", panel.viewer.note.text())
        self.type_at_end(panel, "b")
        panel.viewer.save()
        self.assertEqual(self.saver.calls[-1], ("place", new_path, MINE.replace("\r\n", "\n") + "a=1b"))

    def test_saving_from_a_button_gives_the_text_back_the_focus(self):
        d, panel = self.window(writable=False)
        d.activateWindow()
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "a=1")
        panel.viewer.save_new_button.setFocus()
        panel.viewer.save_new_button.click()
        self.assertEqual(self.saver.calls[-1][0], "new")
        self.assertIs(d.focusWidget(), panel.viewer.view)   # typing goes on in the text, not into the button

    def test_compare_in_the_same_window_and_back(self):
        d, panel = self.window()
        panel.viewer.compare_button.click()
        self.assertTrue(panel.comparing())
        self.assertIs(panel.window(), d)
        self.assertGreaterEqual(d.width(), 700)
        panel.diff.back_button.click()
        self.assertFalse(panel.comparing())

    def test_unsaved_text_moves_between_view_and_compare(self):
        _d, panel = self.window()
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "added=1")
        panel.show_compare()
        z = panel.diff.contenders[0]
        self.assertTrue(panel.diff.is_dirty(z))
        self.assertEqual(panel.diff.lines(z)[-1], "added=1")
        self.assertFalse(panel.viewer.is_modified())               # one owner at a time
        panel.diff.take(panel.diff._starts[0], "left")
        panel.show_view()
        self.assertTrue(panel.viewer.is_modified())
        self.assertTrue(panel.viewer.editing)
        self.assertIn("added=1", panel.viewer.text())
        self.assertTrue(panel.viewer.text().startswith("; v2\n"))
        self.assertFalse(panel.diff.is_dirty(z))

    def test_saving_in_compare_updates_the_view(self):
        _d, panel = self.window()
        panel.show_compare()
        panel.diff.take(panel.diff._starts[0], "left")
        panel.diff.save(panel.diff.left)
        panel.show_view()
        self.assertTrue(panel.viewer.text().startswith("; v2\n"))
        self.assertFalse(panel.viewer.is_modified())

    def test_close_button_asks_and_cancel_keeps_the_window(self):
        d, panel = self.window()
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "x")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel) as q:
            QTest.mouseClick(d.close_button, Qt.MouseButton.LeftButton)
            QApplication.processEvents()
        self.assertTrue(q.called)
        self.assertTrue(d.isVisible())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Save):
            QTest.mouseClick(d.close_button, Qt.MouseButton.LeftButton)
            QApplication.processEvents()
        self.assertFalse(d.isVisible())
        self.assertTrue(read(self.path).endswith(b"x"))

    def test_escape_and_title_bar_close_ask(self):
        d, panel = self.window()
        panel.show_compare()
        panel.diff.take(panel.diff._starts[0], "left")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            QTest.keyClick(panel.diff.left.view, Qt.Key.Key_Escape)
            self.assertTrue(d.isVisible())
            d.close()
            self.assertTrue(d.isVisible())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            d.close()
        self.assertFalse(d.isVisible())
        self.assertEqual(read(self.path), MINE.encode())

    def test_nothing_unsaved_closes_without_asking(self):
        d, panel = self.window()
        with mock.patch.object(QMessageBox, "question") as q:
            QTest.mouseClick(d.close_button, Qt.MouseButton.LeftButton)
        self.assertFalse(q.called)
        self.assertFalse(d.isVisible())

    def test_next_page_keeps_edits_and_one_guard_covers_all_pages(self):
        target = FileTarget(self.other, r"SKSE\x.ini", TextFormat(), True, "Mod X")
        second = PreviewPanel(NEW, INI, INI, target=target, saver=self.saver)
        d, panel = self.window()
        d.stack.addWidget(second)
        panel.viewer.edit_button.click()
        self.type_at_end(panel, "x")
        d.next_button.click()
        QApplication.processEvents()
        self.assertIs(d.stack.currentWidget(), second)
        self.assertTrue(panel.viewer.is_modified())
        guards = [g for g in d.findChildren(PreviewGuard)]
        self.assertEqual(len(guards), 1)
        self.assertEqual(guards[0].unsaved(), ["Mod Z"])


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class CompareEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mine = os.path.join(self.tmp.name, "z", "x.ini")
        self.new = os.path.join(self.tmp.name, "x2", "x.ini")
        for path, text in ((self.mine, MINE), (self.new, NEW)):
            write_atomic(path, text.encode())
        self.saver = FakeSaver(self.tmp.name)
        self.contenders = [Contender("Mod Z", self.mine, winner=True), Contender("Mod X", self.new)]
        self.d = DiffView(r"SKSE\x.ini", self.contenders, INI, INI, saver=self.saver)
        self.d.resize(1100, 500)
        self.d.show()
        QApplication.processEvents()

    def tearDown(self):
        self.d._edits.clear()
        self.d.close()
        self.tmp.cleanup()

    def test_arrow_copies_a_change_and_undo_redo(self):
        d = self.d
        before = list(d.lines(self.contenders[0]))
        start = d._starts[0]
        d.take(start, "left")
        self.assertNotEqual(d.lines(self.contenders[0]), before)
        self.assertTrue(d.is_dirty(self.contenders[0]))
        self.assertIn("●", d.left.combo.itemText(0))
        self.assertTrue(d.left.save_button.isEnabled())
        d.undo()
        self.assertEqual(d.lines(self.contenders[0]), before)
        self.assertFalse(d.is_dirty(self.contenders[0]))
        d.redo()
        self.assertTrue(d.is_dirty(self.contenders[0]))

    def test_bridge_draws_arrows_and_a_click_takes(self):
        d = self.d
        QApplication.processEvents()
        hits = d.bridge._layout()
        self.assertTrue(any(into == "left" for _r, _s, into in hits))
        rect, start, into = next(h for h in hits if h[2] == "right")
        QTest.mouseClick(d.bridge, Qt.MouseButton.LeftButton, pos=rect.center())
        self.assertTrue(d.is_dirty(self.contenders[1]))

    def test_take_everything_makes_them_identical(self):
        d = self.d
        while d._starts:
            d.take(d._starts[0], "left")
        self.assertEqual(d.status.text(), "Identical")
        self.assertEqual(d.lines(self.contenders[0]), NEW.rstrip("\n").split("\n"))

    def test_wand_merges_into_left(self):
        d = self.d
        with mock.patch.object(QMessageBox, "open"):
            d.merge("left")
        self.assertEqual(d.lines(self.contenders[0]),
                         ["; v2", "[Settings]", "iPlaybackMode = 1", "bShowStats = false"])
        self.assertEqual(d.last_merge.dropped, ["[Settings] bOld"])
        self.assertEqual(d.last_merge.new, ["[Settings] bShowStats"])

    def test_wand_needs_ini_or_toml(self):
        d = self.d
        d._picked("json")
        self.assertFalse(d.merge_button.isEnabled())
        d.merge("left")
        self.assertFalse(d.is_dirty(self.contenders[0]))

    def test_save_keeps_the_file_format(self):
        d = self.d
        with mock.patch.object(QMessageBox, "open"):
            d.merge("left")
        d.save(d.left)
        self.assertEqual(read(self.mine), b"; v2\r\n[Settings]\r\niPlaybackMode = 1\r\nbShowStats = false\r\n")
        self.assertFalse(d.is_dirty(self.contenders[0]))
        self.assertNotIn("●", d.left.combo.itemText(0))

    def test_typing_is_taken_in_and_realigned(self):
        d = self.d
        view = d.left.view
        view.setFocus()
        row = next(i for i, r in enumerate(d._rows) if r.left == 0)   # row 0 is a filler: start of [Settings]
        view.setTextCursor(view.textCursor().__class__(view.document().findBlockByNumber(row)))
        QTest.keyClicks(view, ";top")
        QTest.keyClick(view, Qt.Key.Key_Return)
        d.commit_typing()
        self.assertEqual(d.lines(self.contenders[0])[0], ";top")
        self.assertEqual(d.left.view.blockCount(), d.right.view.blockCount())
        self.assertEqual(d.left.view.textCursor().block().text(), "[Settings]")  # cursor kept on its line
        QTest.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(d.lines(self.contenders[0]), MINE.rstrip("\r\n").split("\r\n"))

    def test_typing_into_a_filler_row_makes_a_line(self):
        d = self.d
        filler = next(i for i, r in enumerate(d._rows) if r.left is None)
        view = d.left.view
        view.setFocus()
        view.setTextCursor(view.textCursor().__class__(view.document().findBlockByNumber(filler)))
        QTest.keyClicks(view, "typed")
        d.commit_typing()
        self.assertIn("typed", d.lines(self.contenders[0]))
        self.assertEqual(len(d.lines(self.contenders[0])), len(MINE.rstrip("\r\n").split("\r\n")) + 1)

    def test_save_in_new_mod_adds_a_contender(self):
        d = self.d
        d.take(d._starts[0], "left")
        d.save_new(d.left)
        self.assertEqual(d.current(d.left).name, "New Mod")
        self.assertEqual(d.left.combo.count(), 3)
        self.assertFalse(d.is_dirty(self.contenders[0]))
        self.assertEqual(read(self.mine), MINE.encode())

    def test_not_writable_side_saves_in_new_mod(self):
        d = self.d
        d.contenders[0].writable = False
        d.take(d._starts[0], "left")
        self.assertFalse(d.left.save_button.isEnabled())
        d.save(d.left)
        self.assertEqual(self.saver.calls[-1][0], "new")

    def test_save_dirty_and_discard(self):
        d = self.d
        d.take(d._starts[0], "left")
        d.take(d._starts[0], "right") if d._starts else None
        self.assertTrue(d.dirty())
        self.assertTrue(d.save_dirty())
        self.assertFalse(d.dirty())
        self.assertNotEqual(read(self.mine), MINE.encode())
        d.take(d._starts[0], "left") if d._starts else d.set_lines(self.contenders[0], ["changed"])
        d.discard()
        self.assertFalse(d.dirty())

    def test_save_dirty_refuses_a_side_that_cannot_be_saved_in_place(self):
        d = self.d
        d.contenders[0].writable = False
        d.take(d._starts[0], "left")
        with mock.patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(d.save_dirty())
        self.assertTrue(warn.called)
        self.assertEqual(read(self.mine), MINE.encode())

    def test_read_only_without_saver(self):
        d = DiffView(r"SKSE\x.ini", self.contenders, INI, INI)
        self.addCleanup(d.close)
        self.assertTrue(d.left.view.isReadOnly())
        self.assertFalse(d.bridge.isVisibleTo(d))
        self.assertFalse(d.merge_button.isVisibleTo(d))

    def test_render(self):
        """Writes the window to a PNG when ENHANCED_EDITOR_SHOTS names a folder (to look at by eye)."""
        folder = os.environ.get("ENHANCED_EDITOR_SHOTS")
        if not folder:
            self.skipTest("ENHANCED_EDITOR_SHOTS not set")
        self.d.take(self.d._starts[0], "left")
        QApplication.processEvents()
        self.d.grab().save(os.path.join(folder, "compare_edit.png"))


# ---------------------------------------------------------------------- the saver, with stand-ins for MO2

class FakeMod:
    def __init__(self, name, folder, separator=False):
        self._name, self.folder, self.separator = name, folder, separator

    def name(self):
        return self._name

    def absolutePath(self):  # noqa: N802
        return self.folder

    def isSeparator(self):  # noqa: N802
        return self.separator

    def isOverwrite(self):  # noqa: N802
        return False

    def isBackup(self):  # noqa: N802
        return False


class FakeModList:
    def __init__(self, order):
        self.order = order        # names, priority 0 first
        self.mods = {}
        self.active = set()

    def getMod(self, name):  # noqa: N802
        return self.mods.get(name)

    def priority(self, name):
        return self.order.index(name)

    def setPriority(self, name, priority):  # noqa: N802
        self.order.remove(name)
        self.order.insert(priority, name)

    def setActive(self, name, on):  # noqa: N802
        if on:
            self.active.add(name)


class FakeOrganizer:
    def __init__(self, root):
        self.root = root
        self.mods_dir = os.path.join(root, "mods")
        self.ml = FakeModList([])
        self.origins = []
        self.callbacks = []

    def modsPath(self):  # noqa: N802
        return self.mods_dir

    def overwritePath(self):  # noqa: N802
        return os.path.join(self.root, "overwrite")

    def managedGame(self):  # noqa: N802
        raise RuntimeError("no game in tests")

    def modList(self):  # noqa: N802
        return self.ml

    def getFileOrigins(self, relative):  # noqa: N802
        return self.origins

    def add_mod(self, name):
        folder = os.path.join(self.mods_dir, name)
        os.makedirs(folder, exist_ok=True)
        self.ml.mods[name] = FakeMod(name, folder)
        return self.ml.mods[name]

    def createMod(self, name):  # noqa: N802
        mod = self.add_mod(str(name))
        self.ml.order.append(str(name))   # new mods arrive at the end
        return mod

    def onNextRefresh(self, callback, immediate):  # noqa: N802
        self.callbacks.append(callback)

    def refresh(self, save=True):
        while self.callbacks:
            self.callbacks.pop(0)()


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class Mo2SaverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.org = FakeOrganizer(self.tmp.name)
        for name in ("Base", "Mod Z", "After"):
            self.org.add_mod(name)
        self.org.ml.order = ["Base", "Mod Z", "After"]
        self.org.origins = ["Mod Z", "Base"]
        self.file = os.path.join(self.org.mods_dir, "Mod Z", "SKSE", "x.ini")
        write_atomic(self.file, b"a=1\r\n")
        self.settings = {"backup_on_save": False}
        self.saver = Mo2Saver(self.org, self.settings.get)
        self.target = FileTarget(self.file, r"SKSE\x.ini", TextFormat("UTF-8", "\r\n"), True, "Mod Z")

    def tearDown(self):
        self.tmp.cleanup()

    def test_writable(self):
        self.assertTrue(self.saver.writable(self.file))
        outside = os.path.join(self.tmp.name, "elsewhere.ini")
        write_atomic(outside, b"")
        self.assertFalse(self.saver.writable(outside))
        self.assertFalse(self.saver.writable(os.path.join(self.org.mods_dir, "missing.ini")))

    def test_save_in_place_with_backup(self):
        self.settings["backup_on_save"] = True
        self.assertTrue(self.saver.save_in_place(self.target, "a=2\n"))
        self.assertEqual(read(self.file), b"a=2\r\n")
        self.assertEqual(read(self.file + ".bak"), b"a=1\r\n")

    def test_new_mod_is_created_enabled_and_placed_above_the_winner(self):
        with mock.patch("enhanced_editor.saver.QInputDialog.getText", return_value=("My Edit", True)):
            saved = self.saver.save_in_new_mod(self.target, "a=3\n")
        path = os.path.join(self.org.mods_dir, "My Edit", "SKSE", "x.ini")
        self.assertEqual(saved.path, path)
        self.assertEqual(saved.owner, "My Edit")
        self.assertEqual(read(path), b"a=3\r\n")
        self.assertEqual(read(self.file), b"a=1\r\n")
        self.assertIn("My Edit", self.org.ml.active)
        self.assertEqual(self.org.ml.order, ["Base", "Mod Z", "My Edit", "After"])

    def test_existing_mod_is_offered(self):
        self.org.add_mod("My Configs")
        self.org.ml.order.insert(0, "My Configs")
        with mock.patch("enhanced_editor.saver.QInputDialog.getText", return_value=("My Configs", True)), \
                mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                mock.patch.object(QMessageBox, "information") as info:
            saved = self.saver.save_in_new_mod(self.target, "a=4\n")
        self.assertEqual(read(saved.path), b"a=4\r\n")
        self.assertEqual(self.org.ml.order[0], "My Configs")   # the user's own mods are never moved
        self.assertIn("still wins", info.call_args[0][2])

    def test_bad_name_asks_again_and_cancel_stops(self):
        answers = iter([("bad/name", True), ("", False)])
        with mock.patch("enhanced_editor.saver.QInputDialog.getText", side_effect=lambda *a: next(answers)), \
                mock.patch.object(QMessageBox, "warning") as warn:
            self.assertIsNone(self.saver.save_in_new_mod(self.target, "x"))
        self.assertTrue(warn.called)

    def test_overwrite_winner_is_reported(self):
        self.org.origins = ["overwrite", "Mod Z"]
        with mock.patch("enhanced_editor.saver.QInputDialog.getText", return_value=("Mine", True)), \
                mock.patch.object(QMessageBox, "information") as info:
            self.saver.save_in_new_mod(self.target, "a=5\n")
        self.assertIn("Overwrite", info.call_args[0][2])


if __name__ == "__main__":
    unittest.main()
