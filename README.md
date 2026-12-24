# MO2 Enhanced Editor

Syntax highlighting and small IDE comforts for the text views inside
[Mod Organizer 2](https://github.com/ModOrganizer2/modorganizer): the Mod Info dialog's text and INI tabs, the
file preview window, and the INI Editor.

## Features

- Highlighting for **JSON, TOML, INI, Papyrus scripts (`.psc`) and log files**, plus a mode for **SPID / KID / BOS** distribution INIs.
- **Content detection:** `.txt`, `.log` and other files are recognised by what they contain, not only by
  extension.
- **Language selector** in the editor's top-right corner, for when detection guesses wrong. Remembered per file.
- **Line-number gutter** and an optional **line wrap** (off by default).
- **Settings page** (Tools → Tool Plugins → Enhanced Editor settings, or the bottom of the language menu):
  every setting in one place. Editor **font and size** with a live sample, colours, editing options, the
  shortcuts (click a field and press the keys) and the language-by-file-name rules. The font applies to the
  preview, the compare view and MO2's own editors. Settings → Plugins → Enhanced Editor lists the same values.
- **Shortcuts** (rebind or turn off any of them on the settings page):

  | Keys | Action |
  |---|---|
  | Tab / Shift+Tab | Indent / outdent the line or the selected lines |
  | Ctrl+/ | Comment or uncomment (`;` in INI and Papyrus, `#` in TOML) |
  | Ctrl+D | Duplicate the line or the selection |
  | Alt+Up / Alt+Down | Move the line or the selected lines |
  | Ctrl+Shift+K | Delete the line |
  | Enter / Home | Keep the indentation / jump to the first non-blank character |
  | Ctrl+F, F3, Shift+F3 | Find bar, next and previous match |
  | Ctrl+G | Go to line |
  | Ctrl+S | Save (while editing in the preview) |

  Every edit is one undo step. On layouts where Ctrl+/ needs Shift (QWERTZ, for example), Ctrl+Shift+7
  works too, or pick another key.
- **Compare contenders:** when several mods provide the same file (Data tab, double-click a file), the preview
  has a **Compare** button. See the winning version (always on the right, as priority reads left to right)
  next to any other, for example a settings file from a mod
  you just updated that loses to an older copy. Aligned rows, changed characters marked, F7 / Shift+F7 to jump
  between changes, ignore whitespace, swap sides.
- **Light and dark** palettes, matched to your MO2 style automatically.
- **MO2's own editors** get the same highlighting, language menu, find bar and shortcuts: the Mod Info
  dialog's Text Files and INI Files tabs, and the INI Editor (Tools → Tool Plugins → INI Editor, when its
  "use an external editor" setting is off). MO2 still does the saving there.
- **Pick where it works**: the settings page has a checkbox for the preview window and for each of MO2's editors
  (Editing tab), and one for each file type the preview window opens (Files tab). Turned off, the preview shows plain text and MO2's editors stay as MO2 made them.
- **Edit and save** right in the preview window: **Edit** unlocks the text, with the same shortcuts, and the
  preview asks before closing if anything is unsaved.
  **Save** (Ctrl+S) writes it where it is, keeping its encoding and line endings. **Save in new mod…** puts a
  copy at the same path in a new mod (or one you already have, like a "my configs" mod). A new mod is enabled and
  placed right above the mod that wins the file now. Files from the game's own folder or inside a BSA can only
  be saved in a mod.
- **In the compare view** (same window, ← Back to return): edit either side, copy a change across with » / « (Alt+Right / Alt+Left), and use
  the **Merge** wand for INI and TOML: take the updated file's layout (new keys, comments, order) and keep your
  values. You get a report of what was kept, what's new and which of your keys the new file no longer has.
  Ctrl+Z undoes, and nothing is written until you press Save.

It never changes a file on its own: highlighting is display-only, and files are written only when you press Save.

## Requirements

- Mod Organizer 2 **2.5.x** with Python plugin support (the default install has it)
- No other dependencies

## Installation

1. Download the release zip from [Releases](https://github.com/alias-mods/mo2-enhanced-editor/releases) or Nexus Mods.
2. Extract it into your MO2 folder, so that you get `<MO2>/plugins/enhanced_editor/`.
3. Restart MO2.

Enhanced Editor opens all its file types in the preview window from then on. To leave some to MO2's own preview,
untick them in **Tools → Tool Plugins → Enhanced Editor settings → Files**.

## Development

```powershell
# link the source folder into an MO2 install for testing (MO2 must be closed; restart it afterwards)
.\tools\dev_link.ps1 -MO2 "D:\path\to\Mod Organizer"

# run the unit tests (plain Python 3.12, no MO2 needed). The Qt tests (shortcuts, find, the editor hook)
# are skipped unless PyQt6 is installed in that Python: pip install PyQt6 (test-only, the plugin uses MO2's)
py -m unittest discover -s tests

# build the release zip into dist/
py tools/build_release.py
```

The version lives in `src/enhanced_editor/version.py`. Push a `vX.Y.Z` tag and GitHub Actions builds and
attaches the zip to a release.

## Licence

[GPL-3.0](LICENSE), the same as Mod Organizer 2.
