import unittest
from types import SimpleNamespace
from unittest.mock import patch
from backend.number_recovery import NumberRecovery
from backend.reference_detection import LiveReferenceDetector
from backend.web import Application
from backend.recognition_display import DisplayEvent
from backend.reference_parser import Reference, ReferenceSession, parse_references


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

    def decode(self, tamil, english='', pending='', fallback=''):
        detector = LiveReferenceDetector(self.app.stores['en'])
        session = ReferenceSession()
        if pending:
            session.feed(pending)
        def decoder(text):
            return NumberRecovery(SimpleNamespace(transcribe=lambda audio: text), detector.store)
        self.app.tamil = decoder(tamil)
        self.app.tamil_fallback = decoder(fallback)
        self.app.engine = SimpleNamespace(detect=lambda *a, **kw: [], last_diagnostics={
            'models': [dict(language='en', decoded=english)]})
        return self.app.recognize_chunk(None, detector, session, float('-inf'))

    def test_matthew_joined_numbers_and_decimal(self):
        for text in ['மத்தையு ஒன்னுரெண்டு', 'மத்தேயோ 1.2', 'matheyu one two',
                     'மத்தேோ ஒன்னுரெண்டு', 'மத்தேயு oneTwo']:
            self.assertEqual(parse_references(text), [Reference('Matthew', 1, 2)], text)
        self.assertEqual(parse_references('மத்தேயு 425'), [])

    def test_book_inside_sentence_then_numbers_after_pause(self):
        event, _, _ = self.decode('எல்லாரும் அப்போஸ்தலர் எடுத்துக்கொள்வோம்')
        self.assertEqual(self.app.state['book'], 'Acts')
        self.assertEqual(event.book, 'Acts')
        event, _, _ = self.decode('ஆறு ஏழு')
        self.assertEqual(event.key, ('references', (Reference('Acts', 6, 7),)))
        self.app.select('Matthew')
        event, _, _ = self.decode('', 'SIX SEVEN')
        self.assertEqual(event.key, ('references', (Reference('Matthew', 6, 7),)))
        for phrase in ('aposthalar six seven', 'matheyu aaru eelu'):
            expected = 'Acts' if phrase.startswith('aposthalar') else 'Matthew'
            self.assertEqual(parse_references(phrase), [Reference(expected, 6, 7)])

    def test_joined_james_numbers_reach_live_reference(self):
        for text in ['yaakobu rendurendu', 'ஏ கோபு ரெண்டு ரெண்டு']:
            with self.subTest(text=text):
                event, heard, allow = self.decode(text)
                self.assertEqual(heard, text)
                self.assertEqual(event.key, ('references', (Reference('James', 2, 2),)))
                self.assertTrue(allow)

    def test_mixed_reference_keeps_tamil_book_and_previews_english_numbers(self):
        event, heard, live = self.decode('மத்தேயு சாப்டர்', 'MAT A CHAPTER FOUR VERSE TWENTY FIVE')
        self.assertEqual(event.key, ('references', (Reference('Matthew', 4, 25),)))
        self.assertIn('TWENTY FIVE', heard)
        self.assertFalse(live)
        self.assertIsNone(self.app.mixed_numbers('Matthew', 'John three sixteen'))
        self.assertIsNone(self.app.mixed_numbers('Matthew', 'somebody has three children'))

    def test_unrecognized_tamil_does_not_discard_english_continuation(self):
        event, heard, _ = self.decode('அ', 'ONE TWO', pending='Matthew')
        self.assertEqual(event.key, ('references', (Reference('Matthew', 1, 2),)))
        self.assertEqual(heard, 'ONE TWO')
        event, _, _ = self.decode('அ', 'SIXTEEN', pending='John 3')
        self.assertEqual(event.key, ('references', (Reference('John', 3, 16),)))

    def test_short_tamil_digit_with_clearer_tens_in_second_reading(self):
        event, _, live = self.decode('மூணு', pending='Psalms', fallback='இருவத்திமோனு')
        self.assertEqual(event.key[1:3], ('Psalms', 23))
        self.assertFalse(live)

    def test_model_switch_keeps_requested_primary(self):
        app = self.app
        app.model_options['trained'] = app.model_options['original']
        app.set_model('trained')
        app.stop.clear()
        app.engine = app.recovery = unittest.mock.Mock()
        with patch('backend.speech_engine.TamilCTC') as trained, \
             patch('backend.speech_engine.TamilIndicConformer') as original, \
             patch('backend.audio_stream.microphone_segments', return_value=(i for i in ())):
            app.listen()
        self.assertEqual(app.state['status'], 'idle', app.state['message'])
        self.assertIs(app.tamil.recognizer, trained.return_value)
        self.assertIs(app.tamil_fallback.recognizer, original.return_value)
        self.assertEqual(app.state['model'], 'trained')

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
