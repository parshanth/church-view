"""Conservative Tamil/English spoken Bible reference parsing (no model needed)."""
from dataclasses import dataclass
import re
import time
import unicodedata

from .vocabulary import BIBLE_BOOKS
from .corrector import PREFIXES, match_book, phonetic, similarity, spoken_tamil_book
from .speech_forms import (normalize_spoken_text, tamil_ordinals, CHAPTER_WORDS,
                           VERSE_WORDS, ORDINAL_SUFFIXES, BOOK_CONNECTORS,
                           TAMIL_CARDINALS, tamil_tens_forms)


@dataclass(frozen=True)
class Reference:
    book: str
    chapter: int
    verse: int
    end_verse: int | None = None

    def __str__(self):
        suffix = f'-{self.end_verse}' if self.end_verse else ''
        return f'{self.book} {self.chapter}:{self.verse}{suffix}'


EN_ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
NUMBERS = {word: i for i, word in enumerate(EN_ONES)}
NUMBERS.update(dict(zip('twenty thirty forty fifty sixty seventy eighty ninety'.split(), range(20, 100, 10))))
TA_ONES = 'பூஜ்ஜியம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று பன்னிரண்டு பதின்மூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது'.split()
NUMBERS.update({word: i for i, word in enumerate(TA_ONES)})
NUMBERS.update({'முதல்': 1, 'முதலாம்': 1, 'இரண்டாம்': 2, 'மூன்றாம்': 3})
TA_TENS = ['இருபது', 'முப்பது', 'நாற்பது', 'ஐம்பது', 'அறுபது', 'எழுபது', 'எண்பது', 'தொண்ணூறு']
TA_STEMS = ['இருபத்தி', 'முப்பத்தி', 'நாற்பத்தி', 'ஐம்பத்தி', 'அறுபத்தி', 'எழுபத்தி', 'எண்பத்தி', 'தொண்ணூற்றி']
TA_CONNECTORS = dict(zip(TA_STEMS, range(20, 100, 10)))
TA_CONNECTORS['இருவத்தி'] = 20
TA_CONNECTORS.update({stem[:-1] + 'ு': base for stem, base in list(TA_CONNECTORS.items())})
for tens, (word, stem) in enumerate(zip(TA_TENS, TA_STEMS), 2):
    NUMBERS[word] = NUMBERS[stem] = tens * 10
    for unit in range(1, 10):
        NUMBERS[stem + TA_ONES[unit]] = tens * 10 + unit
# Common joined forms where Tamil sandhi changes the suffix.
for stem, base in zip(TA_STEMS, range(20, 100, 10)):
    for tail, unit in [('யொன்று', 1), ('ரண்டு', 2), ('மூன்று', 3), ('நான்கு', 4), ('யைந்து', 5), ('யாறு', 6), ('யேழு', 7), ('யெட்டு', 8), ('யொன்பது', 9)]:
        NUMBERS[stem + tail] = base + unit
NUMBERS.update({'நூறு': 100, 'நூற்று': 100})
# Common spoken/ASR spellings, kept explicit rather than fuzzy-matching numbers.
NUMBERS.update({'ஒண்ணு': 1, 'ரெண்டு': 2, 'நாலு': 4, 'அஞ்சு': 5, 'நூற்றி': 100})
NUMBERS.update(TAMIL_CARDINALS)
NUMBERS['நானாம்'] = 4
NUMBERS.update(TA_CONNECTORS)
NUMBERS.update(tamil_tens_forms(TA_CONNECTORS))
for word, value in list(NUMBERS.items()):
    if 'று' in word:
        NUMBERS[word.replace('று', 'ரு')] = value
    if 0 < value < 100 and re.search('[\u0b80-\u0bff]', word):
        NUMBERS['நூற்றி' + word] = 100 + value
        NUMBERS['நூற்றுப்' + word] = 100 + value
        NUMBERS['நூற்று' + word] = 100 + value
        vowels = {'அ': '', 'ஆ': 'ா', 'இ': 'ி', 'ஈ': 'ீ', 'உ': 'ு', 'ஊ': 'ூ',
                  'எ': 'ெ', 'ஏ': 'ே', 'ஐ': 'ை', 'ஒ': 'ொ', 'ஓ': 'ோ'}
        if word[0] in vowels:
            NUMBERS['நூற்ற' + vowels[word[0]] + word[1:]] = 100 + value
