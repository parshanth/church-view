import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.recognition_display import DisplayEvent
from backend.reference_parser import Reference, parse_references
from backend.web import Application


class PresentationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = Application('ta', directory.name, tamil_model=Path(directory.name))

    def speech(self, *refs, allow=True):
        self.app.apply_event(DisplayEvent('', ('references', refs), 3), allow_live=allow)

    def test_manual_selection_projects_and_speech_previews(self):
        self.app.choose('John', 3, 16)
        slide = self.app.projection
        self.assertEqual(list(slide['texts']), ['ta'])
        self.speech(Reference('Genesis', 1, 1))
        self.assertEqual(self.app.snapshot()['book'], 'Genesis')
        self.assertIs(self.app.projection, slide)
        self.app.choose('Genesis', 2, None)
        self.assertIs(self.app.projection, slide)
        self.app.choose('Genesis', 2, 1)
        self.assertIsNot(self.app.projection, slide)

    def test_auto_live_rejects_guesses_ranges_and_multiple_verses(self):
        self.app.set_mode(True, 'both')
        self.app.apply_event(DisplayEvent('Guess', ('book', 'John', 3, 16, None), 1))
        self.speech(Reference('John', 3, 16, 18))
        self.speech(Reference('John', 3, 16), Reference('John', 3, 18))
        self.speech(Reference('Genesis', 1, 1), allow=False)
        self.assertIsNone(self.app.projection)
        self.speech(Reference('Genesis', 1, 1))
        self.assertEqual(list(self.app.projection['texts']), ['ta', 'en'])
        self.assertEqual(set(self.app.projection), {'title', 'texts', 'language'})
        self.app.blank()
        self.speech(Reference('Genesis', 1, 2))
        self.assertIsNone(self.app.projection)
        self.assertFalse(self.app.snapshot()['auto_live'])

    def test_different_translation_limits(self):
        self.app.choose('3 John', 1, 15)
        self.assertEqual(list(self.app.projection['texts']), ['ta'])
        self.app.set_mode(True, 'both')
        self.assertIsNone(self.app.state['verse'])
        with self.assertRaises(ValueError):
            self.app.choose('Revelation', 12, 17)
        self.app.set_mode(False, 'en')
        self.app.choose('Revelation', 12, 17)
        self.assertEqual(self.app.projection['title'], 'Revelation 12:17')

    def test_offline_tamil_book_then_numbers(self):
        self.app.set_mode(True, 'en')
        def segments(**kwargs):
            for _ in range(2):
                yield 'audio', bytes(960)
                if _ == 0:
                    self.assertEqual(self.app.state['book'], 'John')
                    self.assertIsNone(self.app.state['chapter'])
                    self.assertIsNone(self.app.projection)
        with patch('backend.audio_stream.microphone_segments', segments), \
                patch('backend.speech_engine.TamilIndicConformer') as engine:
            engine.return_value.transcribe.side_effect = ['யோவான்', 'மூன்று பதினாறு']
            self.app.listen()
        self.assertEqual(self.app.state['status'], 'idle', self.app.state['message'])
        self.assertEqual(self.app.projection['title'], 'John 3:16')

    def test_offline_tamil_word_boundaries(self):
        for text, expected in [
            ('ஆதி ஆகமம் ஒன்று ஒன்று', Reference('Genesis', 1, 1)),
            ('முதலாம் கொறிந்தியர் பதிின்மூன்று நான்கு', Reference('1 Corinthians', 13, 4)),
            ('யோவான் சுபசேஷ மூன்று பதினாறு', Reference('John', 3, 16)),
        ]:
            self.assertEqual(parse_references(text), [expected])
