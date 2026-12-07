"""The release zip has the layout MO2 users expect (run: py -m unittest discover -s tests)."""
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
build_release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_release)


class BuildReleaseTest(unittest.TestCase):
    def test_version_is_semver(self):
        self.assertRegex(build_release.read_version(), r"^\d+\.\d+\.\d+")

    def test_archive_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_release.DIST = Path(tmp)
            out = build_release.build(build_release.read_version(), build_release.collect())
            with zipfile.ZipFile(out) as z:  # closed before the temp dir is removed (Windows file locks)
                names = z.namelist()
        self.assertIn("plugins/enhanced_editor/__init__.py", names)
        self.assertIn("plugins/enhanced_editor/version.py", names)
        self.assertIn("plugins/enhanced_editor/LICENSE", names)
        self.assertIn("plugins/enhanced_editor/README.md", names)
        self.assertTrue(all(n.startswith("plugins/enhanced_editor/") for n in names), names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])

    def test_build_is_reproducible(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            build_release.DIST = Path(a)
            first = build_release.build("0.0.0", build_release.collect()).read_bytes()
            build_release.DIST = Path(b)
            second = build_release.build("0.0.0", build_release.collect()).read_bytes()
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
