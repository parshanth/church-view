"""Canonical, database-validated reference candidates and clarification.

These are interpretation results, not permission to project. Live CTC candidates
add an independent book-evidence gate before exposing a parsed reference.
"""
from dataclasses import dataclass
import time

from .bible_store import BibleStore
from .reference_parser import Reference, ReferenceSession, number_word_value, parse_references, tokenize
from .vocabulary import BIBLE_BOOKS


@dataclass(frozen=True)
class Interpretation:
    references: tuple[Reference, ...] = ()
    message: str = ''


def clarify(text):
    words = tokenize(text)
    families = {}
    for book, tamil in BIBLE_BOOKS.items():
        if book[0].isdigit():
            for name in [book, tamil]:
                families.setdefault(name.split(' ', 1)[1].casefold(), set()).add(book)
    for i, word in enumerate(words):
        for size in (2, 1):
            stem = ' '.join(words[i:i + size])
            choices = families.get(stem)
            if not choices:
                continue
            if i:
                previous = words[i - 1]
                prefix = int(previous) if previous.isdigit() else number_word_value(previous)
                if prefix is not None:
                    if any(book.startswith(f'{prefix} ') for book in choices):
                        continue
                    return 'That book number does not exist. Please specify ' + ' or '.join(sorted(choices)) + ', then the chapter and verse.'
            # John is also an unnumbered canonical book; do not invent ambiguity.
            if stem in {b.casefold() for b in BIBLE_BOOKS} or stem in set(BIBLE_BOOKS.values()):
                continue
            return 'Please specify ' + ' or '.join(sorted(choices)) + ', then the chapter and verse.'
    return ''


def interpret(text, store=None):
    store = store or BibleStore()
    clarification = clarify(text)
    if clarification:
        return Interpretation(message=clarification)
    refs = parse_references(text)
    if not refs:
        return Interpretation(message='Need an unambiguous book, chapter and verse.')
    valid, errors = [], []
    for ref in refs:
        try:
            store.lookup(ref)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            valid.append(ref)
    return Interpretation(tuple(valid), '; '.join(errors))


class LiveReferenceDetector:
    """Keep model languages separate; never combine incompatible hypotheses."""
    def __init__(self, store=None, timeout=15.0):
        self.store = store or BibleStore()
        self.timeout = timeout
        self.sessions = {}
        self.evidence = {}

    def reset(self):
        self.sessions.clear()
        self.evidence.clear()

    def feed(self, models, matches, now=None):
        now = time.monotonic() if now is None else now
        self.evidence = {key: stamp for key, stamp in self.evidence.items() if now - stamp < self.timeout}
        for match in matches:
            if match.evidence == 'cross_language_conflict':
                self.evidence.pop((match.language, match.book), None)
            if match.evidence not in ('missing_book_number', 'cross_language_conflict'):
                self.evidence[(match.language, match.book)] = now
        results, messages, language_results = [], [], {}
        if not models:
            self.reset()
        for model in models:
            lang = model['language']
            text = model.get('decoded', '')
            # Replace only an independently detected book span. Numbers and all
            # surrounding words remain untouched; output is still reviewable.
            words = text.split()
            eligible = {m.book for m in matches if m.language == lang
                        and m.evidence not in ('missing_book_number', 'cross_language_conflict')}
            spans = [d for d in model.get('decisions', []) if d.get('selected_book') in eligible]
            for span in sorted(spans, key=lambda d: d['start_word'], reverse=True):
                start, end = span['start_word'], span['end_word']
                if 0 <= start < end <= len(words) and ' '.join(words[start:end]) == span['heard_text']:
                    words[start:end] = span['selected_book'].split()
            text = ' '.join(words)
            session = self.sessions.setdefault(lang, ReferenceSession(timeout=self.timeout))
            message = clarify(text)
            if message:
                session.pending = ''
                self.evidence = {k: v for k, v in self.evidence.items() if k[0] != lang}
                messages.append(message)
                continue
            references = session.feed(text, now=now)
            if not session.pending and not references:
                self.evidence = {k: v for k, v in self.evidence.items() if k[0] != lang}
            for ref in references:
                if (lang, ref.book) not in self.evidence:
                    continue
                try:
                    self.store.lookup(ref)
                except ValueError as exc:
                    messages.append(str(exc))
                else:
                    language_results.setdefault(lang, set()).add(ref)
                    if ref not in results:
                        results.append(ref)
        if len(language_results) > 1:
            readings = list(language_results.values())
            if any(reading != readings[0] for reading in readings[1:]):
                return Interpretation(message='Chapter/verse readings disagree. Please repeat the book, chapter and verse.')
        return Interpretation(tuple(results), '; '.join(dict.fromkeys(messages)))