for word, value in list(NUMBERS.items()):
    if re.search('[\u0b80-\u0bff]', word):
        NUMBERS[word + 'ஆம்'] = value
        NUMBERS[word + 'ம்'] = value
        NUMBERS[word + 'ஆவது'] = value
ORDINALS = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10}
ORDINALS.update(dict(zip('eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth'.split(), range(11, 20))))
ORDINALS.update(dict(zip('twentieth thirtieth fortieth fiftieth sixtieth seventieth eightieth ninetieth'.split(), range(20, 100, 10))))
ORDINALS['hundredth'] = 100
NUMBERS['hundred'] = 100
NUMBERS.update(ORDINALS)
NUMBERS.update({word: int(number) for word, number in PREFIXES.items() if not word.isdigit()})
NUMBERS.update(tamil_ordinals(NUMBERS))
PHONETIC_NUMBERS = {}
for word, value in NUMBERS.items():
    if re.search('[\u0b80-\u0bff]', word):
        PHONETIC_NUMBERS.setdefault(phonetic(word), set()).add(value)


def number_word_value(word):
    if word in NUMBERS:
        return NUMBERS[word]
    if len(word) >= 4 and re.search('[\u0b80-\u0bff]', word):
        values = PHONETIC_NUMBERS.get(phonetic(word), set())
        if len(values) == 1:
            return next(iter(values))
    return None


def number_fragment(word):
    """Do not silently discard a suffix split off by ASR (e.g. பத்து ன்பது).

    The suffix does not identify a unique number, so this only signals ambiguity;
    it never reconstructs a guessed value from spelling similarity.
    """
    if len(word) < 3 or number_word_value(word) is not None:
        return False
    return any(len(candidate) > len(word) and candidate.endswith(word) for candidate in NUMBERS)


def grammar_marker(word):
    if word in CHAPTER_WORDS | VERSE_WORDS or len(word) < 5:
        return word
    if not re.search('[\u0b80-\u0bff]', word):
        return word
    scores = [(max(similarity(word, alias) for alias in group), canonical)
              for group, canonical in [(CHAPTER_WORDS, 'அதிகாரம்'), (VERSE_WORDS, 'வசனம்')]]
    scores.sort(reverse=True)
    if scores[0][0] >= 88 and scores[0][0] - scores[1][0] >= 10:
        return scores[0][1]
    return word


MARKERS = {'chapter', 'chapters', 'verse', 'verses', 'அதிகாரம்', 'அதிகாரத்தில்', 'அதிகாரத்திலே', 'வசனம்', 'வசனங்கள்', 'வசனத்தை', 'ஆம்', 'ம்', ':'}
MARKERS.update(CHAPTER_WORDS | VERSE_WORDS | ORDINAL_SUFFIXES)
RANGES = {'to', 'through', '-', 'முதல்'}
ALIASES = {unicodedata.normalize('NFC', alias).casefold(): book for book, tamil in BIBLE_BOOKS.items() for alias in (book, tamil)}
ALIASES.update({'நியாதிபதிகள்': 'Judges', 'நியாயதிபதிகள்': 'Judges', 'psalm': 'Psalms', 'song of songs': 'Song of Solomon', 'revelations': 'Revelation', 'வெளிப்படுத்துதல்': 'Revelation', 'வெளிப்படுத்தின': 'Revelation', 'சங்கீதங்கள்': 'Psalms', 'அப்போஸ்தலர் நடபடிகள்': 'Acts', 'அப்போஸ்தலருடைய நடபடிகள்': 'Acts'})
# Observed Tamil ASR split of யாக்கோபு; keep this correction exact.
ALIASES['ஏ கோபு'] = 'James'
REVERSE = {tamil: english for english, tamil in BIBLE_BOOKS.items()}


