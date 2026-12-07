"""MO2 Enhanced Editor: syntax highlighting and IDE comforts for Mod Organizer 2's text views.

Not implemented yet: createPlugins() returns no plugins, so linking this folder into MO2 is harmless.
See docs/DESIGN.md for the plan (preview plugin first, then the Mod Info editor hook).
"""

from .version import VERSION

__all__ = ["VERSION", "createPlugins"]


def createPlugins() -> list:
    return []
