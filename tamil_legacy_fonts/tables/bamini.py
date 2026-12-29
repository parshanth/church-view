"""Bamini (Kalaham-family) Tamil glyph tables.

The Bamini family of legacy Tamil fonts (Bamini, Kalaham, Baamini,
Geethapria, NCTsunami and related) stores each akshara as ASCII/Latin-1
glyph codes following the font's keyboard layout: the pre-base vowel signs
``ெ``/``ே``/``ை`` are encoded *before* their consonant (``n``/``N``/``i``),
mirroring visual order, while Unicode is logically ordered.

Structure (see :mod:`tamil_legacy_fonts.bamini` for the tokeniser):

* ``CONSONANTS`` — the base consonant key for each of the 18+4 consonants;
* ``SIGNS`` — suffix glyphs after a base key: ``;`` pulli, ``h`` ா,
  ``p`` ி, ``P`` ீ;
* ``U_FORMS``/``UU_FORMS`` — dedicated ு/ூ glyph keys, which vary
  per consonant and do not follow a uniform suffix rule;
* ``PREBASE`` — the pre-base markers and what they become;
* ``SPECIALS`` — dedicated/irregular keys that don't fit the
  consonant+suffix shape, including legacy decoder quirks reproduced for
  compatibility (see ``QUIRKS``).

Entries marked ``# quirk:`` reproduce the established output of earlier
decoders rather than the orthographically obvious value. They are
documented in ``docs/encoding.md``.
"""

from __future__ import annotations

# Independent vowels.
VOWELS: dict[str, str] = {
    "m": "அ",
    "M": "ஆ",
    ",": "இ",
    "<": "ஈ",
    "c": "உ",
    "C": "ஊ",
    "v": "எ",
    "V": "ஏ",
    "I": "ஐ",
    "x": "ஒ",
    "X": "ஓ",
    "/": "ஃ",
}

# Base consonant keys. 'h' is deliberately absent: it is the ா suffix
# after a consonant, and is ர only in the h;/hp/hP forms (see SPECIALS).
CONSONANTS: dict[str, str] = {
    "f": "க",
    "q": "ங",
    "r": "ச",
    "Q": "ஞ",
    "l": "ட",
    "z": "ண",
    "j": "த",
    "e": "ந",
    "g": "ப",
    "k": "ம",
    "a": "ய",
    "u": "ர",
    "y": "ல",
    "t": "வ",
    "o": "ழ",
    "s": "ள",
    "w": "ற",
    "d": "ன",
    "[": "ஜ",
    "\\": "ஷ",
    "]": "ஸ",
    "`": "ஹ",
}

# Suffix glyphs after a base consonant key.
SIGNS: dict[str, str] = {
    ";": "்",  # pulli
    "h": "ா",
    "p": "ி",
    "P": "ீ",
}

# Consonants whose 's' back-part after a pre-base marker produces ௌ.
# For 't', 'w', '\\', ']', 'o', '`' the plain marker form is produced
# instead and 's' parses separately (the old decoders' key order shadows
# those nCs keys — e.g. 'nts' -> வெ + ள, never வௌ).
S_TAIL: frozenset[str] = frozenset("fqrQlzjegkauysd[")

# Pre-base markers -> the combined post-base sign for each trailing glyph:
#   marker + C        -> C + base sign
#   marker + C + "h"  -> C + h-form    (ொ / ோ; not used for ை)
#   marker + C + "s"  -> C + s-form    (ௌ; not used for ை)
# Values: "base" = the sign alone, "h"/"s" = the back-part glyphs (absent
# when that back part is not used with the marker — e.g. N+C+s, i+C+h).
PREBASE: dict[str, dict[str, str]] = {
    "n": {"base": "ெ", "h": "ொ", "s": "ௌ"},
    "N": {"base": "ே", "h": "ோ"},
    "i": {"base": "ை"},
}