def split_spoken_pair(word):
    # Keep known compound numbers intact. Split only unambiguous word pairs.
    if len(word) < 5 or len(word) > 50 or word in NUMBERS or word.isdigit():
        return [word]
    pairs = {}
    for i in range(2, len(word) - 1):
        first, second = word[:i], word[i:]
        if first in NUMBERS and second in NUMBERS and first not in TA_CONNECTORS:
            pairs[NUMBERS[first], NUMBERS[second]] = [first, second]
    return next(iter(pairs.values())) if len(pairs) == 1 else [word]


def tokenize(text):
    text = normalize_spoken_text(text)
    text = ''.join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    text = re.sub(r'(\d+)(?:st|nd|rd|th|ஆம்|ம்|ஆவது|வது)(?=\s|$|[.,:;])', r'\1', text)
    text = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text)
    tokens = re.findall(r'\d+|[^\W\d_]+[\u0300-\u036f\u0b80-\u0bff]*|[:-]', text, re.UNICODE)
    return [grammar_marker(word) for token in tokens for word in split_spoken_pair(token)]


def book_at(words, start):
    # Do not salvage "John" from a nonexistent "fourth John" / "4 John".
    # Valid numbered aliases are consumed from their prefix position instead.
    if start:
        previous = words[start - 1]
        number = int(previous) if previous.isdigit() else number_word_value(previous)
        if (number is not None and 1 <= number <= 9) or previous.endswith('ன்காம்'):
            return None
    for size in range(min(4, len(words) - start), 0, -1):
        part = words[start:start + size]
        if size > 1:
            prefix = PREFIXES.get(part[0])
            if prefix is None and number_word_value(part[0]) in (1, 2, 3):
                prefix = str(number_word_value(part[0]))
            if prefix:
                tail = part[1:]
                if tail and tail[0] in ORDINAL_SUFFIXES:
                    tail = tail[1:]
                part = [prefix] + tail
        book = ALIASES.get(' '.join(part))
        if book:
            return book, size
    # Only join Tamil fragments in a book position. Preserve numbered families.
    for size in range(min(4, len(words) - start), 0, -1):
        end = start + size
        parts = words[start:end]
        if not (start == 0 and end == len(words)) and not (
                end < len(words) and (words[end] in MARKERS or number_at(words, end))):
            continue
        prefix = number_word_value(parts[0])
        if prefix in (1, 2, 3):
            parts = parts[1:]
        if not parts or not all(re.fullmatch('[அ-௿]+', part)
                and number_word_value(part) is None and part not in MARKERS for part in parts):
            continue
        name = ''.join(parts)
        if prefix is None:
            for variant in sorted(TAMIL_CARDINALS, key=len, reverse=True):
                if TAMIL_CARDINALS[variant] <= 3 and name.startswith(variant) and len(name) >= len(variant) + 4:
                    prefix = TAMIL_CARDINALS[variant]
                    name = name[len(variant):]
                    break
        candidate = f'{prefix} {name}' if prefix else name
        tamil = match_book(candidate, threshold=80 if len(name) >= 6 else 88)
        if tamil:
            return REVERSE[tamil], size
    # A distinctive pronunciation can start a reference across a pause.
    prefix = PREFIXES.get(words[start])
    name_index = start + 1 if prefix else start
    if (name_index < len(words) and re.search('[அ-ஹ]', words[name_index])
            and words[name_index] not in MARKERS and number_word_value(words[name_index]) is None):
        end = name_index + 1
        standalone = start == 0 and end == len(words)
        if standalone or (end < len(words) and (words[end] in MARKERS or number_at(words, end))):
            name = words[name_index]
            tamil = spoken_tamil_book(f'{prefix} {name}' if prefix else name)
            if tamil:
                return REVERSE[tamil], end - start
    # Correct only a substantial book word immediately followed by reference syntax.
    if start + 1 < len(words) and (words[start + 1] in MARKERS or number_at(words, start + 1)):
        candidate = words[start]
        if len(candidate) >= 5:
            tamil = match_book(candidate, threshold=88)
            if tamil:
                return REVERSE[tamil], 1
    return None


