import unittest

import support  # noqa: F401  (puts src/ on the path)
from enhanced_editor.core.editops import (comment_prefix, detect_indent, enter_indent, indent_lines, move_lines,
                                          outdent_lines, smart_home, spaces_to_next_stop, toggle_comment)


class IndentTests(unittest.TestCase):
    def test_detect_from_setting(self):
        self.assertEqual(detect_indent("x", "tab"), "\t")
        self.assertEqual(detect_indent("x", "2"), "  ")
        self.assertEqual(detect_indent("x", "4"), "    ")

    def test_detect_from_text(self):
        self.assertEqual(detect_indent('{\n\t"a": 1,\n\t"b": {\n\t\t"c": 2\n\t}\n}'), "\t")
        self.assertEqual(detect_indent('{\n  "a": 1,\n  "b": {\n    "c": 2\n  }\n}'), "  ")
        self.assertEqual(detect_indent('{\n    "a": 1,\n    "b": {\n        "c": 2\n    }\n}'), "    ")
        self.assertEqual(detect_indent("[General]\nbEnabled=1\n"), "    ")  # nothing indented: the default

    def test_indent_skips_blank_lines(self):
        self.assertEqual(indent_lines(["a", "", "  b"], "    "), ["    a", "", "      b"])

    def test_outdent(self):
        self.assertEqual(outdent_lines(["    a", "\tb", "  c", "d", "      e"], "    "), ["a", "b", "c", "d", "  e"])
        self.assertEqual(outdent_lines(["\t\ta", "    b"], "\t"), ["\ta", "b"])

    def test_tab_without_selection_goes_to_the_next_stop(self):
        self.assertEqual(spaces_to_next_stop(0, "    "), "    ")
        self.assertEqual(spaces_to_next_stop(5, "    "), "   ")
        self.assertEqual(spaces_to_next_stop(3, "\t"), "\t")


class CommentTests(unittest.TestCase):
    def test_prefix_per_language(self):
        self.assertEqual(comment_prefix("ini"), ";")
        self.assertEqual(comment_prefix("spid"), ";")
        self.assertEqual(comment_prefix("papyrus", "# a\n# b\n"), ";")
        self.assertEqual(comment_prefix("toml"), "# ")
        self.assertIsNone(comment_prefix("json"))
        self.assertIsNone(comment_prefix("plain"))
        self.assertIsNone(comment_prefix("log"))

    def test_ini_that_uses_hashes_keeps_hashes(self):
        self.assertEqual(comment_prefix("ini", "# one\n# two\n[S]\nk=v\n"), "#")
        self.assertEqual(comment_prefix("ini", "; one\n# two\n; three\n"), ";")

    def test_comment_and_uncomment_round_trip(self):
        lines = ["[Display]", "fShadowDistance=8000", "", "bSnow=0"]
        commented = toggle_comment(lines, ";")
        self.assertEqual(commented, [";[Display]", ";fShadowDistance=8000", "", ";bSnow=0"])
        self.assertEqual(toggle_comment(commented, ";"), lines)

    def test_mixed_selection_comments_everything(self):
        self.assertEqual(toggle_comment([";a", "b"], ";"), [";;a", ";b"])

    def test_aligned_to_the_smallest_indent(self):
        self.assertEqual(toggle_comment(["  a = 1", "    b = 2"], "# "), ["  # a = 1", "  #   b = 2"])
        self.assertEqual(toggle_comment(["  # a = 1", "  #   b = 2"], "# "), ["  a = 1", "    b = 2"])

    def test_uncomment_without_the_space(self):
        self.assertEqual(toggle_comment(["#a = 1"], "# "), ["a = 1"])

    def test_blank_only(self):
        self.assertEqual(toggle_comment(["", "  "], ";"), ["", "  "])


class CursorTests(unittest.TestCase):
    def test_smart_home(self):
        self.assertEqual(smart_home("    key = 1", 9), 4)
        self.assertEqual(smart_home("    key = 1", 4), 0)
        self.assertEqual(smart_home("    key = 1", 0), 4)
        self.assertEqual(smart_home("key", 2), 0)
        self.assertEqual(smart_home("    ", 2), 0)

    def test_enter_keeps_indentation(self):
        self.assertEqual(enter_indent("    key = 1", 11), "    ")
        self.assertEqual(enter_indent("\tkey", 4), "\t")
        self.assertEqual(enter_indent("    key", 2), "  ")  # cursor inside the indentation


class MoveTests(unittest.TestCase):
    def test_move_up_and_down(self):
        lines = ["a", "b", "c", "d"]
        self.assertEqual(move_lines(lines, 1, 2, -1), (["b", "c", "a", "d"], 0))
        self.assertEqual(move_lines(lines, 1, 2, 1), (["a", "d", "b", "c"], 2))

    def test_edges(self):
        self.assertIsNone(move_lines(["a", "b"], 0, 0, -1))
        self.assertIsNone(move_lines(["a", "b"], 1, 1, 1))
        self.assertIsNone(move_lines(["a", "b"], 0, 1, 1))


if __name__ == "__main__":
    unittest.main()
