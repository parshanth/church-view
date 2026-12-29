"""Offline Media workspace. Uses Application's existing projection and background state."""
import copy
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import shutil
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit
import uuid

from .song_store import USER_DIR

FORMATS = {
    '.png': ('image/png', b'\x89PNG\r\n\x1a\n'),
    '.jpg': ('image/jpeg', b'\xff\xd8\xff'),
    '.jpeg': ('image/jpeg', b'\xff\xd8\xff'),
    '.webp': ('image/webp', b'RIFF'),
    '.bmp': ('image/bmp', b'BM'),
    '.gif': ('image/gif', b'GIF8'),
    '.mp4': ('video/mp4', None),
    '.mov': ('video/quicktime', None),
    '.webm': ('video/webm', b'\x1a\x45\xdf\xa3'),
}


class MediaModule:
    def __init__(self, app, directory=None):
        self.app = app
        self.root = Path(directory or USER_DIR / 'media-library')
        self.root.mkdir(parents=True, exist_ok=True)
        self.files = self.root / 'files'
        self.files.mkdir(exist_ok=True)
        self.database = self.root / 'media.sqlite3'
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS media (
                    id TEXT PRIMARY KEY, display_name TEXT NOT NULL, original_filename TEXT NOT NULL,
                    mime TEXT NOT NULL, file TEXT NOT NULL, checksum TEXT NOT NULL, size INTEGER NOT NULL,
                    category TEXT NOT NULL DEFAULT '', favourite INTEGER NOT NULL DEFAULT 0,
                    width INTEGER, height INTEGER, duration REAL, thumbnail TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS saved_text (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, text TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS text_history (
                    id TEXT PRIMARY KEY, text TEXT NOT NULL, updated_at REAL NOT NULL);
            """)
        self.keyboard_dictionary = None
        self.keyboard_lock = threading.Lock()
        self.previous = []
        self.background_before = None
        self.background_changed = False
        self.collect_unused_files()

    def collect_unused_files(self):
        with self.connect() as db:
            referenced = set()
            for row in db.execute('SELECT file,thumbnail FROM media'):
                referenced.update(value for value in row if value)
        slides = [self.app.projection] + [entry[0] for entry in self.previous]
        for slide in slides:
            if slide and slide.get('url', '').startswith('/api/media/file/'):
                referenced.add(slide['url'].rsplit('/', 1)[1])
        for path in self.files.iterdir():
            if path.name not in referenced and re.fullmatch(r'[a-f0-9]{64}(?:-thumb)?\.[a-z0-9]+', path.name):
                path.unlink(missing_ok=True)

    def transliteration_dictionary(self):
        with self.keyboard_lock:
            if self.keyboard_dictionary is None:
                from .media_transliteration import build_keyboard_dictionary
                self.keyboard_dictionary = build_keyboard_dictionary(self.app.stores['ta'].books)
            return self.keyboard_dictionary

    def connect(self):
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        return db

    def library(self):
        with self.connect() as db:
            items = [dict(row) for row in db.execute('SELECT * FROM media ORDER BY created_at DESC, rowid DESC')]
            for item in items:
                item['url'] = '/api/media/file/' + item['file']
                item['thumbnail_url'] = '/api/media/file/' + item['thumbnail'] if item['thumbnail'] else None
                item['missing'] = not (self.files / item['file']).is_file()
            return dict(items=items, saved=[dict(row) for row in db.execute('SELECT * FROM saved_text ORDER BY name')],
                        history=[dict(row) for row in db.execute('SELECT * FROM text_history ORDER BY updated_at DESC LIMIT 50')])

    def get(self, item_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM media WHERE id=?', (item_id,)).fetchone()
        if row is None:
            raise ValueError('Media entry no longer exists.')
        return dict(row)

    def import_file(self, filename, stream, length):
        filename = Path(filename.replace('\\', '/')).name
        ext = Path(filename).suffix.lower()
        if ext not in FORMATS or length <= 0:
            raise ValueError('Choose a supported image or video file.')
        mime, signature = FORMATS[ext]
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.files, delete=False) as temporary:
            path = Path(temporary.name)
            try:
                header = stream.read(min(length, 32))
                if ((signature and not header.startswith(signature)) or
                        (ext == '.webp' and header[8:12] != b'WEBP') or
                        (ext in ('.mp4', '.mov') and header[4:8] != b'ftyp')):
                    raise ValueError('File contents do not match the selected media format.')
                temporary.write(header)
                digest.update(header)
                remaining = length - len(header)
                while remaining:
                    chunk = stream.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise ValueError('Media upload was interrupted.')
                    temporary.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
                temporary.close()
                checksum = digest.hexdigest()
                managed = checksum + ('.jpg' if ext == '.jpeg' else ext)
                item_id = uuid.uuid4().hex
                with self.app.lock, self.connect() as db:
                    if not (self.files / managed).exists():
                        path.replace(self.files / managed)
                    db.execute('INSERT INTO media(id,display_name,original_filename,mime,file,checksum,size) VALUES(?,?,?,?,?,?,?)',
                               (item_id, Path(filename).stem, filename, mime, managed, checksum, length))
                return self.get(item_id)
            finally:
                path.unlink(missing_ok=True)

    def snapshot_output(self):
        app = self.app
        slide = copy.deepcopy(app.projection)
        if slide and slide.get('kind') == 'media_video':
            playback = slide['playback']
            if playback['playing']:
                position = playback['position'] + max(0, time.time() - playback['started'])
                duration = playback.get('duration')
                if duration:
                    position = position % duration if playback['loop'] else min(duration, position)
                playback.update(position=position, playing=False)
        return (slide, copy.deepcopy(app.song_live), copy.deepcopy(app.live_song_snapshot),
                app.screen_black, app.background_image)

    def remember(self):
        if self.app.projection:
            snapshot = self.snapshot_output()
            if not self.previous or snapshot != self.previous[-1]:
                self.previous.append(snapshot)
                self.previous = self.previous[-20:]

    def replace(self, slide, remember=True):
        if remember:
            self.remember()
        self.app.projection = slide
        self.app.song_live = None
        self.app.screen_black = False
        self.app.update()
        if remember:
            self.collect_unused_files()

    def project_text(self, data):
        text = data.get('text')
        if not isinstance(text, str) or len(text) > 100000:
            raise ValueError('Text must be under 100,000 characters.')
        token = data.get('token')
        current = self.app.projection or {}
        if token and current.get('media_token') != token:
            raise ValueError('Live text is suspended. Start Live to reactivate.')
        token = token or uuid.uuid4().hex
        self.replace(dict(kind='live_text', title='Live Text', language='ta',
                          texts={'ta': text}, media_token=token), remember=not data.get('token'))
        if data.get('record') and text.strip():
            with self.connect() as db:
                db.execute('INSERT INTO text_history VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET text=excluded.text,updated_at=excluded.updated_at',
                           (token, text, time.time()))
                db.execute('DELETE FROM text_history WHERE id NOT IN (SELECT id FROM text_history ORDER BY updated_at DESC LIMIT 50)')
        return {'token': token}

    def project_media(self, data):
        item = self.get(data.get('id'))
        if not (self.files / item['file']).is_file():
            raise ValueError('Managed media file is missing.')
        video = item['mime'].startswith('video/')
        self.replace(dict(kind='media_video' if video else 'media_image', title=item['display_name'],
                          language='en', texts={}, media_id=item['id'], url='/api/media/file/' + item['file'],
                          fit='fit', playback=dict(position=0, started=time.time(), playing=bool(data.get('autoplay', True)),
                                                   volume=1, muted=False, loop=False, duration=item['duration'])))
        return {'ok': True}

    def playback(self, data):
        slide = self.app.projection or {}
        if slide.get('kind') not in ('media_video', 'media_image'):
            raise ValueError('No standalone media is projected.')
        if data.get('fit') in ('fit', 'fill', 'stretch'):
            slide['fit'] = data['fit']
        if slide['kind'] == 'media_video':
            playback = slide['playback']
            now = time.time()
            position = playback['position'] + (now - playback['started'] if playback['playing'] else 0)
            duration = playback['duration']
            if duration and duration > 0:
                position = position % duration if playback['loop'] else min(duration, position)
            if 'position' in data:
                position = max(0, float(data['position']))
                if duration:
                    position = min(duration, position)
            playback.update(position=position, started=now)
            for name in ('playing', 'muted', 'loop'):
                if name in data:
                    playback[name] = bool(data[name])
            if 'volume' in data:
                playback['volume'] = max(0, min(1, float(data['volume'])))
        self.app.update()
        return {'ok': True}

    def action(self, name, data):
        with self.app.lock:
            if name == 'text':
                return self.project_text(data)
            if name == 'project':
                return self.project_media(data)
            if name == 'playback':
                return self.playback(data)
            if name == 'black':
                self.app.toggle_black()
            elif name == 'clear':
                if getattr(self.app, 'media_module', None) is not self:
                    self.remember()
                self.app.clear_lyrics()
            elif name == 'restore':
                if not self.previous:
                    raise ValueError('No previous output is available.')
                slide, song, snapshot, black, background = self.previous.pop()
                if slide and slide.get('kind') == 'media_video':
                    slide['playback']['playing'] = False
                if slide and slide.get('kind') == 'live_text':
                    slide['media_token'] = uuid.uuid4().hex
                self.app.projection, self.app.song_live, self.app.live_song_snapshot = slide, song, snapshot
                self.app.screen_black = black
                if background and background.exists():
                    self.app.select_background(background.name)
                elif not background:
                    self.app.clear_background()
                self.app.update()
                self.collect_unused_files()
            elif name == 'background':
                item = self.get(data.get('id'))
                path = self.files / item['file']
                if item['mime'] not in ('image/png', 'image/jpeg', 'image/webp', 'video/mp4', 'video/webm'):
                    raise ValueError('This format is unavailable in existing background settings.')
                if not self.background_changed:
                    self.background_before = self.app.background_image
                    self.background_changed = True
                if not path.is_file():
                    raise ValueError('Managed media file is missing.')
                directory = self.app.background_directory
                directory.mkdir(parents=True, exist_ok=True)
                name = 'library-' + item['file']
                target = directory / name
                if not target.is_file():
                    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
                        temporary_path = Path(temporary.name)
                        try:
                            with path.open('rb') as source:
                                shutil.copyfileobj(source, temporary, 1024 * 1024)
                            temporary.close()
                            temporary_path.replace(target)
                        finally:
                            temporary_path.unlink(missing_ok=True)
                self.app.select_background(name)
            elif name == 'background-restore':
                if not self.background_changed:
                    raise ValueError('No previous background is available.')
                if self.background_before:
                    self.app.select_background(self.background_before.name)
                else:
                    self.app.clear_background()
                self.background_changed = False
            elif name in ('rename', 'category', 'favourite', 'metadata', 'delete'):
                item = self.get(data.get('id'))
                with self.connect() as db:
                    if name == 'delete':
                        referenced = [self.app.projection] + [entry[0] for entry in self.previous]
                        in_use = any(slide and slide.get('url') == '/api/media/file/' + item['file'] for slide in referenced)
                        db.execute('DELETE FROM media WHERE id=?', (item['id'],))
                        if not in_use and not db.execute('SELECT 1 FROM media WHERE file=?', (item['file'],)).fetchone():
                            (self.files / item['file']).unlink(missing_ok=True)
                        if item['thumbnail'] and not db.execute('SELECT 1 FROM media WHERE thumbnail=?', (item['thumbnail'],)).fetchone():
                            (self.files / item['thumbnail']).unlink(missing_ok=True)
                    elif name == 'metadata':
                        import base64
                        thumbnail = item['checksum'] + '-thumb.jpg'
                        raw = base64.b64decode(data.get('thumbnail', ''), validate=True)
                        if not raw.startswith(b'\xff\xd8\xff') or len(raw) > 500000:
                            raise ValueError('Invalid thumbnail.')
                        (self.files / thumbnail).write_bytes(raw)
                        db.execute('UPDATE media SET thumbnail=?,width=?,height=?,duration=? WHERE id=?',
                                   (thumbnail, data.get('width'), data.get('height'), data.get('duration'), item['id']))
                    else:
                        field = {'rename': 'display_name', 'category': 'category', 'favourite': 'favourite'}[name]
                        value = int(bool(data.get('value'))) if name == 'favourite' else str(data.get('value', ''))[:300]
                        if name == 'rename' and not value.strip():
                            raise ValueError('Enter a display name.')
                        db.execute(f'UPDATE media SET {field}=? WHERE id=?', (value, item['id']))
            elif name in ('save-text', 'rename-text', 'delete-text'):
                with self.connect() as db:
                    if name == 'save-text':
                        title, text = str(data.get('name', '')).strip(), str(data.get('text', ''))
                        if not title or not text.strip():
                            raise ValueError('Enter a name and text.')
                        db.execute('INSERT INTO saved_text VALUES(?,?,?)', (uuid.uuid4().hex, title[:300], text))
                    elif name == 'rename-text':
                        title = str(data.get('name', '')).strip()
                        if not title:
                            raise ValueError('Enter a name.')
                        db.execute('UPDATE saved_text SET name=? WHERE id=?', (title[:300], data.get('id')))
                    else:
                        db.execute('DELETE FROM saved_text WHERE id=?', (data.get('id'),))
            else:
                raise ValueError('Unknown Media action.')
        return {'ok': True}

    def serve_file(self, handler, filename):
        if not re.fullmatch(r'[a-f0-9]{64}(?:-thumb)?\.(?:png|jpg|webp|bmp|gif|mp4|mov|webm)', filename):
            handler.send_error(404)
            return
        path = self.files / filename
        if not path.is_file():
            handler.send_error(404)
            return
        size = path.stat().st_size
        start, end = 0, size - 1
        requested = handler.headers.get('Range')
        if requested:
            match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
            if not match or int(match[1]) >= size:
                handler.send_error(416)
                return
            start = int(match[1])
            end = min(int(match[2]), end) if match[2] else end
            if end < start:
                handler.send_error(416)
                return
        handler.send_response(206 if requested else 200)
        handler.send_header('Content-Type', FORMATS[path.suffix][0])
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('Accept-Ranges', 'bytes')
        handler.send_header('Content-Length', str(end - start + 1))
        if requested:
            handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        handler.end_headers()
        with path.open('rb') as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                remaining -= len(chunk)

    @classmethod
    def handle(cls, handler, method):
        app = handler.app
        with app.lock:
            if not hasattr(app, 'media_module'):
                app.media_module = cls(app)
            module = app.media_module
        path = urlsplit(handler.path).path.removeprefix('/api/media/')
        try:
            if method == 'GET':
                if path == 'transliteration':
                    handler.respond(module.transliteration_dictionary())
                elif path.startswith('file/'):
                    module.serve_file(handler, path.removeprefix('file/'))
                else:
                    handler.respond(module.library())
            else:
                length = int(handler.headers.get('Content-Length', 0))
                if path == 'import':
                    handler.respond(module.import_file(unquote(handler.headers.get('X-Filename', '')), handler.rfile, length))
                else:
                    if not 0 <= length <= 2000000:
                        raise ValueError('Request too large.')
                    data = json.loads(handler.rfile.read(length) or b'{}')
                    handler.respond(module.action(path, data))
        except (ValueError, OSError, sqlite3.Error, TypeError) as exc:
            handler.respond({'error': str(exc)}, 400)
