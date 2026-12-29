"""Shree-Lipi (SHREE-TAM7) Tamil glyph tables.

Shree-Lipi fonts store Tamil in single-byte glyph slots in sequential
order: each consonant occupies a block of neighbouring slots for its
base, ா, ி, ீ, ு, ூ and pulli forms, and the independent vowels occupy
the A–L range. The pre-base vowel signs ``ö``/``÷``/``ø``
(ெ / ே / ை) are encoded *before* their consonant, mirroring visual
order, with ``õ`` and ``Í`` as the ொ/ோ and ௌ back-part glyphs.

Structure (see :mod:`tamil_legacy_fonts.shreelipi` for the tokeniser):

* ``VOWELS`` — independent vowels A–L;
* ``CONSONANTS`` — base glyph of each consonant block (``<base>`` alone
  is the consonant, ``<base>õ`` is its ா form);
* ``FORMS`` — the dedicated ி/ீ/ு/ூ/pulli glyph of each block, plus
  alternate glyph slots used by some font variants;
* ``PREBASE`` — the pre-base markers and their back-part glyphs;
* ``QUIRKS`` — non-Tamil outputs reproduced for compatibility.

The Grantha consonants use ``ú``/``ü`` as their ு/ூ suffix glyphs.
"""

from __future__ import annotations

VOWELS: dict[str, str] = {
    "A": "அ",
    "B": "ஆ",
    "C": "இ",
    "D": "ஈ",
    "E": "உ",
    "F": "ஊ",
    "G": "எ",
    "H": "ஏ",
    "I": "ஐ",
    "J": "ஒ",
    "K": "ஓ",
    "L": "ஃ",
}

# Base glyph -> consonant. 'Í' is also the ௌ back-part glyph after a
# pre-base sign (see PREBASE); the tokeniser resolves it contextually.
CONSONANTS: dict[str, str] = {
    "P": "க",
    "V": "ங",
    "\\": "ச",
    "b": "ஞ",
    "h": "ட",
    "n": "ண",
    "u": "த",
    "|": "ந",
    "£": "ப",
    "©": "ம",
    "¯": "ய",
    "µ": "ர",
    "»": "ல",
    "Á": "வ",
    "Ç": "ழ",
    "Í": "ள",
    "Ó": "ற",
    "Ú": "ன",
    "á": "ஜ",
    "å": "ஷ",
    "é": "ஸ",
    "í": "ஹ",
    "ñ": "க்ஷ",
}

# The ா suffix glyph (uniform after every base consonant key).
AA_SIGN = "õ"

# Grantha consonant ு/ூ suffix glyphs.
GRANTHA_U = "ú"
GRANTHA_UU = "ü"
GRANTHA_CONSONANTS: frozenset[str] = frozenset("áåéíñ")

