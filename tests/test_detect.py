import unittest

import support  # noqa: F401  (puts src/ on the path)
from support import (BOS, INI_IN_TXT, JSON_MCM, JSONC, MO2_LOG, PAPYRUS_LOG, PSC, README, SKYRIM_INI, SPDLOG, SPID,
                     TOML)

from enhanced_editor.core.detect import Detection, detect, sniff


class DetectOrderTest(unittest.TestCase):
    def test_manual_wins(self):
        self.assertEqual(detect(JSON_MCM, "config.json", manual="ini"), Detection("ini", "manual"))

    def test_unknown_manual_is_ignored(self):
        self.assertEqual(detect(JSON_MCM, "config.json", manual="cobol").language, "json")

    def test_rule_beats_extension(self):
        self.assertEqual(detect(SKYRIM_INI, "MyMod_DISTR.ini"), Detection("spid", "rule"))
        self.assertEqual(detect("", "Foo_kid.INI"), Detection("spid", "rule"))

    def test_custom_rules(self):
        self.assertEqual(detect("", "notes.cfg", rules=[("*.cfg", "toml")]), Detection("toml", "rule"))

    def test_extension_decides(self):
        self.assertEqual(detect(README, "x.json"), Detection("json", "extension"))
        self.assertEqual(detect("", "EngineFixes.toml"), Detection("toml", "extension"))
        self.assertEqual(detect(TOML, "Skyrim.ini"), Detection("ini", "extension"))

    def test_windows_paths(self):
        self.assertEqual(detect("", r"C:\Mods\Foo\SKSE\Plugins\Bar_DISTR.ini").language, "spid")
        self.assertEqual(detect("", "Data/SKSE/Plugins/po3.toml").language, "toml")

    def test_txt_is_sniffed(self):
        self.assertEqual(detect(INI_IN_TXT, "settings.txt"), Detection("ini", "content"))
        self.assertEqual(detect(README, "readme.txt"), Detection("plain", "default"))

    def test_log_falls_back_to_log(self):
        self.assertEqual(detect("plugin loaded correctly\nall done", "skse64.log"), Detection("log", "extension"))
        self.assertEqual(detect(SPDLOG, "x.log"), Detection("log", "content"))

    def test_no_name(self):
        self.assertEqual(detect(""), Detection("plain", "default"))
        self.assertEqual(detect(JSON_MCM), Detection("json", "content"))


class SniffTest(unittest.TestCase):
    def test_json(self):
        self.assertEqual(sniff(JSON_MCM), "json")
        self.assertEqual(sniff("\ufeff" + JSON_MCM), "json")
        self.assertEqual(sniff('[{"a": 1}, {"a": 2}]'), "json")

    def test_jsonc(self):
        self.assertEqual(sniff(JSONC), "json")

    def test_broken_json_object(self):
        self.assertEqual(sniff('{\n  "a": 1,\n  "b": 2,\n  "c": '), "json")

    def test_ini_section_is_not_a_json_array(self):
        self.assertEqual(sniff(SKYRIM_INI), "ini")
        self.assertEqual(sniff(INI_IN_TXT), "ini")

    def test_toml(self):
        self.assertEqual(sniff(TOML), "toml")

    def test_ambiguous_ini_toml_is_one_of_them(self):
        self.assertIn(sniff("[Patches]\nMaxStdio = 8192\nEnable = true\n"), ("ini", "toml"))

    def test_spid_and_bos(self):
        self.assertEqual(sniff(SPID), "spid")
        self.assertEqual(sniff(BOS), "spid")

    def test_logs(self):
        self.assertEqual(sniff(PAPYRUS_LOG), "log")
        self.assertEqual(sniff(SPDLOG), "log")
        self.assertEqual(sniff(MO2_LOG), "log")

    def test_ini_section_named_info_is_not_a_log(self):
        self.assertEqual(sniff("[Info]\nname=foo\nauthor=bar\n"), "ini")

    # regressions found by running detection over a real mod list
    def test_xml_fragment_is_plain(self):
        xml = ('\t\t<hkobject name="#abc$12" class="hkbClipGenerator" signature="0x1">\n'
               '\t\t\t<hkparam name="userData">0</hkparam>\n'
               '\t\t\t<hkparam name="name">SomeClip</hkparam>\n'
               '\t\t</hkobject>\n')
        self.assertIsNone(sniff(xml))
        self.assertIsNone(sniff('<?xml version="1.0"?>\n<config>\n  <moduleName>X</moduleName>\n</config>\n'))

    def test_ini_with_dotted_keys_and_semicolon_comments(self):
        ini = ("; ======\n[Input]\n; ======\ncontrols.pc.search = 57 ; SPACE\n"
               "controls.pc.switchTab = 56 ; ALT\ncontrols.gamepad.sortOrder = 272 ; LEFT_THUMB\n")
        self.assertEqual(sniff(ini), "ini")

    def test_semicolon_separated_list_is_plain(self):
        lst = "".join(f"skyrim.esm;000E1EC{i};TreeFern0{i},Scale=2\n" for i in range(6))
        self.assertIsNone(sniff(lst))

    def test_prose_is_plain(self):
        self.assertIsNone(sniff(README))
        self.assertIsNone(sniff(""))
        self.assertIsNone(sniff("\n\n  \n"))


class PapyrusTest(unittest.TestCase):
    def test_extension(self):
        self.assertEqual(detect("", r"Scripts\Source\Foo.PSC"), Detection("papyrus", "extension"))

    def test_content(self):
        self.assertEqual(detect(PSC, "script.txt"), Detection("papyrus", "content"))
        self.assertEqual(sniff(PSC.replace("\n", "\r\n")), "papyrus")

    def test_talking_about_scripts_is_not_a_script(self):
        self.assertNotEqual(sniff("Every script has a header.\nScriptName Foo goes on the first line.\n"), "papyrus")


if __name__ == "__main__":
    unittest.main()
