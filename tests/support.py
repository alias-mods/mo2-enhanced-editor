"""Test helpers: puts src/ on the path and holds sample files (written for these tests)."""
import sys
import textwrap
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def toks(lexer, line, state=0):
    """(text, token) pairs for one line, in emission order, plus the end state."""
    spans, end = lexer(line, state)
    return [(line[s.start:s.start + s.length], s.token) for s in spans], end


def sample(text: str) -> str:
    return textwrap.dedent(text).lstrip("\n")


SKYRIM_INI = sample("""
    [Display]
    fShadowDistance=8000.0000
    bEnableImprovedSnow=0 ; turned off for performance
    sResourceArchiveList2=Skyrim - Voices_en0.bsa, Skyrim - Textures0.bsa

    ; Papyrus logging
    [Papyrus]
    bEnableLogging=1
    sLanguage=ENGLISH
    """)

INI_IN_TXT = sample("""
    [General]
    bEnabled=1
    fScale=1.5
    sName=Lydia
    """)

SPID = sample("""
    ; Give bandits a fire spell
    Spell = 0x12FCD~Skyrim.esm|ActorTypeNPC|BanditFaction|5/20|NONE|NONE|50
    Keyword = MyMod_IsArcher|NONE|-Bow,*Archer|NONE|F
    Item = 0x800~My Cool Mod.esp|NONE|Dawnguard.esm
    """)

BOS = sample("""
    [Forms]
    0x12345~Skyrim.esm|0x800~MyTrees.esp
    0x2A~Skyrim.esm|0x801~MyTrees.esp ; birch
    """)

TOML = sample('''
    # engine fix style settings
    title = "My config"

    [Patches]
    MaxStdio = 8_192
    EnableAchievementsWithMods = true
    paths = ["a", 'b']
    released = 2026-12-06T18:30:00Z

    [[presets]]
    name = "fast"
    point = { x = 1, y = 2 }
    notes = """
    first line \\n
    last line"""
    ''')

JSON_MCM = sample("""
    {
      "modName": "MyMod",
      "displayName": "My Mod",
      "minMcmVersion": 9,
      "content": [
        { "text": "Enabled", "type": "toggle", "valueOptions": { "default": true, "min": -1.5e3 } }
      ]
    }
    """)

JSONC = sample("""
    {
      // where to look
      "url": "http://example.com/a//b", /* trailing */
      "list": [1, 2, 3,],
    }
    """)

PSC = sample('''
    ; My quest script
    ScriptName MyQuest:Main extends Quest Hidden
    {What it does,
    ScriptName is not a keyword in here}
    import Utility

    Actor Property PlayerRef Auto
    ObjectReference[] akRefs
    ;/ Function Old()
    EndFunction /; int iCount = 0x1F

    Auto State Waiting
        Event OnInit()
            float fWait = 1.5 ; seconds
            If (akRefs[0] as Actor).IsDead() && !None
                Debug.Notification("Dead:\\t\\"" + iCount)
            EndIf
        EndEvent
    EndState
    ''')

PAPYRUS_LOG = sample("""
    [12/06/2026 - 06:35:12PM] Papyrus log opened (PC-64)
    [12/06/2026 - 06:35:12PM] Update budget: 1.200000ms (Extra tasklet budget: 1.200000ms)
    [12/06/2026 - 06:35:13PM] error: Unable to bind script MyScript to  (0x0001A2B3) because their base types do not match
    [12/06/2026 - 06:35:13PM] warning: Property Foo on script Bar attached to Baz (0x00012345) cannot be initialized
    """)

SPDLOG = sample("""
    [2026-12-06 18:23:54.123] [info] [1234] KeywordDistributor v3.4.0
    [2026-12-06 18:23:54.125] [warning] [1234] Keyword not found: MyKeyword (Foo.esp)
    [2026-12-06 18:23:54.130] [error] [1234] Failed to load "Missing.esp"
    """)

MO2_LOG = sample("""
    18:23:54.123 [I] loading plugins
    18:23:54.200 [W] plugin took long to load
    18:23:54.300 [E] failed to load plugin
    """)

README = sample("""
    My Mod v1.0

    Requirements:
    - SKSE
    - Address Library

    Install with your mod manager. Report bugs on the Nexus page.
    Info about permissions is below.
    """)
