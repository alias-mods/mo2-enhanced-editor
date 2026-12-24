# MO2 Enhanced Editor: design

Syntax highlighting and light IDE comforts for the text views inside Mod Organizer 2: the Mod Info dialog's
text and INI tabs, the file preview window, and the INI Editor plugin's dialog.

Status: 1.1.0, milestones 1 to 6 done, plus the settings page. Target: MO2 2.5.x (Qt 6 / PyQt6, Python 3.12).

## Constraints

- **Standalone.** Depends only on `mobase` and the PyQt6 that ships with MO2. No other plugins, no external
  packages, no network, no hard-coded paths.
- **Never changes file contents on its own.** Highlighting is display-only; MO2 keeps owning load and save in its
  own editors. Our preview writes only when the user presses Save (5.6, 5.7).
  Editing shortcuts only change text in editors that are already editable.
- **Fails soft.** If a hook point is missing (a future MO2 renames a class), that view falls back to plain MO2
  behaviour and logs one line. It never raises into MO2.
- **Testable core.** Detection, tokenising and theme logic live in modules with no `mobase` or Qt widget
  imports, so they are unit-tested with plain Python outside MO2.

## Where text appears in MO2, and how we reach it

| View | Owner | Hook |
|---|---|---|
| File preview (double-click in the Data tab, Conflicts tab, file tree) | Preview plugins (`IPluginPreview`) | **Official API.** We register a preview plugin for our extensions. Preview Base claims most of them too, but registers after us, so MO2 picks us (see milestone 8). |
| Mod Info → Textfiles / INI-Files tabs | MO2's `TextEditor` (a `QPlainTextEdit` subclass) | **Widget watcher.** No application-wide event filter (every MO2 event would pass through Python): on `focusWindowChanged` the hook scans visible windows for `TextEditor` instances, and `focusChanged` catches one that gets focus. |
| Tools → INI Editor | `inieditor.dll` opens uibase's `MOBase::TextViewer` | **Same watcher.** One plain `QTextEdit` per file in a `QTabWidget` named `editorTabs` (see below). Only when the INI Editor's `external` setting is off; with it on, files open in the system editor. |
| Bottom log pane | MO2 | Out of scope: it is a list view and already colour-coded. |

Found in MO2 2.5.2's `ModOrganizer.exe` (RTTI and meta-object strings):

- `TextEditor` (Q_OBJECT, properties `textColor` / `backgroundColor`)
- `TextEditorHighlighter` (a `QSyntaxHighlighter` that only paints those two stylesheet colours)
- `TextEditorLineNumbers` (MO2's own gutter)
- `TextEditorToolbar` (Save, word wrap, open in Explorer)
- `TextFilesTab`, `IniFilesTab`, `PreviewDialog`

### Attaching to MO2's `TextEditor`

- Match on `widget.metaObject().className() == "TextEditor"`, then treat it as a `QPlainTextEdit`.
- Two highlighters on one `QTextDocument` overwrite each other's formats. So we detach MO2's
  `TextEditorHighlighter` (the `QSyntaxHighlighter` child of the document: `setDocument(None)`) and attach ours.
  Ours reads the editor's `textColor` / `backgroundColor` properties as its base colours, so stylesheets that
  set them keep working.
- The file path comes from the read-only `QLineEdit` inside `TextEditorToolbar`; the language button is added to
  that toolbar's layout (or floats over the editor's top-right corner if the toolbar is not found). Detection
  reruns when the path field changes or the whole document is replaced (MO2 loads with `setPlainText`).
  Choices are shared with the preview window (same file key).
- Widget tree seen in 2.5.2 (`textFileEditor`): `QWidget` > `TextEditorToolbar` (3 `QToolButton`, `QLineEdit`)
  + `TextEditor` (viewport, scroll bars, `TextEditorLineNumbers`). The Text Files and INI Files tabs each have one;
  the INI Files tab's is named `iniFileEditor` (checked live), which is how `hook.editor_kind` tells them apart.
