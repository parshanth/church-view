"""Offline Tamil romanisation, indexed candidates and stanza ranking."""
from difflib import SequenceMatcher
import re
import unicodedata
try:
    from rapidfuzz.fuzz import ratio as fast_ratio
except ImportError:
    fast_ratio = None

VOWELS = {'அ':'a','ஆ':'aa','இ':'i','ஈ':'ee','உ':'u','ஊ':'oo','எ':'e','ஏ':'ae','ஐ':'ai','ஒ':'o','ஓ':'oa','ஔ':'au'}
MARKS = {'ா':'aa','ி':'i','ீ':'ee','ு':'u','ூ':'oo','ெ':'e','ே':'ae','ை':'ai','ொ':'o','ோ':'oa','ௌ':'au'}
CONSONANTS = {'க':'k','ங':'ng','ச':'s','ஜ':'j','ஞ':'nj','ட':'d','ண':'n','த':'th','ந':'n',
              'ன':'n','ப':'p','ம':'m','ய':'y','ர':'r','ற':'r','ல':'l','ள':'l','ழ':'zh',
              'வ':'v','ஷ':'sh','ஸ':'s','ஹ':'h','ஶ':'sh'}


def romanize(value):
    """Readable Tamil to Latin; preserve non-Tamil letters and word boundaries."""
    value = unicodedata.normalize('NFC', value or '')
    out = []
    i = 0
    while i < len(value):
        char = value[i]
        if char in CONSONANTS:
            base = CONSONANTS[char]
            following = value[i+1] if i+1 < len(value) else ''
            if following == '்':
                out.append(base); i += 2; continue
            if following in MARKS:
                out.append(base + MARKS[following]); i += 2; continue
            out.append(base + 'a')
        elif char in VOWELS:
            out.append(VOWELS[char])
        elif char not in MARKS and char != '்':
            out.append(char)
        i += 1
    return ''.join(out)


def normal(value):
    value = unicodedata.normalize('NFKC', value or '').casefold()
    value = ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c) or '\u0b80' <= c <= '\u0bff')
    return ' '.join(re.findall(r'[\w\u0b80-\u0bff]+', value, re.UNICODE))


def phonetic(value):
    words = normal(romanize(value)).split()
    result = []
    for word in words:
        word = re.sub(r'^(?:iyae|iye|ye|je)', 'e', word)
        word = word.replace('ae','e').replace('oa','o')
        word = re.sub(r'ay$', 'ai', word)
        word = word.replace('dh','t').replace('th','t').replace('zh','l').replace('sh','s')
        word = re.sub(r'([aeiou])\1+', r'\1', word)
        word = re.sub(r'([bcdfghjklmnpqrstvwxyz])\1+', r'\1', word)
        word = word.replace('d','t').replace('v','w')
        word = word.replace('ntr','nr')
        result.append(word)
    return ' '.join(result)


def similarity(query, text):
    if not query or not text: return 0
    if query == text: return 1
    if query in text: return .94
    qwords, words = query.split(), text.split()
    if not qwords or not words: return 0
    width = min(len(words), len(qwords) + 1)
    windows = [' '.join(words[i:i+width]) for i in range(max(1, len(words)-width+1))]
    if fast_ratio:
        return max(fast_ratio(query, piece)/100 for piece in windows)
    return max(SequenceMatcher(None, query, piece).ratio() for piece in windows)


def rank(query, doc):
    q = normal(query)
    qr = normal(romanize(query))
    qp = phonetic(query)
    title = normal(doc['title'])
    alias = normal(doc['alternate_title'])
    lyrics = normal(doc['lyrics'])
    roman_title = normal(doc['roman_title'])
    roman_lyrics = normal(doc['roman_lyrics'])
    phon_title = doc['phon_title']
    phon_lyrics = doc['phon_lyrics']
    scores = [
        (120 if q == title else 115 if q and q in title else 0, 'title'),
        (112 if q == alias else 94 if q and q in alias else 0, 'alias'),
        (110 if q and q in lyrics else 0, 'lyrics'),
        (105 if qr == roman_title else 108 if qr and qr in roman_title else 0, 'roman_title'),
        (100 if qr and qr in roman_lyrics else 0, 'roman_lyrics'),
        (106 if qp and len(qp)>=5 and qp in phon_title else 0, 'phonetic_title_phrase'),
    ]
    score, kind = max(scores)
    if score < 90:
        title_score = 76 * similarity(qp, phon_title)
        lyric_score = 73 * similarity(qp, phon_lyrics)
        if title_score > score: score, kind = title_score, 'phon_title'
        if lyric_score > score: score, kind = lyric_score, 'phon_lyrics'
    if score < 64: return None
    # Exact classes stay above all fuzzy classes. Small word coverage bonus only.
    score += min(3, sum(word in (roman_title+' '+roman_lyrics+' '+alias) for word in qr.split()))
    lines = doc['lyrics'].splitlines()
    best = 0
    for i, line in enumerate(lines):
        if q and q in normal(line) or qr and qr in normal(romanize(line)):
            best = i
            break
    snippet = lines[best] if lines else ''
    words = re.findall(r'[\w\u0b80-\u0bff]+', snippet)
    highlights = [word for word in words if normal(word) in q.split() or
                  (phonetic(word) in qp.split() and len(phonetic(word)) >= 3)]
    return dict(score=round(score, 2), kind=kind, snippet=lines[best] if lines else '',
                line_number=best+1 if lines else None, highlights=highlights)
