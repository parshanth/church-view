"""Local browser interface for the existing offline recognition pipeline."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import uuid
import time
from .correction_memory import CorrectionMemory

from .bible_store import BibleStore
from .song_store import SongStore
from .song_import import suggest_song, read_import, validate_url
from .reference_parser import (Reference, ReferenceSession, tokenize, MARKERS, CHAPTER_WORDS,
                               VERSE_WORDS, book_at, number_at, number_word_value)
from .vocabulary import BIBLE_BOOKS

ROOT = Path(__file__).resolve().parent.parent
IMAGE_TYPES = {'image/jpeg': ('jpg', b'\xff\xd8\xff'), 'image/png': ('png', b'\x89PNG\r\n\x1a\n'),
               'image/webp': ('webp', b'RIFF')}
VIDEO_TYPES = {'video/mp4': ('mp4', b'\x00\x00\x00'), 'video/webm': ('webm', b'\x1a\x45\xdf\xa3')}
MEDIA_TYPES = {**IMAGE_TYPES, **VIDEO_TYPES}


def song_slides(lyrics):
    """Split for legibility without altering stored stanza text."""
    lines = []
    for line in lyrics.splitlines():
        words = line.split(' ')
        current = ''
        for word in words:
            if current and len(current) + len(word) + 1 > 42:
                lines.append(current); current = word
            else: current = (current + ' ' + word).strip()
        lines.append(current)
    return ['\n'.join(lines[i:i+5]) for i in range(0, len(lines), 5)] or ['']



class Application:
    def __init__(self, language='auto', correction_directory=None, *, tamil_model=None, background_directory=None, song_database=None, song_source=None):
        self.stores = {lang: BibleStore(lang) for lang in ('en', 'ta')}
        self.language = language
        self.tamil_model = tamil_model
        trained = ROOT / 'training' / 'checkpoints' / 'tamil-experiment-1' / 'epoch-3'
        original = Path.home() / '.church-view/models/indicconformer-ta'
        if tamil_model:
            if (Path(tamil_model) / 'config.json').is_file():
                trained = Path(tamil_model)
            else:
                original = Path(tamil_model)
        self.model_options = {'original': original}
        if (trained / 'config.json').is_file() and (trained / 'model.safetensors').is_file():
            self.model_options['trained'] = trained
        self.tamil_fallback = None
        self.switching = False
        self.projection = None
        self.songs = SongStore(song_database, song_source) if song_source is not None else SongStore(song_database)
        self.temporary_songs = {}
        self.next_temporary_id = -1
        self.song_live = None
        self.live_song_snapshot = None
        self.screen_black = True
        self.recent_verses = []
        self.projector_open = False
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.worker = None
        self.engine = self.recovery = self.tamil = None
        self.memory = CorrectionMemory(correction_directory or Path.home() / '.church-view' / 'corrections')
        self.background_directory = Path(background_directory or ROOT / 'media')
        self.background_selection = self.background_directory / 'selected.json'
        self.theme_selection = self.background_directory / 'theme.json'
        self.theme_color = '#1e6b4d'
        try:
            saved_theme = json.loads(self.theme_selection.read_text())
            if isinstance(saved_theme, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', saved_theme):
                self.theme_color = saved_theme.lower()
        except (OSError, ValueError):
            pass
        try:
            selected = json.loads(self.background_selection.read_text())
        except (OSError, ValueError):
            selected = None
        media = self.background_media()
        self.background_image = self.background_directory / selected if selected in media else None
        if self.background_image is None and not self.background_selection.is_file():
            self.background_image = next((self.background_directory / name for name in media
                if name.startswith('background.')), None)
        self.last_sample = None
        self.book_context = None
        self.state = dict(revision=0, status='idle', message='Ready when you are.',
                          book=None, chapter=None, verse=None, texts={}, level=0,
                          sample_id=None, transcript='', translation='ta',
                          model='trained' if tamil_model and (Path(tamil_model) / 'config.json').is_file() else 'original')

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
            return dict(self.state, models=list(self.model_options), saved_examples=self.memory.examples(),
                        live=self.projection and self.projection['title'],
                        song_live=self.song_live,
                        song_projection=self.projection if self.song_live else None,
                        screen_black=self.screen_black,
                        projector_open=self.projector_open,
                        recent_verses=list(self.recent_verses),
                        theme_color=self.theme_color,
                        background=self.background_url(),
                        backgrounds=[dict(id=name, url=self.image_url(name), type=self.media_type(name),
                            selected=self.background_image is not None and self.background_image.name == name)
                            for name in self.background_media()])

    def background_media(self):
        return sorted(path.name for path in self.background_directory.glob('*')
                      if path.is_file() and path.suffix in ('.jpg', '.png', '.webp', '.mp4', '.webm'))

    def media_type(self, name):
        return next(kind for kind, (ext, _) in MEDIA_TYPES.items() if name.endswith('.' + ext))

    def image_url(self, name):
        return f'/api/background/{name}?v={(self.background_directory / name).stat().st_mtime_ns}'

    def background_url(self):
        if self.background_image and self.background_image.is_file():
            return self.image_url(self.background_image.name)
        return None

    def set_background(self, content_type, body):
        media = MEDIA_TYPES.get(content_type)
        if not media or not body.startswith(media[1]) or (media[0] == 'webp' and body[8:12] != b'WEBP') or (media[0] == 'mp4' and body[4:8] != b'ftyp'):
            raise ValueError('Choose a JPEG, PNG, WebP, MP4, or WebM file.')
        self.background_directory.mkdir(parents=True, exist_ok=True)
        target = self.background_directory / f'{uuid.uuid4().hex}.{media[0]}'
        temporary = self.background_directory / f'upload-{uuid.uuid4().hex}.tmp'
        try:
            temporary.write_bytes(body)
            with self.lock:
                temporary.replace(target)
                self.background_image = target
                self.background_selection.write_text(json.dumps(target.name))
                self.update()
        finally:
            temporary.unlink(missing_ok=True)

    def select_background(self, name):
        with self.lock:
            if name not in self.background_media():
                raise ValueError('Background no longer exists.')
            self.background_selection.write_text(json.dumps(name))
            self.background_image = self.background_directory / name
            self.update()

    def clear_background(self):
        with self.lock:
            if self.background_image:
                self.background_image = None
                self.background_selection.write_text('null')
                self.update()

    def set_theme_color(self, color):
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise ValueError('Choose a valid color.')
        self.theme_color = color.lower()
        self.background_directory.mkdir(parents=True, exist_ok=True)
        self.theme_selection.write_text(json.dumps(self.theme_color))
        self.update()

    def _project_selection(self):
        """Called with the lock held after validating a complete selection."""
        book, chapter, verse = (self.state[k] for k in ('book', 'chapter', 'verse'))
        language = self.state['translation']
        name = book if language == 'en' else BIBLE_BOOKS[book]
        languages = ('ta', 'en') if language == 'both' else (language,)
        if hasattr(self, 'media_module'):
            self.media_module.remember()
        self.projection = dict(title=f'{name} {chapter}:{verse}', language=languages[0],
                               texts={lang: self.state['texts'][lang] for lang in languages})
        self.song_live = None
        self.screen_black = False

    def set_mode(self, language):
        if language not in ('ta', 'en', 'both'):
            raise ValueError('Invalid presentation language.')
        with self.lock:
            changed = language != self.state['translation']
            if changed and self.state['texts'] and language not in self.state['texts'] and len(self.state['texts']) < 2:
                self.select(self.state['book'], self.state['chapter'])
            self.update(translation=language)
            if changed and self.projection and not self.song_live and not self.screen_black and self.state['verse']:
                self._project_selection()

    def choose(self, book, chapter, verse):
        with self.lock:
            self.select(book, chapter, verse)

    def go_live(self):
        with self.lock:
            if not self.state['book'] or not self.state['chapter'] or not self.state['verse']:
                raise ValueError('Choose a complete verse before going live.')
            self._project_selection()
            self.update()

    def blank(self):
        with self.lock:
            if hasattr(self, 'media_module'):
                self.media_module.remember()
            self.projection = None
            self.song_live = None
            self.screen_black = True
            self.update()

    def project_song(self, song_id, stanza_number, slide_number=0, *, snapshot=False):
        song = self.live_song_snapshot if snapshot else self.get_song(song_id)
        stanzas = song['stanzas']
        if type(stanza_number) is not int or not 1 <= stanza_number <= len(stanzas):
            raise ValueError('Choose a valid stanza.')
        stanza = stanzas[stanza_number-1]
        slides = song_slides(stanza['lyrics'])
        if type(slide_number) is not int or not 0 <= slide_number < len(slides):
            raise ValueError('Choose a valid slide.')
        with self.lock:
            if hasattr(self, 'media_module'):
                self.media_module.remember()
            self.projection = dict(title=song['title'], language='ta' if song['language']=='Tamil' else 'en',
                                   texts={'ta' if song['language']=='Tamil' else 'en': slides[slide_number]},
                                   kind='song', stanza_number=stanza_number, slide_number=slide_number,
                                   slide_count=len(slides))
            self.song_live = dict(song_id=song_id, title=song['title'], stanza_number=stanza_number,
                                  stanza_count=len(stanzas), slide_number=slide_number,
                                  slide_count=len(slides))
            self.live_song_snapshot = song
            self.screen_black = False
            if song_id > 0: self.songs.projected(song_id)
            self.update()

    def get_song(self, song_id):
        if type(song_id) is not int: raise ValueError('Song not found.')
        if song_id < 0:
            with self.lock:
                song = self.temporary_songs.get(song_id)
            if not song: raise ValueError('Temporary song not found.')
            return song
        return self.songs.get(song_id)

    def create_temporary_song(self, data):
        title = str(data.get('title') or '').strip()[:300]
        language = data.get('language')
        stanzas = data.get('stanzas')
        if not title or language not in ('Tamil','English','Mixed','Other') or not isinstance(stanzas,list) or not stanzas or len(stanzas)>200:
            raise ValueError('Enter a title and at least one stanza.')
        prepared=[]
        for index, stanza in enumerate(stanzas):
            if not isinstance(stanza,dict) or not isinstance(stanza.get('lyrics'),str) or not stanza['lyrics'].strip() or len(stanza['lyrics'])>10000:
                raise ValueError('Each temporary stanza needs lyrics.')
            kind=stanza.get('stanza_type','Unlabelled stanza')
            if kind not in ('Verse','Chorus','Bridge','Pallavi','Saranam','Unlabelled stanza'):
                raise ValueError('Invalid stanza label.')
            prepared.append(dict(stanza_number=index+1,sort_order=index,lyrics=stanza['lyrics'].strip(),stanza_type=kind))
        with self.lock:
            song_id=self.next_temporary_id;self.next_temporary_id-=1
            song=dict(id=song_id,title=title,language=language,stanzas=prepared,
                      source_url=str(data.get('source_url') or ''),attribution=str(data.get('attribution') or ''),
                      import_format=str(data.get('import_format') or ''),temporary=True,favourite=False)
            self.temporary_songs[song_id]=song
        return song

    def discard_temporary_song(self, song_id):
        with self.lock:
            self.temporary_songs.pop(song_id,None)

    def step_song(self, step):
        with self.lock:
            live = dict(self.song_live) if self.song_live else None
        if not live: raise ValueError('No song is projected.')
        song = self.live_song_snapshot
        stanza, slide = live['stanza_number'], live['slide_number'] + step
        if slide >= live['slide_count']: stanza += 1; slide = 0
        elif slide < 0: stanza -= 1; slide = len(song_slides(song['stanzas'][stanza-1]['lyrics']))-1 if stanza >= 1 else 0
        if 1 <= stanza <= len(song['stanzas']):
            if stanza != live['stanza_number'] and step > 0: slide = 0
            self.project_song(live['song_id'], stanza, slide, snapshot=True)

    def step_song_stanza(self, step):
        if type(step) is not int or step not in (-1, 1):
            raise ValueError('Choose previous or next stanza.')
        with self.lock:
            live = dict(self.song_live) if self.song_live else None
        if not live:
            raise ValueError('No song is projected.')
        target = live['stanza_number'] + step
        if 1 <= target <= live['stanza_count']:
            self.project_song(live['song_id'], target, 0, snapshot=True)

    def clear_lyrics(self):
        with self.lock:
            if hasattr(self, 'media_module'):
                self.media_module.remember()
            self.projection = None
            self.song_live = None
            self.screen_black = False
            self.update()

    def toggle_black(self):
        with self.lock:
            if not self.screen_black and (self.projection or {}).get('kind') == 'media_video' and hasattr(self, 'media_module'):
                self.media_module.playback({'playing': False})
            self.screen_black = not self.screen_black
            self.update()

    def set_model(self, model):
        if model not in self.model_options:
            raise ValueError('That recognition model is unavailable.')
        with self.lock:
            if self.switching:
                raise ValueError('A model change is already in progress.')
            if model == self.state['model']:
                return
            self.switching = True
            worker = self.worker
            resume = self.state['status'] in ('loading', 'listening')
            self.pause()
        try:
            if worker and worker.is_alive():
                worker.join(timeout=10)
                if worker.is_alive():
                    raise ValueError('The listener is still stopping. Please retry.')
            with self.lock:
                self.tamil = self.tamil_fallback = None
                self.tamil_model = self.model_options[model]
                self.last_sample = None
                self.update(model=model, status='idle', message='Model selected.',
                            sample_id=None, transcript='', detected_book=None)
        finally:
            with self.lock:
                self.switching = False
        if resume:
            self.start()

    def catalog(self):
        return [dict(name=name, tamil=BIBLE_BOOKS[name], chapters=[len(c) for c in book['chapters']],
                     tamil_chapters=[len(c) for c in self.stores['ta'].books[name]['chapters']])
                for name, book in self.stores['en'].books.items()]

    def select(self, book, chapter=None, verse=None, message='Selected manually.', *, project_if_live=True):
        with self.lock:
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
            if verse is not None:
                item = {'book': book, 'chapter': chapter, 'verse': verse}
                self.recent_verses = [item] + [x for x in self.recent_verses if x != item]
                self.recent_verses = self.recent_verses[:20]
            if verse is not None and project_if_live:
                self._project_selection()

    def apply_event(self, event, *, allow_live=True):
        if event is None:
            return
        if event.key[0] == 'references':
            ref = event.key[1][0]
            with self.lock:
                try:
                    self.select(ref.book, ref.chapter, ref.verse, 'Recognized reference · check the selection.',
                                project_if_live=allow_live)
                except ValueError:
                    self.update(message='Reference unavailable in this translation.')
                    return
        elif event.key[0] == 'book':
            _, book, chapter, verse, _ = event.key
            try:
                self.select(book, chapter, verse, event.text, project_if_live=allow_live)
            except ValueError:
                self.select(book, message='Numbers unclear. Please repeat the chapter and verse.')
        else:
            self.update(message=event.text)

    def show_book(self, book, confidence):
        """Publish the acoustic book immediately, before number recovery."""
        with self.lock:
            self.update(detected_book=book, book_confidence=confidence)
            if self.state['book'] != book:
                self.select(book, message='')

    def book_score(self, book, transcript):
        """Report existing detector evidence, or a labelled transcript comparison."""
        if not book:
            return None
        for model in (self.engine.last_diagnostics.get('models', []) if self.engine else []):
            if model.get('decoded', '') not in transcript:
                continue
            for match in model.get('matches', []):
                if match.get('book') == book:
                    return dict(book=book, score=round(match['similarity'], 1),
                                kind='Detector match', gap=round(match['acoustic_gap'], 2))
        from .corrector import normalize, similarity
        raw = normalize(transcript).split()
        best = None
        for start in range(len(raw)):
            for end in range(start + 1, min(len(raw), start + 4) + 1):
                phrase = ' '.join(raw[start:end])
                tokens = tokenize(phrase)
                found = book_at(tokens, 0) if tokens else None
                if found and found == (book, len(tokens)):
                    score = max(similarity(normalize(phrase), normalize(name))
                                for name in (book, BIBLE_BOOKS[book]))
                    best = max(best or 0, score)
        return (dict(book=book, score=round(best, 1), kind='Transcript similarity', gap=None)
                if best is not None else None)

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
        if not words or not all(w in MARKERS or w.isdigit() or number_word_value(w) is not None
                                or w in ('and', 'hundred') for w in words):
            return None
        # A failed reading in one language must leave the other language a chance.
        attempt = ReferenceSession(session.timeout)
        attempt.pending, attempt.updated = session.pending, session.updated
        refs = attempt.feed(transcript)
        if refs:
            try:
                for ref in refs:
                    self.stores['en'].lookup(ref)
            except ValueError:
                return None
            return DisplayEvent(str(refs[0]), ('references', tuple(refs)), 3, refs[0].book)
        partial = recovered_book_preview(attempt.pending, self.stores['en'])
        if partial and partial.chapter is not None and partial.verse is None:
            if 1 <= partial.chapter <= len(self.stores['en'].books[partial.book]['chapters']):
                return DisplayEvent('Chapter recognized. Listening for the verse.',
                                    ('book', partial.book, partial.chapter, None, None), 2, partial.book)
        return None

    def retry_english_numbers(self, audio, match, text):
        """Re-decode the numbers without the book influencing the CTC output."""
        words = tokenize(text)
        if (match.language != 'en' or match.status != 'accepted' or match.end <= 0 or
                not any(number_at(words, i) for i in range(1, len(words)))):
            return
        # CTC emits the last letter before the sound finishes. Allow four
        # additional 20 ms frames for the end of the name.
        tail = audio[int((match.end + .08) * 16000):]
        if len(tail) < 3200:
            return
        self.engine.detect(tail, debug=True, suggest=False)
        pending = ReferenceSession()
        pending.feed(match.book)
        for model in self.engine.last_diagnostics['models']:
            if model['language'] == 'en':
                retry = model.get('decoded', '')
                event = self.continue_numbers(pending, retry)
                if event and event.key[0] == 'references':
                    return event, text + ' / ' + retry, False

    def mixed_numbers(self, book, transcript):
        """Only a complete numeric suffix may complement a book in the other language."""
        words = tokenize(transcript)
        for i, word in enumerate(words[:5]):
            if book_at(words, i):
                return None
            if word in CHAPTER_WORDS or number_at(words, i):
                pending = ReferenceSession()
                pending.feed(book)
                event = self.continue_numbers(pending, ' '.join(words[i:]))
                if event and event.key[0] == 'references' and len(event.key[1]) == 1:
                    return event
                break

    def acoustic_preview(self, acoustics, continuation, book):
        from .acoustic_preview import book_suggestion, number_suggestion
        from .recognition_display import DisplayEvent

        _, spans, _ = acoustics
        text = ' '.join(w.text for w in spans)
        if not text:
            return
        pending = ReferenceSession()
        start = 0
        candidate = None
        # A newly spoken book starts its own reference even when the previous
        # chapter is still pending. Use the original CTC spans for the numbers.
        for end in range(1, min(4, len(spans)) + 1):
            prefix = tokenize(' '.join(w.text for w in spans[:end]))
            found = book_at(prefix, 0) if prefix else None
            if found and found[1] == len(prefix):
                candidate, start = found[0], end
                break
        if candidate:
            if book and book != candidate:
                return
            pending.feed(candidate)
        elif continuation.pending:
            pending.feed(continuation.pending)
        else:
            guess = book_suggestion(acoustics)
            if not guess or (book and guess['book'] != book):
                return
            candidate = guess['book']
            start = guess['end_word']
            pending.feed(candidate)
        tail = ' '.join(w.text for w in spans[start:])
        event = self.continue_numbers(pending, tail) if tail else None
        if not event or event.key[0] != 'references':
            repaired = number_suggestion(acoustics, start)
            if repaired:
                recovered = self.continue_numbers(pending, repaired)
                if recovered:
                    event = recovered
        if event:
            return event, text, False
        if candidate and not tail:
            return DisplayEvent('',
                                ('book', candidate, None, None, None), 1, candidate), text, False

    def recognize_chunk(self, audio, detector, continuation, last_reference_time):
        from .recognition_display import DisplayEvent, present
        from .recognition_preview import recovered_book_preview
        from .reference_detection import Interpretation

        readings, acoustics = [], []
        partial = None
        mixed_book = None
        digit = None
        now = time.monotonic()
        if now - continuation.updated > continuation.timeout:
            continuation.pending = ''

        def try_numbers(text):
            # Keep an unfinished visible selection available across a preacher's
            # pause. Only numeric speech can fill it, through continue_numbers.
            if not continuation.pending and self.state['book'] and self.state['verse'] is None:
                chapter = self.state['chapter']
                continuation.feed(self.state['book'] + (f' {chapter}' if chapter else ''), now)
            if not continuation.pending and now - last_reference_time <= continuation.timeout:
                labels = set(tokenize(text))
                if (self.state['book'] and self.state['verse'] is not None
                        and labels & CHAPTER_WORDS and labels & VERSE_WORDS):
                    continuation.feed(self.state['book'], now)
            if continuation.pending:
                return self.continue_numbers(continuation, text)

        for decoder in (self.tamil, self.tamil_fallback):
            if decoder is None:
                continue
            decoder.reset()
            result = decoder.recover(audio, Interpretation(), [])
            text = decoder.last_diagnostics.get('decoded', '')
            if not text:
                continue
            readings.append(text)
            if digit and result.references:
                return digit[1]
            if result.references:
                return present(result, [], [], detector.store), text, not result.message
            event = try_numbers(text)
            if event:
                words = tokenize(text)
                value = number_at(words, 0)
                if digit:
                    # A clipped onset can leave only the units of a spoken ten.
                    if value and value[1] == len(words) and value[0] >= 20 and value[0] % 10 == digit[0]:
                        return event, text, False
                    return digit[1]
                if (decoder is self.tamil and self.tamil_fallback and value
                        and value[1] == len(words) and 1 <= value[0] <= 9):
                    digit = value[0], (event, text, True)
                    continue
                return event, text, True
            if digit:
                return digit[1]
            if not result.message:
                acoustics.extend(getattr(decoder.recognizer, 'last_acoustics', {}).values())
                # A book can occur inside a sentence before any numbers arrive.
                words = tokenize(text)
                for i in range(len(words)):
                    found = book_at(words, i)
                    if found:
                        book, size = found
                        self.show_book(book, 'recognized')
                        if partial is None:
                            event = DisplayEvent('',
                                ('book', book, None, None, None), 2, book)
                            partial = event, text, True
                        break
            detail = recovered_book_preview(decoder.session.pending, detector.store)
            if detail and detail.verse is None:
                words = tokenize(text)
                found = book_at(words, 0)
                if not found:
                    continue
                end = found[1]
                if end < len(words) and not (words[end] in MARKERS or number_at(words, end)):
                    # An English number may sound like an unrelated Tamil word.
                    # Require a complete English suffix before using this book.
                    if mixed_book is None:
                        mixed_book = detail.book, text
                    continue
                event = DisplayEvent('',
                                     ('book', detail.book, detail.chapter, None, None), 2, detail.book)
                if partial is None or (partial[0].book == detail.book and detail.chapter is not None):
                    partial = event, text, True
                if end == len(words):
                    return partial

        if digit:
            return digit[1]
        matches, models = [], []
        result = Interpretation()
        if self.engine:
            matches = self.engine.detect(audio, debug=True, suggest=False)
            models = self.engine.last_diagnostics['models']
            detector.reset()
            result = detector.feed(models, matches)
            if not result.message:
                acoustics.extend(getattr(self.engine, 'last_acoustics', {}).values())
            for model in models:
                text = model.get('decoded', '')
                if not text:
                    continue
                if result.references:
                    accepted = {m.book for m in matches if m.status == 'accepted'}
                    allow = not result.message and all(r.book in accepted for r in result.references)
                    return present(result, matches, models, detector.store), text, allow
                event = try_numbers(text)
                if event:
                    return event, text, True
                if (partial or mixed_book) and not matches and model['language'] == 'en':
                    book, heard = (partial[0].book, partial[1]) if partial else mixed_book
                    event = self.mixed_numbers(book, text)
                    if event:
                        return event, heard + ' / ' + text, False
                if len(matches) == 1 and matches[0].language == 'en' and not result.message:
                    match = matches[0]
                    if match.evidence in ('exact_acoustic_keyword', 'name_without_reference_context'):
                        for tamil in readings:
                            event = self.mixed_numbers(match.book, tamil)
                            if event:
                                return event, text + ' / ' + tamil, False
                readings.append(text)
            # The operator wants a named book selected even before numbers.
            if matches and not result.message and not partial:
                event = present(result, matches, models, detector.store)
                if event and event.book:
                    self.show_book(event.book, 'recognized')
                    partial = event, readings[-1], any(m.status == 'accepted' for m in matches)
                    if len(models) == 1 and any(d.get('selected_book') == event.book
                            and d.get('heard_text') == readings[-1] for d in models[0].get('decisions', [])):
                        return partial

        # Score near misses using the acoustic frames already produced above.
        # Never compare the raw scores of different models or project a guess.
        alternatives = []
        if not result.message and not any(m.evidence in ('missing_book_number', 'cross_language_conflict')
                                          for m in matches):
            for frames in acoustics:
                option = self.acoustic_preview(frames, continuation, partial[0].book if partial else None)
                if option:
                    alternatives.append(option)
        # An incomplete reading must not veto a complete acoustic alternative
        # for the same book. Conflicting complete readings remain unresolved.
        completed = [option for option in alternatives if option[0].key[0] == 'references']
        candidates = completed or alternatives
        if candidates and len({option[0].key for option in candidates}) == 1:
            best = candidates[0]
            if not partial or best[0].key[0] == 'references' or (
                    best[0].book == partial[0].book and best[0].key[2] is not None):
                return best
        if partial:
            if len(matches) == 1 and partial[0].book == matches[0].book:
                retry = self.retry_english_numbers(audio, matches[0], partial[1])
                if retry:
                    return retry
            return partial
        # Avoid queueing a slow Whisper pass for long unrelated sermon phrases.
        needs_recovery = (not self.engine or (models and (continuation.pending or
                          any(len(t.split()) <= 3 or any(w in MARKERS or number_word_value(w) is not None
                              for w in tokenize(t)) for t in readings))))
        if self.recovery and needs_recovery and not result.message:
            self.recovery.reset()
            result = self.recovery.recover(audio, result, matches)
            text = self.recovery.last_diagnostics.get('decoded', '')
            if result.references:
                return present(result, matches, models, detector.store), text, not result.message
            if text and not result.message:
                event = try_numbers(text)
                if event:
                    return event, text, True
                detail = recovered_book_preview(text, detector.store)
                words = tokenize(text)
                found = book_at(words, 0) if words else None
                if (detail and detail.verse is None and self.recovery.session.pending and found
                        and (found[1] == len(words) or detail.chapter is not None)):
                    return DisplayEvent('Check the book and numbers.',
                        ('book', detail.book, detail.chapter, None, None), 2, detail.book), text, False
        event = present(result, matches, models, detector.store)
        return event, readings[0] if readings else '', False

    def start(self):
        with self.lock:
            if self.switching or (self.worker and self.worker.is_alive()):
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
            from .speech_engine import SpeechEngine, TamilIndicConformer, TamilCTC
            from .audio_stream import microphone_segments, Segmenter
            from .reference_detection import LiveReferenceDetector
            from .recognition_display import DisplayState
            if self.tamil is None and self.language != 'en':
                for key, path in self.model_options.items():
                    if key == 'original' and not self.tamil_model and not (path / 'model.int8.onnx').is_file():
                        continue
                    if self.language == 'ta' and key != self.state['model']:
                        continue
                    try:
                        recognizer = TamilCTC(path) if key == 'trained' else TamilIndicConformer(path)
                    except (ImportError, OSError, ValueError, RuntimeError):
                        if key == self.state['model']:
                            raise
                        continue
                    if key == self.state['model']:
                        self.tamil = NumberRecovery(recognizer, self.stores['en'])
                    else:
                        self.tamil_fallback = NumberRecovery(recognizer, self.stores['en'])
            if self.engine is None and (self.language != 'ta' or self.tamil is None):
                try:
                    from .keyword_engine import KeywordEngine
                    self.engine = KeywordEngine('en' if self.tamil else self.language, threads=4)
                except (ImportError, OSError, ValueError, RuntimeError):
                    if self.tamil is None:
                        raise
            if self.recovery is None and (self.language != 'ta' or self.tamil is None):
                try:
                    self.recovery = NumberRecovery(SpeechEngine('small', self.language, offline=True, beam_size=1), self.stores['en'])
                except (ImportError, OSError, ValueError, RuntimeError):
                    self.recovery = None
            if self.tamil:
                self.tamil.reset()
            continuation = ReferenceSession()
            preview_only = False
            last_reference_time = float('-inf')
            detector = LiveReferenceDetector(self.stores['en'])
            display = DisplayState()
            if self.recovery:
                self.recovery.reset()
            if self.stop.is_set():
                return
            self.update(status='listening', message='Say a book, chapter and verse.')

            def microphone_level(rms):
                # Hold peaks briefly for the polling UI without triggering a
                # full re-render of every selection on each microphone frame.
                with self.lock:
                    self.state['level'] = max(rms, self.state['level'] * .85)

            stream = microphone_segments(stop=self.stop, on_level=microphone_level,
                segmenter=Segmenter(silence_ms=510, min_voice_ms=150, max_speech_ms=6000, overlap_ms=900))
            try:
                for kind, data in stream:
                    if kind in ('warning', 'audio_reset'):
                        self.book_context = None
                        detector.reset()
                        display.reset()
                        last_reference_time = float('-inf')
                        continuation.pending = ''
                        preview_only = False
                        if self.tamil:
                            self.tamil.reset()
                        if self.recovery:
                            self.recovery.reset()
                        self.update(message='Audio interrupted. Please repeat the reference.')
                        if kind == 'warning':
                            continue
                    began = time.perf_counter()
                    audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768
                    peak = float(np.max(np.abs(audio))) if audio.size else 0
                    if .01 < peak < .35:
                        audio *= min(6, .35 / peak)
                    event, transcript, allow_live = self.recognize_chunk(
                        audio, detector, continuation, last_reference_time)
                    if preview_only and continuation.pending:
                        allow_live = False
                    if not event or event.key[0] != 'book':
                        continuation.pending = ''
                    if self.stop.is_set():
                        continue
                    self.capture_sample(bytes(data), transcript)
                    score = self.book_score(event.book if event else None, transcript)
                    self.update(book_score=score)
                    remembered = self.memory.recall(transcript, self.language)
                    self.update(memory_status=(
                        f'Matched saved example: {remembered}' if remembered else
                        ''))
                    # Saved examples remain visible as suggestions in the controls;
                    # they cannot switch scripture during ordinary sermon speech.
                    if not self.stop.is_set() and display.emit(event):
                        self.apply_event(event, allow_live=allow_live)
                        last_reference_time = time.monotonic() if event.key[0] == 'references' else float('-inf')
                        if event.key[0] == 'book' and self.state['verse'] is None:
                            preview_only = not allow_live
                            chapter = self.state['chapter']
                            pending = event.book if chapter is None else f'{event.book} {chapter}'
                            continuation.feed(pending)
                        else:
                            continuation.pending = ''
                            preview_only = False
                        if event.book and not allow_live:
                            self.update(message='')
                        self.update(detected_book=event.book)
                        # Once the full reference is selected, the next spoken
                        # reference may name a different book.
                        self.book_context = None
                    self.update(processing=False, recognition_ms=round((time.perf_counter() - began) * 1000))
            finally:
                stream.close()
        except Exception as exc:
            self.update(status='error', level=0, message=f'Microphone/recognition error: {exc}')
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
        if self.path.startswith('/api/media/'):
            from .media_module import MediaModule
            return MediaModule.handle(self, 'GET')
        if self.path == '/api/projection':
            with self.app.lock:
                projection = self.app.projection
                background = self.app.background_url()
                black = self.app.screen_black
                theme_color = self.app.theme_color
            self.respond(dict(projection, background=background, black=black, theme_color=theme_color)
                         if projection else {'black': black, 'background': background, 'theme_color': theme_color, 'clear': not black})
        elif self.path.startswith('/api/songs'):
            from urllib.parse import parse_qs, urlsplit
            parts = urlsplit(self.path)
            try:
                if parts.path == '/api/songs':
                    query = parse_qs(parts.query)
                    self.respond(self.app.songs.search(query.get('q',[''])[0], query.get('offset',[0])[0],
                                                       language=query.get('language',[''])[0],
                                                       filter=query.get('filter',['all'])[0]))
                elif parts.path == '/api/songs/status':
                    self.respond(self.app.songs.status())
                elif parts.path == '/api/songs/temporary':
                    with self.app.lock:
                        self.respond({'songs':list(self.app.temporary_songs.values())})
                elif parts.path.startswith('/api/songs/'):
                    self.respond(self.app.get_song(int(parts.path.rsplit('/',1)[1])))
                else: self.respond({'error':'Not found'},404)
            except (ValueError, TypeError) as exc: self.respond({'error':str(exc)},400)
        elif self.path.startswith('/api/background/'):
            from urllib.parse import urlsplit, unquote
            name = unquote(urlsplit(self.path).path.removeprefix('/api/background/'))
            with self.app.lock:
                if name not in self.app.background_media():
                    self.send_error(404)
                    return
                path = self.app.background_directory / name
                content_type = self.app.media_type(name)
                size = path.stat().st_size
            # Browsers request byte ranges when starting or looping a video.
            start, end = 0, size - 1
            requested = self.headers.get('Range', '')
            if requested:
                import re
                match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
                if not match or int(match[1]) >= size:
                    self.send_error(416)
                    return
                start = int(match[1])
                end = min(int(match[2]), end) if match[2] else end
                if end < start:
                    self.send_error(416)
                    return
            self.send_response(206 if requested else 200)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Accept-Ranges', 'bytes')
            if requested:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('Content-Length', str(end - start + 1))
            self.end_headers()
            with path.open('rb') as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        elif self.path == '/api/state':
            self.respond(self.app.snapshot())
        elif self.path == '/api/books':
            self.respond(self.app.catalog())
        elif self.path.startswith('/api/chapter-verses?'):
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            book = query.get('book', [''])[0]
            chapter_text = query.get('chapter', [''])[0]
            language = query.get('language', ['ta'])[0]
            try:
                chapter = int(chapter_text)
                if language not in ('ta', 'en', 'both'):
                    raise ValueError
                languages = ('ta', 'en') if language == 'both' else (language,)
                count = min(len(self.app.stores[lang].books[book]['chapters'][chapter - 1])
                            for lang in languages)
                verses = []
                for verse in range(1, count + 1):
                    texts = {}
                    for lang in languages:
                        texts[lang] = self.app.stores[lang].lookup(Reference(book, chapter, verse))[0][1]
                    verses.append(dict(verse=verse, texts=texts))
                self.respond(verses)
            except (KeyError, IndexError, TypeError, ValueError):
                self.respond({'error': 'Choose a valid book and chapter.'}, 400)
        else:
            super().do_GET()

    def do_POST(self):
        # Only same-origin browser requests may control the local microphone.
        if self.headers.get('Origin') not in (None, f"http://{self.headers.get('Host')}"):
            self.respond({'error': 'Origin not allowed.'}, 403)
            return
        if self.path.startswith('/api/media/'):
            from .media_module import MediaModule
            return MediaModule.handle(self, 'POST')
        if self.path == '/api/background':
            try:
                length = int(self.headers.get('Content-Length', 0))
                if not 0 < length <= 200 * 1024 * 1024:
                    raise ValueError('Choose a file smaller than 200 MB.')
                self.app.set_background(self.headers.get('Content-Type', '').split(';')[0], self.rfile.read(length))
                self.respond(self.app.snapshot())
            except (ValueError, OSError) as exc:
                self.respond({'error': str(exc)}, 400)
            return
        if self.path == '/api/songs/import/file':
            try:
                length=int(self.headers.get('Content-Length',0))
                if not 0 < length <= 64*1024*1024: raise ValueError('Choose a file smaller than 64 MiB.')
                from urllib.parse import unquote
                name=unquote(self.headers.get('X-Filename',''))
                result=read_import(name,self.rfile.read(length),ocr_language=self.headers.get('X-OCR-Language','tam+eng'))
                self.respond(result)
            except (ValueError,TypeError,OverflowError) as exc:
                self.respond({'error':str(exc)},400)
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            max_length=96*1024*1024 if self.path=='/api/songs/import/duplicates' else 2000000
            if not 0 <= length <= max_length:
                raise ValueError('Request too large.')
            data = json.loads(self.rfile.read(length) or b'{}')
            if not isinstance(data, dict):
                raise ValueError('Expected an object.')
            if self.path == '/api/start':
                self.app.start()
            elif self.path == '/api/songs/save':
                self.respond(self.app.songs.save(data, data.get('id'))); return
            elif self.path == '/api/songs/duplicates':
                self.respond({'songs': self.app.songs.duplicates(data.get('title'),data.get('stanzas',[]),data.get('id'))}); return
            elif self.path == '/api/songs/import/duplicates':
                self.respond({'ids':self.app.songs.bulk_duplicates(data.get('songs'))}); return
            elif self.path == '/api/songs/import/preview':
                self.respond(suggest_song(data.get('text',''),title=data.get('title',''),
                    source_url=validate_url(data['source_url']) if data.get('source_url') else '',
                    attribution=str(data.get('attribution') or ''))); return
            elif self.path == '/api/songs/temporary':
                self.respond(self.app.create_temporary_song(data)); return
            elif self.path == '/api/songs/temporary/delete':
                self.app.discard_temporary_song(data.get('id'))
                self.respond({'ok':True}); return
            elif self.path == '/api/songs/favourite':
                self.respond(self.app.songs.favourite(data.get('id'),data.get('favourite'))); return
            elif self.path == '/api/songs/delete':
                self.app.songs.delete(data.get('id'))
                self.respond({'ok': True}); return
            elif self.path == '/api/songs/project':
                self.app.project_song(data.get('id'),data.get('stanza'),data.get('slide',0))
            elif self.path == '/api/songs/step':
                self.app.step_song(data.get('step'))
            elif self.path == '/api/songs/stanza-step':
                self.app.step_song_stanza(data.get('step'))
            elif self.path == '/api/songs/clear':
                self.app.clear_lyrics()
            elif self.path == '/api/songs/black':
                self.app.toggle_black()
            elif self.path == '/api/mode':
                self.app.set_mode(data.get('language'))
            elif self.path == '/api/blank':
                self.app.blank()
            elif self.path == '/api/highlight':
                with self.app.lock:
                    projection = self.app.projection
                    language = data.get('language')
                    start, end = data.get('start'), data.get('end')
                    if (projection and not self.app.song_live and projection.get('title') == data.get('title')
                            and data.get('clear') is True):
                        projection.pop('highlight', None)
                    if (projection and not self.app.song_live and projection.get('title') == data.get('title')
                            and language in projection['texts'] and type(start) is int and type(end) is int
                            and 0 <= start < end <= len(projection['texts'][language])):
                        projection['highlight'] = dict(language=language, start=start, end=end)
            elif self.path == '/api/go-live':
                self.app.go_live()
            elif self.path == '/api/background/clear':
                self.app.clear_background()
            elif self.path == '/api/background/select':
                self.app.select_background(data.get('id'))
            elif self.path == '/api/theme':
                self.app.set_theme_color(data.get('color'))
            elif self.path == '/api/model':
                self.app.set_model(data.get('model'))
            elif self.path == '/api/stop':
                self.app.pause()
            elif self.path == '/api/select':
                if data.get('preview_only'):
                    self.app.select(data.get('book'), data.get('chapter'), data.get('verse'), project_if_live=False)
                else:
                    self.app.choose(data.get('book'), data.get('chapter'), data.get('verse'))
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
    parser.add_argument('--tamil-ctc-model', type=Path, help='Optional Hugging Face Tamil CTC checkpoint for a separate test server')
    args = parser.parse_args()
    app = Application(args.language, tamil_model=args.tamil_ctc_model)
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
