"""Persistent, offline song library and read-only import of the bundled source."""
import html
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
from tamil_legacy_fonts import tamil_bamini_to_unicode
from tamil_legacy_fonts.ananthi import VARIANT_MARKERS, decode_ananthi
from .song_search import normal, phonetic, rank, romanize

INDEX_VERSION = 4
SOURCE_DECODER_VERSION = 2

SOURCE = Path(__file__).resolve().parent.parent / 'songs.db'
USER_DIR = (Path(os.environ['CHURCH_VIEW_DATA_DIR']) if os.environ.get('CHURCH_VIEW_DATA_DIR')
            else Path(os.environ['APPDATA']) / 'Church View' if sys.platform == 'win32' and os.environ.get('APPDATA')
            else Path.home() / 'Library/Application Support/Church View' if sys.platform == 'darwin'
            else Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'church-view')
LANGUAGES = {'Tamil', 'English', 'Mixed', 'Other'}
TYPES = {'Verse', 'Chorus', 'Bridge', 'Pallavi', 'Saranam', 'Unlabelled stanza'}


def split_lyrics(value):
    value = re.sub(r'(?i)<br\s*/?>', '\n', value or '')
    value = re.sub(r'(?i)<slide\s*/?>', '\n\n', value)
    value = html.unescape(value.replace('\r\n', '\n').replace('\r', '\n'))
    return ['\n'.join(line.strip() for line in part.strip().split('\n')).strip()
            for part in re.split(r'\n[ \t]*\n+', value) if part.strip()]


def suggest_language(text):
    tamil = bool(re.search(r'[\u0b80-\u0bff]', text))
    latin = bool(re.search(r'[A-Za-z]', text))
    return 'Mixed' if tamil and latin else 'Tamil' if tamil else 'English' if latin else 'Other'


def source_language(category):
    if category == 'VV Tamil 2021': return 'Tamil'
    if category in ('English1', 'Sunday School'): return 'English'
    return 'Other'


def decode_source_stanza(stanza, category, title_hint=''):
    # TamilBible and Tamil-Ananthi use Bamini glyph codes in many source rows.
    # Convert only clearly encoded stanzas; English verses within bilingual
    # songs and already-Unicode Tamil must stay untouched.
    if (category != 'VV Tamil 2021' or
            len(re.findall(r'[A-Za-z]', stanza)) <= 8 or
            len(re.findall(r'[\u0b80-\u0bff]', stanza)) >= 3):
        return stanza
    if ';' not in stanza:
        candidate = tamil_bamini_to_unicode(stanza.splitlines()[0]).strip()
        if not (re.search(r'[\u0b80-\u0bff]', title_hint) and
                candidate.startswith(title_hint.strip()[:8])):
            return stanza
    return '\n'.join(tamil_bamini_to_unicode(line) for line in stanza.split('\n'))


def decode_source_song(stanzas, category, title, font=''):
    source = '\n'.join(stanzas)
    variant = (category == 'VV Tamil 2021' and font == 'Tamil-Ananthi'
               and len(VARIANT_MARKERS.findall(source)) >= 2)
    return [
        decode_ananthi(stanza) if variant and not re.search(r'[\u0b80-\u0bff]', stanza) and ';' in stanza
        else decode_source_stanza(stanza, category, title if index == 0 else '')
        for index, stanza in enumerate(stanzas)
    ]


