import unittest
from backend.reference_parser import Reference, ReferenceSession, parse_references
from backend.bible_store import BibleStore
from backend.audio_stream import Segmenter
from backend.vocabulary import BIBLE_BOOKS


class ReferencesTest(unittest.TestCase):
    def test_spoken_references(self):
        cases = {
            'John chapter three verse sixteen': Reference('John', 3, 16),
            'Please read John 3:16.': Reference('John', 3, 16),
            'First John chapter one verse nine': Reference('1 John', 1, 9),
            '2nd Timothy 3:16': Reference('2 Timothy', 3, 16),
            'Song of Solomon two verse one': Reference('Song of Solomon', 2, 1),
            'Psalm one hundred and nineteen verse one hundred and five': Reference('Psalms', 119, 105),
            'Psalm twenty-three verse one': Reference('Psalms', 23, 1),
            'யோவான் மூன்றாம் அதிகாரம் பதினாறு வசனம்': Reference('John', 3, 16),
            'யோவான் மூன்றாம் அதிகாரம் பதினாரு வசனம்': Reference('John', 3, 16),
            'முதலாம் யோவான் ஒன்று ஒன்பது': Reference('1 John', 1, 9),
            'யோவான் ௩:௧௬': Reference('John', 3, 16),
            'யோவான் 3ஆம் அதிகாரம் 16ஆம் வசனம்': Reference('John', 3, 16),
            'சங்கீதம் இருபத்தி மூன்று ஒன்று': Reference('Psalms', 23, 1),
            'சங்கீதம் இருபத்திமூன்று ஒன்று': Reference('Psalms', 23, 1),
            'யோவான் chapter three verse sixteen': Reference('John', 3, 16),
            'John 3:16-18': Reference('John', 3, 16, 18),
            'John three sixteen through eighteen': Reference('John', 3, 16, 18),
            'யோவான் மூன்று பதினாறு முதல் பதினெட்டு': Reference('John', 3, 16, 18),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_references(text), [expected])

    def test_spoken_book_vowels_and_pauses(self):
        for name, book in [('mathuyu', 'Matthew'), ('matheyu', 'Matthew'),
                           ('மத்துயு', 'Matthew'), ('மதயு', 'Matthew'),
                           ('சங்கிதம்', 'Psalms'), ('ரெண்டு சாமுவேலு', '2 Samuel')]:
            with self.subTest(name=name):
                expected = [Reference(book, 1, 2)]
                self.assertEqual(parse_references(name + ' onu rendu'), expected)
                session = ReferenceSession()
                session.feed(name, now=0)
                self.assertEqual(session.feed('ஒன்று இரண்டு', now=1), expected)

    def test_every_book_both_languages(self):
        for english, tamil in BIBLE_BOOKS.items():
            for name in (english, tamil):
                with self.subTest(name=name):
                    self.assertEqual(parse_references(f'{name} 1:1'), [Reference(english, 1, 1)])

    def test_no_guessed_numbers(self):
        for text in ['John', 'John chapter three', 'chapter three verse sixteen', 'God loves everyone', 'John has three children and sixteen friends', 'Mark my words', 'job number sixteen']:
            with self.subTest(text=text):
                self.assertEqual(parse_references(text), [])

    def test_nonexistent_numbered_books(self):
        for text in ['4 John 3:16', 'fourth John chapter three verse sixteen',
                     '3 Samuel 1:1', '5 Corinthians 1:1', 'நான்கு யோவான் மூன்று பதினாறு']:
            with self.subTest(text=text):
                self.assertEqual(parse_references(text), [])

    def test_multiple_references(self):
        self.assertEqual(parse_references('John 3:16 and Romans 8:28'), [Reference('John', 3, 16), Reference('Romans', 8, 28)])

    def test_colloquial_tamil_references(self):
        self.assertEqual(parse_references('ஒன்னு சாமுவேல் மூணு ரெண்டு'), [Reference('1 Samuel', 3, 2)])
        self.assertEqual(parse_references('ரெண்டு பேதுரு ஒண்ணு மூணு'), [Reference('2 Peter', 1, 3)])
        self.assertEqual(parse_references('மூணு யோவான் ஒன்னு ரெண்டு'), [Reference('3 John', 1, 2)])
        self.assertEqual(parse_references('மூணு பேதுரு ஒன்று ஒன்று'), [])

    def test_incomplete_range(self):
        session = ReferenceSession()
        self.assertEqual(session.feed('John three sixteen to', now=0), [])
        self.assertEqual(session.feed('eighteen', now=1), [Reference('John', 3, 16, 18)])

    def test_pauses_and_expiry(self):
        session = ReferenceSession()
        self.assertEqual(session.feed('John', now=0), [])
        self.assertEqual(session.feed('chapter three', now=1), [])
        self.assertEqual(session.feed('verse sixteen', now=2), [Reference('John', 3, 16)])
        self.assertEqual(session.feed('verse seventeen', now=3), [])
        session.feed('John chapter three', now=5)
        self.assertEqual(session.feed('verse sixteen', now=30), [])

    def test_new_book_or_unrelated_speech_resets_context(self):
        session = ReferenceSession()
        session.feed('John chapter three', now=0)
        self.assertEqual(session.feed('Romans eight twenty eight', now=1), [Reference('Romans', 8, 28)])
        session.feed('John chapter three', now=2)
        session.feed('We have sixteen people', now=3)
        self.assertEqual(session.feed('verse sixteen', now=4), [])


class BibleTest(unittest.TestCase):
    def test_data_and_lookup(self):
        for language in ['en', 'ta']:
            store = BibleStore(language)
            for book in BIBLE_BOOKS:
                self.assertTrue(store.lookup(Reference(book, 1, 1))[0][1])
            self.assertEqual(len(store.lookup(Reference('John', 3, 16, 18))), 3)
        self.assertIn('For God so loved', BibleStore().lookup(Reference('John', 3, 16))[0][1])

    def test_invalid_references(self):
        store = BibleStore()
        for ref in [Reference('John', 0, 1), Reference('John', 22, 1), Reference('John', 3, 0), Reference('John', 3, 99), Reference('John', 3, 18, 16), Reference('John', 3, 16, 0)]:
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                store.lookup(ref)


class AudioTest(unittest.TestCase):
    def test_keeps_reference_longer_than_three_seconds(self):
        segmenter = Segmenter()
        for _ in range(150):
            self.assertIsNone(segmenter.feed(b'v', True))
        outputs = [segmenter.feed(b's', False) for _ in range(25)]
        self.assertEqual(outputs[-1], b'v' * 150 + b's' * 25)

    def test_rejects_short_noise(self):
        segmenter = Segmenter()
        segmenter.feed(b'v', True)
        self.assertTrue(all(segmenter.feed(b's', False) is None for _ in range(30)))

    def test_caps_continuous_speech(self):
        segmenter = Segmenter(max_speech_ms=300)
        outputs = [segmenter.feed(b'v', True) for _ in range(10)]
        self.assertEqual(outputs[-1], b'v' * 10)
        self.assertFalse(segmenter.buffer)


if __name__ == '__main__':
    unittest.main()
