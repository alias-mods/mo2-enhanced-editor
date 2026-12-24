"""The plugin object against a stand-in for mobase: file types and Preview Base. Needs PyQt6; skipped without."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import support  # noqa: F401  (puts src/ on the path)

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QMessageBox
except ImportError:  # pragma: no cover
    QApplication = None

EDITOR, BASE = "Enhanced Editor", "Preview Base"


class Organizer:
    """`base`: Preview Base's blacklist, or None while it is not registered."""

    def __init__(self, folder, base=None, off=""):
        self.folder = folder
        self.stored = {(EDITOR, "preview_types_off"): off}
        if base is not None:
            self.stored[BASE, "blacklisted_extensions"] = base
        self.changed = None

    def pluginDataPath(self):  # noqa: N802
        return self.folder

    def onUserInterfaceInitialized(self, callback):  # noqa: N802
        self.ready = callback

    def onPluginSettingChanged(self, callback):  # noqa: N802
        self.changed = callback

    def pluginSetting(self, plugin, key):  # noqa: N802
        return self.stored.get((plugin, key))

    def setPluginSetting(self, plugin, key, value):  # noqa: N802
        old, self.stored[plugin, key] = self.stored.get((plugin, key)), value
        self.changed(plugin, key, old, value)

    @property
    def blacklist(self):
        return self.stored.get((BASE, "blacklisted_extensions"))


@unittest.skipIf(QApplication is None, "PyQt6 is not installed")
class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        fake = types.ModuleType("mobase")
        fake.IPluginPreview = type("IPluginPreview", (), {})
        fake.IPluginTool = type("IPluginTool", (), {})
        fake.__getattr__ = lambda name: mock.MagicMock(name=name)   # annotations: IOrganizer, VersionInfo ...
        with mock.patch.dict(sys.modules, {"mobase": fake}):
            from enhanced_editor import plugin
        cls.module = plugin

    def start(self, **kwargs):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        organizer = Organizer(folder.name, **kwargs)
        plugin = self.module.EnhancedEditorPlugin()
        self.assertTrue(plugin.init(organizer))
        self.addCleanup(setattr, self.module.LanguageButton, "settings_opener", None)
        return plugin, organizer

    def test_all_types_on_and_preview_base_left_alone(self):
        plugin, organizer = self.start()
        self.assertEqual(plugin.supportedExtensions(),
                         {"txt", "ini", "json", "jsonc", "json5", "toml", "log", "cfg", "psc"})
        self.assertIsNone(organizer.blacklist)

    def test_start_shows_no_question(self):
        _, organizer = self.start()
        organizer.stored[BASE, "blacklisted_extensions"] = ""   # registered after us, as on Windows
        with mock.patch.object(QMessageBox, "question") as question, \
                mock.patch.object(self.module, "EditorHook"):
            organizer.ready(None)
        question.assert_not_called()
        self.assertEqual(organizer.blacklist, "")

    def test_a_type_turned_off_applies_at_once(self):
        plugin, organizer = self.start()
        organizer.setPluginSetting(EDITOR, "preview_types_off", "txt")
        self.assertNotIn("txt", plugin.supportedExtensions())
        organizer.setPluginSetting(EDITOR, "preview_types_off", "")
        self.assertIn("txt", plugin.supportedExtensions())

    def test_a_type_turned_off_goes_back_to_preview_base(self):
        _, organizer = self.start()
        organizer.stored[BASE, "blacklisted_extensions"] = "ini,png,psc,txt"   # left by 1.0 / 1.1
        organizer.setPluginSetting(EDITOR, "preview_types_off", "txt")
        self.assertEqual(organizer.blacklist, "ini,png,psc")

    def test_preview_base_registered_first(self):
        _, organizer = self.start(base="png", off="txt,json,log,cfg")
        self.assertEqual(organizer.blacklist, "png,ini,psc,toml")


if __name__ == "__main__":
    unittest.main()
