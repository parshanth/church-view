from types import SimpleNamespace
import unittest

from backend.bible_store import BibleStore
from backend.recognition_display import present, DisplayState, DisplayEvent
from backend.reference_detection import Interpretation, LiveReferenceDetector, interpret
from backend.reference_parser import Reference


def match(book='1 Samuel', language='ta', status='accepted', reason='exact_acoustic_keyword'):
    return SimpleNamespace(book=book, tamil='1 சாமுவேல்', language=language, status=status, evidence=reason)


def guessed_model(language, book, similarity=95, gap=.1, text='SOM 2 3'):
    return {'language': language, 'decoded': text,
            'suggestion': dict(book=book, start_word=0, end_word=1, heard_text=text.split()[0],
                               similarity=similarity, acoustic_gap=gap)}


class DisplayTest(unittest.TestCase):
    def setUp(self):
        self.store = BibleStore()

    def test_complete_reference_has_one_output_not_book_plus_reference(self):
        event = present(Interpretation((Reference('1 Samuel', 2, 3),)), [match()], [], self.store)
        self.assertEqual(event.text.count('1 Samuel'), 1)
        self.assertNotIn('Keyword:', event.text)
        self.assertIn('1 Samuel 2:3', event.text)

    def test_model_disagreement_is_one_clarification_not_two_guesses(self):
        models = [guessed_model('ta', '1 Samuel'), guessed_model('en', 'Romans')]
        event = present(Interpretation(), [], models, self.store)
        self.assertEqual(event.priority, 0)
        self.assertNotIn('Romans', event.text)
        self.assertNotIn('Samuel', event.text)

    def test_agreeing_models_show_one_guess(self):
        models = [guessed_model('ta', '1 Samuel'), guessed_model('en', '1 Samuel')]
        event = present(Interpretation(), [], models, self.store)
        self.assertEqual(event.text.count('Best guess'), 1)
        self.assertEqual(event.text.count('1 Samuel'), 1)
        self.assertIn('Chapter: 2 | Verse: 3', event.text)

    def test_weak_guess_cannot_replace_recognized_samuel(self):
        models = [guessed_model('en', 'Amos', similarity=54, gap=4.1)]
        event = present(Interpretation(), [match()], models, self.store)
        self.assertIn('1 Samuel', event.text)
        self.assertNotIn('Amos', event.text)
        event = present(Interpretation(), [], models, self.store)
        self.assertEqual(event.priority, 1)
        self.assertIn('Best guess (low confidence): Amos', event.text)
        self.assertIn('Chapter: 2 | Verse: 3', event.text)

    def test_logged_weak_nahum_is_visible_without_inventing_numbers(self):
        model = guessed_model('ta', 'Nahum', similarity=59.09, gap=3.235, text='க்ஷும்')
        event = present(Interpretation(), [], [model], self.store)
        self.assertIn('Best guess (low confidence): Nahum / நாகூம்', event.text)
        self.assertIn('Chapter: ? | Verse: ?', event.text)
        self.assertIsNone(present(Interpretation(), [], [model], self.store, strict=True))

    def test_no_hypothesis_still_requests_repeat(self):
        event = present(Interpretation(), [], [{'language': 'ta', 'decoded': 'ஊ', 'suggestion': None}], self.store)
        self.assertEqual(event.priority, 0)
        self.assertIsNone(present(Interpretation(), [], [], self.store))

    def test_second_pass_numbered_book_beats_logged_wrong_guesses(self):
        for text, wrong in [('இரண்டு சாமுவில்', 'Joel'), ('இரண்டு சாமவில்', 'Daniel'),
                            ('இரண்டு சாமுவில்', 'Daniel')]:
            event = present(Interpretation(), [], [guessed_model('ta', wrong)], self.store,
                            recovery={'used': True, 'decoded': text})
            self.assertEqual(event.book, '2 Samuel')
            self.assertIn('Chapter: ? | Verse: ?', event.text)
            self.assertNotIn(wrong, event.text)

    def test_second_pass_preserves_number_and_reference_fields(self):
        for text, book, fields in [('ஒன்று சாமு வேல்', '1 Samuel', 'Chapter: ? | Verse: ?'),
                                   ('ரெண்டு சாமுவில் 2 3', '2 Samuel', 'Chapter: 2 | Verse: 3')]:
            event = present(Interpretation(), [], [guessed_model('ta', 'Daniel')], self.store,
                            recovery={'used': True, 'decoded': text})
            self.assertEqual(event.book, book)
            self.assertIn(fields, event.text)

    def test_recovery_preview_does_not_override_strong_match_or_invent_prefix(self):
        from backend.recognition_preview import recovered_book_preview
        for text in ['சாமுவில்', 'நாலு சாமுவில்', 'மூணு பேதுரு', 'இரண்டு மூன்று', 'we have two children']:
            self.assertIsNone(recovered_book_preview(text, self.store), text)
        models = [guessed_model('ta', 'Daniel')]
        recovery = {'used': True, 'decoded': 'இரண்டு சாமுவில்'}
        event = present(Interpretation(), [match()], models, self.store, recovery=recovery)
        self.assertEqual(event.book, '1 Samuel')
        self.assertIsNone(present(Interpretation(), [], models, self.store, strict=True, recovery=recovery))

    def test_full_reference_suppresses_overlap_tail_and_duplicate(self):
        state = DisplayState()
        ref = present(Interpretation((Reference('1 Samuel', 2, 3),)), [match()], [], self.store)
        self.assertIsNotNone(state.emit(ref, now=0))
        self.assertIsNone(state.emit(ref, now=2))
        tail = DisplayEvent('Wrong weak tail', ('book', 'Romans'), 1, 'Romans')
        self.assertIsNone(state.emit(tail, now=2.4))
        next_ref = present(Interpretation((Reference('John', 3, 16),)), [], [], self.store)
        self.assertIsNotNone(state.emit(next_ref, now=3))
        self.assertIsNotNone(state.emit(ref, now=8))

    def test_status_or_language_change_does_not_repeat_same_book(self):
        state = DisplayState()
        first = present(Interpretation(), [match(status='review')], [], self.store)
        second = present(Interpretation(), [match(status='accepted', language='en')], [], self.store)
        self.assertEqual(first.key, second.key)
        self.assertIsNotNone(state.emit(first, now=0))
        self.assertIsNone(state.emit(second, now=1))
        state.reset()
        self.assertIsNotNone(state.emit(second, now=2))

    def test_conflicting_numbers_from_models_do_not_show_two_references(self):
        detector = LiveReferenceDetector(self.store)
        result = detector.feed([{'language': 'ta', 'decoded': '1 Samuel 2 3'},
                                {'language': 'en', 'decoded': '1 Samuel 2 4'}],
                               [match(), match(language='en')], now=0)
        self.assertFalse(result.references)
        self.assertIn('disagree', result.message)

    def test_user_reference_maps_to_first_samuel(self):
        for text in ['ஒன்று சாமுவேல் 2 3', 'ondru samuvel 2 3', 'ஒன்று சாமுவேல் இரண்டு மூன்று']:
            self.assertEqual(interpret(text, self.store).references, (Reference('1 Samuel', 2, 3),))


if __name__ == '__main__':
    unittest.main()
