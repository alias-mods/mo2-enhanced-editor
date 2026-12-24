import unittest

import support  # noqa: F401  (puts src/ on the path)
from support import BOS, JSON_MCM, JSONC, PAPYRUS_LOG, PSC, SKYRIM_INI, SPDLOG, SPID, TOML, toks

from enhanced_editor.core.lexers import LEXERS, lex_ini, lex_json, lex_log, lex_papyrus, lex_spid, lex_text, lex_toml
from enhanced_editor.core.model import TOKENS, Span, to_utf16

UESC = "\\" + "u00e9"  # the six characters backslash-u-0-0-e-9


class IniTest(unittest.TestCase):
    def test_section(self):
        t, _ = toks(lex_ini, "[Display]")
        self.assertEqual(t, [("[", "punctuation"), ("Display", "section"), ("]", "punctuation")])

    def test_section_with_comment(self):
        t, _ = toks(lex_ini, "[Display] ; graphics")
        self.assertIn(("; graphics", "comment"), t)

    def test_key_number(self):
        t, _ = toks(lex_ini, "fShadowDistance=8000.0000")
        self.assertEqual(t, [("fShadowDistance", "key"), ("=", "punctuation"), ("8000.0000", "number")])

    def test_inline_comment(self):
        t, _ = toks(lex_ini, "bEnableImprovedSnow=0 ; turned off")
        self.assertEqual(t[2:], [("0", "number"), ("; turned off", "comment")])

    def test_empty_value_then_comment(self):
        t, _ = toks(lex_ini, "sFoo= ; note")
        self.assertEqual(t[-1], ("; note", "comment"))

    def test_bare_text_value_has_no_token(self):
        t, _ = toks(lex_ini, "sResourceArchiveList2=Skyrim - Voices_en0.bsa, Skyrim - Textures0.bsa")
        self.assertEqual([tok for _, tok in t], ["key", "punctuation"])

    def test_values(self):
        self.assertIn(('"quoted value"', "string"), toks(lex_ini, 'sName="quoted value"')[0])
        self.assertIn(("true", "constant"), toks(lex_ini, "bOn = true")[0])
        self.assertIn(("0x1F", "number"), toks(lex_ini, "iColor=0x1F")[0])
        self.assertIn(("1, 2, 3", "number"), toks(lex_ini, "list=1, 2, 3")[0])

    def test_hash_in_value_is_not_a_comment(self):
        t, _ = toks(lex_ini, "color = #FFFFFF")
        self.assertNotIn("comment", [tok for _, tok in t])

    def test_comment_lines(self):
        self.assertEqual(toks(lex_ini, "  ; note")[0], [("; note", "comment")])
        self.assertEqual(toks(lex_ini, "# note")[0], [("# note", "comment")])

    def test_whole_sample_has_no_state(self):
        self.assertTrue(all(isinstance(spans, list) for spans in lex_text(SKYRIM_INI, "ini")))


