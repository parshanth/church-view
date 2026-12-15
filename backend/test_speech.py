"""Run with python -m backend.test_speech, or python backend/test_speech.py."""
import argparse
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.bible_store import BibleStore
from backend.reference_parser import ReferenceSession
from backend.vocabulary import BIBLE_BOOKS


def main(argv=None):
    parser = argparse.ArgumentParser(description='Church View: Tamil/English live Bible references')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--text', help='Test a transcript without loading speech models')
    source.add_argument('--audio', help='Transcribe an existing audio file')
    source.add_argument('--list-devices', action='store_true')
    parser.add_argument('--language', choices=['auto', 'ta', 'en'], default='auto', help='Speech language; setting ta/en helps short phrases')
    parser.add_argument('--translation', choices=['ta', 'en', 'both'], default='both')
    parser.add_argument('--model', default='small', help='Whisper model name or local model directory')
    parser.add_argument('--offline', action='store_true', help='Use cached models only')
    parser.add_argument('--device', help='Input device index or name (see --list-devices)')
    args = parser.parse_args(argv)
    session = ReferenceSession()

    try:
        if args.list_devices:
            import sounddevice as sd
            print(sd.query_devices())
            return 0
        languages = ['en', 'ta'] if args.translation == 'both' else [args.translation]
        stores = [BibleStore(language) for language in languages]

        def display(text):
            if not text:
                return False
            print(f'Heard: {text}', flush=True)
            references = session.feed(text)
            matched = False
            for reference in references:
                try:
                    # Validate every translation before displaying any result.
                    passages = [(store, store.lookup(reference)) for store in stores]
                except ValueError as exc:
                    print(str(exc), file=sys.stderr, flush=True)
                    continue
                for store, verses in passages:
                    name = reference.book if store.language == 'en' else BIBLE_BOOKS[reference.book]
                    print(f'\n{name} {reference.chapter}:{reference.verse}'
                          + (f'-{reference.end_verse}' if reference.end_verse else '')
                          + f' [{store.translation}]', flush=True)
                    for number, verse in verses:
                        print(f'{number}. {verse}', flush=True)
                matched = True
            if not references:
                print('Waiting for a complete book, chapter and verse reference.', flush=True)
            return matched

        if args.text is not None:
            return 0 if display(args.text) else 1
        from backend.speech_engine import SpeechEngine
        print(f'Loading {args.model} speech model...', flush=True)
        engine = SpeechEngine(args.model, args.language, args.offline)
        if args.audio:
            return 0 if display(engine.transcribe(args.audio)) else 1
        from backend.audio_stream import microphone_segments
        import numpy as np
        device = int(args.device) if args.device and args.device.isdigit() else args.device
        print('Listening. Say a book, chapter and verse in Tamil or English. Ctrl+C stops.', flush=True)
        stream = microphone_segments(device)
        try:
            for kind, data in stream:
                if kind == 'warning':
                    session.pending = ''
                    print(data, file=sys.stderr, flush=True)
                    continue
                if kind == 'audio_reset':
                    session.pending = ''
                audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                display(engine.transcribe(audio))
        finally:
            stream.close()
    except KeyboardInterrupt:
        print('\nChurch View stopped.')
        return 0
    except Exception as exc:
        print(f'Church View could not continue: {exc}', file=sys.stderr)
        print('Check microphone access, --list-devices, and model availability. Use --text to test lookup independently.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
