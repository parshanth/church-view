"""Conservative automatic selection during continuous church speech."""
from .recognition_display import DisplayEvent
from .reference_detection import Interpretation
from .reference_parser import parse_references, tokenize, MARKERS, RANGES, number_word_value


def best_book(matches, models):
    """Choose book evidence independently of chapter/verse parsing.

    Acoustic gaps are ranked only within a language model, never across models.
    """
    choices = []
    for model in models:
        candidates = [m for m in matches if m.language == model['language']
                      and m.evidence not in ('missing_book_number', 'cross_language_conflict')]
        if candidates:
            winner = min(candidates, key=lambda m: (m.status != 'accepted',
                         m.acoustic_gap, -m.similarity))
            choices.append((winner.book, winner.status == 'accepted'))
        elif model.get('suggestion') and not any(
                m.language == model['language'] and m.evidence == 'missing_book_number' for m in matches):
            choices.append((model['suggestion']['book'], False))
    if not choices or len({book for book, _ in choices}) != 1:
        return None, None
    return choices[0][0], 'recognized' if any(accepted for _, accepted in choices) else 'suggestion'


def reference_event(result, matches, selected_book=None):
    """No partial/nearest-book previews or remembered guesses on the stage."""
    if result.message or not result.references:
        return None
    if any(m.evidence == 'cross_language_conflict' for m in matches):
        return None
    accepted = {m.book for m in matches if m.status == 'accepted'
                and m.evidence != 'missing_book_number'}
    if selected_book:
        accepted.add(selected_book)
    refs = tuple(dict.fromkeys(result.references))
    if selected_book and any(ref.book != selected_book for ref in refs):
        return None
    if len(refs) != 1 or refs[0].book not in accepted:
        return None
    return DisplayEvent('Recognized reference · check the selection.',
                        ('references', refs), 3, refs[0].book)


def resolve_book_numbers(book, models, transcript, store):
    """Use acoustic book selection, preserving independently decoded numbers.

    Replace only the model's recorded book span. Never strip arbitrary sermon
    words to fish out numbers, or split a merged number to make a verse fit.
    """
    if not book:
        return Interpretation()
    texts = []
    for model in models:
        words = model.get('decoded', '').split()
        spans = list(model.get('decisions', []))
        if model.get('suggestion'):
            spans.append(model['suggestion'])
        for span in spans:
            if span.get('selected_book', span.get('book')) != book:
                continue
            start, end = span['start_word'], span['end_word']
            if 0 <= start < end <= len(words) and ' '.join(words[start:end]) == span['heard_text']:
                texts.append(' '.join(words[:start] + book.split() + words[end:]))
    if transcript:
        words = tokenize(transcript)
        numeric_only = bool(words) and all(w in MARKERS or w in RANGES or w.isdigit()
            or number_word_value(w) is not None or w in {'and', 'மற்றும்'} for w in words)
        texts.append(f'{book} {transcript}' if numeric_only else transcript)
    readings = set()
    for text in texts:
        refs = parse_references(text)
        if len(refs) != 1 or refs[0].book != book:
            continue
        try:
            store.lookup(refs[0])
        except ValueError:
            continue
        readings.add(refs[0])
    if len(readings) > 1:
        return Interpretation(message='Chapter/verse readings disagree. Please repeat the numbers.')
    return Interpretation(tuple(readings))
