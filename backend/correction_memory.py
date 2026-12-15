"""Local, explicit correction examples. Does not retrain speech model weights."""
import json
import sqlite3
import threading
import uuid
import wave
from pathlib import Path

from .reference_parser import Reference, tokenize


class CorrectionMemory:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.lock = threading.Lock()

    def connect(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.directory / 'examples.sqlite3')
        db.execute('CREATE TABLE IF NOT EXISTS examples '
                   '(id TEXT PRIMARY KEY, transcript TEXT, normalized TEXT, language TEXT, '
                   'book TEXT, chapter INTEGER, verse INTEGER, audio TEXT, '
                   'created_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        return db

    def save(self, transcript, audio, language, reference):
        if not transcript.strip() or not audio:
            raise ValueError('Record a spoken reference before saving a correction.')
        key = uuid.uuid4().hex
        with self.lock, self.connect() as db:
            filename = key + '.wav'
            path = self.directory / filename
            try:
                with wave.open(str(path), 'wb') as output:
                    output.setnchannels(1)
                    output.setsampwidth(2)
                    output.setframerate(16000)
                    output.writeframes(audio)
                db.execute('INSERT INTO examples '
                           '(id, transcript, normalized, language, book, chapter, verse, audio) '
                           'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                           (key, transcript, json.dumps(tokenize(transcript)), language,
                            reference.book, reference.chapter, reference.verse, filename))
            except Exception:
                path.unlink(missing_ok=True)
                raise
        return key

    def recall(self, transcript, language):
        if not transcript.strip() or not (self.directory / 'examples.sqlite3').exists():
            return None
        with self.lock, self.connect() as db:
            rows = db.execute('SELECT DISTINCT book, chapter, verse FROM examples '
                              'WHERE normalized = ? AND language = ?',
                              (json.dumps(tokenize(transcript)), language)).fetchall()
        # Conflicting corrections require review; never pick an arbitrary verse.
        return Reference(*rows[0]) if len(rows) == 1 else None

    def examples(self):
        if not (self.directory / 'examples.sqlite3').exists():
            return []
        with self.lock, self.connect() as db:
            rows = db.execute('SELECT transcript, book, chapter, verse, COUNT(*) FROM examples '
                              'GROUP BY normalized, language, book, chapter, verse '
                              'ORDER BY MAX(created_at) DESC LIMIT 50').fetchall()
        return [dict(transcript=text, reference=f'{book} {chapter}:{verse}', recordings=count)
                for text, book, chapter, verse, count in rows]
