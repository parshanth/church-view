
import re
import unicodedata
from rapidfuzz import fuzz
try:
    from .vocabulary import BIBLE_BOOKS, SPOKEN_BOOK_PREFIXES
except ImportError:  # Legacy direct script use
    from vocabulary import BIBLE_BOOKS, SPOKEN_BOOK_PREFIXES


def normalize(text):
    text = unicodedata.normalize("NFC", text)
    text = text.casefold()
    text = re.sub(r"[.,:;!?()\[\]\"']", " ", text)
    return " ".join(text.split())


def phonetic(text):
    text = normalize(text)

    groups = {
        "ா": "",
        "ீ": "ி",
        "ூ": "ு",
        "ே": "ெ",
        "ோ": "ொ",
        "ண": "ன",
        "ந": "ன",
        "ற": "ர",
        "ள": "ல",
        "ழ": "ல"
    }

    for original, replacement in groups.items():
        text = text.replace(original, replacement)

    return text


PREFIXES = {str(number): str(number) for number in (1, 2, 3)}
PREFIXES.update({word.casefold(): number
                 for groups in SPOKEN_BOOK_PREFIXES.values()
                 for number, variants in groups.items() for word in variants})


BOOK_INDEX = {}

for english, tamil in BIBLE_BOOKS.items():
    BOOK_INDEX[normalize(english)] = tamil
    BOOK_INDEX[normalize(tamil)] = tamil


def similarity(a, b):
    spelling = fuzz.ratio(a, b)
    sound = fuzz.ratio(phonetic(a), phonetic(b))

    return (spelling * 0.6) + (sound * 0.4)


def tamil_book_key(text):
    # Vowel marks and doubled consonants often vary between speakers.
    letters = re.sub(r'[ா-்ௗ]', '', phonetic(text))
    return re.sub(r'([க-ஹ])\1+', r'\1', letters)


TAMIL_BOOK_KEYS = {}
for name in BIBLE_BOOKS.values():
    TAMIL_BOOK_KEYS.setdefault(tamil_book_key(name), []).append(name)


def spoken_tamil_book(text):
    key = tamil_book_key(text)
    if len(re.findall(r'[அ-ஹ]', key)) < 3:
        return None
    choices = TAMIL_BOOK_KEYS.get(key, [])
    if len(choices) == 1 and similarity(text, choices[0]) >= 70:
        return choices[0]
    return None


def match_book(text, threshold=76):
    text = normalize(text)

    if text in BOOK_INDEX:
        return BOOK_INDEX[text]

    if len(text) < 5:
        return None

    prefix = text.split()[0]
    has_prefix = prefix in ("1", "2", "3")

    scores = {}

    for alias, canonical in BOOK_INDEX.items():

        alias_prefix = alias.split()[0]
        alias_numbered = alias_prefix in ("1", "2", "3")

        if has_prefix != alias_numbered:
            continue

        if has_prefix and prefix != alias_prefix:
            continue

        score = similarity(text, alias)

        scores[canonical] = max(
            scores.get(canonical, 0),
            score
        )

    ranked = sorted(
        scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    if not ranked:
        return None

    best_book, best_score = ranked[0]

    second_score = ranked[1][1] if len(ranked) > 1 else 0

    if best_score < threshold:
        return None

    if best_score - second_score < 5:
        return None

    return best_book


def extract_books(text):
    words = normalize(text).split()

    results = []
    i = 0

    while i < len(words):

        # Handle numbered books
        prefix = PREFIXES.get(words[i])

        if prefix and i + 1 < len(words):

            candidate = f"{prefix} {words[i + 1]}"
            book = match_book(candidate)

            if book:
                results.append(book)
                i += 2
                continue

        # Check multi-word book names first
        matched = False

        for size in (3, 2, 1):

            if i + size > len(words):
                continue

            candidate = " ".join(words[i:i + size])

            if candidate in BOOK_INDEX:
                results.append(BOOK_INDEX[candidate])
                i += size
                matched = True
                break

        if matched:
            continue

        # Dynamic spelling and sound matching
        book = match_book(words[i])

        if book:
            results.append(book)

        i += 1

    return results
