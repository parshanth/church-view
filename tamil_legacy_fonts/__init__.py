"""Convert legacy (non-Unicode) Tamil font text to Unicode."""

from __future__ import annotations

from tamil_legacy_fonts.bamini import tamil_bamini_to_unicode, tamil_legacy_to_unicode
from tamil_legacy_fonts.fonts import base_font_name, encoding_for_font
from tamil_legacy_fonts.shreelipi import tamil_shree_to_unicode

__all__ = [
    "base_font_name",
    "encoding_for_font",
    "tamil_bamini_to_unicode",
    "tamil_legacy_to_unicode",
    "tamil_shree_to_unicode",
]
__version__ = "0.1.0"
