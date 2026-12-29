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

    def test_live_projector_follows_complete_verse_selections_and_go_black_clears_it(self):
        self.app.choose('John', 3, 16)
        self.assertIsNone(self.app.projection)
        self.app.go_live()
        slide = self.app.projection
        self.assertEqual(list(slide['texts']), ['ta'])
        self.speech(Reference('Genesis', 1, 1))
        self.assertEqual(self.app.snapshot()['book'], 'Genesis')
        self.assertEqual(self.app.projection['title'], 'ஆதியாகமம் 1:1')
        self.assertIsNot(self.app.projection, slide)
        slide = self.app.projection
        self.app.choose('Genesis', 2, None)
        self.assertIs(self.app.projection, slide)
        self.app.choose('Genesis', 2, 1)
        self.assertEqual(self.app.projection['title'], 'ஆதியாகமம் 2:1')
        self.assertIsNot(self.app.projection, slide)
        slide = self.app.projection
        self.speech(Reference('John', 3, 16), allow=False)
        self.assertIs(self.app.projection, slide)
        self.app.blank()
        self.assertIsNone(self.app.projection)

    def test_go_live_requires_complete_verse(self):
        with self.assertRaises(ValueError):
            self.app.go_live()
        self.app.choose('John', 3, None)
        with self.assertRaises(ValueError):
            self.app.go_live()

    def test_background_media_is_saved_selected_and_cleared(self):
        with TemporaryDirectory() as directory:
            app = Application('ta', directory, background_directory=directory)
            app.set_background('video/mp4', b'\x00\x00\x00\x18ftypisomtest')
            video = app.snapshot()['backgrounds'][0]
            self.assertEqual(video['type'], 'video/mp4')
            self.assertTrue(video['selected'])
            self.assertTrue((Path(directory) / video['id']).is_file())
            app.set_background('image/png', b'\x89PNG\r\n\x1a\nimage')
            self.assertEqual(len(app.snapshot()['backgrounds']), 2)
            app.select_background(video['id'])
            self.assertEqual(Application('ta', directory, background_directory=directory).snapshot()['background'], video['url'])
            app.clear_background()
            self.assertIsNone(app.snapshot()['background'])

    def test_recognition_only_previews_until_go_live(self):
        self.app.set_mode('both')
        self.app.apply_event(DisplayEvent('Guess', ('book', 'John', 3, 16, None), 1))
        self.speech(Reference('John', 3, 16, 18))
        self.speech(Reference('John', 3, 16), Reference('John', 3, 18))
        self.speech(Reference('Genesis', 1, 1), allow=False)
        self.assertIsNone(self.app.projection)
        self.speech(Reference('Genesis', 1, 1))
        self.assertIsNone(self.app.projection)
        self.app.go_live()
        self.assertEqual(list(self.app.projection['texts']), ['ta', 'en'])
        self.assertEqual(set(self.app.projection), {'title', 'texts', 'language'})
        self.app.blank()
        self.speech(Reference('Genesis', 1, 2))
        self.assertIsNone(self.app.projection)

    def test_different_translation_limits(self):
        self.app.choose('3 John', 1, 15)
        self.app.go_live()
        self.assertEqual(list(self.app.projection['texts']), ['ta'])
        self.app.set_mode('both')
        self.assertIsNone(self.app.state['verse'])
        with self.assertRaises(ValueError):
            self.app.choose('Revelation', 12, 17)
        self.app.set_mode('en')
        self.app.choose('Revelation', 12, 17)
        self.app.go_live()
        self.assertEqual(self.app.projection['title'], 'Revelation 12:17')

    def test_offline_tamil_book_then_numbers(self):
        self.app.set_mode('en')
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
        self.assertIsNone(self.app.projection)
        self.app.go_live()
        self.assertEqual(self.app.projection['title'], 'John 3:16')

    def test_offline_tamil_word_boundaries(self):
        for text, expected in [
            ('ஆதி ஆகமம் ஒன்று ஒன்று', Reference('Genesis', 1, 1)),
            ('முதலாம் கொறிந்தியர் பதிின்மூன்று நான்கு', Reference('1 Corinthians', 13, 4)),
            ('யோவான் சுபசேஷ மூன்று பதினாறு', Reference('John', 3, 16)),
        ]:
            self.assertEqual(parse_references(text), [expected])
