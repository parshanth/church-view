"""Offline verse lookup with canonical book IDs and strict bounds checks."""
import json
from pathlib import Path
from .vocabulary import BIBLE_BOOKS

DATA_DIR = Path(__file__).resolve().parent.parent / 'bible_data'
BOOK_IDS = 'gn ex lv nm dt js jz rt 1sm 2sm 1rs 2rs 1cr 2cr ed ne et jó sl pv ec ct is jr lm ez dn os jl am ob jn mq na hc sf ag zc ml mt mc lc jo atos rm 1co 2co gl ef fp cl 1ts 2ts 1tm 2tm tt fm hb tg 1pe 2pe 1jo 2jo 3jo jd ap'.split()


class BibleStore:
    def __init__(self, language='en', data_dir=DATA_DIR):
        filename = {'en': 'en_kjv.json', 'ta': 'ta_irvtam.json'}[language]
        self.language = language
        self.translation = 'KJV' if language == 'en' else 'Tamil IRV'
        path = Path(data_dir) / filename
        try:
            books = json.loads(path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError as exc:
            raise ValueError(f'Missing Bible data: {path}. Restore the bundled bible_data files.') from exc
        if len(books) != len(BIBLE_BOOKS):
            raise ValueError(f'{path}: expected 66 canonical books')
        by_id = {item['abbrev']: item for item in books}
        if set(by_id) != set(BOOK_IDS):
            raise ValueError('Unexpected or duplicate Bible book identifiers')
        self.books = {canonical: by_id[book_id] for canonical, book_id in zip(BIBLE_BOOKS, BOOK_IDS)}

    def lookup(self, reference):
        book = self.books.get(reference.book)
        if not book or not 1 <= reference.chapter <= len(book['chapters']):
            raise ValueError(f'Invalid chapter: {reference}')
        verses = book['chapters'][reference.chapter - 1]
        end = reference.end_verse if reference.end_verse is not None else reference.verse
        if not 1 <= reference.verse <= end <= len(verses):
            raise ValueError(f'Invalid verse or range: {reference} (chapter has {len(verses)} verses)')
        return [(n, verses[n - 1]) for n in range(reference.verse, end + 1)]