- Each kind of editor has its own on/off setting. The hook is always installed and asks `enabled(kind)` when an
  editor gets focus; one that is off is not marked, so turning its kind back on takes effect at its next focus.
  Checked live: with the INI Files tab off, the Mod Info dialog's INI tab stays MO2's plain editor and the Text
  Files tab is still highlighted, no restart.
- The preview can't hand a file back to Preview Base per call (MO2 picks one previewer per extension), so with
  `highlight_preview` off we return a plain read-only view instead. Checked live from the Data tab.
- There is no master switch: an earlier draft had `highlight_mo2_editors` above the three, removed so all four
  places sit side by side.
- **INI Editor** (`MOBase::TextViewer`, uibase): a dialog with a description label, the `editorTabs` tab widget
  (one `QTextEdit` per file, tab text = file name) and a Show Whitespace check box. It saves with its own Ctrl+S
  through an event filter on each editor, which we leave alone (not one of our bindings). There is no toolbar
  and no path field: the file name comes from the tab, the language buttons share one holder in the tab bar's
  top-right corner (only the current tab's button shows), and each tab's find bar goes below the tabs (a tab
  switch closes the other's). `centerCursor` and `blockCount` are `QPlainTextEdit`-only, so the finder uses the
  document and `ensureCursorVisible` for a `QTextEdit`.
  A `QTextEdit` emits `textChanged` when only formats change, and `TextViewer::modified` (connected to it) marks
  the tab unsaved and asks on close. So the highlighter holds that editor's signals during whole-document
  passes, and runs Qt's queued first pass itself (`settle()`: `sendPostedEvents(highlighter, MetaCall)`) so the
  hold covers it. Typing still emits `textChanged` as usual.
- **Lifetime:** the highlighter, overlay widgets and event filters are parented to the editor or its document,
  so Qt deletes them with it. Python keeps no strong references to MO2 widgets. A dangling reference is the
  classic way to crash MO2.

## Features (v1)

### Highlighting

Languages: **JSON, TOML, INI, Papyrus, LOG**, plus **SPID/KID/BOS distribution INI** (`*_DISTR.ini`, `*_KID.ini`,
`*_SWAP.ini`). That mode highlights `0x…` form IDs, `~Plugin.esp`, `|` field separators, filter syntax and
`EditorID`s.

Detection order:
1. A per-file manual choice saved earlier (see Language selector).
2. A user pattern rule (for example `*_DISTR.ini` → SPID).
3. Extension: `.json` → JSON, `.toml` → TOML, `.ini` → INI, `.psc` → Papyrus.
4. Content sniffing for `.txt`, `.log`, `.cfg` and anything else:
   - JSON: the text parses with `json`, or starts with `{`/`[` and parses as JSON with comments.
   - Papyrus: a `ScriptName Foo extends Bar` line.
   - TOML: `[[table]]`, quoted keys or values, arrays, `key = "..."`.
   - INI: `[Section]` headers, `key=value` lines, `;` comments.
   - LOG: timestamps or `[ERROR]`/`WARN`/`INFO` level markers on most of the first lines.
   - Otherwise plain text.

Only the first ~200 lines are sniffed. INI/TOML confusion is cheap, since both highlight almost the same way.

**Size cap:** above a configurable size (default ~2 MB or ~50k lines) highlighting is off, with a hint in the
selector. A Python `highlightBlock` on a huge log is slow.

### Language selector

- A small button in the editor's **top-right corner** showing the current mode, for example `INI (auto)`.
  Clicking it opens a menu: Auto, JSON, TOML, INI, SPID/KID, Papyrus, LOG, Plain.
- Mod Info editor: the plugin adds it to `TextEditorToolbar`'s layout when it finds the toolbar, otherwise it
  floats it over the editor viewport's top-right corner (repositioned on resize, faint until hovered). Preview:
  part of our own layout.
- **Remembered per file** in a JSON store under `organizer.pluginDataPath()`, keyed by the path inside the mod
  (survives mod renames and moves). A settings action forgets saved choices.
- Optional "use this for every file matching `<pattern>`" to create a rule.

### Gutter and wrapping

- Mod Info editor: keep MO2's `TextEditorLineNumbers` and restyle it to match the palette.
- Preview: our own gutter (the Qt "code editor" pattern). The width follows the digit count, and the current
  line is emphasised in the gutter and faintly across the text.
- **Wrap long lines: off by default** (setting). Each view has a toggle that doesn't change the default.
  With wrapping on, the gutter numbers real lines, not screen rows.
- To verify: whether MO2 persists its own word-wrap state. If it does, don't fight it.

### Keyboard shortcuts

Caught by an event filter on the editor while it has focus. Every action is one undo step
(`beginEditBlock`/`endEditBlock`). **All bindings can be changed in settings**, because some layouts (AZERTY)
can't type Ctrl+/ comfortably.

Editing (editable views only):

| Default | Action |
|---|---|
| Tab / Shift+Tab | Indent / outdent the line or every selected line. Tab without a selection inserts an indent. |
| Ctrl+/ | Toggle comment. INI `;` (or `#` if the file already uses `#`), Papyrus `;`, TOML `#`, JSON: none. If all selected lines are commented it uncomments, otherwise it comments, aligned to the indentation. |
| Enter | Keep the current indentation |
| Ctrl+D | Duplicate line or selection |
| Alt+Up / Alt+Down | Move line or selection |
| Ctrl+Shift+K | Delete line |
| Home | First non-blank character, then column 0 |

Navigation (all views, the preview included):

| Default | Action |
|---|---|
| Ctrl+F | Find bar: highlight all matches, Enter / Shift+Enter for next / previous, Esc to close |
| Ctrl+G | Go to line |

- Indent style is detected per file (tab, 2 or 4 spaces). A setting overrides it.
- MO2's own shortcuts (Ctrl+S save) are left alone. Check for collisions with other popular MO2 plugins that
  bind keys.

### Theming

- Light and dark palettes, picked from the luminance of the active `QPalette` window colour (so any MO2
  stylesheet works). A setting forces Light or Dark.
- Font: `font_family` / `font_size`. MO2 styles set fonts in their stylesheet (`* { font-size: 12px; }`), which
  beats `setFont`, so the font goes in as a rule in the widget's own stylesheet (that beats the application's),
  appended to whatever the widget had and removed again when both settings are back at their defaults. One
  `FontManager` tracks every view and MO2 editor we attach to and re-applies on a change (the settings dialog,
  or `onPluginSettingChanged` for edits in Settings → Plugins). mobase checks that callback's argument count, so it must be a plain four-argument method, not one wrapped by `@safe`. Checked in MO2 2.5.2 with vs15 Dark: the Tools entry and the language menu entry open the page, Consolas 14 pt shows in the preview over the style's font, and an open preview follows the change back to the defaults.
- Token classes: comment, section/table, key, string, number, boolean/null, punctuation, form ID, plugin name,
  log levels (error, warning, info, debug), timestamp.

## Out of scope

- **Multi-cursor.** Explicitly dropped: too much work for what it gives. Users who need it open an IDE.
- Autocomplete, linting, folding, minimap.
- Highlighting MO2's log pane.
- XML, for now. Detection leaves it plain. It is the best candidate for a later version: FOMOD
  `ModuleConfig.xml` and Nemesis behaviour files are common things to read in MO2.

## Settings (MO2 → Settings → Plugins)

The settings page (Tools → Tool Plugins → Enhanced Editor settings, or the language menu's last entry) edits
every one of them on four tabs; MO2's list shows the same stored values (both read and write MO2's plugin
settings). `DEFAULTS` / `DESCRIPTIONS` in `qt/settings_dialog.py` is the one table: `plugin.settings()` builds
MO2's list from it. The page writes only what changed, and leaves a value that merely reads differently
(`ctrl+d`, spaces in the rules) as it is. Shortcuts are recorded by our own `KeyRecorder`: Qt's
`QKeySequenceEdit` lets plain Tab move the focus, and Tab is the indent key. Checked live in MO2 2.5.2: Tab
records, a clash is flagged, Esc closes without writing, a pattern still being typed is saved by OK.

| Key | Default | Meaning |
|---|---|---|
| `font_family` | empty | Editor font. Empty: the system monospace font in our views, MO2's font in its editors |
| `font_size` | 0 | Points (6 to 40), 0 for the default |
| `highlight_preview` | true | Our preview window; off: `plain_preview` (read-only `QPlainTextEdit`, no Compare/Edit) |
| `highlight_mod_info_text` | true | Attach to the Mod Info dialog's Text Files tab (`TextEditor` named `textFileEditor`) |
| `highlight_mod_info_ini` | true | Attach to the Mod Info dialog's INI Files tab (`TextEditor` named `iniFileEditor`) |
| `highlight_ini_editor` | true | Attach to the INI Editor's tabs (no restart for these three: checked at focus) |
| `theme` | auto | auto / light / dark |
| `wrap_lines` | false | Default wrap state |
| `max_highlight_kb` | 1024 | Above this, show plain text |
| `indent` | auto | auto / tab / 2 / 4 |
| `pattern_rules` | `*_DISTR.ini=spid;*_KID.ini=spid;*_SWAP.ini=spid` | Pattern → language |
| `auto_indent` | true | Enter keeps the indentation |
| `smart_home` | true | Home: first non-blank character, then column 0 |
| `backup_on_save` | false | Saving where the file is keeps `<name>.bak` |
| `key_<action>` | as above | One per action (`key_toggle_comment`, `key_move_up`, ...). Empty turns it off. Read when an editor opens, so no restart is needed |

## Code layout

```
src/enhanced_editor/
  __init__.py        createPlugins(), imports mobase lazily so the core tests run without MO2
  version.py         VERSION, the single source of truth (read by tools/build_release.py)
  plugin.py          the MO2 plugin (an IPluginPreview): settings, previews, file types; and
                     SettingsTool, the Tools menu entry that opens the settings page
  core/              pure Python, unit-tested
    model.py         language ids, token classes, Span, UTF-16 offset conversion for Qt
    editops.py       line operations behind the shortcuts (indent, comment, move, smart Home...)
    detect.py        language detection, pattern rules
    lexers.py        per-language tokenisers: (start, length, token class) per line, with line state
    themes.py        palettes as plain data, contrast maths, light/dark pick
    store.py         per-file choices (JSON in MO2's plugin data folder), file keys inside mods
    textio.py        bytes to text (BOMs, UTF-8, Windows-1252), size limit
    saving.py        text back to bytes as read, atomic writes, mod names, where a new mod goes
    filetypes.py     the preview's file types and their setting, edits to Preview Base's blacklist
    merge.py         merge by key for INI / TOML (the compare view's wand)
    diff.py          aligned line diff with character spans, change summary
  qt/                PyQt6 widgets, no mobase
    highlighter.py   QSyntaxHighlighter driving core.lexers
    codeview.py      QPlainTextEdit + gutter, current line, find highlights, wrap
    finder.py        find highlights and go to line for any QPlainTextEdit (keeps MO2's own extra selections)
    findbar.py       find bar (Ctrl+F, F3 / Shift+F3)
    keys.py          shortcut bindings and the per-editor key event filter
    langbutton.py    language menu button (shared by the viewer and the hook), ends with the settings entry
    fonts.py         the font setting: stylesheet rule per widget, FontManager that re-applies on a change
    settings_dialog.py  the settings page, every setting on four tabs, and the settings table (no mobase)
    viewer.py        preview viewer: language menu, wrap button, Ctrl+G, theme from the active style
    diffview.py      compare view: two aligned panes, one per contender; editing, » / «, wand, saving
    preview.py       what the preview window shows: viewer / compare switch, and the unsaved-changes guard
    safe.py          decorator that logs and swallows exceptions in slots (they would abort MO2)
  saver.py           saving for MO2: in place, or in a new mod (createMod, enable, place)
  hook.py            finds MO2's TextEditor widgets and the INI Editor's tabs, and swaps their highlighter for ours
```

## Milestones

1. **Core:** detection, lexers and themes, with tests. **Done.** Checked against a real mod list (29,592 text
   files, 2.2 M lines): no lexer crashes, detection about 0.1 ms per file. That run caught three wrong guesses,
   now covered by tests: Nemesis behaviour fragments (`#1234.txt`, XML) were read as INI because of
   `name="…"`, SkyUI's `config.txt` (dotted keys plus `;` comments) was read as TOML, and DynDOLOD's
   `skyrim.esm;000E1ECD;Fern,Scale=2` lists were read as key=value.
2. **Preview plugin:** official API, our own viewer with gutter, selector, wrap, find. Lowest risk. **Done.**
   Checked in MO2 2.5.2 (portable, vs15 Dark style) on a KID file (filename rule), EngineFixes.toml and an
   SKSE plugin log: highlighting, language menu with per-file memory, find with all matches, line numbers,
   dark palette picked from the style. Until 1.2.0 (see 8), on first start the plugin offered to add its extensions to Preview Base's
   `blacklisted_extensions` (MO2 hands an extension to whichever plugin registered first, so Preview Base
   would win). MO2's Python log bridge ignores `%` arguments: log with f-strings.
3. **Editor hook:** attach to the Mod Info tabs, replace MO2's highlighter, selector in the toolbar or floating.
   **Done.** Checked in MO2 2.5.2 on Main Menu Video Settings (`po3_MainMenuVideo.ini`): both tabs attach, the
   button sits in MO2's toolbar, detection reruns on Next/Previous, a pick is remembered and Auto clears it.
   Not yet checked: a light style, and saving after an edit (MO2's own save path; we never touch the text).
4. **Shortcuts.** **Done.** A `KeyHandler` event filter on each editor (never application-wide) takes a
   binding's `ShortcutOverride` so window shortcuts do not steal it. Line operations are pure Python
   (`core/editops.py`). Each edit block starts from a copy of the editor's cursor: Qt's undo restores the cursor
   recorded at `beginEditBlock`, and a fresh cursor would send it to the top of the file (caught in MO2).
   Checked in MO2 2.5.2: find bar below the Mod Info editor, Ctrl+G, Ctrl+/ marks the file modified and undo
   clears it again. Qt tests (`tests/test_qt_*.py`) drive real key events offscreen against a stand-in for
   MO2's widget tree; they need PyQt6 in the test Python (CI installs it).
5. **SPID/KID/BOS mode.** **Done.** One mode, the format told apart per line: `Type = ...` is SPID unless
   it is `Keyword = Form|<KID item type>|...` (KID); lines without `=` are BOS. Field roles: the KID item
   type (`Misc Item`) shows as a string, trait fields (SPID 5th, KID 4th: `F/-U`, `GEM(1)`) as constants,
   filters as plain text with `, + - *` as operators, `NONE` as a constant, BOS properties (`PosA(...)`,
   `chanceR(...)`) as keys. `[Forms|filters]` sections. Plugin names may hold spaces, brackets, `'` and `&`.
   `~~` is an error; a line that is none of comment, section, `Type = ...` or `a|b` is a warning (the INI
   parser skips it), unless it has no letters or digits (a `-----` divider, shown as a comment).
   Checked on a real mod list: 228 files (98 SPID, 56 KID, 74 BOS), 38,407 lines, about 45 us per line,
   1 error (a real `~~` typo) and 6 warnings (a description missing its `;`, BOS entries without a swap).
5.5. **Compare contenders.** **Done.** When a previewed loose file is provided by more than one origin
   (`getFileOrigins`: mods, `overwrite`, the game's `data`), the preview gets a **Compare (N)** button. It opens
   a two-pane view that reads like priority, left to right: the winner is always on the right, the previewed
   file on the left (the runner-up when the previewed file is the winner), each side picked from a list of
   every contender. Rows are aligned with
   `difflib` (`core/diff.py`), filler rows are hatched, changed lines get character marks, and the gutter shows
   each file's own line numbers. ↑/↓ (Shift+F7/F7) step through the changes, a toggle ignores whitespace, ⇄
   swaps the sides; scrolling and the cursor row are synced; the highlighter and language menu are the
   viewer's. Files inside BSAs are not offered (their origins are archives). Editing came in 5.7.
   Checked in MO2 2.5.2 on `SKSE\Plugins\po3_MainMenuVideo.ini` (4 origins): status, tints, fillers, swap.
   That check caught a note row ("UTF-8 BOM") on one side only pushing that pane's rows down a line; both
   panes now show or hide their note row together. Slots are wrapped in `qt/safe.py`: an exception in a PyQt
   slot otherwise aborts MO2.
5.6. **Edit and save from the preview.** **Done.** Everything stays inside MO2's preview window (no extra
   windows): the preview is read-only until its **Edit** toggle unlocks it in place, with the editing
   shortcuts. What we return from `genFilePreview` is a `PreviewPanel` (`qt/preview.py`): a stack holding the
   viewer and, once Compare is pressed, the compare view (← Back returns; a small window is enlarged for the
   two panes). Unsaved text moves with the file between the two, so there is one owner of each edit.
   MO2's preview window keeps one page per mod that has the file (Next / Previous flip pages and destroy
   nothing) and closes through its Close button (`accept()`), Esc or the title bar. A `PreviewGuard` (one per
   window, a child `QObject` found by name) filters those three: the Close button's press is held, the prompt
   (Save / Discard / Cancel, listing every unsaved file on every page) runs, and the click is replayed if the
   window may close. A non-spontaneous Hide with unsaved edits still offers Save / Discard as a last resort.
   **Save** (Ctrl+S, rebindable as `key_save`; only our views,
   never MO2's editors, which have their own) writes the file where it is, keeping its encoding, BOM and line
   ends (`core/saving.py`; Windows-1252 text that gained a character it cannot hold is saved as UTF-8 and the
   user is told). Writes go through a temporary file and `os.replace`; `backup_on_save` keeps `<name>.bak`.
   Allowed only under the mods folder or Overwrite: never the game's own folder, never an archive.
   **Save in new mod…** asks for a name (default `<file> (edited)`); an existing mod is offered instead of
   refused, so a "my configs" mod works. A new mod is made with MO2's `createMod`, then on the next refresh
   enabled and placed right above the mod that wins the file now (`priority_above`: wins, and lands under
   the same separator). The user's own existing mods are never moved; if one loses the file, or Overwrite holds
   it, the user is told. Files inside BSAs can be edited and saved in a new mod. `saver.py` holds this, tested
   with a stand-in organizer.
5.7. **Compare: edit, copy changes across, merge.** **Done.** With a saver, both sides of the compare view
   are editable. Each side's text is a list of lines; the views are rebuilt from it after every change, so the
   alignment holds: typing is taken in after a 450 ms pause (filler rows are marked with a `QTextBlockUserData`;
   one still empty is not a line, one typed into becomes one), and the cursor goes back to its line. Qt's undo
   would not survive the rebuilds, so the view keeps its own (Ctrl+Z / Ctrl+Y, both sides). » / « in the
   strip between the panes (Alt+Right / Alt+Left at the cursor) copy one change across (`take_block`). The
   **Merge** wand (`core/merge.py`, INI and TOML) gives one side the other side's layout with its own values:
   there is no common ancestor, so instead of guessing who changed what it matches keys (per section,
   duplicates in order, INI case-insensitive, TOML multi-line values and `[[array]]` tables), keeps your value
   where it differs, keeps new keys' defaults, and leaves out keys the other file no longer has, listing them
   in the report. Unsaved sides show `●`; each side has Save and Save in new mod (which adds the new copy as a
   contender). Checked in MO2 2.5.2 on `po3_MainMenuVideo.ini`: the wand turned 8 differences
   into 2 (the user's `iPlaybackMode` and `iScalingMode` kept, `bDrawSolidBackground` reported as left out),
   Ctrl+Z restored it. In the same preview window: Edit in place, Compare in place with the unsaved line carried
   over, Esc and MO2's Close button both asked; Cancel kept the window, Discard closed it with the file
   untouched. Saving checked live too: Save in new mod from the winner's preview created
   "Enhanced Editor save test", enabled it and placed it directly above the old winner (priority 262 over 261,
   same separator); the copy kept the BOM and CRLF, and the original was untouched. Save (Ctrl+S) then wrote the
   new copy in place. The test mod was removed afterwards and the mod list matched the snapshot. The check found
   focus staying on the Save button after the name dialog, so saving now gives the text the focus back.
   Compare showed the runner-up on the left and the winner on the right.
6. **INI Editor, polish, 1.0.0.** **Done.** `inieditor.dll` turned out to open uibase's `TextViewer` (strings in
   `inieditor.dll` and `uibase.dll`: `TextViewer::addFile`, `saveFile(QTextEdit const*)`, `editorTabs`,
   `showWhitespace`), so the hook attaches to it as described above. Tested against a stand-in with the same
   layout (highlighting per tab, corner buttons, find bar, shortcuts, Ctrl+S still reaching the dialog, a
   `QTextEdit` in any other window left alone). Not checked live: the INI Editor on this setup is set to open
   files in an external editor. A light style was checked in offscreen renders (Fusion, white base): the auto
   palette turns light in the preview, the compare view and the INI Editor; palette contrast is unit-tested.
   Version 1.0.0, release zip built by `tools/build_release.py`.
7. **Papyrus (`.psc`), 1.2.0.** **Done.** `lex_papyrus` carries `;/ /;` and `{ }` comments across lines. Two names in
   a row are a declaration, so the first is a type. Fallout 4's `Group`, `Struct` and `CustomEvent` count as
   keywords only where they open or close a block: Skyrim scripts use `Group` as a variable. Checked on a real
   mod list: 5,208 scripts, 370,680 lines, about 6 us per line, all recognised by content alone, block keywords
   balanced in every file apart from `native` events, which have no `EndEvent`. The preview was checked in
   MO2 2.5.2.
8. **No startup question, file type choice, 1.2.0.** 1.0 and 1.1 asked to put our types on Preview Base's
   `blacklisted_extensions`, on the assumption that it registers first. It does not. MO2 2.5.2 walks its plugins
   folder in directory order (by name on NTFS) and the Python proxy registers every Python plugin while
   `plugin_python.dll` loads, before `preview_base.dll`. `PreviewGenerator` takes the first enabled plugin whose
   `supportedExtensions()` has the extension, asked on every preview, so `preview_types_off` applies at once.
   Only where Preview Base is already registered during our `init` (its settings are readable) do we add our
   types to its blacklist, silently. Unticking a type takes it off that blacklist, which 1.0 and 1.1 filled;
   Preview Base reads it only at startup.

## Release

- `py tools/build_release.py` writes `dist/MO2-Enhanced-Editor-<version>.zip` with this layout:
  `plugins/enhanced_editor/…` plus `LICENSE` and `README.md` inside the plugin folder. Users extract it into the
  MO2 folder (MO2 can't install plugins through its mod installer).
- GitHub: pushing a `v*` tag runs `.github/workflows/release.yml`, which builds the same zip and attaches it to
  a GitHub release.
- Nexus: upload the same zip. The description draft is in `nexus/description.bbcode`.
- Licence: GPL-3.0, the same as MO2.
