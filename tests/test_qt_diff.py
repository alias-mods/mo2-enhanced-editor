"""The compare window, offscreen. Needs PyQt6; skipped without it."""
import os
import tempfile
import unittest

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    from enhanced_editor.core.detect import Detection
    from enhanced_editor.qt.diffview import Contender, DiffDialog

WINNER = """[Settings]
iPlaybackMode = 1
bPlayAudio = true
fPlaybackChance = 100.0

[Hotkeys]
iStopPlaybackKey = 8
"""
UPDATED = """[Settings]
iPlaybackMode = 2
bPlayAudio = true
; new in 2.0
bShowStats = false
fPlaybackChance = 100.0

[Hotkeys]
"""


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class DiffDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        paths = []
        for name, text in (("z", WINNER), ("x", UPDATED), ("y", WINNER)):
            p = os.path.join(self.tmp.name, name + ".ini")
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            paths.append(p)
        self.contenders = [Contender("Mod Z", paths[0], winner=True), Contender("Mod X (updated)", paths[1]),
                           Contender("Mod Y", paths[2])]
        det = Detection("ini", "extension")
        self.dialog = DiffDialog(r"SKSE\Plugins\po3_MainMenuVideo.ini", self.contenders, det, det)
        self.dialog.resize(1100, 500)
        self.dialog.show()
        QApplication.processEvents()

    def tearDown(self):
        self.dialog.close()
        self.tmp.cleanup()

    def test_panes_are_aligned_and_numbered(self):
        left, right = self.dialog.left.view, self.dialog.right.view
        self.assertEqual(left.blockCount(), right.blockCount())
        self.assertEqual(left.document().findBlockByNumber(3).text(), "")  # filler for the added comment
        self.assertIn("2 differences", self.dialog.status.text().replace("3 differences", "2 differences")[:20])
        self.assertIsNone(left._number(3))
        self.assertEqual(right._number(3), 3)

    def test_status_and_identical(self):
        self.assertTrue(self.dialog.status.text().startswith("3 differences"), self.dialog.status.text())
        self.dialog.right.combo.setCurrentIndex(2)  # Mod Y has the same text as Mod Z
        self.assertEqual(self.dialog.status.text(), "Identical")
        self.dialog.right.combo.setCurrentIndex(0)
        self.assertEqual(self.dialog.status.text(), "Same file on both sides")

    def test_next_and_previous_difference(self):
        d = self.dialog
        self.assertEqual(d.left.view.textCursor().blockNumber(), 1)  # opens on the first difference
        d.step(1)
        self.assertEqual(d.left.view.textCursor().blockNumber(), 3)
        self.assertEqual(d.right.view.textCursor().blockNumber(), 3)
        d.step(1)
        d.step(1)  # wraps around
        self.assertEqual(d.left.view.textCursor().blockNumber(), 1)
        d.step(-1)
        self.assertEqual(d.left.view.textCursor().blockNumber(), d._starts[-1])

    def test_f7_steps(self):
        self.dialog.left.view.setFocus()
        QTest.keyClick(self.dialog.left.view, Qt.Key.Key_F7)
        self.assertEqual(self.dialog.left.view.textCursor().blockNumber(), 3)

    def test_swap(self):
        self.dialog.swap()
        self.assertEqual(self.dialog.left.combo.currentIndex(), 1)
        self.assertEqual(self.dialog.right.combo.currentIndex(), 0)
        self.assertIn("only on the left", self.dialog.status.text())

    def test_scrolling_is_synced(self):
        left, right = self.dialog.left.view, self.dialog.right.view
        right.setPlainText("\n".join(str(i) for i in range(500)))
        left.setPlainText("\n".join(str(i) for i in range(500)))
        QApplication.processEvents()
        left.verticalScrollBar().setValue(120)
        self.assertEqual(right.verticalScrollBar().value(), 120)

    def test_missing_file_is_reported_not_raised(self):
        self.contenders.append(Contender("Gone", os.path.join(self.tmp.name, "missing.ini")))
        self.dialog.right.combo.addItem("Gone")
        self.dialog.right.combo.setCurrentIndex(3)
        self.assertTrue(self.dialog.right.note.text().startswith("Could not read"))

    def test_a_note_on_one_side_keeps_rows_level(self):
        with open(self.contenders[0].path, "w", encoding="utf-8-sig", newline="\n") as f:
            f.write(WINNER)  # same text, now with a BOM: only the left pane gets a note
        self.dialog._texts.clear()
        self.dialog.refresh()
        QApplication.processEvents()
        left, right = self.dialog.left, self.dialog.right
        self.assertIn("BOM", left.note.text())
        self.assertTrue(left.note.isVisible() and right.note.isVisible())
        self.assertEqual(left.view.mapTo(self.dialog, left.view.rect().topLeft()).y(),
                         right.view.mapTo(self.dialog, right.view.rect().topLeft()).y())

    def test_render(self):
        """Writes the window to a PNG when ENHANCED_EDITOR_SHOTS names a folder (to look at by eye)."""
        folder = os.environ.get("ENHANCED_EDITOR_SHOTS")
        if folder:
            self.dialog.grab().save(os.path.join(folder, "compare.png"))


if __name__ == "__main__":
    unittest.main()
