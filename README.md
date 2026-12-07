# MO2 Enhanced Editor

Syntax highlighting and small IDE comforts for the text views inside
[Mod Organizer 2](https://github.com/ModOrganizer2/modorganizer): the Mod Info dialog's text and INI tabs, the
file preview window, and the INI Editor.

> **Status: in development.** Nothing is released yet. See [docs/DESIGN.md](docs/DESIGN.md) for the plan.

## Features (planned for 1.0)

- Highlighting for **JSON, TOML, INI and log files**, plus a mode for **SPID / KID / BOS** distribution INIs.
- **Content detection:** `.txt`, `.log` and other files are recognised by what they contain, not only by
  extension.
- **Language selector** in the editor's top-right corner, for when detection guesses wrong. Remembered per file.
- **Line-number gutter** and an optional **line wrap** (off by default).
- **Shortcuts:** indent/outdent with Tab, toggle comments with Ctrl+/, move/duplicate/delete lines, find
  (Ctrl+F), go to line (Ctrl+G). All rebindable.
- **Light and dark** palettes, matched to your MO2 style automatically.

It never changes a file on its own: highlighting is display-only, and MO2 still does the saving.

## Requirements

- Mod Organizer 2 **2.5.x** with Python plugin support (the default install has it)
- No other dependencies

## Installation

1. Download the release zip from [Releases](https://github.com/alias-mods/mo2-enhanced-editor/releases) or Nexus Mods.
2. Extract it into your MO2 folder, so that you get `<MO2>/plugins/enhanced_editor/`.
3. Restart MO2.
4. On first start the plugin asks whether it may take over previews of `txt, ini, json, toml, log, cfg`
   from MO2's built-in Preview Base plugin. Say yes and restart MO2 once. (It adds them to
   **Settings → Plugins → Preview Base → blacklisted_extensions**, where you can undo it.)

## Development

```powershell
# link the source folder into an MO2 install for testing (MO2 must be closed; restart it afterwards)
.\tools\dev_link.ps1 -MO2 "D:\path\to\Mod Organizer"

# run the unit tests (plain Python 3.12, no MO2 needed)
py -m unittest discover -s tests

# build the release zip into dist/
py tools/build_release.py
```

The version lives in `src/enhanced_editor/version.py`. Push a `vX.Y.Z` tag and GitHub Actions builds and
attaches the zip to a release.

## Licence

[GPL-3.0](LICENSE), the same as Mod Organizer 2.