class SongStore:
    def __init__(self, path=None, source=SOURCE):
        self.path = Path(path or USER_DIR / 'songs.sqlite3')
        self.source = Path(source)
        self.lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS songs (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, alternate_title TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL, original_lyrics TEXT NOT NULL,
                    transliteration TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, source TEXT NOT NULL DEFAULT 'local',
                    source_id TEXT, deleted_source INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(source, source_id));
                CREATE TABLE IF NOT EXISTS stanzas (
                    id INTEGER PRIMARY KEY, song_id INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                    stanza_number INTEGER NOT NULL, stanza_type TEXT NOT NULL DEFAULT 'Unlabelled stanza',
                    lyrics TEXT NOT NULL, transliteration TEXT NOT NULL DEFAULT '', sort_order INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS songs_title ON songs(title COLLATE NOCASE);
                CREATE INDEX IF NOT EXISTS songs_alternate_title ON songs(alternate_title COLLATE NOCASE);
                CREATE INDEX IF NOT EXISTS stanzas_song_order ON stanzas(song_id, sort_order);
                CREATE INDEX IF NOT EXISTS stanzas_lyrics ON stanzas(lyrics);
                CREATE TABLE IF NOT EXISTS import_state (source TEXT PRIMARY KEY, imported INTEGER NOT NULL,
                    skipped INTEGER NOT NULL, error TEXT, finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS deleted_imports (source TEXT NOT NULL, source_id TEXT NOT NULL,
                    PRIMARY KEY(source,source_id));
                CREATE TABLE IF NOT EXISTS song_search_docs (
                    id INTEGER PRIMARY KEY, song_id INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                    stanza_id INTEGER REFERENCES stanzas(id) ON DELETE CASCADE,
                    stanza_number INTEGER, title TEXT NOT NULL, alternate_title TEXT NOT NULL,
                    lyrics TEXT NOT NULL, roman_title TEXT NOT NULL, roman_lyrics TEXT NOT NULL,
                    phon_title TEXT NOT NULL, phon_lyrics TEXT NOT NULL, search_text TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS song_search_docs_song ON song_search_docs(song_id);
                CREATE TABLE IF NOT EXISTS song_search_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS song_favourites (song_id INTEGER PRIMARY KEY REFERENCES songs(id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS song_recent (song_id INTEGER PRIMARY KEY REFERENCES songs(id) ON DELETE CASCADE,
                    last_projected TEXT NOT NULL, projection_count INTEGER NOT NULL DEFAULT 0);
                PRAGMA user_version=2;
            ''')
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS song_search_fts USING fts5(search_text, tokenize='trigram')")
                self.fts = True
            except sqlite3.OperationalError:
                self.fts = False
            version = db.execute("SELECT value FROM song_search_meta WHERE key='version'").fetchone()
            if not version or int(version[0]) != INDEX_VERSION:
                db.execute('DELETE FROM song_search_docs')
                if self.fts: db.execute('DELETE FROM song_search_fts')
                db.execute("INSERT INTO song_search_meta(key,value) VALUES('version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(INDEX_VERSION),))
            columns = {row[1] for row in db.execute('PRAGMA table_info(songs)')}
            for name in ('source_url','attribution','import_format'):
                if name not in columns:
                    db.execute(f"ALTER TABLE songs ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        self.indexed = 0
        self.index_total = 0
        self.import_thread = None
        self.import_thread = threading.Thread(target=self._initialize_library, daemon=True)
        self.import_thread.start()

    def _initialize_library(self):
        if self.source.is_file():
            stat = self.source.stat()
            signature = f'{stat.st_size}:{stat.st_mtime_ns}:{SOURCE_DECODER_VERSION}'
            with self.connect() as db:
                prior = db.execute("SELECT value FROM song_search_meta WHERE key='source_signature'").fetchone()
                if prior and prior[0] == signature:
                    db.execute("UPDATE import_state SET imported=0,skipped=(SELECT count(*) FROM songs WHERE source='songs.db'),finished_at=CURRENT_TIMESTAMP WHERE source='songs.db'")
            if not prior or prior[0] != signature: self.import_source()
        self.index_missing()

    def _index_song(self, db, song_id):
        old = [row[0] for row in db.execute('SELECT id FROM song_search_docs WHERE song_id=?', (song_id,))]
        if self.fts:
            db.executemany('DELETE FROM song_search_fts WHERE rowid=?', ((id,) for id in old))
        db.execute('DELETE FROM song_search_docs WHERE song_id=?', (song_id,))
        song = db.execute('SELECT title,alternate_title FROM songs WHERE id=?', (song_id,)).fetchone()
        if not song: return
        title, alias = song
        roman_title = romanize(title)
        for stanza in db.execute('SELECT id,stanza_number,lyrics,transliteration FROM stanzas WHERE song_id=? ORDER BY sort_order,id', (song_id,)):
            generated = romanize(stanza['lyrics'])
            roman_lyrics = generated + ('\n' + stanza['transliteration'] if stanza['transliteration'] else '')
            search_text = normal(' '.join((title, alias, stanza['lyrics'], roman_title, roman_lyrics,
                                           phonetic(title), phonetic(roman_lyrics))))
            cur = db.execute('''INSERT INTO song_search_docs(song_id,stanza_id,stanza_number,title,alternate_title,
                lyrics,roman_title,roman_lyrics,phon_title,phon_lyrics,search_text) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                (song_id, stanza['id'], stanza['stanza_number'], title, alias, stanza['lyrics'], roman_title,
                 roman_lyrics, phonetic(title), phonetic(roman_lyrics), search_text))
            if self.fts:
                db.execute('INSERT INTO song_search_fts(rowid,search_text) VALUES(?,?)', (cur.lastrowid, search_text))

    def index_missing(self):
        with self.lock, self.connect() as db:
            ids = [r[0] for r in db.execute('SELECT s.id FROM songs s WHERE NOT EXISTS (SELECT 1 FROM song_search_docs d WHERE d.song_id=s.id)')]
            self.index_total = len(ids)
            for i, song_id in enumerate(ids):
                self._index_song(db, song_id)
                self.indexed = i+1
                if i % 100 == 99: db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=30000')
        return db

    def import_source(self):
        with self.lock:
            imported = skipped = 0
            try:
                with sqlite3.connect(f'file:{self.source}?mode=ro&immutable=1', uri=True) as src, self.connect() as db:
                    stat = self.source.stat()
                    signature = f'{stat.st_size}:{stat.st_mtime_ns}:{SOURCE_DECODER_VERSION}'
                    src.row_factory = sqlite3.Row
                    columns = {row[1] for row in src.execute('PRAGMA table_info(sm)')}
                    if not {'id','name','cat','lyrics'}.issubset(columns):
                        raise ValueError('Unsupported songs.db schema')
                    font = 'font' if 'font' in columns else "'' AS font"
                    for row in src.execute(f'SELECT id,name,cat,lyrics,lyrics2,title2,{font} FROM sm'):
                        title = (row['title2'] or '').strip()
                        if title.lower() == 'null': title = ''
                        roman = (row['name'] or '').strip()
                        stanzas = split_lyrics(row['lyrics'])
                        if not (title or roman) or not stanzas:
                            skipped += 1; continue
                        if db.execute('SELECT 1 FROM deleted_imports WHERE source=? AND source_id=?', ('songs.db', str(row['id']))).fetchone():
                            skipped += 1; continue
                        existing = db.execute('SELECT id,language FROM songs WHERE source=? AND source_id=?',
                                              ('songs.db', str(row['id']))).fetchone()
                        if existing:
                            self.repair_existing(db, existing, row['cat'], stanzas, title, row['font'])
                            skipped += 1; continue
                        decoded = decode_source_song(stanzas, row['cat'], title, row['font'])
                        original = '\n\n'.join(decoded)
                        trans = split_lyrics(row['lyrics2'])
                        language = source_language(row['cat'])
                        song = db.execute('INSERT INTO songs(title,alternate_title,language,original_lyrics,transliteration,source,source_id) VALUES(?,?,?,?,?,?,?)',
                                          (title or roman, roman if title else '', language, original, '\n\n'.join(trans), 'songs.db', str(row['id'])))
                        for i, stanza in enumerate(decoded):
                            db.execute('INSERT INTO stanzas(song_id,stanza_number,lyrics,transliteration,sort_order) VALUES(?,?,?,?,?)',
                                       (song.lastrowid, i+1, stanza, trans[i] if i < len(trans) else '', i))
                        self._index_song(db, song.lastrowid)
                        imported += 1
                        if imported % 100 == 0: db.commit()
                    db.execute('INSERT INTO import_state(source,imported,skipped,error) VALUES(?,?,?,NULL) ON CONFLICT(source) DO UPDATE SET imported=excluded.imported,skipped=excluded.skipped,error=NULL,finished_at=CURRENT_TIMESTAMP',
                               ('songs.db', imported, skipped))
                    db.execute("INSERT INTO song_search_meta(key,value) VALUES('source_signature',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (signature,))
            except (sqlite3.Error, OSError, ValueError) as exc:
                with self.connect() as db:
                    db.execute('INSERT INTO import_state(source,imported,skipped,error) VALUES(?,?,?,?) ON CONFLICT(source) DO UPDATE SET error=excluded.error,finished_at=CURRENT_TIMESTAMP',
                               ('songs.db', imported, skipped, str(exc)))

    def repair_existing(self, db, existing, category, source_stanzas, title, font=''):
        """Upgrade rows that still match text generated from their source."""
        decoded = decode_source_song(source_stanzas, category, title, font)
        candidates = {}
        for index, (before, after) in enumerate(zip(source_stanzas, decoded)):
            previous = decode_source_stanza(before, category, title if index == 0 else '')
            for key in (before, previous):
                candidates.setdefault(key, set()).add(after)
        changed = False
        for stanza in db.execute('SELECT id,lyrics FROM stanzas WHERE song_id=?', (existing['id'],)).fetchall():
            before = stanza['lyrics']
            matches = candidates.get(before, ())
            if len(matches) == 1:
                after = next(iter(matches))
                if after != before:
                    db.execute('UPDATE stanzas SET lyrics=? WHERE id=?', (after, stanza['id']))
                    changed = True
        old_language = suggest_language('\n\n'.join(source_stanzas))
        new_language = source_language(category)
        if existing['language'] == old_language and new_language != old_language:
            db.execute('UPDATE songs SET language=? WHERE id=?', (new_language, existing['id']))
        if changed:
            lyrics = '\n\n'.join(row[0] for row in db.execute(
                'SELECT lyrics FROM stanzas WHERE song_id=? ORDER BY sort_order,id', (existing['id'],)))
            db.execute('UPDATE songs SET original_lyrics=? WHERE id=?', (lyrics, existing['id']))
            self._index_song(db, existing['id'])

    def status(self):
        with self.connect() as db:
            row = db.execute('SELECT imported,skipped,error FROM import_state WHERE source=?', ('songs.db',)).fetchone()
            count = db.execute('SELECT count(*) FROM songs').fetchone()[0]
            indexed_songs = db.execute('SELECT count(DISTINCT song_id) FROM song_search_docs').fetchone()[0]
            indexed_stanzas = db.execute('SELECT count(*) FROM song_search_docs').fetchone()[0]
        return dict(count=count, indexed_songs=indexed_songs, indexed_stanzas=indexed_stanzas,
                    indexing_progress=dict(done=self.indexed,total=self.index_total),
                    importing=bool(self.import_thread and self.import_thread.is_alive()),
                    import_result=dict(row) if row else None, source_available=self.source.is_file())

    def search(self, query='', offset=0, limit=80, language='', filter='all'):
        query = query.strip()
        if language and language not in LANGUAGES: raise ValueError('Invalid language filter.')
        if filter not in ('all','favourites','recent'): raise ValueError('Invalid song filter.')
        offset = max(0, int(offset)); limit = min(100, max(1, int(limit)))
        with self.connect() as db:
            clauses = []; args = []
            if language:
                clauses.append('s.language=?'); args.append(language)
            if filter == 'favourites': clauses.append('EXISTS (SELECT 1 FROM song_favourites f WHERE f.song_id=s.id)')
            if filter == 'recent': clauses.append('EXISTS (SELECT 1 FROM song_recent r WHERE r.song_id=s.id)')
            where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
            args = tuple(args)
            if not query:
                total = db.execute('SELECT count(*) FROM songs s '+where, args).fetchone()[0]
                order = 'r.last_projected DESC,' if filter == 'recent' else ''
                rows = db.execute('''SELECT s.id,s.title,s.alternate_title,s.language,
                    (f.song_id IS NOT NULL) favourite, r.last_projected,r.projection_count
                    FROM songs s LEFT JOIN song_favourites f ON f.song_id=s.id
                    LEFT JOIN song_recent r ON r.song_id=s.id'''+where+
                    ' ORDER BY '+order+'s.title COLLATE NOCASE,s.id LIMIT ? OFFSET ?', args+(limit,offset)).fetchall()
                return dict(songs=[dict(r) for r in rows],total=total,offset=offset,limit=limit)
            q = normal(query)
            qr = normal(romanize(query))
            qp = phonetic(query)
            terms = list(dict.fromkeys(t for t in (q,qr,qp) if len(t) >= 3))
            ids = set()
            if self.fts:
                for term in terms:
                    escaped = term.replace('%','\\%').replace('_','\\_')
                    ids.update(r[0] for r in db.execute("SELECT rowid FROM song_search_fts WHERE search_text LIKE ? ESCAPE '\\' LIMIT 900", ('%'+escaped+'%',)))
                if not ids and qp:
                    grams = list(dict.fromkeys(qp.replace(' ','')[i:i+3] for i in range(max(0,len(qp.replace(' ',''))-2))))
                    if grams:
                        expression = ' OR '.join('"'+g.replace('"','')+'"' for g in grams[:6])
                        try: ids.update(r[0] for r in db.execute('SELECT rowid FROM song_search_fts WHERE song_search_fts MATCH ? LIMIT 350', (expression,)))
                        except sqlite3.OperationalError: pass
            else:
                for term in terms:
                    ids.update(r[0] for r in db.execute('SELECT id FROM song_search_docs WHERE search_text LIKE ? LIMIT 900', ('%'+term+'%',)))
            if not ids and len(q) < 3:
                ids.update(r[0] for r in db.execute('SELECT id FROM song_search_docs WHERE title LIKE ? OR alternate_title LIKE ? LIMIT 500', (q+'%',q+'%')))
            if not ids: return dict(songs=[],total=0,offset=offset,limit=limit)
            candidates = []
            for batch_start in range(0,len(ids),400):
                batch = list(ids)[batch_start:batch_start+400]
                marks = ','.join('?' for _ in batch)
                candidates += db.execute('''SELECT d.*,s.language,(f.song_id IS NOT NULL) favourite,
                    r.last_projected,r.projection_count FROM song_search_docs d
                    JOIN songs s ON s.id=d.song_id
                    LEFT JOIN song_favourites f ON f.song_id=s.id
                    LEFT JOIN song_recent r ON r.song_id=s.id WHERE d.id IN ('''+marks+')'+
                    (' AND '+ ' AND '.join(clauses) if clauses else ''), tuple(batch)+args).fetchall()
            grouped = {}
            for row in candidates:
                match = rank(query,row)
                if not match: continue
                song = grouped.setdefault(row['song_id'], dict(id=row['song_id'],title=row['title'],
                    alternate_title=row['alternate_title'],language=row['language'],favourite=bool(row['favourite']),
                    last_projected=row['last_projected'],projection_count=row['projection_count'],matches=[]))
                song['matches'].append(dict(stanza_id=row['stanza_id'],stanza_number=row['stanza_number'],**match))
            result = list(grouped.values())
            for song in result:
                song['matches'].sort(key=lambda m:(-m['score'],m['stanza_number']))
                song['match_stanza'] = song['matches'][0]['stanza_number']
                song['score'] = song['matches'][0]['score']
            result.sort(key=lambda s:(-s['score'],not s['favourite'],not bool(s['last_projected']),s['title'].casefold()))
            return dict(songs=result[offset:offset+limit],total=len(result),offset=offset,limit=limit)

    def get(self, song_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM songs WHERE id=?', (song_id,)).fetchone()
            if not row: raise ValueError('Song not found.')
            stanzas = [dict(x) for x in db.execute('SELECT * FROM stanzas WHERE song_id=? ORDER BY sort_order,id', (song_id,))]
            favourite = bool(db.execute('SELECT 1 FROM song_favourites WHERE song_id=?', (song_id,)).fetchone())
            return dict(row) | {'stanzas': stanzas, 'favourite': favourite}

    def favourite(self, song_id, value):
        with self.lock, self.connect() as db:
            if not db.execute('SELECT 1 FROM songs WHERE id=?', (song_id,)).fetchone(): raise ValueError('Song not found.')
            if value: db.execute('INSERT OR IGNORE INTO song_favourites(song_id) VALUES(?)', (song_id,))
            else: db.execute('DELETE FROM song_favourites WHERE song_id=?', (song_id,))
        return {'favourite': bool(value)}

    def projected(self, song_id):
        with self.lock, self.connect() as db:
            if not db.execute('SELECT 1 FROM songs WHERE id=?', (song_id,)).fetchone(): return
            db.execute('''INSERT INTO song_recent(song_id,last_projected,projection_count) VALUES(?,CURRENT_TIMESTAMP,1)
                ON CONFLICT(song_id) DO UPDATE SET last_projected=CURRENT_TIMESTAMP,projection_count=projection_count+1''', (song_id,))

    def save(self, data, song_id=None):
        title = str(data.get('title') or '').strip()
        language = data.get('language')
        raw = data.get('stanzas')
        if not title or len(title)>300: raise ValueError('Enter a song title (up to 300 characters).')
        if language not in LANGUAGES: raise ValueError('Choose a language.')
        if not isinstance(raw,list) or not raw or len(raw)>200: raise ValueError('Add at least one stanza.')
        stanzas=[]
        source_url=str(data.get('source_url') or '').strip()
        attribution=str(data.get('attribution') or '').strip()
        import_format=str(data.get('import_format') or '').strip()
        if len(source_url)>2048 or len(attribution)>2000 or len(import_format)>40:
            raise ValueError('Source information is too long.')
        if source_url:
            from .song_import import validate_url
            source_url=validate_url(source_url)
        for item in raw:
            if not isinstance(item,dict) or not isinstance(item.get('lyrics'),str): raise ValueError('Invalid stanza.')
            lyrics='\n'.join(line.strip() for line in item['lyrics'].replace('\r\n','\n').replace('\r','\n').strip().split('\n')).strip()
            if not lyrics or len(lyrics)>10000: raise ValueError('Each stanza needs lyrics (up to 10,000 characters).')
            kind=item.get('stanza_type','Unlabelled stanza')
            if kind not in TYPES: raise ValueError('Invalid stanza label.')
            stanzas.append((lyrics,kind))
        with self.lock, self.connect() as db:
            old_transliterations = {}
            if song_id:
                if 'base_stanzas' in data:
                    current = self.get(song_id)
                    if (current['stanzas'] != data['base_stanzas'] or
                            current['title'] != data.get('base_title') or
                            current['language'] != data.get('base_language')):
                        raise ValueError('Song changed on another device. Copy your edits before reopening it.')
                old=db.execute('SELECT id FROM songs WHERE id=?',(song_id,)).fetchone()
                if not old: raise ValueError('Song not found.')
                for previous in db.execute('SELECT lyrics,transliteration FROM stanzas WHERE song_id=? ORDER BY sort_order',(song_id,)):
                    old_transliterations.setdefault(previous['lyrics'], []).append(previous['transliteration'])
                if self.fts:
                    db.executemany('DELETE FROM song_search_fts WHERE rowid=?',
                        db.execute('SELECT id FROM song_search_docs WHERE song_id=?', (song_id,)).fetchall())
                db.execute('''UPDATE songs SET title=?,language=?,original_lyrics=?,
                    source_url=CASE WHEN ?='' THEN source_url ELSE ? END,
                    attribution=CASE WHEN ?='' THEN attribution ELSE ? END,
                    import_format=CASE WHEN ?='' THEN import_format ELSE ? END,
                    updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                    (title,language,'\n\n'.join(x[0] for x in stanzas),source_url,source_url,
                     attribution,attribution,import_format,import_format,song_id))
                db.execute('DELETE FROM stanzas WHERE song_id=?',(song_id,))
            else:
                dupe=db.execute('SELECT id FROM songs WHERE title=? COLLATE NOCASE AND original_lyrics=?',
                                (title,'\n\n'.join(x[0] for x in stanzas))).fetchone()
                if dupe and data.get('reuse_exact') is True:
                    return self.get(dupe['id'])
                if dupe and not data.get('allow_duplicate'): raise ValueError('This song already exists.')
                song_id=db.execute('''INSERT INTO songs(title,language,original_lyrics,source_url,attribution,import_format)
                    VALUES(?,?,?,?,?,?)''',
                    (title,language,'\n\n'.join(x[0] for x in stanzas),source_url,attribution,import_format)).lastrowid
            kept_transliterations = []
            for i,(lyrics,kind) in enumerate(stanzas):
                previous = old_transliterations.get(lyrics, [])
                transliteration = previous.pop(0) if previous else ''
                kept_transliterations.append(transliteration)
                db.execute('INSERT INTO stanzas(song_id,stanza_number,stanza_type,lyrics,transliteration,sort_order) VALUES(?,?,?,?,?,?)',
                           (song_id,i+1,kind,lyrics,transliteration,i))
            db.execute('UPDATE songs SET transliteration=? WHERE id=?',
                       ('\n\n'.join(kept_transliterations),song_id))
            self._index_song(db, song_id)
        return self.get(song_id)

    def delete(self, song_id):
        with self.lock, self.connect() as db:
            row = db.execute('SELECT source,source_id FROM songs WHERE id=?',(song_id,)).fetchone()
            if not row: raise ValueError('Song not found.')
            if row['source_id']:
                db.execute('INSERT OR IGNORE INTO deleted_imports(source,source_id) VALUES(?,?)',
                           (row['source'],row['source_id']))
            if self.fts:
                db.executemany('DELETE FROM song_search_fts WHERE rowid=?',
                    db.execute('SELECT id FROM song_search_docs WHERE song_id=?', (song_id,)).fetchall())
            db.execute('DELETE FROM songs WHERE id=?',(song_id,))

    def duplicates(self, title, stanzas, exclude_id=None):
        title = normal(str(title or ''))
        lyrics = normal('\n'.join(x.get('lyrics','') for x in stanzas if isinstance(x,dict)))
        roman = normal(romanize(title))
        with self.connect() as db:
            rows = db.execute('''SELECT DISTINCT s.id,s.title,s.language,s.original_lyrics FROM songs s
                JOIN song_search_docs d ON d.song_id=s.id WHERE s.id!=? AND
                (d.search_text LIKE ? OR d.roman_title LIKE ? OR d.lyrics LIKE ?) LIMIT 80''',
                (exclude_id or -1,'%'+title[:50]+'%', '%'+roman[:50]+'%', '%'+lyrics[:35]+'%')).fetchall()
        from .song_search import similarity
        return [dict(id=r['id'],title=r['title'],language=r['language']) for r in rows
                if normal(r['title']) == title or normal(romanize(r['title'])) == roman
                or (lyrics and similarity(lyrics, normal(r['original_lyrics'])) > .92)]

    def bulk_duplicates(self, records):
        if not isinstance(records,list) or len(records)>12000: raise ValueError('Too many songs to review.')
        by_title={};by_roman={};by_lyrics={}
        with self.connect() as db:
            for row in db.execute('SELECT id,title,original_lyrics FROM songs'):
                by_title.setdefault(normal(row['title']),row['id'])
                by_roman.setdefault(phonetic(row['title']),row['id'])
                by_lyrics.setdefault(normal(row['original_lyrics']),row['id'])
        results=[]
        for record in records:
            if not isinstance(record,dict): results.append(None);continue
            title=str(record.get('title') or '')
            stanzas=record.get('stanzas') or []
            lyrics=normal('\n\n'.join(x.get('lyrics','') for x in stanzas if isinstance(x,dict)))
            results.append(by_title.get(normal(title)) or by_roman.get(phonetic(title)) or (by_lyrics.get(lyrics) if lyrics else None))
        return results
