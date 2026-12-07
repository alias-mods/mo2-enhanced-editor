import unittest

import support  # noqa: F401  (puts src/ on the path)

from enhanced_editor.core.model import TOKENS
from enhanced_editor.core.themes import DARK, LIGHT, contrast_ratio, hex_to_rgb, is_dark, palette_for

# editor backgrounds the palettes must stay readable on (MO2's bundled dark and light styles sit in these ranges)
DARK_BACKGROUNDS = ["#1E1E1E", "#252526", "#2D2D30", "#323232"]
LIGHT_BACKGROUNDS = ["#FFFFFF", "#F5F5F5", "#F0F0F0"]
# de-emphasised on purpose: they only need to be legible (WCAG 3:1), everything else needs 4.5:1
SOFT = {"comment", "punctuation", "timestamp", "debug"}


class ContrastTest(unittest.TestCase):
    def check(self, palette, backgrounds):
        for bg in backgrounds:
            for token in TOKENS:
                need = 3.0 if token in SOFT else 4.5
                ratio = contrast_ratio(palette.tokens[token].color, bg)
                self.assertGreaterEqual(ratio, need, f"{palette.name} {token} on {bg}: {ratio:.2f}")

    def test_dark(self):
        self.check(DARK, DARK_BACKGROUNDS)

    def test_light(self):
        self.check(LIGHT, LIGHT_BACKGROUNDS)

    def test_base_text(self):
        for p in (DARK, LIGHT):
            self.assertGreaterEqual(contrast_ratio(p.base["foreground"], p.base["background"]), 7)
            self.assertGreaterEqual(contrast_ratio(p.base["gutter_foreground"], p.base["background"]), 3)


    def test_tokens_readable_on_diff_backgrounds(self):
        for p in (DARK, LIGHT):
            for key in ("diff_removed", "diff_added", "diff_changed", "diff_char"):
                for token in TOKENS:
                    ratio = contrast_ratio(p.tokens[token].color, p.base[key])
                    self.assertGreaterEqual(ratio, 3.0, f"{p.name} {token} on {key}: {ratio:.2f}")
                self.assertGreaterEqual(contrast_ratio(p.base["foreground"], p.base[key]), 7, f"{p.name} {key}")


class PickTest(unittest.TestCase):
    def test_is_dark(self):
        self.assertTrue(is_dark("#1E1E1E"))
        self.assertTrue(is_dark((45, 45, 48)))
        self.assertFalse(is_dark("#FFFFFF"))
        self.assertFalse(is_dark("#F0F0F0"))
        self.assertFalse(is_dark("#BBB"))

    def test_palette_for(self):
        self.assertIs(palette_for("light", "#000000"), LIGHT)
        self.assertIs(palette_for("dark", "#FFFFFF"), DARK)
        self.assertIs(palette_for("auto", "#202020"), DARK)
        self.assertIs(palette_for("auto", "#FAFAFA"), LIGHT)
        self.assertIs(palette_for(), DARK)

    def test_hex_parsing(self):
        self.assertEqual(hex_to_rgb("#0a0B0c"), (10, 11, 12))
        with self.assertRaises(ValueError):
            hex_to_rgb("#12345")


if __name__ == "__main__":
    unittest.main()
