"""Local browser interface for the existing offline recognition pipeline."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import uuid
import time
from .correction_memory import CorrectionMemory

from .bible_store import BibleStore
from .reference_parser import Reference, ReferenceSession, tokenize, MARKERS, CHAPTER_WORDS, VERSE_WORDS, number_at
from .vocabulary import BIBLE_BOOKS

ROOT = Path(__file__).resolve().parent.parent


class Application:
    def __init__(self, language='auto', correction_directory=None, *, tamil_model=None):
        self.stores = {lang: BibleStore(lang) for lang in ('en', 'ta')}
        self.language = language
        self.tamil_model = tamil_model
        self.projection = None
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.worker = None
        self.engine = self.recovery = self.tamil = None
        self.memory = CorrectionMemory(correction_directory or Path.home() / '.church-view' / 'corrections')
        self.last_sample = None
        self.book_context = None
        self.state = dict(revision=0, status='idle', message='Ready when you are.',
                          book=None, chapter=None, verse=None, texts={}, level=0,
                          sample_id=None, transcript='', auto_live=False, translation='ta')

    def capture_sample(self, audio, transcript):
        with self.lock:
            sample_id = uuid.uuid4().hex
            self.last_sample = (sample_id, audio, transcript, self.language)
            self.update(sample_id=sample_id, transcript=transcript, detected_book=None)

    def correct(self, sample_id, book, chapter, verse):
        # Bind the correction to the exact displayed recording, not a later chunk.
        with self.lock:
            if not self.last_sample or self.last_sample[0] != sample_id:
                raise ValueError('Recording changed. Pause listening and correct the latest recording.')
            reference = Reference(book, chapter, verse)
            if type(chapter) is not int or type(verse) is not int:
                raise ValueError('Choose both chapter and verse.')
            for store in self.stores.values():
                store.lookup(reference)
            _, audio, transcript, language = self.last_sample
            self.memory.save(transcript, audio, language, reference)
            self.select(book, chapter, verse, 'Correction saved. Matching transcripts will show a remembered suggestion.')

    def update(self, **values):
        with self.lock:
            self.state.update(values)
            self.state['revision'] += 1

    def snapshot(self):
        with self.lock:
            return dict(self.state, saved_examples=self.memory.examples(),
                        live=self.projection and self.projection['title'])

    def _project_selection(self):
        """Called with the lock held after validating a complete selection."""
        book, chapter, verse = (self.state[k] for k in ('book', 'chapter', 'verse'))
        language = self.state['translation']
        name = book if language == 'en' else BIBLE_BOOKS[book]
        languages = ('ta', 'en') if language == 'both' else (language,)
        self.projection = dict(title=f'{name} {chapter}:{verse}', language=languages[0],
                               texts={lang: self.state['texts'][lang] for lang in languages})

    def set_mode(self, automatic, language):
        if type(automatic) is not bool or language not in ('ta', 'en', 'both'):
            raise ValueError('Invalid presentation mode or language.')
        # Arming the switch never sends a stale or unconfirmed preview.
        with self.lock:
            changed = language != self.state['translation']
            if changed and self.state['texts'] and language not in self.state['texts'] and len(self.state['texts']) < 2:
                self.select(self.state['book'], self.state['chapter'])
            self.update(auto_live=automatic, translation=language)

    def choose(self, book, chapter, verse):
        with self.lock:
            self.select(book, chapter, verse)
            if verse is not None:
                self._project_selection()

    def blank(self):
        with self.lock:
            self.projection = None
            self.update(auto_live=False)

    def catalog(self):
        return [dict(name=name, tamil=BIBLE_BOOKS[name], chapters=[len(c) for c in book['chapters']],
                     tamil_chapters=[len(c) for c in self.stores['ta'].books[name]['chapters']])
                for name, book in self.stores['en'].books.items()]

    def select(self, book, chapter=None, verse=None, message='Selected manually.'):
        if book not in BIBLE_BOOKS:
            raise ValueError('Choose a valid book.')
        chapters = self.stores['en'].books[book]['chapters']
        if chapter is not None and (type(chapter) is not int or not 1 <= chapter <= len(chapters)):
            raise ValueError('Choose a valid chapter.')
        texts = {}
        if verse is not None:
            if chapter is None or type(verse) is not int:
                raise ValueError('Choose a chapter and valid verse.')
            ref = Reference(book, chapter, verse)
            for lang, store in self.stores.items():
                if self.state['translation'] in (lang, 'both') or 1 <= verse <= len(store.books[book]['chapters'][chapter - 1]):
                    texts[lang] = store.lookup(ref)[0][1]
        self.update(book=book, chapter=chapter, verse=verse, texts=texts, message=message)

    def apply_event(self, event, *, allow_live=True):
        if event is None:
            return
        if event.key[0] == 'references':
            ref = event.key[1][0]
            with self.lock:
                try:
                    self.select(ref.book, ref.chapter, ref.verse, 'Recognized reference · check the selection.')
                except ValueError:
                    self.update(message='Reference unavailable in this translation.')
                    return
                if (allow_live and self.state['auto_live'] and len(event.key[1]) == 1 and ref.end_verse is None
                        and event.priority >= 3):
                    self._project_selection()
        elif event.key[0] == 'book':
            _, book, chapter, verse, _ = event.key
            try:
                self.select(book, chapter, verse, event.text)
            except ValueError:
                self.select(book, message='Numbers unclear. Please repeat the chapter and verse.')
        else:
            self.update(message=event.text)

    def show_book(self, book, confidence):
        """Publish the acoustic book immediately, before number recovery."""
        with self.lock:
            self.update(detected_book=book, book_confidence=confidence)
            if self.state['book'] != book:
                self.select(book, message='Book recognized. Listening for chapter and verse.')

    def contextual_book(self, candidate, confidence, now=None):
        """Keep the book stable while its chapter and verse are being spoken."""
        now = time.monotonic() if now is None else now
        with self.lock:
            if self.book_context and now - self.book_context[2] <= 15:
                book, previous_confidence, _ = self.book_context
                return book, previous_confidence
            self.book_context = (candidate, confidence, now) if candidate else None
            return candidate, confidence

    def continue_numbers(self, session, transcript):
        from .recognition_display import DisplayEvent
        from .recognition_preview import recovered_book_preview

        words = tokenize(transcript)
        i = 0
        while i < len(words):
            if words[i] in MARKERS:
                i += 1
                continue
            number = number_at(words, i)
            if number is None:
                session.pending = ''
                return None
            i = number[1]
        if not words:
            return None
        refs = session.feed(transcript)
        if refs:
            try:
                for ref in refs:
                    self.stores['en'].lookup(ref)
            except ValueError:
                return None
            return DisplayEvent(str(refs[0]), ('references', tuple(refs)), 3, refs[0].book)
        partial = recovered_book_preview(session.pending, self.stores['en'])
        if partial and partial.chapter is not None and partial.verse is None:
            if 1 <= partial.chapter <= len(self.stores['en'].books[partial.book]['chapters']):
                return DisplayEvent('Chapter recognized. Listening for the verse.',
                                    ('book', partial.book, partial.chapter, None, None), 2, partial.book)
        return None

    def start(self):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.stop.clear()
            self.book_context = None
            self.update(status='loading', message='Loading local speech models…')
            self.worker = threading.Thread(target=self.listen, daemon=True)
            self.worker.start()

    def pause(self):
        with self.lock:
            self.stop.set()
            if self.worker and self.worker.is_alive() and self.state['status'] in ('loading', 'listening'):
                self.update(status='stopping', message='Stopping microphone…')

    def listen(self):
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        try:
            import numpy as np
            from .number_recovery import NumberRecovery
            from .speech_engine import SpeechEngine, TamilIndicConformer
            from .audio_stream import microphone_segments, Segmenter
            from .reference_detection import Interpretation, LiveReferenceDetector
            from .recognition_display import DisplayEvent, DisplayState, present
            from .recognition_preview import recovered_book_preview
            if self.tamil_model is not None:
                if self.tamil is None:
                    self.tamil = NumberRecovery(TamilIndicConformer(self.tamil_model), self.stores['en'])
            elif self.engine is None:
                from .keyword_engine import KeywordEngine
                self.engine = KeywordEngine(self.language, threads=4)
                model_dir = Path.home() / '.church-view' / 'models' / 'indicconformer-ta'
                if self.language in ('ta', 'auto') and all(
                    (model_dir / filename).is_file() for filename in ('model.int8.onnx', 'tokens.txt')
                ):
                    self.tamil = NumberRecovery(TamilIndicConformer(model_dir), self.stores['en'])
                try:
                    self.recovery = NumberRecovery(SpeechEngine('small', self.language, offline=True), self.stores['en'])
                except (OSError, ValueError, RuntimeError):
                    self.recovery = None
            if self.tamil:
                self.tamil.reset()
            continuation = ReferenceSession()
            last_reference_time = float('-inf')
            detector = LiveReferenceDetector(self.stores['en'])
            display = DisplayState()
            if self.recovery:
                self.recovery.reset()
            if self.stop.is_set():
                return
            self.update(status='listening', message='Say a book, chapter and verse.' +
                        (' Number recovery unavailable; using CTC.' if self.recovery is None else ''))
            stream = microphone_segments(stop=self.stop,
                segmenter=Segmenter(silence_ms=750, max_speech_ms=6000, overlap_ms=900))
            try:
                for kind, data in stream:
                    if kind in ('warning', 'audio_reset'):
                        self.book_context = None
                        detector.reset()
                        display.reset()
                        last_reference_time = float('-inf')
                        continuation.pending = ''
                        if self.tamil:
                            self.tamil.reset()
                        if self.recovery:
                            self.recovery.reset()
                        self.update(message='Audio interrupted. Please repeat the reference.')
                        if kind == 'warning':
                            continue
                    began = time.perf_counter()
                    audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768
                    result = Interpretation()
                    matches, models = [], []
                    transcript = ''
                    if self.tamil:
                        result = self.tamil.recover(audio, result, matches)
                        transcript = self.tamil.last_diagnostics.get('decoded', '')
                    # Continue the book actually shown to the operator, even
                    # when another recognizer supplied that book.
                    continuation_event = None
                    if not continuation.pending and time.monotonic() - last_reference_time <= continuation.timeout:
                        labels = set(tokenize(transcript))
                        if (self.state['book'] and self.state['verse'] is not None
                                and labels & CHAPTER_WORDS and labels & VERSE_WORDS):
                            continuation.feed(self.state['book'])
                    if continuation.pending and transcript and not result.references and not result.message:
                        continuation_event = self.continue_numbers(continuation, transcript)
                    if self.tamil and self.tamil.session.pending and not continuation_event:
                        partial = recovered_book_preview(self.tamil.session.pending, detector.store)
                        if partial and partial.verse is None:
                            continuation_event = DisplayEvent(
                                'Book recognized. Listening for chapter and verse.',
                                ('book', partial.book, partial.chapter, None, None), 2, partial.book)
                    if self.engine is not None and continuation_event is None and not result.references and not result.message:
                        matches = self.engine.detect(audio, debug=True, suggest=False)
                        models = self.engine.last_diagnostics['models']
                        result = detector.feed(models, matches)
                        if self.recovery:
                            result = self.recovery.recover(audio, result, matches, has_speech=bool(models))
                            transcript = transcript or self.recovery.last_diagnostics.get('decoded', '')
                    elif self.recovery:
                        self.recovery.reset()
                    if result.references or result.message:
                        detector.reset()
                        if self.tamil:
                            self.tamil.reset()
                    event = continuation_event or present(result, matches, models, detector.store,
                                    recovery=self.recovery.last_diagnostics if self.recovery else None)
                    if not transcript:
                        transcript = next((m.get('decoded', '') for m in models if m.get('decoded')), '')
                    if self.stop.is_set():
                        continue
                    self.capture_sample(bytes(data), transcript)
                    remembered = self.memory.recall(transcript, self.language)
                    self.update(memory_status=(
                        f'Matched saved example: {remembered}' if remembered else
                        ''))
                    # Saved examples remain visible as suggestions in the controls;
                    # they cannot switch scripture during ordinary sermon speech.
                    if not self.stop.is_set() and display.emit(event):
                        self.apply_event(event, allow_live=not result.message)
                        last_reference_time = time.monotonic() if event.key[0] == 'references' else float('-inf')
                        if event.key[0] == 'book' and event.priority >= 2 and self.state['verse'] is None:
                            chapter = self.state['chapter']
                            pending = event.book if chapter is None else f'{event.book} {chapter}'
                            continuation.feed(pending)
                        else:
                            continuation.pending = ''
                        self.update(detected_book=event.book)
                        # Once the full reference is selected, the next spoken
                        # reference may name a different book.
                        self.book_context = None
                    self.update(processing=False, recognition_ms=round((time.perf_counter() - began) * 1000))
            finally:
                stream.close()
        except Exception as exc:
            self.update(status='error', message=f'Microphone/recognition error: {exc}')
        finally:
            if self.state['status'] != 'error':
                self.update(status='idle', message='Listening paused.', level=0, processing=False)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, app, **kwargs):
        self.app = app
        super().__init__(*args, directory=str(ROOT / 'frontend'), **kwargs)

    def log_message(self, *args):
        pass

    def respond(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/api/projection':
            with self.app.lock:
                projection = self.app.projection
            self.respond(projection)
        elif self.path == '/api/state':
            self.respond(self.app.snapshot())
        elif self.path == '/api/books':
            self.respond(self.app.catalog())
        else:
            super().do_GET()

    def do_POST(self):
        # Only same-origin browser requests may control the local microphone.
        if self.headers.get('Origin') not in (None, f"http://{self.headers.get('Host')}"):
            self.respond({'error': 'Origin not allowed.'}, 403)
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 <= length <= 4096:
                raise ValueError('Request too large.')
            data = json.loads(self.rfile.read(length) or b'{}')
            if not isinstance(data, dict):
                raise ValueError('Expected an object.')
            if self.path == '/api/start':
                self.app.start()
            elif self.path == '/api/mode':
                self.app.set_mode(data.get('automatic'), data.get('language'))
            elif self.path == '/api/blank':
                self.app.blank()
            elif self.path == '/api/stop':
                self.app.pause()
            elif self.path == '/api/select':
                select = self.app.select if data.get('preview_only') else self.app.choose
                select(data.get('book'), data.get('chapter'), data.get('verse'))
            elif self.path == '/api/correct':
                self.app.correct(data.get('sample_id'), data.get('book'), data.get('chapter'), data.get('verse'))
            else:
                self.respond({'error': 'Not found'}, 404)
                return
            self.respond(self.app.snapshot())
        except (ValueError, TypeError) as exc:
            self.respond({'error': str(exc)}, 400)
        except OSError:
            self.respond({'error': 'Unable to save the recording. Check local storage permissions and free space.'}, 500)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--language', choices=['auto', 'ta', 'en'], default='auto')
    args = parser.parse_args()
    app = Application(args.language)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), partial(Handler, app=app))
    print(f'Church View: http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop.set()
        server.server_close()


if __name__ == '__main__':
    main()
