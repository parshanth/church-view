import base64
import io
import tempfile
import unittest
from pathlib import Path

from backend.media_module import MediaModule
from backend.web import Application


class MediaModuleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        directory = Path(self.temporary.name)
        self.app = Application('ta', directory, background_directory=directory / 'backgrounds',
                               song_database=directory / 'songs.sqlite3', song_source=directory / 'missing.db')
        self.module = MediaModule(self.app, directory / 'library')
        self.app.media_module = self.module

    def test_text_history_and_projection_ownership(self):
        self.app.choose('John', 3, 16)
        original = self.app.projection.copy()
        token = self.module.project_text({'text': 'Praise the Lord!\nகர்த்தருக்கு ஸ்தோத்திரம்', 'record': True})['token']
        self.module.project_text({'text': 'Next announcement', 'token': token, 'record': True})
        self.assertEqual(len(self.module.library()['history']), 1)
        self.module.action('restore', {})
        self.assertEqual(self.app.projection, original)
        with self.assertRaises(ValueError):
            self.module.project_text({'text': 'Stale text', 'token': token})

    def test_managed_import_duplicate_and_metadata_persistence(self):
        body = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD2kAAAAASUVORK5CYII=')
        first = self.module.import_file('photo.png', io.BytesIO(body), len(body))
        second = self.module.import_file('other.png', io.BytesIO(body), len(body))
        self.assertEqual(first['file'], second['file'])
        self.module.action('rename', {'id': second['id'], 'value': 'Welcome'})
        self.module.action('delete', {'id': first['id']})
        self.assertTrue((self.module.files / first['file']).exists())
        reopened = MediaModule(self.app, self.module.root)
        self.assertEqual(reopened.get(second['id'])['display_name'], 'Welcome')
        reopened.action('delete', {'id': second['id']})
        self.assertFalse((self.module.files / second['file']).exists())

    def test_previous_output_after_bible_replaces_live_text(self):
        token = self.module.project_text({'text': 'Welcome', 'record': True})['token']
        self.app.choose('John', 3, 16)
        self.module.action('restore', {})
        self.assertEqual(self.app.projection['texts']['ta'], 'Welcome')
        self.assertNotEqual(self.app.projection['media_token'], token)

    def test_video_black_pause_and_restore(self):
        body = b'\x00\x00\x00\x18ftypisomtest'
        item = self.module.import_file('video.mp4', io.BytesIO(body), len(body))
        self.module.action('project', {'id': item['id']})
        self.module.action('playback', {'position': 5, 'playing': True})
        self.module.action('black', {})
        self.assertTrue(self.app.screen_black)
        self.assertFalse(self.app.projection['playback']['playing'])
        self.module.action('black', {})
        self.assertFalse(self.app.screen_black)
        self.app.choose('John', 3, 16)
        self.module.action('restore', {})
        self.assertEqual(self.app.projection['kind'], 'media_video')
        self.assertFalse(self.app.projection['playback']['playing'])
        self.assertGreaterEqual(self.app.projection['playback']['position'], 5)

    def test_offline_tamil_transliteration_dictionary(self):
        from backend.media_transliteration import keyboard_key
        dictionary = self.module.transliteration_dictionary()
        for roman, tamil in [('kartharai', 'கர்த்தரை'), ('thuthiyungal', 'துதியுங்கள்'),
                             ('vanakkam', 'வணக்கம்'), ('yesu', 'இயேசு'), ('tamil', 'தமிழ்')]:
            self.assertEqual(dictionary['exact'][roman][0], tamil)
            self.assertIn(tamil, dictionary['sounds'][keyboard_key(roman)])
        self.assertIs(dictionary, self.module.transliteration_dictionary())

    def test_invalid_media_and_saved_text(self):
        with self.assertRaises(ValueError):
            self.module.import_file('broken.png', io.BytesIO(b'bad'), 3)
        self.module.action('save-text', {'name': 'Welcome', 'text': 'Welcome\nEveryone'})
        saved = self.module.library()['saved'][0]
        self.module.action('rename-text', {'id': saved['id'], 'name': 'Greeting'})
        self.assertEqual(self.module.library()['saved'][0]['name'], 'Greeting')
        self.module.action('delete-text', {'id': saved['id']})
        self.assertEqual(self.module.library()['saved'], [])


if __name__ == '__main__':
    unittest.main()
