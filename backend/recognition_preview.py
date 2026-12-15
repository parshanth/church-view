"""Display-only hypotheses. Never updates reference or projection state."""
from dataclasses import dataclass

from .reference_parser import Reference, MARKERS, VERSE_WORDS, BOOK_CONNECTORS, number_at, parse_references, tokenize
from .vocabulary import BIBLE_BOOKS


def recovered_book_preview(text, store):
    """Use second-pass book-only evidence for display, never session context.

    Fuzzy numbered names must retain an explicitly decoded valid prefix.
    Joining Tamil name fragments handles ASR spaces such as சாமு வேல்.
    """
    from .corrector import match_book
    from .reference_parser import book_at, number_word_value
    words = tokenize(text)
    if not words:
        return None
    found = book_at(words, 0)
    if not found:
        number = number_word_value(words[0])
        if words[0].isdigit():
            number = int(words[0])
        if number not in (1, 2, 3):
            return None
        for end in range(2, min(4, len(words)) + 1):
            tail = words[1:end]
            if any(w in MARKERS or w.isdigit() or number_word_value(w) is not None for w in tail):
                break
            # Only Tamil fragments may lose spaces; English names keep them.
            tamil = any('\u0b80' <= c <= '\u0bff' for w in tail for c in w)
            name = ('' if tamil else ' ').join(tail)
            canonical = match_book(f'{number} {name}', threshold=80)
            if canonical:
                book = next(b for b, t in BIBLE_BOOKS.items() if t == canonical)
                found = book, end
                break
    if not found:
        return None
    book, end = found
    model = {'decoded': ' '.join(words), 'language': 'recovery'}
    return preview(model, dict(book=book, start_word=0, end_word=end,
                               heard_text=' '.join(words[:end])), store)


@dataclass(frozen=True)
class Preview:
    book: str
    tamil: str
    language: str
    chapter: int | None = None
    verse: int | None = None
    end_verse: int | None = None
    note: str = 'unconfirmed'

    def fields(self):
        verse = str(self.verse) if self.verse is not None else '?'
        if self.end_verse is not None:
            verse += f'-{self.end_verse}'
        return f'Chapter: {self.chapter if self.chapter is not None else "?"} | Verse: {verse}'


def preview(model, hypothesis, store):
    book = hypothesis.get('book', hypothesis.get('selected_book'))
    if book not in BIBLE_BOOKS:
        return None
    words = model.get('decoded', '').split()
    start, end = hypothesis['start_word'], hypothesis['end_word']
    if not 0 <= start < end <= len(words) or ' '.join(words[start:end]) != hypothesis['heard_text']:
        return None
    # Only the proposed book span is replaced; no numbers are generated.
    text = ' '.join(words[:start] + book.split() + words[end:])
    refs = [r for r in parse_references(text) if r.book == book]
    if refs:
        ref = refs[0]
        try:
            store.lookup(ref)
            note = 'unconfirmed'
        except ValueError:
            note = 'invalid chapter/verse; please repeat'
        return Preview(book, BIBLE_BOOKS[book], model['language'], ref.chapter, ref.verse, ref.end_verse, note)
    # Partial references show only numbers actually heard. Unknowns stay '?'.
    tail = tokenize(' '.join(words[end:]))
    if tail and tail[0] in BOOK_CONNECTORS:
        tail = tail[1:]
    verse_only = bool(tail and tail[0] in VERSE_WORDS)
    values, i = [], 0
    while i < len(tail) and len(values) < 2:
        if tail[i] in MARKERS:
            i += 1
            continue
        number = number_at(tail, i)
        if not number:
            break
        value, i = number
        values.append(value)
    if len(values) >= 2:
        # Complete grammar rejected these numbers: do not present an invented pair.
        return Preview(book, BIBLE_BOOKS[book], model['language'], note='ambiguous numbers; please repeat')
    chapter = values[0] if values and not verse_only else None
    verse = values[0] if values and verse_only else None
    return Preview(book, BIBLE_BOOKS[book], model['language'], chapter, verse)
