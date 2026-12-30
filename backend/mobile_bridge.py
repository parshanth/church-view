"""Authenticated local-network access to the existing Bethel View application."""
from functools import partial
from http.server import ThreadingHTTPServer
import hashlib
import hmac
import json
import secrets
import socket
from urllib.parse import parse_qs, urlsplit

from .web import Handler


def local_address():
    """Find the address other devices on this Wi-Fi can reach."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(('192.0.2.1', 80))
            return probe.getsockname()[0]
        except OSError:
            return None


def song_version(song):
    raw = json.dumps(song, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def media_module(app):
    with app.lock:
        if not hasattr(app, 'media_module'):
            from .media_module import MediaModule
            app.media_module = MediaModule(app)
        return app.media_module


class MobileHandler(Handler):
    def __init__(self, *args, app, token, **kwargs):
        self.mobile_token = token
        super().__init__(*args, app=app, **kwargs)

    def paired(self):
        cookie = self.headers.get('Cookie', '')
        return any(hmac.compare_digest(part.strip(), 'church_view_mobile=' + self.mobile_token)
                   for part in cookie.split(';'))

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == '/mobile/pair':
            supplied = parse_qs(parsed.query).get('token', [''])[0]
            if hmac.compare_digest(supplied, self.mobile_token):
                page = b"""<!doctype html><meta name="viewport" content="width=device-width">
<meta name="referrer" content="no-referrer"><title>Bethel View</title>
<p>Connecting to Bethel View...</p>
<script>
history.replaceState(null, '', '/mobile/pair');
fetch('/api/books').then(response => {
  if (!response.ok) throw Error();
  location.replace('/mobile.html');
}).catch(() => document.querySelector('p').textContent =
  'Open the QR link in Safari or Chrome with cookies enabled. Scan again from Connect phone.');
</script>"""
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(page)))
                self.send_header('Set-Cookie', 'church_view_mobile=' + self.mobile_token + '; HttpOnly; SameSite=Lax; Path=/')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(page)
                return
        if not self.paired():
            self.respond({'error': 'Scan the pairing code on Bethel View.'}, 403)
            return
        if parsed.path == '/api/mobile/bible':
            self.respond({lang: {name: book['chapters'] for name, book in store.books.items()}
                          for lang, store in self.app.stores.items()})
            return
        if parsed.path == '/api/mobile/song-page':
            try:
                offset = max(0, int(parse_qs(parsed.query).get('offset', ['0'])[0]))
                with self.app.songs.lock:
                    listing = self.app.songs.search(offset=offset, limit=100)
                    songs = []
                    for item in listing['songs']:
                        song = self.app.songs.get(item['id'])
                        songs.append(song | {'_version': song_version(song), 'last_projected': item['last_projected']})
                self.respond({'songs': songs,
                              'total': listing['total'], 'offset': offset})
            except (ValueError, TypeError) as exc:
                self.respond({'error': str(exc)}, 400)
            return
        if parsed.path.startswith('/api/mobile/song/'):
            try:
                song = self.app.songs.get(int(parsed.path.rsplit('/', 1)[1]))
                self.respond(song | {'_version': song_version(song)})
            except (ValueError, TypeError) as exc:
                self.respond({'error': str(exc)}, 400)
            return
        if parsed.path == '/api/mobile/media-library':
            library = media_module(self.app).library()
            for item in library['items']:
                item['_version'] = song_version({key:value for key,value in item.items()
                                                  if key not in ('url','thumbnail_url','missing')})
            self.respond(library)
            return
        super().do_GET()

    def changed(self, section):
        with self.app.lock:
            self.app.update(**{section + '_changed': secrets.token_hex(8)})

    def do_POST(self):
        if not self.paired():
            self.respond({'error': 'Scan the pairing code on Bethel View.'}, 403)
            return
        if self.path in ('/api/mobile/song-save', '/api/mobile/song-delete', '/api/mobile/media-action'):
            if self.headers.get('Origin') not in (None, f"http://{self.headers.get('Host')}"):
                self.respond({'error': 'Origin not allowed.'}, 403)
                return
            try:
                length = int(self.headers.get('Content-Length', 0))
                if not 0 < length <= 2000000:
                    raise ValueError('Request too large.')
                data = json.loads(self.rfile.read(length))
                if self.path.endswith('media-action'):
                    name = data.get('name')
                    if name not in ('rename','category','favourite','delete'):
                        raise ValueError('Unknown Media action.')
                    module = media_module(self.app)
                    with self.app.lock:
                        current = module.get(data.get('id'))
                        if not hmac.compare_digest(str(data.get('base_version', '')), song_version(current)):
                            self.respond({'error': 'This media entry changed on the computer. Reopen it before editing.'}, 409)
                            return
                        result = module.action(name, data)
                        self.changed('media')
                        self.respond(result)
                    return
                song_id = data.get('id')
                with self.app.songs.lock:
                    if song_id:
                        current = self.app.songs.get(song_id)
                        if not hmac.compare_digest(str(data.get('base_version', '')), song_version(current)):
                            self.respond({'error': 'This song changed on the computer. Reopen it before saving.'}, 409)
                            return
                    if self.path.endswith('song-delete'):
                        if not song_id:
                            raise ValueError('Choose a song to delete.')
                        self.app.songs.delete(song_id)
                        self.changed('songs')
                        self.respond({'ok': True})
                    else:
                        saved = self.app.songs.save(data | {'reuse_exact': True}, song_id)
                        self.changed('songs')
                        self.respond(saved | {'_version': song_version(saved)})
            except (ValueError, TypeError, KeyError) as exc:
                self.respond({'error': str(exc)}, 400)
            return
        if self.path == '/api/mobile/close':
            if self.headers.get('Origin') != 'http://' + self.headers.get('Host'):
                return self.respond({'error': 'Origin not allowed.'}, 403)
            self.app.blank()
            self.changed('close')
            return self.respond({'ok': True})
        super().do_POST()
        if self.path in ('/api/media/import', '/api/media/save-text', '/api/media/rename-text', '/api/media/delete-text'):
            self.changed('media')
        elif self.path == '/api/songs/favourite':
            self.changed('songs')


def start_mobile_server(app):
    """Start a separate listener; the original desktop server stays on localhost."""
    address = local_address()
    if not address:
        return None, None
    token = secrets.token_urlsafe(24)
    try:
        handler = partial(MobileHandler, app=app, token=token)
        try:
            server = ThreadingHTTPServer((address, 8766), handler)
        except OSError:
            server = ThreadingHTTPServer((address, 0), handler)
    except OSError:
        return None, None
    url = f'http://{address}:{server.server_port}/mobile/pair?token={token}'
    return server, url
