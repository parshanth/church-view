"""Offline second pass for incomplete CTC references; no automatic projection."""
import time

from .reference_detection import Interpretation, clarify
from .reference_parser import ReferenceSession, book_at, tokenize, MARKERS, number_word_value


class NumberRecovery:
    def __init__(self, recognizer, store):
        self.recognizer = recognizer
        self.store = store
        self.session = ReferenceSession()
        self.last_diagnostics = {}

    def reset(self):
        self.session.pending = ''
        self.last_diagnostics = {}

    def recover(self, audio, primary, matches, has_speech=True, now=None):
        if primary.references or primary.message or not has_speech:
            self.reset()
            self.last_diagnostics = {'used': False, 'reason': 'primary_complete_or_clarification_or_no_speech'}
            return primary
        start = time.perf_counter()
        text = self.recognizer.transcribe(audio)
        self.last_diagnostics = {'used': True, 'decoded': text,
                                 'segments': getattr(self.recognizer, 'last_segments', []),
                                 'latency': time.perf_counter() - start}
        if not text:
            self.session.pending = ''
            return primary
        message = clarify(text)
        if message:
            self.session.pending = ''
            return Interpretation(message=message)
        words = tokenize(text)
        explicit_book = any(book_at(words, i) for i in range(len(words)))
        strong_books = {m.book for m in matches if m.status == 'accepted'
                        and m.evidence not in ('missing_book_number', 'cross_language_conflict')}
        # A numbers-only second pass may use an independently recognized book
        # from this same chunk. Never seed a book from a best guess.
        numeric_tail = bool(words) and all(w in MARKERS or number_word_value(w) is not None
                                         or w.isdigit() or w in {'and', 'hundred', 'to', 'through', '-', 'முதல்', 'மற்றும்'}
                                         for w in words)
        if not explicit_book and numeric_tail and len(strong_books) == 1 and not self.session.pending:
            self.session.feed(next(iter(strong_books)), now=now)
        references = self.session.feed(text, now=now)
        if not references:
            # A pause may put the book in one audio chunk and the numbers in
            # the next. Preserve independent accepted book evidence even when
            # the second recognizer missed its spelling in the first chunk.
            # ReferenceSession expires this context; reset clears it on gaps.
            if (not self.session.pending and len(strong_books) == 1
                    and not numeric_tail and not explicit_book
                    and not any(m.evidence == 'cross_language_conflict' for m in matches)):
                self.session.feed(next(iter(strong_books)), now=now)
            return primary
        if any(m.evidence == 'cross_language_conflict' for m in matches):
            self.session.pending = ''
            return Interpretation(message='Book recognizers disagree. Please repeat the full reference.')
        if strong_books and any(ref.book not in strong_books for ref in references):
            self.session.pending = ''
            return Interpretation(message='Book recognizers disagree. Please repeat the full reference.')
        valid, errors = [], []
        for ref in references:
            try:
                self.store.lookup(ref)
            except ValueError as exc:
                errors.append(str(exc))
            else:
                if ref not in valid:
                    valid.append(ref)
        self.last_diagnostics['references'] = [str(r) for r in valid]
        self.last_diagnostics['source'] = 'offline_small_second_pass'
        return Interpretation(tuple(valid), '; '.join(errors))
