"""Local recording studio for building the supervised ASR dataset."""
import argparse
import base64
import json
import re
import subprocess
import shutil
import tempfile
import wave
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .vocabulary import BIBLE_BOOKS
from .reference_parser import EN_ONES, TA_ONES

ROOT = Path(__file__).resolve().parent.parent
TRAINING = ROOT / 'training'
FRONTEND = ROOT / 'frontend'
MANIFEST = TRAINING / 'recordings.jsonl'
PROGRESS = TRAINING / 'studio_progress.json'
_TOKENIZER = None

def number(n, lang):
    if n < 20:
        return (EN_ONES if lang == 'en' else TA_ONES)[n]
    if n == 100:
        return 'one hundred' if lang == 'en' else 'நூறு'
    if n > 100:
        return ('one hundred and ' if lang == 'en' else 'நூற்றி ') + number(n - 100, lang)
    en = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
    ta = 'இருபது முப்பது நாற்பது ஐம்பது அறுபது எழுபது எண்பது தொண்ணூறு'.split()
    tens, unit = divmod(n, 10)
    return (en if lang == 'en' else ta)[tens - 2] + ((' ' + number(unit, lang)) if unit else '')

def prompts():
    rows = []
    for lang in ('ta', 'en'):
        for book, tamil in BIBLE_BOOKS.items():
            name = tamil if lang == 'ta' else book
            if lang == 'ta' and name[:1].isdigit():
                prefix, tail = name.split(' ', 1)
                name = number(int(prefix), 'ta') + ' ' + tail
            rows.append({'id': f'{lang}-book-{book}', 'language': lang, 'category': 'book', 'text': name, 'book': book})
        for n in range(1, 151):
            rows.append({'id': f'{lang}-number-{n}', 'language': lang, 'category': 'number', 'text': number(n, lang), 'number': n})
    colloquial = [('ஒன்னு ரெண்டு', 'ta'), ('மூணு நாலு', 'ta'), ('அஞ்சு ஆறு', 'ta'),
                  ('முப்பத்தி ஒன்னு', 'ta'), ('முப்பத்தி ஒம்பது', 'ta'), ('இருபத்தி ஒன்று', 'ta'),
                  ('onu rendu', 'mixed'), ('moonu naalu', 'mixed'), ('mupathi onu', 'mixed'), ('mupathi ombothu', 'mixed')]
    for i, (text, lang) in enumerate(colloquial):
        rows.append({'id': f'ta-colloquial-{i}', 'language': lang, 'category': 'colloquial', 'text': text})
    for lang in ('ta', 'en'):
        for book, tamil in BIBLE_BOOKS.items():
            name = tamil if lang == 'ta' else book
            if lang == 'ta' and name[:1].isdigit():
                prefix, tail = name.split(' ', 1)
                name = number(int(prefix), 'ta') + ' ' + tail
            rows.append({'id': f'{lang}-ref-{book}', 'language': lang, 'category': 'reference',
                         'text': f'{name} {number(1, lang)} {number(2, lang)}', 'book': book})
    rows += [
        {'id': 'mixed-1', 'language': 'mixed', 'category': 'mixed', 'text': 'யோவான் chapter three verse sixteen'},
        {'id': 'mixed-2', 'language': 'mixed', 'category': 'mixed', 'text': 'Matthew மூன்று பதினாறு'},
        {'id': 'mixed-3', 'language': 'mixed', 'category': 'mixed', 'text': 'அப்போஸ்தலர் 15 17'},
    ]
    for i, text in enumerate(['இன்று நாம் தேவனுடைய வார்த்தையை வாசிப்போம்', 'Please turn to the next passage',
                              'வசனத்தை தெளிவாக வாசிக்கிறோம்', 'The preacher is reading from the Bible']):
        rows.append({'id': f'preaching-{i}', 'language': 'ta' if i % 2 == 0 else 'en', 'category': 'preaching', 'text': text})
    return rows

def read_rows():
    if not MANIFEST.exists(): return []
    return [json.loads(line) for line in MANIFEST.read_text(encoding='utf-8').splitlines() if line.strip()]

