# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

- Project set up: design, release tooling.
- Core: language detection (JSON, TOML, INI, SPID/KID/BOS, log, plain), line lexers for each language, light
  and dark palettes checked for contrast.
- Preview window: highlighted viewer for txt, ini, json, toml, log and cfg files (also inside BSAs), with line
  numbers, a language menu remembered per file, wrap toggle, find (Ctrl+F, F3) and go to line (Ctrl+G).
- Mod Info dialog: the Text Files and INI Files tabs are highlighted too, with the language menu in MO2's own
  editor toolbar. Choices are shared with the preview window. Turn off with `highlight_mo2_editors`.
- First start: offers to hand those extensions over from Preview Base.
- Settings: theme, default wrap, highlight size limit, filename rules.
