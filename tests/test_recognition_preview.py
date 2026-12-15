import unittest

from backend.bible_store import BibleStore
from backend.keyword_engine import KeywordEngine
from backend.recognition_preview import preview
from backend.reference_detection import LiveReferenceDetector
from test_keywords import fixture, evidence


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.store = BibleStore()

    def test_complete_reference_uses_only_heard_numbers(self):
        model = {'language': 'en', 'decoded': 'JON chapter three verse sixteen'}
        guess = dict(book='John', start_word=0, end_word=1, heard_text='JON')
        result = preview(model, guess, self.store)
        self.assertEqual((result.book, result.chapter, result.verse, result.note), ('John', 3, 16, 'unconfirmed'))

    def test_unknown_numbers_are_not_filled_in(self):
        guess = dict(book='John', start_word=0, end_word=1, heard_text='JON')
        for text, chapter, verse in [('JON', None, None), ('JON chapter three', 3, None), ('JON verse sixteen', None, 16)]:
            with self.subTest(text=text):
                result = preview({'language': 'en', 'decoded': text}, guess, self.store)
                self.assertEqual((result.chapter, result.verse), (chapter, verse))

    def test_invalid_and_ambiguous_numbers_stay_unconfirmed(self):
        guess = dict(book='John', start_word=0, end_word=1, heard_text='JON')
        result = preview({'language': 'en', 'decoded': 'JON 99:99'}, guess, self.store)
        self.assertIn('invalid', result.note)
        result = preview({'language': 'en', 'decoded': 'JON 3 16 18'}, guess, self.store)
        self.assertIsNone(result.verse)
        self.assertIn('ambiguous', result.note)

    def test_bad_span_or_noncanonical_book_rejected(self):
        model = {'language': 'en', 'decoded': 'JON 3 16'}
        self.assertIsNone(preview(model, dict(book='4 John', start_word=0, end_word=1, heard_text='JON'), self.store))
        self.assertIsNone(preview(model, dict(book='John', start_word=0, end_word=1, heard_text='ROMANS'), self.store))

    def test_guess_is_not_evidence_for_reference_or_future_context(self):
        detector = LiveReferenceDetector(self.store)
        model = {'language': 'en', 'decoded': 'John 3:16',
                 'suggestion': dict(book='John', status='guess', start_word=0, end_word=1, heard_text='John')}
        self.assertEqual(detector.feed([model], [], now=0).references, ())
        self.assertFalse(detector.evidence)

    def test_acoustic_suggestion_is_explicitly_a_guess(self):
        engine = fixture('en')
        lp, words = evidence('JON', engine['processor'].tokenizer)
        guess = KeywordEngine.__new__(KeywordEngine)._best_guess(lp, words, engine)
        self.assertIsNotNone(guess)
        self.assertEqual(guess['status'], 'guess')
        self.assertIn(guess['book'], self.store.books)

    def test_no_guess_for_numbers_only_or_nonexistent_prefix(self):
        engine = fixture('en')
        detector = KeywordEngine.__new__(KeywordEngine)
        for text in ['FOUR JOHN', 'THREE FOUR']:
            lp, words = evidence(text, engine['processor'].tokenizer)
            self.assertIsNone(detector._best_guess(lp, words, engine))
        self.assertIsNone(detector._best_guess(lp, [], engine))

    def test_guess_preserves_phonetic_book_number(self):
        engine = fixture('ta')
        lp, words = evidence('ரேண்டு சாமுவேல்', engine['processor'].tokenizer)
        result = KeywordEngine.__new__(KeywordEngine)._best_guess(lp, words, engine)
        self.assertEqual(result['book'], '2 Samuel')
        self.assertEqual(result['start_word'], 0)


if __name__ == '__main__':
    unittest.main()
