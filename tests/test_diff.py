import unittest

import support  # noqa: F401  (puts src/ on the path)
from enhanced_editor.core.diff import (ADDED, CHANGED, EQUAL, REMOVED, change_starts, diff_lines, intraline,
                                       split_lines, summarize)
from enhanced_editor.core.store import data_relative

OLD = split_lines("""[Settings]
iPlaybackMode = 1
bPlayAudio = true
fPlaybackChance = 100.0

[Hotkeys]
iStopPlaybackKey = 8
""")
NEW = split_lines("""[Settings]
iPlaybackMode = 2
bPlayAudio = true
bShowStats = false
fPlaybackChance = 100.0

[Hotkeys]
""")


class DiffTests(unittest.TestCase):
    def test_rows_align_both_sides(self):
        rows = diff_lines(OLD, NEW)
        kinds = [r.kind for r in rows]
        self.assertEqual(kinds, [EQUAL, CHANGED, EQUAL, ADDED, EQUAL, EQUAL, EQUAL, REMOVED])
        # every line of each side appears exactly once, in order
        self.assertEqual([r.left for r in rows if r.left is not None], list(range(len(OLD))))
        self.assertEqual([r.right for r in rows if r.right is not None], list(range(len(NEW))))

    def test_changed_characters(self):
        rows = diff_lines(OLD, NEW)
        changed = rows[1]
        self.assertEqual(changed.left_spans, [(16, 1)])   # the "1"
        self.assertEqual(changed.right_spans, [(16, 1)])  # the "2"

    def test_unrelated_lines_get_no_character_marks(self):
        self.assertEqual(intraline("bEnabled=1", "; something else entirely"), ([], []))

    def test_summary_and_blocks(self):
        rows = diff_lines(OLD, NEW)
        s = summarize(rows)
        self.assertEqual((s.changed, s.added, s.removed, s.blocks), (1, 1, 1, 3))
        self.assertEqual(change_starts(rows), [1, 3, 7])
        self.assertTrue(summarize(diff_lines(OLD, OLD)).identical)

    def test_ignore_whitespace(self):
        a, b = ["key = 1", "x=2"], ["key=1 ", "x=2"]
        self.assertEqual(summarize(diff_lines(a, b)).changed, 1)
        self.assertTrue(summarize(diff_lines(["key  =  1"], ["key = 1"], ignore_whitespace=True)).identical)

    def test_replace_block_of_unequal_size(self):
        rows = diff_lines(["a", "b1", "b2", "c"], ["a", "B1", "c"])
        self.assertEqual([r.kind for r in rows], [EQUAL, CHANGED, REMOVED, EQUAL])

    def test_empty_sides(self):
        self.assertEqual([r.kind for r in diff_lines([], ["x"])], [ADDED])
        self.assertEqual([r.kind for r in diff_lines(["x"], [])], [REMOVED])

    def test_split_lines(self):
        self.assertEqual(split_lines("a\r\nb\n"), ["a", "b"])
        self.assertEqual(split_lines(""), [""])


class DataRelativeTests(unittest.TestCase):
    ROOTS = [(r"D:\MO2\mods", True), (r"D:\MO2\overwrite", False), (r"D:\Steam\Skyrim\Data", False)]

    def test_keeps_case_and_drops_the_mod_folder(self):
        self.assertEqual(data_relative(r"D:\MO2\mods\Main Menu\SKSE\Plugins\po3_X.ini", self.ROOTS),
                         r"SKSE\Plugins\po3_X.ini")
        self.assertEqual(data_relative("d:/mo2/OVERWRITE/SKSE/Plugins/x.ini", self.ROOTS), r"SKSE\Plugins\x.ini")
        self.assertEqual(data_relative(r"D:\Steam\Skyrim\Data\Skyrim.ini", self.ROOTS), "Skyrim.ini")

    def test_outside_every_root(self):
        self.assertIsNone(data_relative(r"C:\Temp\x.ini", self.ROOTS))
        self.assertIsNone(data_relative(r"D:\MO2\mods\OnlyAModFolder", self.ROOTS))


if __name__ == "__main__":
    unittest.main()
