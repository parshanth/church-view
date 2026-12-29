"""Convert Shree-Lipi (``SHREE-TAM7-*``) legacy Tamil text to Unicode.

Shree-Lipi fonts store Tamil in single-byte glyph slots laid out
sequentially (see :mod:`tamil_legacy_fonts.tables.shreelipi`). The
pre-base signs ``ö``/``÷``/``ø`` precede their consonant and are reordered
during conversion. Only the ``SHREE-TAM7`` family is verified; the
remapped variant some fonts ship is not used.

Text-layer repairs applied before conversion, each a
linguistically-unambiguous rewrite of an extraction artefact:

  1. Some documents emit the ``ே`` sign as ``@`` instead of ``÷``; ``@``
     directly before a consonant glyph is rewritten to ``÷``.
  2. Letter-spaced (justified) runs put whitespace inside an akshara. A
     pre-base sign can never end a word and ``õ`` (``ா``) can never start
     one, so whitespace between ``ö``/``÷``/``ø``/``@`` and a consonant
     glyph, and before ``õ``, is dropped. Whitespace between aksharas is
     left alone.
  3. ``¾õ`` (லு + ா, i.e. லூ printed as two glyphs) decodes as ``லுா``
     preserving the printed spelling, and the alternate Grantha ``û``
     ு-sign is normalised to ``ú``.
  4. After conversion, the dash slot ``&`` and the list bullet ``·``
     become ``-`` and ``•``.
"""

from __future__ import annotations

import re

from tamil_legacy_fonts.tables.shreelipi import (
    AA_BEFORE_AI,
    AA_SIGN,
    CONSONANTS,
    FORMS,
    GRANTHA_CONSONANTS,
    GRANTHA_U,
    GRANTHA_UU,
    PREBASE,
    QUIRKS,
    VOWELS,
)

# Consonant glyphs recognised by the whitespace/@ repairs.
_CONSONANT_GLYPHS = "VÚuPÓñníhéÇbåÁáµ©£»¯|\\\\Í"
_PREBASE_WS = re.compile(f"([öø÷@])[ \t\\u00a0]+(?=[{_CONSONANT_GLYPHS}])")
_WS_BEFORE_AA = re.compile("(?<=\\S)[ \t\u00a0]+(?=õ)")
_AT_E_SIGN = re.compile(f"@(?=[{_CONSONANT_GLYPHS}])")
_U_AA = re.compile("¾õ")  # ¾õ -> லு + ா (as printed)
_GRANTHA_U_RE = re.compile("([ñíéåá])û")  # <grantha>û -> <grantha>ú (ு)
_POST_PUNCT = str.maketrans({"&": "-", "·": "•"})


def _repair_glyph_stream(text: str) -> str:
    """Pre-conversion fixes over the raw Shree-Lipi glyph stream."""
    text = _PREBASE_WS.sub(r"\1", text)
    text = _WS_BEFORE_AA.sub("", text)
    text = _AT_E_SIGN.sub("÷", text)
    text = _GRANTHA_U_RE.sub("\\1ú", text)
    return _U_AA.sub("லுா", text)


# 'JÍ' = ஒ + the ஔ back-part glyph.
_SPECIALS = {"JÍ": "ஔ", **QUIRKS}
_SPECIAL_KEYS = sorted(_SPECIALS, key=len, reverse=True)


def _consume_cluster(s: str, start: int) -> tuple[str, int]:
    ch = s[start]
    # Pre-base marker + consonant + optional back-part glyph.
    if ch in PREBASE and start + 1 < len(s) and s[start + 1] in CONSONANTS:
        cons = CONSONANTS[s[start + 1]]
        j = start + 2
        rule = PREBASE[ch]
        if j < len(s):
            nxt = s[j]
            # ÷ + a Grantha consonant + ú/ü: the Grantha suffix keys
            # precede the ÷ combos and strand the marker (÷áú -> ÷ஜு).
            if ch == "÷" and s[start + 1] in GRANTHA_CONSONANTS and nxt in (GRANTHA_U, GRANTHA_UU):
                return ch, start + 1
            # 'Íõ' (ளா) fires inside the cluster before the ௌ combos
            # (öPÍõ -> கெளா).
            if nxt == "Í" and j + 1 < len(s) and s[j + 1] == AA_SIGN:
                return cons + rule["base"], j
            if nxt == AA_SIGN:
                bp = rule.get("õ")
                if bp is not None:
                    return cons + bp, j + 1
                # For the ை marker the Cõ keys for க/ங/ள/ன/த precede
                # the øC combos and strand it; elsewhere the marker
                # applies and õ passes through (ø\õ -> சைõ).
                if s[start + 1] in AA_BEFORE_AI:
                    return ch, start + 1
            elif nxt == "Í":
                bp = rule.get("Í")
                if bp is not None:
                    return cons + bp, j + 1
                # Without an Í back part the marker still applies and
                # Í converts on its own (øPÍ -> கைள, ÷PÍ -> கேள).
        return cons + rule["base"], j
    # Base consonant + ா suffix, or Grantha ு/ூ suffixes.
    if ch in CONSONANTS:
        cons = CONSONANTS[ch]
        j = start + 1
        if j < len(s) and s[j] == AA_SIGN:
            return cons + "ா", j + 1
        if ch in GRANTHA_CONSONANTS and j < len(s):
            if s[j] == GRANTHA_U:
                return cons + "ு", j + 1
            if s[j] == GRANTHA_UU:
                return cons + "ூ", j + 1
        return cons, j
    if ch in VOWELS:
        return VOWELS[ch], start + 1
    return ch, start + 1


def _convert(s: str) -> str:
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        key = None
        for cand in _SPECIAL_KEYS:
            if s.startswith(cand, i):
                key = cand
                break
        if key is not None:
            out.append(_SPECIALS[key])
            i += len(key)
            continue
        ch = s[i]
        if ch in FORMS:
            out.append(FORMS[ch])
            i += 1
            continue
        token, i = _consume_cluster(s, i)
        out.append(token)
    return "".join(out)


def tamil_shree_to_unicode(text: str) -> str:
    """Convert Shree-Lipi (``SHREE-TAM7-*``) Tamil glyph-stream text to Unicode.

    ``text`` is a glyph stream extracted from a source typeset in a
    SHREE-TAM7 font. Returns the equivalent Unicode string. Unrecognised
    glyph codes pass through unchanged; empty or whitespace-only input is
    returned as-is.
    """
    if not text or not text.strip():
        return text
    out = _convert(_repair_glyph_stream(text))
    return out.translate(_POST_PUNCT)