# Dedicated ு-sign glyphs: not a uniform suffix — each consonant's ு
# form is a separate key. ஙு has no key in the font.
U_FORMS: dict[str, str] = {
    "F": "கு",
    "R": "சு",
    "Qc": "ஞு",  # ு tail is the c glyph after ஞ
    "L": "டு",
    "Z": "ணு",
    "J": "து",
    "E": "நு",
    "G": "பு",
    "K": "மு",
    "A": "யு",
    "U": "ரு",
    "Y": "லு",
    "T": "வு",
    "O": "ழு",
    "S": "ளு",
    "W": "று",
    "D": "னு",
    "[{": "ஜு",
    "\\{": "ஷு",
    "]{": "ஸு",
    "`{": "ஹு",
}

# Dedicated ூ-sign glyphs. Two flavours: a single key, or the ு key
# plus a tail glyph ('h', '}', '+', '_'). For consonants with no dedicated
# key the ு-sign-plus-"+" tail is handled by the converter's post-pass.
UU_FORMS: dict[str, str] = {
    "$": "கூ",
    "#": "சூ",
    "Qc}": "ஞூ",
    "^": "டூ",
    "Zh": "ணூ",
    "Z}": "ணூ",
    "Jh": "தூ",
    "J}": "தூ",
    "Eh": "நூ",
    "E}": "நூ",
    "Dh": "னூ",
    "D}": "னூ",
    "%": "மூ",
    "A+": "யூ",
    "&": "ரூ",
    "Yh": "லூ",
    "Y}": "லூ",
    "*": "ழூ",
    "Sh": "ளூ",
    "Wh": "றூ",
    "W}": "றூ",
    "[_": "ஜூ",
    "\\_": "ஷூ",
    "]_": "ஸூ",
    "`_": "ஹூ",
    "A\\+": "யூ",  # quirk: literal backslash+plus tail key
    "G\\+": "பூ",  # quirk: literal backslash+plus tail key
    "\\*": "ழூ",  # quirk: alternate ழூ glyph
    "\\^": "டூ",  # quirk: alternate டூ glyph
}

# Dedicated / irregular keys that do not follow consonant+suffix shape.
SPECIALS: dict[str, str] = {
    "b": "டி",  # dedicated டி glyph (lp also works)
    "B": "டீ",  # dedicated டீ glyph (lP also works)
    "h;": "ர்",  # h is ர before pulli/ி/ீ …
    "hp": "ரி",
    "hP": "ரீ",
    "H": "ர்",
    "=": "ஸ்ரீ",
    ">": ",",  # quirk: '>' is a comma glyph, not Tamil
    "–": "-",  # quirk: en-dash slot maps to hyphen
    "\\+": "10",  # quirk: the long-u tail was keyed as backslash+plus
    "noo": "ழௌ",  # ழௌ keyed as n+o+o, not n+o+s
    "n``": "ஹௌ",  # ஹௌ keyed as n+`+`, not n+`+s
}

# Outputs of legacy decoders reproduced for compatibility. Old decoders
# applied their key table in a fixed order, so some intended entries were
# shadowed by earlier partial matches:
#
#   'xs' (ஔ) is shadowed by 'x' (ஒ) + 's' (ள)  -> ஒள
#   'nt' … 'ntt' is shadowed into nt + t      -> வெ + வ = வெவ
#   'n\s' (ஷௌ), 'n]s' (ஸௌ), 'nws' (றௌ) never existed as keys — the
#       plain 's' -> ள tail and the 's*' (ளி/ளீ/ள்) keys fire first,
#       producing ஷெள / ஸெள / றெள through the generic cluster rules.
#
QUIRKS: dict[str, str] = {}

# Second-pass keys: a handful of legacy decoder entries match on partially
# converted text (a Tamil consonant+ு cluster followed by the literal
# "10" produced by the "\\+" key). Reproduced as a post-pass.
POSTPASS: dict[str, str] = {
    "பு10": "பூ",
    "யு10": "யூ",
    "வு10": "வூ",
}
