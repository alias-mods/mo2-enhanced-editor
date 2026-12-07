import json
import os
import tempfile
import unittest

import support  # noqa: F401  (puts src/ on the path)

from enhanced_editor.core.detect import DEFAULT_RULES, DEFAULT_RULES_TEXT, parse_rules
from enhanced_editor.core.store import ChoiceStore, file_key
from enhanced_editor.core.textio import decode_bytes, read_text


class FileKeyTest(unittest.TestCase):
    ROOTS = [(r"D:\MO2\mods", True), (r"D:\MO2\overwrite", False), ("D:/Steam/Skyrim/Data", False)]

    def test_mod_folder_is_dropped(self):
        self.assertEqual(file_key(r"D:\MO2\mods\My Mod\SKSE\Plugins\Foo_DISTR.ini", self.ROOTS),
                         "skse/plugins/foo_distr.ini")

    def test_same_file_in_two_mods_shares_a_key(self):
        a = file_key(r"D:\MO2\mods\Mod A\interface\skyui\config.txt", self.ROOTS)
        b = file_key("d:/mo2/MODS/Mod B (renamed)/Interface/SkyUI/config.txt", self.ROOTS)
        self.assertEqual(a, b)

    def test_overwrite_and_data(self):
        self.assertEqual(file_key(r"D:\MO2\overwrite\SKSE\Plugins\x.ini", self.ROOTS), "skse/plugins/x.ini")
        self.assertEqual(file_key(r"D:\Steam\Skyrim\Data\Skyrim.ini", self.ROOTS), "skyrim.ini")

    def test_outside_roots(self):
        self.assertEqual(file_key(r"C:\Temp\Notes.TXT", self.ROOTS), "temp/notes.txt")
        self.assertEqual(file_key("interface/translations/x.txt"), "interface/translations/x.txt")

    def test_root_prefix_must_be_a_folder(self):
        self.assertEqual(file_key(r"D:\MO2\modsX\a.txt", self.ROOTS), "mo2/modsx/a.txt")


class ChoiceStoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "choices.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_roundtrip(self):
        s = ChoiceStore(self.path)
        self.assertIsNone(s.get("a.txt"))
        s.set("a.txt", "ini")
        s.set("b.txt", "toml")
        self.assertEqual(ChoiceStore(self.path).get("a.txt"), "ini")
        self.assertEqual(len(ChoiceStore(self.path)), 2)
        s.set("a.txt", None)
        self.assertIsNone(ChoiceStore(self.path).get("a.txt"))
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"version": 1, "files": {"b.txt": "toml"}})

    def test_unknown_language_is_refused(self):
        with self.assertRaises(ValueError):
            ChoiceStore(self.path).set("a.txt", "cobol")

    def test_clear(self):
        s = ChoiceStore(self.path)
        s.set("a", "ini")
        s.set("b", "log")
        self.assertEqual(s.clear(), 2)
        self.assertEqual(len(ChoiceStore(self.path)), 0)

    def test_broken_or_odd_files_start_empty(self):
        os.makedirs(os.path.dirname(self.path))
        for content in ("{not json", "[1, 2]", '{"files": {"a": "cobol", "b": "ini", "c": 3}}'):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(content)
            s = ChoiceStore(self.path)
            self.assertIsNone(s.get("a"))
            self.assertIsNone(s.get("c"))
        self.assertEqual(ChoiceStore(self.path).get("b"), "ini")

    def test_nothing_written_until_a_change(self):
        s = ChoiceStore(self.path)
        s.get("x")
        s.set("x", None)
        self.assertFalse(os.path.exists(self.path))


class RulesTest(unittest.TestCase):
    def test_default_text_roundtrips(self):
        self.assertEqual(parse_rules(DEFAULT_RULES_TEXT), list(DEFAULT_RULES))

    def test_parsing(self):
        self.assertEqual(parse_rules(" *.cfg = INI ;; bad ; x=cobol;\n*.txt=log=1\n=ini;notes.md=plain"),
                         [("*.cfg", "ini"), ("notes.md", "plain")])


class DecodeTest(unittest.TestCase):
    def test_encodings(self):
        self.assertEqual(decode_bytes("é".encode("utf-8")), ("é", "UTF-8"))
        self.assertEqual(decode_bytes(b"\xef\xbb\xbfa=1"), ("a=1", "UTF-8 BOM"))
        self.assertEqual(decode_bytes("a=é".encode("utf-16")), ("a=é", "UTF-16 LE"))
        self.assertEqual(decode_bytes("é".encode("cp1252")), ("é", "Windows-1252"))

    def test_cut_inside_a_utf8_character(self):
        data = ("abc" + "é").encode("utf-8")[:-1]
        self.assertEqual(decode_bytes(data, truncated=True), ("abc", "UTF-8"))

    def test_read_text_limit(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "big.log")
            with open(p, "wb") as f:
                f.write(b"x" * 100)
            self.assertEqual(read_text(p, limit=10), ("x" * 10, "UTF-8", True))
            self.assertEqual(read_text(p, limit=100), ("x" * 100, "UTF-8", False))


if __name__ == "__main__":
    unittest.main()