# Dedicated form glyphs: ி, ீ, ு, ூ, pulli per consonant, in block
# order, plus alternate slots and ஸ்ரீ.
FORMS: dict[str, str] = {
    # க (base P; Põ = கா)
    "Q": "கி",
    "R": "கீ",
    "S": "கு",
    "T": "கூ",
    "U": "க்",
    # ங (V)
    "W": "ஙி",
    "X": "ஙீ",
    "Y": "ஙு",
    "Z": "ஙூ",
    "[": "ங்",
    # ச (\)
    "]": "சி",
    "^": "சீ",
    "_": "சு",
    "`": "சூ",
    "a": "ச்",
    # ஞ (b)
    "c": "ஞி",
    "d": "ஞீ",
    "e": "ஞு",
    "f": "ஞூ",
    "g": "ஞ்",
    # ட (h)
    "i": "டி",
    "j": "டீ",
    "k": "டு",
    "l": "டூ",
    "m": "ட்",
    # த (u)
    "v": "தி",
    "w": "தீ",
    "x": "து",
    "y": "தூ",
    "z": "த்",
    # ண (n)
    "o": "ணி",
    "p": "ணீ",
    "q": "ணு",
    "r": "ணூ",
    "s": "ண்",
    # ந (|)
    "{": "நி",
    "}": "நீ",
    "~": "நு",
    "¡": "நூ",
    "¢": "ந்",
    # ப (£)
    "¤": "பி",
    "¥": "பீ",
    "¦": "பு",
    "§": "பூ",
    "¨": "ப்",
    # ம (©)
    "ª": "மி",
    "«": "மீ",
    "\x95": "மு",
    "\x89": "மூ",
    "®": "ம்",
    "•": "மு",  # alternate slot (also the bullet code point)
    "‰": "மூ",  # alternate slot
    # ய (¯)
    "°": "யி",
    "±": "யீ",
    "²": "யு",
    "³": "யூ",
    "´": "ய்",
    # ர (µ)
    "\x9b": "ரி",
    "\x9f": "ரீ",
    "›": "ரி",  # alternate slot
    "Ÿ": "ரீ",  # alternate slot
    "¸": "ரு",
    "¹": "ரூ",
    "º": "ர்",
    # ல (»)
    "¼": "லி",
    "½": "லீ",
    "¾": "லு",
    "¿": "லூ",
    "À": "ல்",
    # வ (Á)
    "Â": "வி",
    "Ã": "வீ",
    "Ä": "வு",
    "Å": "வூ",
    "Æ": "வ்",
    # ழ (Ç)
    "È": "ழி",
    "É": "ழீ",
    "Ê": "ழு",
    "Ë": "ழூ",
    "Ì": "ழ்",
    # ள (Í)
    "Î": "ளி",
    "Ï": "ளீ",
    "Ð": "ளு",
    "Ñ": "ளூ",
    "Ò": "ள்",
    # ற (Ó)
    "Ô": "றி",
    "Õ": "றீ",
    "Ö": "று",
    "×": "றூ",
    "Ø": "ற்",
    # ன (Ú)
    "Û": "னி",
    "Ü": "னீ",
    "Ý": "னு",
    "Þ": "னூ",
    "ß": "ன்",
    # Grantha ஜ ஷ ஸ ஹ க்ஷ (u/uu via ú/ü suffixes)
    "â": "ஜி",
    "ã": "ஜீ",
    "ä": "ஜ்",
    "æ": "ஷி",
    "ç": "ஷீ",
    "è": "ஷ்",
    "ê": "ஸி",
    "ë": "ஸீ",
    "ì": "ஸ்",
    "î": "ஹி",
    "ï": "ஹீ",
    "ð": "ஹ்",
    "ò": "க்ஷி",
    "ó": "க்ஷீ",
    "ô": "க்ஷ்",
    # ஸ்ரீ ligature
    "ÿ": "ஸ்ரீ",
}

# Pre-base markers. ``marker + C`` gives C+base sign; ``marker + C + õ``
# gives the ொ/ோ form; ``ö + C + Í`` gives ௌ (Í is the ஔ back part).
# ``JÍ`` (ஒ + back part) gives ஔ and is handled as a special. Absent
# keys mean that back part is not used with the marker.
PREBASE: dict[str, dict[str, str]] = {
    "ö": {"base": "ெ", "õ": "ொ", "Í": "ௌ"},
    "÷": {"base": "ே", "õ": "ோ"},
    "ø": {"base": "ை"},
}

# Legacy-decoder ordering quirk: the Cõ (ா) keys for க/ங/ள/ன/த precede
# the 'ø' (ை) pre-base combos and strand the marker ('øPõ' -> 'øகா');
# for every other consonant the marker applies and 'õ' passes through
# ('ø\õ' -> 'சைõ').
AA_BEFORE_AI: frozenset[str] = frozenset("PVÍÚu")

# Non-Tamil outputs reproduced for compatibility (legacy decoders map
# doubled straight quotes to curly quotes).
QUIRKS: dict[str, str] = {
    '""': "“",
    "''": "”",
}
