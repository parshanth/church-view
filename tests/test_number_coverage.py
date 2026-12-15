"""End-to-end coverage across the numeric limits of the bundled Bible."""
import unittest

from backend.bible_store import BibleStore
from backend.reference_parser import Reference, ReferenceSession, parse_references
from backend.reference_detection import interpret

EN_SMALL = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
EN_TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
TA_SMALL = 'பூஜ்ஜியம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று பன்னிரண்டு பதின்மூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது'.split()
TA_TENS = 'பூஜ்ஜியம் பத்து இருபது முப்பது நாற்பது ஐம்பது அறுபது எழுபது எண்பது தொண்ணூறு'.split()
TA_PREFIX = ['', '', 'இருபத்', 'முப்பத்', 'நாற்பத்', 'ஐம்பத்', 'அறுபத்', 'எழுபத்', 'எண்பத்', 'தொண்ணூற்']
TA_END = ['', 'தொன்று', 'திரண்டு', 'துமூன்று', 'துநான்கு', 'தைந்து', 'தாறு', 'தேழு', 'தெட்டு', 'தொன்பது']
EN_ORDINAL = dict(zip(EN_SMALL[1:], 'first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth'.split()))
EN_ORDINAL.update(dict(zip(EN_TENS[2:], 'twentieth thirtieth fortieth fiftieth sixtieth seventieth eightieth ninetieth'.split())))
EN_ORDINAL['hundred'] = 'hundredth'


