"""Choose one display result, rather than printing competing detector paths."""
from dataclasses import dataclass
import time

from .recognition_preview import preview, Preview, recovered_book_preview


@dataclass(frozen=True)
class DisplayEvent:
    text: str
    key: tuple
    priority: int
    book: str | None = None


def unclear(message=''):
    return DisplayEvent(message, ('unclear', message), 0)


def present(result, matches, models, store, strict=False, recovery=None):
    if result.references:
        refs = tuple(dict.fromkeys(result.references))
        return DisplayEvent('Reference candidate: ' + '; '.join(str(r) for r in refs) + ' (verify before projection)',
                            ('references', refs), 3, refs[0].book)
    if result.message:
        return unclear(result.message)
    if any(m.evidence == 'cross_language_conflict' for m in matches):
        return unclear('Recognition disagrees. Please repeat the book, chapter and verse.')
    families = [m for m in matches if m.evidence == 'missing_book_number']
    if families:
        names = sorted({m.book for m in families})
        return unclear('Specify book number: ' + ' or '.join(names))
    # A strong canonical match takes precedence over a weaker competing hypothesis.
    selected = [m for m in matches if m.status == 'accepted'] or list(matches)
    if selected:
        books = {m.book for m in selected}
        if len(books) != 1:
            return unclear('More than one book is possible. Please repeat the full reference.')
        details = []
        for match in selected:
            for model in models:
                if model['language'] == match.language:
                    for span in model.get('decisions', []):
                        if span.get('selected_book') == match.book:
                            detail = preview(model, span, store)
                            if detail:
                                details.append(detail)
        if not details:
            match = selected[0]
            details = [Preview(match.book, match.tamil, match.language)]
        detail = agree(details)
        if detail is None:
            return unclear('Chapter/verse readings disagree. Please repeat the numbers.')
        label = 'Keyword' if any(m.status == 'accepted' for m in selected) else 'Needs review'
        return DisplayEvent(f'{label}: {detail.book} / {detail.tamil} | {detail.fields()}',
                            ('book', detail.book, detail.chapter, detail.verse, detail.end_verse), 2, detail.book)
    if strict or not models:
        return None
    if recovery and recovery.get('used'):
        detail = recovered_book_preview(recovery.get('decoded', ''), store)
        if detail:
            return DisplayEvent(f'Needs review (second recognizer): {detail.book} / {detail.tamil} | {detail.fields()} ({detail.note})',
                                ('book', detail.book, detail.chapter, detail.verse, detail.end_verse), 2, detail.book)
    suggestions = []
    for model in models:
        hypothesis = model.get('suggestion')
        if not hypothesis:
            continue
        # The operator explicitly wants the nearest available book even when
        # weak. This remains a labelled display-only guess, never a confirmed
        # reference or input to the live reference context.
        detail = preview(model, hypothesis, store)
        if detail:
            suggestions.append(detail)
    detail = agree(suggestions)
    if detail is None:
        return unclear()
    return DisplayEvent(f'Best guess (low confidence): {detail.book} / {detail.tamil} | {detail.fields()} ({detail.note})',
                        ('book', detail.book, detail.chapter, detail.verse, detail.end_verse), 1, detail.book)


def agree(details):
    if not details or len({d.book for d in details}) != 1:
        return None
    for field in ('chapter', 'verse', 'end_verse'):
        if len({getattr(d, field) for d in details if getattr(d, field) is not None}) > 1:
            return None
    # Select one model's result; never assemble new numbers across models.
    return max(details, key=lambda d: sum(v is not None for v in (d.chapter, d.verse, d.end_verse)))


class DisplayState:
    def __init__(self, cooldown=4.0):
        self.cooldown = cooldown
        self.reset()

    def reset(self):
        self.seen = {}
        self.last = None
        self.last_time = float('-inf')

    def emit(self, event, now=None):
        if event is None:
            return None
        now = time.monotonic() if now is None else now
        self.seen = {key: stamp for key, stamp in self.seen.items() if now - stamp < self.cooldown}
        if event.key in self.seen:
            return None
        if self.last and now - self.last_time < self.cooldown:
            # An overlapping audio tail cannot downgrade a completed reference
            # or replace a stronger book with an unrelated weak suggestion.
            new_book = event.priority == 2 and event.book and event.book != self.last.book
            if event.priority < self.last.priority and not new_book:
                return None
            if event.priority == self.last.priority == 1 and event.book != self.last.book:
                return None
        self.seen[event.key] = now
        self.last, self.last_time = event, now
        return event.text