class TomlTest(unittest.TestCase):
    def test_table_and_array_table(self):
        self.assertEqual(toks(lex_toml, "[Patches]")[0],
                         [("[", "punctuation"), ("Patches", "section"), ("]", "punctuation")])
        self.assertEqual(toks(lex_toml, "[[presets]] # list")[0],
                         [("[[", "punctuation"), ("presets", "section"), ("]]", "punctuation"),
                          ("# list", "comment")])

    def test_dotted_and_quoted_keys(self):
        self.assertEqual(toks(lex_toml, "a.b = 1")[0][0], ("a.b", "key"))
        self.assertEqual(toks(lex_toml, '"my key" = 1')[0][0], ('"my key"', "key"))

    def test_values(self):
        t, _ = toks(lex_toml, "paths = [\"a\", 'b'] # two")
        self.assertIn(('"a"', "string"), t)
        self.assertIn(("'b'", "string"), t)
        self.assertEqual(t[-1], ("# two", "comment"))
        self.assertIn(("8_192", "number"), toks(lex_toml, "MaxStdio = 8_192")[0])
        self.assertIn(("true", "constant"), toks(lex_toml, "x = true")[0])
        self.assertIn(("2026-12-06T18:30:00Z", "number"), toks(lex_toml, "released = 2026-12-06T18:30:00Z")[0])
        self.assertIn(("-inf", "number"), toks(lex_toml, "x = -inf")[0])

    def test_inline_table_keys(self):
        t, _ = toks(lex_toml, "point = { x = 1, y = 2 }")
        self.assertEqual([s for s, tok in t if tok == "key"], ["point", "x", "y"])

    def test_escapes(self):
        t, _ = toks(lex_toml, r'msg = "a\tb' + UESC + '"')
        self.assertEqual([s for s, tok in t if tok == "escape"], [r"\t", UESC])
        t, _ = toks(lex_toml, r"raw = 'a\tb'")
        self.assertNotIn("escape", [tok for _, tok in t])

    def test_multiline_string_state(self):
        t, state = toks(lex_toml, 'notes = """')
        self.assertNotEqual(state & 3, 0)
        t, state = toks(lex_toml, "middle = not a key", state)
        self.assertEqual(t, [("middle = not a key", "string")])
        t, state = toks(lex_toml, 'end""" # done', state)
        self.assertEqual(t[0], ('end"""', "string"))
        self.assertEqual(t[-1], ("# done", "comment"))
        self.assertEqual(state, 0)

    def test_nested_array_line_is_not_a_header(self):
        _, state = toks(lex_toml, "matrix = [")
        t, state = toks(lex_toml, '  ["a"],', state)
        self.assertNotIn("section", [tok for _, tok in t])
        _, state = toks(lex_toml, "]", state)
        self.assertEqual(state, 0)
        self.assertIn("section", [tok for _, tok in toks(lex_toml, "[next]", state)[0]])

    def test_sample_ends_clean(self):
        state = 0
        for line in TOML.split("\n"):
            _, state = lex_toml(line, state)
        self.assertEqual(state, 0)


class JsonTest(unittest.TestCase):
    def test_keys_strings_values(self):
        t, _ = toks(lex_json, '  "min": -1.5e3, "on": true, "name": "x", "none": null')
        self.assertEqual([s for s, tok in t if tok == "key"], ['"min"', '"on"', '"name"', '"none"'])
        self.assertIn(("-1.5e3", "number"), t)
        self.assertIn(("true", "constant"), t)
        self.assertIn(('"x"', "string"), t)
        self.assertIn(("null", "constant"), t)

    def test_escapes(self):
        t, _ = toks(lex_json, r'"a": "line\nquote\" ' + UESC + '"')
        self.assertEqual([s for s, tok in t if tok == "escape"], [r"\n", r"\"", UESC])

    def test_url_is_not_a_comment(self):
        t, _ = toks(lex_json, '"url": "http://example.com" // real comment')
        self.assertEqual(t[-1], ("// real comment", "comment"))
        self.assertIn(('"http://example.com"', "string"), t)

    def test_block_comment_across_lines(self):
        t, state = toks(lex_json, '"a": 1, /* starts')
        self.assertEqual((t[-1], state), (("/* starts", "comment"), 1))
        t, state = toks(lex_json, "still comment", state)
        self.assertEqual((t, state), ([("still comment", "comment")], 1))
        t, state = toks(lex_json, 'ends */ "b": 2', state)
        self.assertEqual(t[0], ("ends */", "comment"))
        self.assertIn(('"b"', "key"), t)
        self.assertEqual(state, 0)

    def test_samples(self):
        for text in (JSON_MCM, JSONC):
            state = 0
            for line in text.split("\n"):
                _, state = lex_json(line, state)
            self.assertEqual(state, 0)


