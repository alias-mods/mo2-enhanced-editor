"""Merge by key, block copy, and the save helpers (pure Python)."""
import codecs
import os
import tempfile
import unittest

import support  # noqa: F401  (puts src/ on the path)
from support import sample

from enhanced_editor.core.diff import block_at, diff_lines, take_block
from enhanced_editor.core.merge import merge_values, parse
from enhanced_editor.core.saving import (TextFormat, default_mod_name, encode_text, is_inside, join_lines,
                                         mod_name_problem, priority_above, text_format, write_atomic)
from enhanced_editor.core.textio import decode_bytes

MINE = sample("""
    [Settings]
    iPlaybackMode=2
    bPlayAudio = false ; I hate the music
    fPlaybackChance = 100.0
    bOldSetting = 1

    [Hotkeys]
    iStopKey = 8
    """)

NEW = sample("""
    ; Main Menu Video 2.0
    [Settings]
    ; 0 = once, 1 = next, 2 = loop
    iPlaybackMode = 0
    bPlayAudio = true ; play the video's audio
    ; new in 2.0
    bShowStats = false
    fPlaybackChance = 100.0

    [Hotkeys]
    iStopKey = 14
    """)


class IniMergeTests(unittest.TestCase):
    def setUp(self):
        self.r = merge_values(NEW, MINE, "ini")
        self.lines = self.r.text.split("\n")

    def test_layout_of_the_new_file(self):
        self.assertEqual(self.lines[0], "; Main Menu Video 2.0")
        self.assertIn("; new in 2.0", self.lines)
        self.assertIn("bShowStats = false", self.lines)

    def test_my_values_with_the_new_spacing(self):
        self.assertIn("iPlaybackMode = 2", self.lines)
        self.assertIn("bPlayAudio = false ; I hate the music", self.lines)
        self.assertIn("iStopKey = 8", self.lines)

    def test_report(self):
        self.assertEqual(self.r.kept, ["[Settings] iPlaybackMode", "[Settings] bPlayAudio", "[Hotkeys] iStopKey"])
        self.assertEqual(self.r.same, 1)
        self.assertEqual(self.r.new, ["[Settings] bShowStats"])
        self.assertEqual(self.r.dropped, ["[Settings] bOldSetting"])
        self.assertIn("3 of your values kept", self.r.summary())

    def test_case_insensitive_and_same_value_takes_the_new_comment(self):
        r = merge_values("[A]\nKey = 1 ; new note\n", "[a]\nkey=1 ; old note\n", "ini")
        self.assertEqual(r.text, "[A]\nKey = 1 ; new note\n")
        self.assertEqual((r.same, r.kept), (1, []))

    def test_duplicate_keys_match_in_order(self):
        r = merge_values("[L]\nx = a\nx = b\nx = c\n", "[L]\nx = 1\nx = 2\n", "ini")
        self.assertEqual(r.text, "[L]\nx = 1\nx = 2\nx = c\n")
        self.assertEqual(r.new, ["[L] x #3"])

    def test_keys_before_any_section(self):
        r = merge_values("a = 1\n[S]\nb = 2\n", "a = 9\n", "ini")
        self.assertEqual(r.text, "a = 9\n[S]\nb = 2\n")

    def test_unknown_language(self):
        with self.assertRaises(ValueError):
            merge_values("", "", "json")


class TomlMergeTests(unittest.TestCase):
    NEW = sample('''
        # EngineFixes 7
        [Patches]
        MaxStdio = 8192
        Paths = [
            "a",
            "b",
        ]
        Notes = """
        x = 1
        """
        Fresh = true

        [[preset]]
        name = "one"
        [[preset]]
        name = "two"
        ''')
    MINE = sample('''
        [Patches]
        MaxStdio = 2048
        Paths = ["mine"]
        Notes = "short"

        [[preset]]
        name = "first"
        [[preset]]
        name = "two"
        ''')

    def test_multiline_values_and_array_tables(self):
        r = merge_values(self.NEW, self.MINE, "toml")
        self.assertEqual(r.text, sample('''
            # EngineFixes 7
            [Patches]
            MaxStdio = 2048
            Paths = ["mine"]
            Notes = "short"
            Fresh = true

            [[preset]]
            name = "first"
            [[preset]]
            name = "two"
            '''))
        self.assertEqual(r.new, ["[Patches] Fresh"])
        self.assertEqual(r.same, 1)

    def test_a_key_inside_a_multiline_string_is_not_a_key(self):
        keys = [e.key for e in parse(self.NEW.split("\n"), "toml")]
        self.assertEqual(keys, ["MaxStdio", "Paths", "Notes", "Fresh", "name", "name"])

    def test_my_multiline_value_replaces_a_single_line(self):
        r = merge_values("a = 1\nb = 2\n", 'a = [\n  1,\n  2,\n]\n', "toml")
        self.assertEqual(r.text, "a = [\n  1,\n  2,\n]\nb = 2\n")


