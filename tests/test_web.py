import unittest
from backend.web import Application
from backend.recognition_display import DisplayEvent
from backend.reference_parser import Reference


class WebTests(unittest.TestCase):
    def test_numbers_cannot_replace_pending_book_with_another_guess(self):
        app = Application()
        self.assertEqual(app.contextual_book('Judges', 'suggestion', now=0)[0], 'Judges')
        self.assertEqual(app.contextual_book('Genesis', 'suggestion', now=1)[0], 'Judges')
        self.assertEqual(app.contextual_book(None, None, now=2)[0], 'Judges')
        self.assertEqual(app.contextual_book('Exodus', 'recognized', now=16)[0], 'Exodus')

    def test_book_is_selected_before_chapter_verse_recovery(self):
        app = Application()
        app.show_book('Judges', 'suggestion')
        self.assertEqual(app.snapshot()['book'], 'Judges')
        self.assertIsNone(app.snapshot()['chapter'])
        self.assertEqual(app.snapshot()['texts'], {})
        app.select('Judges', 21, 24)
        app.show_book('Judges', 'recognized')
        self.assertEqual(app.snapshot()['verse'], 24)
        app.show_book('Genesis', 'recognized')
        self.assertEqual(app.snapshot()['book'], 'Genesis')
        self.assertIsNone(app.snapshot()['verse'])

    def setUp(self):
        self.app = Application()

    def test_recognized_reference_shows_only_one_verse(self):
        ref = Reference('John', 3, 16, 18)
        self.app.apply_event(DisplayEvent('', ('references', (ref,)), 3, 'John'))
        state = self.app.snapshot()
        self.assertEqual((state['book'], state['chapter'], state['verse']), ('John', 3, 16))
        self.assertEqual(state['texts']['en'], self.app.stores['en'].lookup(Reference('John', 3, 16))[0][1])
        self.assertTrue(state['texts']['ta'])

    def test_new_book_clears_previous_verse(self):
        self.app.select('John', 3, 16)
        self.app.apply_event(DisplayEvent('Keyword: Genesis', ('book', 'Genesis', None, None, None), 2, 'Genesis'))
        self.assertEqual(self.app.snapshot()['texts'], {})
        self.assertIsNone(self.app.snapshot()['chapter'])

    def test_invalid_manual_selection_does_not_replace_verse(self):
        self.app.select('John', 3, 16)
        with self.assertRaises(ValueError):
            self.app.select('John', 3, 999)
        self.assertEqual(self.app.snapshot()['verse'], 16)

    def test_invalid_recognized_numbers_clear_old_verse(self):
        self.app.select('John', 3, 16)
        self.app.apply_event(DisplayEvent('', ('book', 'Genesis', 999, 2, None), 2, 'Genesis'))
        self.assertEqual(self.app.snapshot()['book'], 'Genesis')
        self.assertEqual(self.app.snapshot()['texts'], {})

    def test_catalog(self):
        self.assertEqual(len(self.app.catalog()), 66)
        self.assertEqual(self.app.catalog()[0]['chapters'][0], 31)