class SpidTest(unittest.TestCase):
    def test_distribution_line(self):
        t, _ = toks(lex_spid, "Spell = 0x12FCD~Skyrim.esm|ActorTypeNPC|BanditFaction|5/20|NONE|NONE|50")
        self.assertEqual(t[:5], [("Spell", "key"), ("=", "punctuation"), ("0x12FCD", "formid"),
                                 ("~", "punctuation"), ("Skyrim.esm", "plugin")])
        self.assertIn(("5", "number"), t)
        self.assertIn(("20", "number"), t)
        self.assertIn(("50", "number"), t)
        self.assertEqual([s for s, tok in t if tok == "constant"], ["NONE", "NONE"])
        self.assertEqual(sum(1 for s, _ in t if s == "|"), 6)

    def test_plugin_with_spaces_and_standalone_plugin(self):
        t, _ = toks(lex_spid, "Item = 0x800~My Cool Mod.esp|NONE|Dawnguard.esm")
        self.assertEqual([s for s, tok in t if tok == "plugin"], ["My Cool Mod.esp", "Dawnguard.esm"])

    def test_filter_prefixes(self):
        t, _ = toks(lex_spid, "Keyword = MyMod_IsArcher|NONE|-Bow,*Archer|NONE|F")
        self.assertIn(("-", "punctuation"), t)
        self.assertIn(("*", "punctuation"), t)
        self.assertNotIn("plugin", [tok for _, tok in t])

    def test_comment(self):
        self.assertEqual(toks(lex_spid, "; header")[0], [("; header", "comment")])
        t, _ = toks(lex_spid, "Perk = 0x1~A.esp ; trailing")
        self.assertEqual(t[-1], ("; trailing", "comment"))

    def test_bos_lines(self):
        self.assertEqual(toks(lex_spid, "[Forms]")[0][1], ("Forms", "section"))
        t, _ = toks(lex_spid, "0x12345~Skyrim.esm|0x800~MyTrees.esp")
        self.assertEqual([s for s, tok in t if tok == "formid"], ["0x12345", "0x800"])
        self.assertEqual([s for s, tok in t if tok == "plugin"], ["Skyrim.esm", "MyTrees.esp"])
        self.assertNotIn("key", [tok for _, tok in t])

    def test_spid_traits_and_levels(self):
        t, _ = toks(lex_spid, "Perk = 0x1~A.esp|ActorTypeNPC|NONE|14(50/50)|F/-U|NONE|100")
        self.assertEqual([s for s, tok in t if tok == "constant"], ["NONE", "F", "U", "NONE"])
        self.assertEqual([s for s, tok in t if tok == "number"], ["14", "50", "50", "100"])
        self.assertNotIn(("ActorTypeNPC", "constant"), t)  # filters are plain text, traits are not

    def test_filter_operators(self):
        t, _ = toks(lex_spid, "Outfit = 0xDAB7B~Skyrim.esm|NONE|JobJarlFaction+Erikur,-Bow,*Archer")
        self.assertEqual([s for s, tok in t if tok == "punctuation" and s in "+-*,"], ["+", ",", "-", ",", "*"])

    def test_plugin_names_with_brackets_apostrophes_and_ampersands(self):
        for plugin in ("(SmolSaltLemon) Desert Trader.esp", "JK's Blue Palace.esp",
                       "Complete Alchemy & Cooking Overhaul.esp", "C.O.C.K.S.Enhanced.esp"):
            t, _ = toks(lex_spid, f"Outfit = 0x86a~{plugin}||0x13baa~Skyrim.esm||||100")
            self.assertEqual([s for s, tok in t if tok == "plugin"], [plugin, "Skyrim.esm"], plugin)

    def test_kid_line(self):
        t, _ = toks(lex_spid, "Keyword = COCK_KYWD_Food_Fish|Misc Item|0x064B3B~Skyrim.esm|F|50")
        self.assertIn(("Misc Item", "string"), t)
        self.assertIn(("F", "constant"), t)
        self.assertIn(("50", "number"), t)
        t, _ = toks(lex_spid, "Keyword = OCF_SlgmGemPetty|Soul Gem|NONE|GEM(1)")
        self.assertIn(("Soul Gem", "string"), t)
        self.assertIn(("GEM", "constant"), t)
        self.assertIn(("1", "number"), t)

    def test_spid_keyword_is_not_kid(self):
        t, _ = toks(lex_spid, "Keyword = ActorTypeFireDragon|DCOSpectralFire,EncDragon02Fire|NONE")
        self.assertNotIn("string", [tok for _, tok in t])

    def test_double_tilde_is_an_error(self):
        t, _ = toks(lex_spid, "Keyword = 0x1E719~Skyrim.esm|Ammo|0x80B~~Prvti_ElvenSteel.esp")
        self.assertIn(("~~", "error"), t)
        self.assertIn(("Prvti_ElvenSteel.esp", "plugin"), t)

    def test_bos_section_with_filters(self):
        t, _ = toks(lex_spid, "   [Forms|LocTypeDungeon,-0x0001EE62~Skyrim.esm]   ")
        self.assertEqual(t[:3], [("[", "punctuation"), ("Forms", "section"), ("|", "punctuation")])
        self.assertIn(("-", "punctuation"), t)
        self.assertIn(("0x0001EE62", "formid"), t)
        self.assertIn(("Skyrim.esm", "plugin"), t)
        self.assertEqual(t[-1], ("]", "punctuation"))

    def test_bos_properties(self):
        t, _ = toks(lex_spid, "0xB30~JK's Blue Palace.esp|PosA(-2199.5056,1551.3583,-30000.0),RotA(0.0,0.0,0.0),"
                              "flags(0x00000800)")
        self.assertEqual([s for s, tok in t if tok == "key"], ["PosA", "RotA", "flags"])
        self.assertIn(("-2199.5056", "number"), t)
        self.assertIn(("0x00000800", "formid"), t)
        t, _ = toks(lex_spid, "0x0105390~Skyrim.esm|CraftingTanningRackMarker03C|NONE|chanceR(45.0)")
        self.assertEqual([s for s, tok in t if tok in ("key", "number", "constant")],
                         ["NONE", "chanceR", "45.0"])

    def test_lines_no_format_accepts_are_flagged(self):
        # both seen in real mods: a description that lost its ; and a BOS entry without a swap
        self.assertEqual(toks(lex_spid, "Dragonhide Light HOOD NOBUCKLER to CULTISTS ALL")[0],
                         [("Dragonhide Light HOOD NOBUCKLER to CULTISTS ALL", "warning")])
        self.assertEqual(toks(lex_spid, "  NPCOBedrollGroundR ; note")[0],
                         [("NPCOBedrollGroundR", "warning"), ("; note", "comment")])
        self.assertEqual(toks(lex_spid, "-----------")[0], [("-----------", "comment")])  # a divider

    def test_semicolon_inside_a_value_is_not_a_comment(self):
        t, _ = toks(lex_spid, "Spell = 0x1~A.esp|ActorTypeNPC,-PlayerKeyword;===Distri")
        self.assertNotIn("comment", [tok for _, tok in t])
        t, _ = toks(lex_spid, "Spell = 0x1~A.esp|ActorTypeNPC ;note")
        self.assertEqual(t[-1], (";note", "comment"))

    def test_samples_cover_every_line(self):
        for text in (SPID, BOS):
            for line, spans in zip(text.split("\n"), lex_text(text, "spid")):
                if line.strip():
                    self.assertTrue(spans, line)


