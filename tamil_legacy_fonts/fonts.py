"""Font-name recognition for the encodings this package converts.

Real documents name the font (``Kalaham``, ``SHREE-TAM7-0800``, …), often
with a PDF subset prefix (``ABCDEF+Kalaham``). ``encoding_for_font``
reports the encoding of a named font — ``"bamini"``, ``"shreelipi"`` or
``None`` when the name is unknown or unverified — it never guesses from
text and never returns an unverified variant as supported.

Only four ``SHREE-TAM7`` variants are verified against rendered output:
``-0800`` (body), ``-0803`` and ``-0805`` (emphasis) and ``-1316`` (sans
headings), each optionally suffixed ``-SC<n>``. Other ``SHREE-TAM*``
names return ``None`` — they may share the encoding, but that has not
been checked, and converting wrongly is worse than not converting.
"""

from __future__ import annotations

import re

# A PDF subset prefix: six capitals and a plus.
_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")

# Fonts known to use the Bamini encoding. Kalaham is the most common;
# the others are the same layout under different foundry names.
BAMINI_PREFIXES = (
    "NCTsunami",
    "Kalaham",
    "Geethapria",
    "NCEdisan",
    "Baamini",
    "Bamini",
    "Tharmini",
    "Baami",
)

# Verified Shree-Lipi variants only.
_SHREE_VERIFIED_RE = re.compile(r"^SHREE-TAM7-(0800|0803|0805|1316)(?:-SC\d+)?$")

ENCODING_BAMINI = "bamini"
ENCODING_SHREELIPI = "shreelipi"


def base_font_name(name: str) -> str:
    """Drop a PDF subset prefix (``ABCDEF+``) from a font name."""
    return _SUBSET_PREFIX_RE.sub("", name)


def encoding_for_font(name: str) -> str | None:
    """Return ``"bamini"``/``"shreelipi"`` for recognised fonts, else ``None``.

    Matching is case-sensitive. Bamini-family prefixes are matched by
    ``startswith``; Shree-Lipi requires an exact verified variant.
    """
    base = base_font_name(name or "")
    if _SHREE_VERIFIED_RE.fullmatch(base):
        return ENCODING_SHREELIPI
    if base.startswith(BAMINI_PREFIXES):
        return ENCODING_BAMINI
    return None
