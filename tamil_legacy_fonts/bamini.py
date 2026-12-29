"""Convert Bamini-family legacy (non-Unicode) Tamil text to Unicode.

The Bamini family of legacy Tamil fonts (Bamini, Kalaham, Baamini,
Geethapria, NCTsunami, NCEdisan, Tharmini and related) stores each akshara
as ASCII/Latin-1 glyph codes following the font's keyboard layout. The
pre-base vowel signs ``ெ``/``ே``/``ை`` are encoded *before* their
consonant (``n``/``N``/``i`` markers), mirroring visual order; Unicode is
logically ordered, so conversion reorders each cluster.

The tokeniser works cluster by cluster (see
:mod:`tamil_legacy_fonts.tables.bamini` for the tables):

  1. Legacy-decoder quirks and dedicated/irregular keys are consumed
     first (longest match);
  2. a pre-base marker followed by a base consonant consumes the marker
     and reorders onto the consonant, optionally absorbing the ``h``/``s``
     back-part glyphs (ொ/ோ/ௌ);
  3. dedicated ு/ூ glyph keys;
  4. a base consonant plus one suffix glyph (``;`` pulli, ``h`` ா,
     ``p`` ி, ``P`` ீ) — ``h`` is ர only in ``h;``/``hp``/``hP``;
  5. independent vowels and anything else passes through.

A post-pass reproduces the second-pass keys of earlier decoders
(:data:`POSTPASS`), and ``+`` directly after a Tamil consonant or a
consonant+ு cluster becomes ``ூ`` — except before an independent vowel,
where a literal plus is unambiguous (arithmetic/plus signs).

Text-layer repair: PDF extraction can separate a vowel-sign glyph from
its consonant (line wraps, letter spacing). ``_repair_glyph_stream``
rejoins the stranded signs before conversion: post-base signs never start
a Tamil word and a pulli can never precede a vowel sign, so the rewrites
only fire on genuine extraction artefacts.
"""

from __future__ import annotations

import re

from tamil_legacy_fonts.tables.bamini import (
    CONSONANTS,
    POSTPASS,
    PREBASE,
    QUIRKS,
    S_TAIL,
    SIGNS,
    SPECIALS,
    U_FORMS,
    UU_FORMS,
    VOWELS,
)

# --- text-layer repairs (pre-conversion) -------------------------------------
#
# A pre-base sign (N/n/i) directly before a pulli ; loses its consonant's
# adjacency; reattach it. A post-base sign (p/P) split from its consonant
# by whitespace, optionally with a spurious pulli, is rejoined.
_WRAP_POSTBASE = re.compile(r"(\S)\s+([pP])")
_PULLI_BEFORE_POSTBASE = re.compile(r";(?=[pP])")
_PREBASE_ACROSS_WS = re.compile(r"([Nni]);(\s+)(?=[A-Za-z])")
_PREBASE_BEFORE_CONSONANT = re.compile(r"([Nni]);(?=[A-Za-z])")
# 'ntt' parses as nt + t (வெ + வ); split so no bogus ntt key can fire.
_E_VA_VA_SPLIT = re.compile(r"(?<=nt)(?=t)")
# '+' after a consonant (optionally carrying ு) becomes ூ, unless it is
# followed by an independent vowel (ூ can never precede one in a word).
_PLUS_UU = re.compile("([க-ஹ])ு?\\+(?![அ-ஔ])")


def _repair_glyph_stream(text: str) -> str:
    text = _WRAP_POSTBASE.sub(r"\1\2", text)
    text = _PULLI_BEFORE_POSTBASE.sub("", text)
    text = _PREBASE_ACROSS_WS.sub(r";\2\1", text)
    return _PREBASE_BEFORE_CONSONANT.sub(r";\1", text)


# --- tokeniser ---------------------------------------------------------------

_SPECIAL_KEYS = sorted({**QUIRKS, **SPECIALS}, key=len, reverse=True)
_DEDICATED_KEYS = sorted({**UU_FORMS, **U_FORMS}, key=len, reverse=True)


def _consume_cluster(s: str, start: int) -> tuple[str, int]:
    ch = s[start]
    # Pre-base marker + base consonant (+ optional back-part glyph).
    if ch in PREBASE and start + 1 < len(s) and s[start + 1] in CONSONANTS:
        cons = CONSONANTS[s[start + 1]]
        j = start + 2
        rule = PREBASE[ch]
        h_sign, s_sign = rule.get("h"), rule.get("s")
        if j < len(s):
            nxt = s[j]
            nxt2 = s[j + 1] if j + 1 < len(s) else None
            # The ி/ீ consonant keys and the ர் key 'u;' fire before the
            # pre-base combos, stranding the marker as a literal.
            if nxt in "pP":
                return ch, start + 1
            if s[start + 1] == "u" and nxt == ";":
                return ch, start + 1
            # ரி/ரீ/ர் (hp/hP/h;) fire inside the cluster, leaving the
            # consonant with the bare base sign.
            if nxt == "h":
                if nxt2 is not None and nxt2 in "pP;":
                    return cons + rule["base"], j
                # The ா consonant keys precede the 'i' marker combos.
                if ch == "i":
                    return ch, start + 1
                if h_sign is not None:
                    return cons + h_sign, j + 1
            elif nxt == "s" and s_sign is not None and s[start + 1] in S_TAIL:
                # 'sp' (ளி) fires even before the mCs combos.
                if nxt2 == "p":
                    return cons + rule["base"], j
                return cons + s_sign, j + 1
        return cons + rule["base"], j
    # Base consonant + optional single suffix glyph. 'h' is the ா suffix
    # only when it is not followed by ;/p/P — in those positions it is the
    # ர shape and binds to its own suffix instead (fhp -> கரி, not காp).
    if ch in CONSONANTS:
        cons = CONSONANTS[ch]
        j = start + 1
        if j < len(s) and s[j] in SIGNS:
            if s[j] == "h" and j + 1 < len(s) and s[j + 1] in ";pP":
                return cons, j
            return cons + SIGNS[s[j]], j + 1
        return cons, j
    # 'h' is ர only before pulli/ி/ீ; elsewhere it passes through
    # (as a suffix it is consumed by the consonant branch above).
    if ch == "h" and start + 1 < len(s) and s[start + 1] in ";pP":
        return "ர" + SIGNS[s[start + 1]], start + 2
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
            out.append((QUIRKS | SPECIALS)[key])
            i += len(key)
            continue
        for cand in _DEDICATED_KEYS:
            if s.startswith(cand, i):
                key = cand
                break
        if key is not None:
            out.append((UU_FORMS | U_FORMS)[key])
            i += len(key)
            continue
        token, i = _consume_cluster(s, i)
        out.append(token)
    return "".join(out)


def tamil_bamini_to_unicode(text: str) -> str:
    """Convert Bamini-family legacy Tamil glyph-stream text to Unicode.

    ``text`` is a glyph stream extracted from a source typeset in a Bamini
    -family font (each character is a glyph code, not a character).
    Returns the equivalent Unicode string. Unrecognised glyph codes pass
    through unchanged; empty or whitespace-only input is returned as-is.
    """
    if not text or not text.strip():
        return text
    repaired = _repair_glyph_stream(text)
    out = "".join(_convert(segment) for segment in _E_VA_VA_SPLIT.split(repaired))
    for legacy, uni in POSTPASS.items():
        out = out.replace(legacy, uni)
    return _PLUS_UU.sub("\\1ூ", out)


# Compatibility alias for the historical name.
tamil_legacy_to_unicode = tamil_bamini_to_unicode