class LogTest(unittest.TestCase):
    def test_papyrus(self):
        lines = PAPYRUS_LOG.split("\n")
        t, _ = toks(lex_log, lines[2])
        self.assertEqual(t[0], ("[12/06/2026 - 06:35:13PM]", "timestamp"))
        self.assertIn(("error", "error"), t)
        self.assertIn(("0x0001A2B3", "number"), t)
        self.assertIn(("warning", "warning"), toks(lex_log, lines[3])[0])

    def test_spdlog(self):
        lines = SPDLOG.split("\n")
        t, _ = toks(lex_log, lines[0])
        self.assertEqual(t[0], ("[2026-12-06 18:23:54.123]", "timestamp"))
        self.assertIn(("[info]", "info"), t)
        self.assertIn(("Foo.esp", "plugin"), toks(lex_log, lines[1])[0])
        t, _ = toks(lex_log, lines[2])
        self.assertIn(("[error]", "error"), t)
        self.assertIn(('"Missing.esp"', "string"), t)

    def test_mo2_style(self):
        t, _ = toks(lex_log, "18:23:54.200 [W] plugin took long")
        self.assertEqual(t, [("18:23:54.200", "timestamp"), ("[W]", "warning")])

    def test_prose_words_are_not_levels(self):
        t, _ = toks(lex_log, "Info about the error is below")
        self.assertEqual(t, [])
        self.assertIn(("ERROR", "error"), toks(lex_log, "ERROR something broke")[0])


