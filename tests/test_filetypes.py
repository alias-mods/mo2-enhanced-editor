"""Which file types the preview takes, and the edits to Preview Base's blacklist."""
import unittest

import support  # noqa: F401  (puts src/ on the path)
from enhanced_editor.core.filetypes import (FILE_TYPES, blacklist_with, blacklist_without, extensions_of,
                                            parse_extensions, supported, types_off)


class FileTypesTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_extensions(" txt, .INI,,json "), {"txt", "ini", "json"})
        self.assertEqual(parse_extensions(""), set())

    def test_everything_is_on_by_default(self):
        self.assertEqual(supported(""), extensions_of(FILE_TYPES))
        self.assertLessEqual({"txt", "json5", "psc"}, supported(""))

    def test_turned_off(self):
        self.assertEqual(types_off("JSON, .txt, nonsense"), ["txt", "json"])
        self.assertEqual(supported("") - supported("json,txt"), {"txt", "json", "jsonc", "json5"})

    def test_blacklist_with(self):
        self.assertEqual(blacklist_with("", {"txt", "ini"}), "ini,txt")
        self.assertEqual(blacklist_with("png, TXT", {"txt", "ini"}), "png, TXT,ini")
        self.assertEqual(blacklist_with("png, TXT", {"txt"}), "png, TXT")

    def test_blacklist_without(self):
        self.assertEqual(blacklist_without("png, TXT,ini", {"txt"}), "png,ini")
        self.assertEqual(blacklist_without("png, ini", {"txt"}), "png, ini")


if __name__ == "__main__":
    unittest.main()
