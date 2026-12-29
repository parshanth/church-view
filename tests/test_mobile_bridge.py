import json
from http.client import HTTPConnection
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.mobile_bridge import MobileHandler
from backend.media_module import MediaModule
from backend.web import Application


class MobileBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.app = Application(correction_directory=root / 'corrections', background_directory=root / 'media',
                               song_database=root / 'songs.sqlite3', song_source=root / 'missing.db')
        self.app.media_module = MediaModule(self.app, directory=root / 'media-library')
        self.token = 'test-pair-token'
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(MobileHandler, app=self.app, token=self.token))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def get(self, path, cookie=None):
        headers = {'Cookie': cookie} if cookie else {}
        return urlopen(Request(self.base + path, headers=headers))

    def post(self, path, data, cookie=None):
        headers = {'Content-Type': 'application/json', 'Cookie': cookie or ''}
        return urlopen(Request(self.base + path, headers=headers,
                               data=json.dumps(data).encode(), method='POST'))

    def test_pairing_protects_api_and_uses_existing_projection(self):
        with self.assertRaises(HTTPError) as unpaired:
            self.get('/api/books')
        self.assertEqual(unpaired.exception.code, 403)
        with self.assertRaises(HTTPError) as invalid:
            self.get('/mobile/pair?token=wrong')
        self.assertEqual(invalid.exception.code, 403)
        with self.assertRaises(HTTPError) as unauthorized_post:
            self.post('/api/go-live', {})
        self.assertEqual(unauthorized_post.exception.code, 403)

        connection = HTTPConnection('127.0.0.1', self.server.server_port)
        connection.request('GET', '/mobile/pair?token=' + self.token)
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        set_cookie = response.getheader('Set-Cookie', '')
        self.assertIn('SameSite=Lax', set_cookie)
        cookie = set_cookie.split(';')[0]
        page = response.read()
        self.assertIn(b"location.replace('/mobile.html')", page)
        self.assertNotIn(self.token.encode(), page)
        connection.close()
        self.assertTrue(cookie.startswith('church_view_mobile='))
        books = json.load(self.get('/api/books', cookie))
        self.assertEqual(len(books), 66)
        song_page = json.load(self.get('/api/mobile/song-page?offset=0', cookie))
        self.assertEqual(song_page['offset'], 0)
        self.assertIn('songs', song_page)
        self.post('/api/mode', {'language':'en'}, cookie)
        self.post('/api/select', {'book':'Genesis','chapter':1,'verse':1}, cookie)
        self.post('/api/go-live', {}, cookie)
        projection = json.load(self.get('/api/projection', cookie))
        self.assertIn('Genesis 1:1', projection['title'])

        image = b'\x89PNG\r\n\x1a\n' + b'example image bytes'
        upload = Request(self.base + '/api/media/import', data=image, method='POST',
                         headers={'Cookie':cookie, 'X-Filename':'sample.png', 'Content-Type':'application/octet-stream'})
        imported = json.load(urlopen(upload))
        self.assertIn('id', imported)
        library = json.load(self.get('/api/media/library', cookie))
        self.assertEqual(len(library['items']), 1)
        self.post('/api/media/project', {'id':imported['id']}, cookie)
        media_projection = json.load(self.get('/api/projection', cookie))
        self.assertEqual(media_projection['kind'], 'media_image')
        mobile_library = json.load(self.get('/api/mobile/media-library', cookie))
        old_media_version = mobile_library['items'][0]['_version']
        self.post('/api/mobile/media-action', {'name':'rename','id':imported['id'],
            'value':'Renamed','base_version':old_media_version}, cookie)
        with self.assertRaises(HTTPError) as media_conflict:
            self.post('/api/mobile/media-action', {'name':'delete','id':imported['id'],
                'base_version':old_media_version}, cookie)
        self.assertEqual(media_conflict.exception.code, 409)

        saved = json.load(self.post('/api/mobile/song-save', {'title':'Local test song','language':'English',
            'stanzas':[{'lyrics':'Original line','stanza_type':'Verse'}]}, cookie))
        first_version = saved['_version']
        changed = json.load(self.post('/api/mobile/song-save', {'id':saved['id'], 'base_version':first_version,
            'title':'Local test song','language':'English',
            'stanzas':[{'lyrics':'Changed line','stanza_type':'Verse'}]}, cookie))
        self.assertNotEqual(changed['_version'], first_version)
        page = json.load(self.get('/api/mobile/song-page?offset=0', cookie))
        self.assertEqual(page['songs'][0]['_version'], changed['_version'])
        with self.assertRaisesRegex(ValueError, 'changed on another device'):
            self.app.songs.save(dict(saved, base_stanzas=saved['stanzas'],
                                     base_title=saved['title'], base_language=saved['language']), saved['id'])
        with self.assertRaises(HTTPError) as conflict:
            self.post('/api/mobile/song-delete', {'id':saved['id'],'base_version':first_version}, cookie)
        self.assertEqual(conflict.exception.code, 409)
        self.assertEqual(self.app.songs.get(saved['id'])['stanzas'][0]['lyrics'], 'Changed line')


if __name__ == '__main__':
    unittest.main()