class PapyrusTest(unittest.TestCase):
    def words(self, line, state=0):
        """Tokens without the punctuation."""
        t, end = toks(lex_papyrus, line, state)
        self.assertEqual(end, 0, line)
        return [x for x in t if x[1] != "punctuation"]

    def test_script_header(self):
        self.assertEqual(self.words("ScriptName Foo extends ObjectReference Conditional"), [
            ("ScriptName", "keyword"), ("Foo", "section"), ("extends", "keyword"), ("ObjectReference", "type"),
            ("Conditional", "keyword")])

    def test_case_does_not_matter(self):
        self.assertEqual(self.words("ENDIF"), [("ENDIF", "keyword")])
        self.assertEqual(self.words("bool b = TRUE")[-1], ("TRUE", "constant"))

    def test_property(self):
        self.assertEqual(self.words("Actor Property PlayerRef = None Auto"), [
            ("Actor", "type"), ("Property", "keyword"), ("PlayerRef", "key"), ("None", "constant"),
            ("Auto", "keyword")])
        self.assertEqual(self.words("Form[] Property Items Auto")[0], ("Form", "type"))

    def test_function(self):
        self.assertEqual(self.words("Int Function Count(Actor akTarget, int n = -5) global native"), [
            ("Int", "type"), ("Function", "keyword"), ("Count", "function"), ("Actor", "type"), ("int", "type"),
            ("5", "number"), ("global", "keyword"), ("native", "keyword")])

    def test_calls_and_casts(self):
        self.assertEqual(self.words("(akRef as Actor).Kill()"), [
            ("as", "keyword"), ("Actor", "type"), ("Kill", "function")])
        self.assertEqual(self.words("x = new int[5]"), [("new", "keyword"), ("int", "type"), ("5", "number")])

    def test_plain_names_stay_plain(self):
        self.assertEqual(self.words("count = other"), [])
        self.assertEqual(self.words("Group = other"), [])
        self.assertEqual(self.words("x = group + struct"), [])   # Fallout 4 words, plain names in Skyrim

    def test_fallout_4(self):
        self.assertEqual(self.words("Group Settings"), [("Group", "keyword"), ("Settings", "section")])
        self.assertEqual(self.words("EndGroup"), [("EndGroup", "keyword")])
        self.assertEqual(self.words("If x is My:Script"), [
            ("If", "keyword"), ("is", "keyword"), ("My:Script", "type")])

    def test_strings(self):
        self.assertEqual(self.words(r'x = "a ; { \" \n"  ; end'), [
            (r'"a ; { \" \n"', "string"), (r'\"', "escape"), (r"\n", "escape"), ("; end", "comment")])

    def test_block_comment(self):
        t, state = toks(lex_papyrus, "x = 1 ;/ off")
        self.assertEqual((t[-2:], state), ([(";/", "comment"), (" off", "comment")], 1))
        self.assertEqual(toks(lex_papyrus, "EndIf ; }", 1), ([("EndIf ; }", "comment")], 1))
        self.assertEqual(self.words("off /; EndIf", 1), [("off /;", "comment"), ("EndIf", "keyword")])
        self.assertEqual(toks(lex_papyrus, "", 1), ([], 1))
        self.assertEqual(self.words(";/ a /; EndIf")[-1], ("EndIf", "keyword"))

    def test_doc_comment(self):
        self.assertEqual(toks(lex_papyrus, "{ one")[1], 2)
        self.assertEqual(toks(lex_papyrus, "If /; two", 2), ([("If /; two", "comment")], 2))
        self.assertEqual(self.words("three }", 2), [("three }", "comment")])

    def test_line_continuation(self):
        self.assertIn(("\\", "punctuation"), toks(lex_papyrus, "x = a + \\")[0])


class SharedTest(unittest.TestCase):
    def test_every_lexer_emits_known_tokens_in_range(self):
        samples = [SKYRIM_INI, TOML, JSON_MCM, JSONC, SPID, BOS, PAPYRUS_LOG, SPDLOG, PSC]
        for language in LEXERS:
            for text in samples:
                lines = text.split("\n")
                for line, spans in zip(lines, lex_text(text, language)):
                    for s in spans:
                        self.assertIn(s.token, TOKENS)
                        self.assertGreater(s.length, 0, (language, line, s))
                        self.assertLessEqual(s.start + s.length, len(line), (language, line, s))

    def test_garbage_does_not_crash(self):
        junk = ['"', "'''", '"""', "[", "]]", "{", "=", "~", "|", "0x", "\\", "/*", "*/", "\x00", "é🙂", "[[a"]
        for language, lexer in LEXERS.items():
            for a in junk:
                for b in junk:
                    state = 0
                    for line in (a + b, b + a, a):
                        _, state = lexer(line, state)

    def test_utf16_offsets(self):
        line = 'name = "🙂🙂" # x'
        spans, _ = lex_toml(line)
        converted = to_utf16(line, spans)
        comment = next(s for s in converted if s.token == "comment")
        self.assertEqual(comment.start, line.index("#") + 2)  # two emoji, one extra UTF-16 unit each
        self.assertEqual(to_utf16("plain ascii", [Span(0, 5, "key")]), [Span(0, 5, "key")])


if __name__ == "__main__":
    unittest.main()