def english(n):
    if n < 20:
        return EN_SMALL[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return EN_TENS[tens] + (' ' + EN_SMALL[unit] if unit else '')
    return 'one hundred' + (' and ' + english(n - 100) if n > 100 else '')


def tamil(n):
    if n < 20:
        return TA_SMALL[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        ending = ('ற' + TA_END[unit][1:]) if tens == 9 and unit else TA_END[unit]
        return TA_PREFIX[tens] + ending if unit else TA_TENS[tens]
    if n == 100:
        return 'நூறு'
    tail = tamil(n - 100)
    vowels = {'ஒ': 'ொ', 'இ': 'ி', 'ஐ': 'ை', 'ஆ': 'ா', 'ஏ': 'ே', 'எ': 'ெ', 'அ': ''}
    return ('நூற்ற' + vowels[tail[0]] + tail[1:]) if tail[0] in vowels else 'நூற்று' + tail


def ordinal(text, language):
    if language == 'en':
        parts = text.split()
        parts[-1] = EN_ORDINAL[parts[-1]]
        return ' '.join(parts)
    return text[:-1] + 'ாம்'


class NumberCoverageTest(unittest.TestCase):
    def test_english_one_one_one_two_and_optional_labels(self):
        from backend.vocabulary import BIBLE_BOOKS
        for book, tamil_name in BIBLE_BOOKS.items():
            for name in (book, tamil_name):
                for verse in (1, 2):
                    for phrase in (f'one {english(verse)}',
                                   f'chapter one verse {english(verse)}',
                                   f'chapter number one verse number {english(verse)}',
                                   f'one colon {english(verse)}'):
                        with self.subTest(book=name, phrase=phrase):
                            self.assertEqual(interpret(f'{name} {phrase}', self.store).references,
                                             (Reference(book, 1, verse),))

    def test_english_numbers_at_every_chapters_verse_boundaries(self):
        from backend.vocabulary import BIBLE_BOOKS
        for book, data in self.store.books.items():
            for chapter, verses in enumerate(data['chapters'], 1):
                for verse in {1, len(verses)}:
                    text = (f'{BIBLE_BOOKS[book]} chapter {english(chapter)} '
                            f'verse {english(verse)}')
                    with self.subTest(reference=(book, chapter, verse)):
                        self.assertEqual(interpret(text, self.store).references,
                                         (Reference(book, chapter, verse),))

    @classmethod
    def setUpClass(cls):
        cls.store = BibleStore()

    def test_all_chapter_and_verse_numbers_as_cardinals_and_ordinals(self):
        chapters = max(len(b['chapters']) for b in self.store.books.values())
        verses = max(len(c) for b in self.store.books.values() for c in b['chapters'])
        self.assertEqual((chapters, verses), (150, 176))
        for language, render in [('en', english), ('ta', tamil)]:
            for n in range(1, verses + 1):
                for is_ordinal in (False, True):
                    number = ordinal(render(n), language) if is_ordinal else render(n)
                    with self.subTest(language=language, n=n, ordinal=is_ordinal):
                        text = f'Psalms chapter 119 verse {number}'
                        self.assertEqual(interpret(text, self.store).references, (Reference('Psalms', 119, n),))
                        if n <= chapters:
                            text = f'Psalms {number} அதிகாரம் 1 வசனம்'
                            self.assertEqual(interpret(text, self.store).references, (Reference('Psalms', n, 1),))

    def test_digits_and_attached_ordinals_across_full_range(self):
        for n in range(1, 177):
            for suffix in ['', 'th', 'ஆம்', 'ஆவது', 'aam', 'aavathu']:
                text = f'Psalms 119 chapter {n}{suffix} verse'
                self.assertEqual(parse_references(text), [Reference('Psalms', 119, n)], text)
            tamil_digits = str(n).translate(str.maketrans('0123456789', '௦௧௨௩௪௫௬௭௮௯'))
            self.assertEqual(parse_references(f'Psalms 119:{tamil_digits}'), [Reference('Psalms', 119, n)])

    def test_compounds_mixed_scripts_and_ordinal_boundaries(self):
        cases = {
            'Psalms nootriirupathiaaru athigaram aaravadhu vasanam': Reference('Psalms', 126, 6),
            'Psalms irupathianjaam athigaram pathinaaraam vasanam': Reference('Psalms', 25, 16),
            'Psalms irupathainthaam athigaram pathinaaraam vasanam': Reference('Psalms', 25, 16),
            'Psalms nootrirupathaaru athigaram ainthaam vasanam': Reference('Psalms', 126, 5),
            'Psalms thonnooraam athigaram pannirandaam vasanam': Reference('Psalms', 90, 12),
            'Psalms நூற்று இருபத்தி ஆறாம் அதிகாரம் பதினேழாவது வசனம்': Reference('Psalms', 126, 17),
            'Psalms one hundred and nineteenth chapter one hundred and seventy-sixth verse': Reference('Psalms', 119, 176),
            'Psalms chapter 1 hundred and 19 verse twenty 5': Reference('Psalms', 119, 25),
            'Psalms twentieth first': Reference('Psalms', 20, 1),
            'Psalms one hundredth first': Reference('Psalms', 100, 1),
            'Psalms chapter hundred verse ஐந்தாம்': Reference('Psalms', 100, 5),
            'Psalms a hundred and nineteenth chapter a hundred and seventy-sixth verse': Reference('Psalms', 119, 176),
            'Psalms 119 verse twenty-first to twenty-fifth': Reference('Psalms', 119, 21, 25),
        }
        for text, expected in cases.items():
            self.assertEqual(parse_references(text), [expected], text)

    def test_roman_tamil_number_components_across_full_range(self):
        small = 'zero onu rendu moonu naalu anju aaru ezhu ettu onbathu pathu pathinonru pannirandu pathinmoondru pathinaalu pathinainthu pathinaaru pathinezhu pathinettu pathombuthu'.split()
        tens = ['', '', 'irupathu', 'muppathu', 'naarpathu', 'aimpathu', 'arupathu', 'ezhupathu', 'enpathu', 'thonnooru']
        stems = ['', '', 'irupathi', 'muppathi', 'naarpathi', 'aimpathi', 'arupathi', 'ezhupathi', 'enpathi', 'thonnootri']

        def render(n, join):
            if n < 20:
                return small[n]
            if n < 100:
                ten, unit = divmod(n, 10)
                return stems[ten] + join + small[unit] if unit else tens[ten]
            return 'nooru' if n == 100 else 'nootri' + join + render(n - 100, join)

        for n in range(1, 177):
            for join in ['', ' ']:
                for suffix in ['', ' aam', ' aavathu']:
                    text = f'Psalms 119 athigaram {render(n, join)}{suffix} vasanam'
                    self.assertEqual(parse_references(text), [Reference('Psalms', 119, n)], text)

    def test_compound_ordinal_continuation_and_limits(self):
        session = ReferenceSession()
        self.assertEqual(session.feed('Psalms one hundred and nineteenth chapter', now=0), [])
        self.assertEqual(session.feed('one hundred and seventy-sixth verse', now=1), [Reference('Psalms', 119, 176)])
        for text in ['Psalms 151:1', 'Psalms 119:177', 'John 3 1 6', 'Psalms chapter hundredth and nineteen verse five']:
            self.assertFalse(interpret(text, self.store).references, text)


if __name__ == '__main__':
    unittest.main()