class TakeBlockTests(unittest.TestCase):
    A = ["one", "two", "three", "four"]
    B = ["one", "TWO", "extra", "three"]

    def setUp(self):
        self.rows = diff_lines(self.A, self.B)

    def test_block_at(self):
        self.assertIsNone(block_at(self.rows, 0))
        start, end = block_at(self.rows, 2)
        self.assertEqual(start, 1)
        self.assertTrue(all(r.kind != "equal" for r in self.rows[start:end]))

    def test_take_into_left_and_right(self):
        start, end = block_at(self.rows, 1)
        self.assertEqual(take_block(self.rows, start, end, self.A, self.B, "left"),
                         ["one", "TWO", "extra", "three", "four"])
        self.assertEqual(take_block(self.rows, start, end, self.A, self.B, "right"), ["one", "two", "three"])

    def test_a_block_only_on_one_side(self):
        rows = diff_lines(["a", "c"], ["a", "b", "c"])
        start, end = block_at(rows, 1)
        self.assertEqual(take_block(rows, start, end, ["a", "c"], ["a", "b", "c"], "left"), ["a", "b", "c"])
        self.assertEqual(take_block(rows, start, end, ["a", "c"], ["a", "b", "c"], "right"), ["a", "c"])


class SavingTests(unittest.TestCase):
    def test_round_trip_keeps_encoding_bom_and_line_ends(self):
        for raw in (b"a=1\r\nb=2\r\n", codecs.BOM_UTF8 + "é=1\n".encode(), "x=é\r\n".encode("cp1252"),
                    codecs.BOM_UTF16_LE + "k=v\r\n".encode("utf-16-le")):
            text, encoding = decode_bytes(raw)
            fmt = text_format(text, encoding)
            edited = text.replace("\r\n", "\n")  # what an editor hands back
            self.assertEqual(encode_text(edited, fmt), (raw, encoding))

    def test_cp1252_falls_back_to_utf8(self):
        data, used = encode_text("snow = ❄\n", TextFormat("Windows-1252"))
        self.assertEqual((data, used), ("snow = ❄\n".encode(), "UTF-8"))

    def test_join_lines(self):
        self.assertEqual(join_lines(["a", "b"], TextFormat()), "a\nb\n")
        self.assertEqual(join_lines(["a", "b"], TextFormat(final_newline=False)), "a\nb")
        self.assertEqual(join_lines([], TextFormat()), "")

    def test_write_atomic_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "x.ini")
            write_atomic(path, b"one")
            write_atomic(path, b"two", backup=True)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"two")
            with open(path + ".bak", "rb") as f:
                self.assertEqual(f.read(), b"one")
            self.assertEqual(sorted(os.listdir(os.path.dirname(path))), ["x.ini", "x.ini.bak"])

    def test_is_inside(self):
        self.assertTrue(is_inside(r"C:\MO2\mods\A\x.ini", r"C:\mo2\Mods"))
        self.assertFalse(is_inside(r"C:\MO2\mods2\x.ini", r"C:\MO2\mods"))
        self.assertFalse(is_inside(r"C:\MO2\mods", r"C:\MO2\mods"))

    def test_mod_names(self):
        self.assertEqual(default_mod_name(r"SKSE\Plugins\po3.ini"), "po3.ini (edited)")
        self.assertIsNone(mod_name_problem("My Configs"))
        for bad in ("", "  ", "a/b", "a:b", "x.", "CON", "overwrite", "Stuff_separator"):
            self.assertIsNotNone(mod_name_problem(bad), bad)

    def test_priority_above(self):
        self.assertEqual(priority_above(new=500, winner=40), 41)  # from above: one past the winner
        self.assertEqual(priority_above(new=10, winner=40), 40)   # from below: MO2 shifts the winner down


if __name__ == "__main__":
    unittest.main()