def write_rows(rows):
    MANIFEST.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')

def duration(path):
    with wave.open(str(path), 'rb') as f: return round(f.getnframes() / f.getframerate(), 3)

def validate_transcript(text, language):
    global _TOKENIZER
    # Mixed-language rows are kept in their own dataset and may contain English
    # tokens that the Tamil tokenizer cannot represent.
    if language != 'ta':
        return
    try:
        if _TOKENIZER is None:
            from transformers import AutoProcessor
            _TOKENIZER = AutoProcessor.from_pretrained(
                'anuragshas/wav2vec2-xlsr-53-tamil', local_files_only=True).tokenizer
        if _TOKENIZER.unk_token_id in _TOKENIZER(text).input_ids:
            raise ValueError('Transcript contains characters unsupported by the Tamil Wav2Vec2 tokenizer.')
    except OSError as exc:
        raise ValueError('Tamil Wav2Vec2 tokenizer is not available locally.') from exc

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(FRONTEND), **kwargs)
    def log_message(self, *args): pass
    def reply(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode(); self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path == '/api/studio/state':
            rows = read_rows(); self.reply({'prompts': prompts(), 'recordings': rows,
                'progress': json.loads(PROGRESS.read_text()) if PROGRESS.exists() else {'index': 0}}); return
        super().do_GET()
    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', 0)); data = json.loads(self.rfile.read(size))
            if self.path == '/api/studio/save':
                if shutil.which('ffmpeg') is None:
                    raise ValueError('ffmpeg is required to convert browser recordings to 16 kHz mono WAV. Install it with: brew install ffmpeg')
                speaker, split, text, language, prompt_id = (data.get(k, '').strip() for k in ('speaker', 'split', 'text', 'language', 'prompt_id'))
                speaker = speaker or 'speaker-1'
                if not speaker or split not in ('train', 'validation', 'test') or not text or language not in ('ta', 'en', 'mixed'):
                    raise ValueError('Speaker, split, language and transcript are required.')
                validate_transcript(text, language)
                rows = read_rows(); prior = {r['speaker']: r['split'] for r in rows}
                if speaker in prior and prior[speaker] != split: raise ValueError(f'{speaker} is already assigned to {prior[speaker]}.')
                raw = base64.b64decode(data['audio'].split(',', 1)[-1]); TRAINING.mkdir(exist_ok=True)
                ident = re.sub(r'[^a-zA-Z0-9_-]+', '-', f'{speaker}-{len(rows)+1:04d}')
                webm = TRAINING / f'.{ident}.webm'; wav = TRAINING / f'{ident}.wav'; webm.write_bytes(raw)
                try: subprocess.run(['ffmpeg', '-y', '-i', str(webm), '-ar', '16000', '-ac', '1', '-sample_fmt', 's16', str(wav)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                finally: webm.unlink(missing_ok=True)
                row = {'audio': wav.relative_to(TRAINING).as_posix(), 'text': text, 'speaker': speaker, 'split': split, 'language': language, 'prompt_id': prompt_id, 'duration': duration(wav)}
                rows.append(row); write_rows(rows); PROGRESS.write_text(json.dumps({'index': data.get('index', 0) + 1}))
                self.reply({'recording': row}); return
            if self.path == '/api/studio/delete':
                rows = read_rows(); row = rows.pop(int(data['index'])); (TRAINING / row['audio']).unlink(missing_ok=True); write_rows(rows)
                self.reply({'prompts': prompts(), 'recordings': rows, 'progress': json.loads(PROGRESS.read_text()) if PROGRESS.exists() else {'index': 0}}); return
            self.reply({'error': 'Not found'}, 404)
        except Exception as exc: self.reply({'error': str(exc)}, 400)

def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--port', type=int, default=8770); args = parser.parse_args()
    print(f'Training Studio: http://127.0.0.1:{args.port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', args.port), partial(Handler)).serve_forever()
if __name__ == '__main__': main()
