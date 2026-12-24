# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.2.0] - 2026-12-23

### Added
- Papyrus script sources (`.psc`): highlighting for keywords, types, functions, properties, strings and all three
  comment forms (`;`, `;/ /;`, `{ }`), including Fallout 4's extra keywords. Works in the preview window (also
  inside BSAs), the compare view and, by content, for scripts saved as `.txt`. Ctrl+/ comments with `;`.
- File types: Settings page > Files has a checkbox for each type the preview window opens with Enhanced Editor
  (txt, ini, cfg, json, toml, psc, log), all on by default. Untick one to leave it to MO2's own preview. New
  setting `preview_types_off`.

### Removed
- The question at startup about taking files over from MO2's Preview Base plugin, and its setting
  `offer_preview_base_setup`. The plugin works for all its file types right after installing. Preview Base's
  settings are no longer changed, except on the rare drive where MO2 loads it first. Types that 1.0 or 1.1 put on
  its `blacklisted_extensions` stay there until you untick them here.

## [1.1.0] - 2026-12-13

### Added
- Settings page (Tools > Tool Plugins > Enhanced Editor settings, or the last entry of the language menu) with
  every setting on four tabs: Appearance (with a highlighted sample), Editing, Shortcuts (press the keys to set
  one, Tab included; a key used twice is flagged) and Files (size limit, the language-by-file-name rules as a
  table, the Preview Base offer). MO2's Settings > Plugins list shows the same values. New settings `font_family` and `font_size` set the
  editor font in the preview, the compare view and MO2's own editors, over the MO2 style's font, and open views
  follow a change at once. Both default to the font each view has today.
- One checkbox per place the plugin works, all on the Editing tab: the preview window (`highlight_preview`),
  the Mod Info dialog's Text Files tab (`highlight_mod_info_text`) and INI Files tab (`highlight_mod_info_ini`),
  and the INI Editor (`highlight_ini_editor`). Turned off, the preview shows plain read-only text and MO2's
  editors stay as MO2 made them. They apply to what you open next, without a restart.

### Changed
- Comments are grey instead of green (`#999999` dark, `#737373` light), still italic.

### Removed
- `highlight_mo2_editors`: replaced by the three MO2 editor checkboxes. If you had turned it off, turn those
  three off.

## [1.0.0] - 2026-12-07

First release.

- Core: language detection (JSON, TOML, INI, SPID/KID/BOS, log, plain), line lexers for each language, light
  and dark palettes checked for contrast.
- Preview window: highlighted viewer for txt, ini, json, toml, log and cfg files (also inside BSAs), with line
  numbers, a language menu remembered per file, wrap toggle, find (Ctrl+F, F3) and go to line (Ctrl+G).
- Mod Info dialog: the Text Files and INI Files tabs are highlighted too, with the language menu in MO2's own
  editor toolbar. Choices are shared with the preview window. Turn off with `highlight_mo2_editors`.
- Shortcuts in the Mod Info editor: Tab / Shift+Tab indent, Ctrl+/ comments (`;` INI, `#` TOML), Ctrl+D
  duplicates, Alt+Up / Alt+Down move lines, Ctrl+Shift+K deletes, Enter keeps the indentation, Home goes to
  the first non-blank character. Find bar (Ctrl+F, F3) and go to line (Ctrl+G) there too. Every binding can be
  changed or turned off in the plugin settings, the preview window's included.
- INI Editor (Tools > Tool Plugins > INI Editor, built-in editor): each file's tab is highlighted, with the
  language menu in the tab bar's corner, the find bar below the tabs and the same shortcuts. Its own Ctrl+S
  and save prompt are untouched.
- SPID / KID / BOS mode: understands each format's fields (KID item types, traits, filter operators,
  `NONE`), BOS `[Forms|filters]` sections and properties like `PosA(...)`, plugin names with spaces or
  brackets. Flags `~~` typos and lines the frameworks would skip.
- Compare: when several mods (or Overwrite, or the game folder) provide the same loose file, the preview
  window gets a Compare button. It opens the versions side by side with aligned rows, changed characters
  marked, F7 / Shift+F7 to step through the changes, an ignore-whitespace toggle and a swap button. Pick any
  two contenders, e.g. the winner against a mod that was just updated. The winner opens on the right.
- Edit and save, all inside the preview window: Edit unlocks the text in place, Compare swaps in the two panes
  (Back returns, unsaved edits come along), and closing the preview asks first when anything is unsaved.
  Save keeps the file's encoding, BOM and line endings; Save in new mod creates a mod (or uses one you name),
  enables it and places it right above the current winner. `backup_on_save` keeps a `.bak`.
- Compare view editing: type on either side, » / « copy a change across, Ctrl+Z / Ctrl+Y, Save per side.
  The Merge wand (INI, TOML) updates one file to the other's layout while keeping its values, with a report.
- First start: offers to hand those extensions over from Preview Base.
- Settings: theme, default wrap, highlight size limit, filename rules.