def number_at(words, start):
    if start >= len(words):
        return None
    token = words[start]
    value = int(token) if token.isdigit() else number_word_value(token)
    if value is None:
        return None
    end = start + 1
    hundred_multiplier = False
    if end < len(words) and words[end] in {'hundred', 'hundredth'} and 1 <= value <= 9:
        hundred_multiplier = True
        value *= 100
        hundredth = words[end] == 'hundredth'
        end += 1
        if hundredth:
            return value, end
    if value >= 100 and (hundred_multiplier or not token.isdigit()) and token not in ORDINALS and (token in {'நூற்று', 'நூற்றி'} or not re.search('[\u0b80-\u0bff]', token)):
        if end < len(words) and words[end] == 'and':
            end += 1
        tail = number_at(words, end)
        if tail and 0 < tail[0] < 100:
            return value + tail[0], tail[1]
    elif value >= 20 and value % 10 == 0 and end < len(words) and (token in TA_CONNECTORS or token in {'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'}):
        unit = int(words[end]) if words[end].isdigit() else number_word_value(words[end])
        if unit is not None and 0 < unit < 10:
            return value + unit, end + 1
    return value, end


def parse_references(text):
    words = tokenize(text)
    results = []
    i = 0
    while i < len(words):
        found = book_at(words, i)
        if not found:
            i += 1
            continue
        book, size = found
        i += size
        if i < len(words) and words[i] in BOOK_CONNECTORS:
            i += 1
        tail_start = i
        # A book followed only by a verse label supplies no chapter. Inverted
        # or repeated labels must not silently swap chapter and verse values.
        if i < len(words) and words[i] in VERSE_WORDS:
            continue
        values = []
        while i < len(words) and len(values) < 2:
            if words[i] in MARKERS:
                i += 1
                continue
            number = number_at(words, i)
            if not number:
                break
            value, i = number
            values.append(value)
        if len(values) != 2:
            continue
        end_verse = None
        j = i
        while j < len(words) and words[j] in MARKERS:
            j += 1
        labels = words[tail_start:j]
        if (sum(w in CHAPTER_WORDS for w in labels) > 1
                or sum(w in VERSE_WORDS for w in labels) > 1
                or any(w in CHAPTER_WORDS for w in words[i:j])):
            continue
        if j < len(words) and words[j] in RANGES:
            tail = number_at(words, j + 1)
            if not tail:
                # Keep a spoken range pending until its end is heard.
                continue
            end_verse, i = tail
        # A third bare number is ambiguous; never silently discard it.
        if end_verse is None and j < len(words) and number_at(words, j):
            continue
        tail_index = i if end_verse is not None else j
        while tail_index < len(words) and words[tail_index] in MARKERS:
            tail_index += 1
        if tail_index < len(words) and number_fragment(words[tail_index]):
            continue
        results.append(Reference(book, *values, end_verse))
        # Explicit verse lists preserve every number; do not reinterpret them
        # as a continuous range ("16 and 20" is two verses, not 16–20).
        k = i if end_verse is not None else j
        while k < len(words) and words[k] in VERSE_WORDS | ORDINAL_SUFFIXES:
            k += 1
        while k < len(words) and words[k] in {'and', 'மற்றும்'}:
            tail = number_at(words, k + 1)
            if not tail:
                break
            verse, k = tail
            results.append(Reference(book, values[0], verse))
            while k < len(words) and words[k] in VERSE_WORDS | ORDINAL_SUFFIXES:
                k += 1
        i = max(i, k)
    return results


class ReferenceSession:
    """Join incomplete references across pauses, with bounded, expiring context."""
    def __init__(self, timeout=15.0):
        self.timeout = timeout
        self.pending = ''
        self.updated = 0.0

    def feed(self, text, now=None):
        now = time.monotonic() if now is None else now
        if now - self.updated > self.timeout:
            self.pending = ''
        words = tokenize(text)
        if any(book_at(words, i) for i in range(len(words))):
            self.pending = text
        elif self.pending and all(w in MARKERS or w in RANGES or number_word_value(w) is not None or w.isdigit() or w in {'hundred', 'and', 'மற்றும்'} for w in words):
            self.pending += ' ' + text
        else:
            self.pending = ''
        self.updated = now
        results = parse_references(self.pending)
        if results or len(self.pending) > 300:
            self.pending = ''
        return results
