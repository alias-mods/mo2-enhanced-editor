"""MO2 Enhanced Editor: syntax highlighting and IDE comforts for Mod Organizer 2's text views.

This module imports nothing from mobase or Qt at import time, so the core can be unit-tested without MO2.
"""

from .version import VERSION

__all__ = ["VERSION", "createPlugins"]


def createPlugins() -> list:  # noqa: N802 (MO2's entry point name)
    from .plugin import EnhancedEditorPlugin, SettingsTool

    main = EnhancedEditorPlugin()
    return [main, SettingsTool(main)]
