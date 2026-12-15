"""Generate a deterministic synthetic smoke corpus using installed macOS voices.

This is not a substitute for held-out recordings of actual church speakers.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import numpy as np
from backend.keyword_engine import aliases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('tests/audio/synthetic'))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('Generation requires macOS say voices; evaluation is cross-platform.')
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = []
    manifest_path = args.output / 'manifest.json'
    previous = {row['path']: row for row in json.loads(manifest_path.read_text())} if manifest_path.exists() else {}

    def add(text, language, books, category, references=None):
        index = len(manifest)
        filename = f'{index:03d}_{language}.aiff'
        if previous.get(filename, {}).get('text') != text or not (args.output / filename).exists():
            subprocess.run(['say', '-v', 'Vani' if language == 'ta' else 'Samantha',
                            '-o', str(args.output / filename), text], check=True)
        manifest.append(dict(path=filename, text=text, language=language, expected_books=books,
                             category=category, expected_references=references or [], source='macOS synthetic speech'))

    for language in ['en', 'ta']:
        seen = set()
        for book, _, alias in aliases(language):
            if book not in seen:
                add(alias, language, [book], 'isolated_book')
                seen.add(book)
    for language, text, book, ref in [
        ('en', 'John chapter three verse sixteen', 'John', 'John 3:16'),
        ('en', 'Romans eight twenty eight', 'Romans', 'Romans 8:28'),
        ('en', 'First Corinthians chapter thirteen verse four', '1 Corinthians', '1 Corinthians 13:4'),
        ('en', 'Please turn to Genesis chapter one verse one', 'Genesis', 'Genesis 1:1'),
        ('ta', 'யோவான் மூன்றாம் அதிகாரம் பதினாறாம் வசனம்', 'John', 'John 3:16'),
        ('ta', 'ஆதியாகமம் ஒன்று ஒன்று', 'Genesis', 'Genesis 1:1'),
        ('ta', 'முதலாம் கொரிந்தியர் பதின்மூன்று நான்கு', '1 Corinthians', '1 Corinthians 13:4'),
        ('ta', 'யோவான் சுவிசேஷம் மூன்று பதினாறு', 'John', 'John 3:16'),
    ]:
        add(text, language, [book], 'reference', [ref])
    for language, texts in {
        'en': ['Please bring lunch tomorrow', 'The weather is wonderful today',
               'We will meet at the church after dinner', 'Andrew and David are visiting this afternoon',
               'Thank you thank you thank you thank you', 'The bus leaves at three sixteen',
               'Third Samuel chapter one verse one', 'Five Corinthians chapter one verse one',
               'Fourth John chapter three verse sixteen'],
        'ta': ['நாளை காலையில் நாம் எல்லோரும் சந்திப்போம்', 'இன்று நல்ல மழை பெய்கிறது',
               'உங்கள் குடும்பத்திற்காக ஜெபிக்கிறோம்', 'நன்றி நன்றி நன்றி நன்றி',
               'நான்காம் யோவான் மூன்று பதினாறு', 'மூன்றாம் சாமுவேல் ஒன்று ஒன்று',
               'ஐந்து கொரிந்தியர் ஒன்று ஒன்று'],
    }.items():
        for text in texts:
            add(text, language, [], 'negative')
    # These names are acoustically real, but must not become verse references.
    for language, text, book in [
        ('en', 'John will bring lunch tomorrow', 'John'),
        ('en', 'Mark my words this is a good job', 'Mark'),
        ('ta', 'யோவான் நாளை வீட்டிற்கு வருவார்', 'John'),
    ]:
        add(text, language, [], 'negative_context')
    for kind in ['silence', 'white_noise', 'hum']:
        filename = f'{len(manifest):03d}_{kind}.wav'
        rng = np.random.default_rng(42)
        samples = np.zeros(48000)
        if kind == 'white_noise':
            samples = rng.normal(0, 0.02, len(samples))
        if kind == 'hum':
            samples = .03 * np.sin(2 * np.pi * 50 * np.arange(len(samples)) / 16000)
        with wave.open(str(args.output / filename), 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(16000)
            output.writeframes((samples * 32767).astype('<i2').tobytes())
        manifest.append(dict(path=filename, language='none', expected_books=[], expected_references=[],
                             category='negative', source='deterministic generated signal'))
    from faster_whisper.audio import decode_audio
    for parts, book, reference in [
        ([('ta', 'யோவான்'), ('en', 'chapter three verse sixteen')], 'John', 'John 3:16'),
        ([('en', 'John'), ('ta', 'மூன்றாம் அதிகாரம் பதினாறாம் வசனம்')], 'John', 'John 3:16'),
        ([('ta', 'முதலாம் கொரிந்தியர்'), ('en', 'chapter thirteen verse four')], '1 Corinthians', '1 Corinthians 13:4'),
        ([('en', 'Romans'), ('ta', 'எட்டு இருபத்தி எட்டு')], 'Romans', 'Romans 8:28'),
    ]:
        filename = f'{len(manifest):03d}_mixed.wav'
        samples = []
        with tempfile.TemporaryDirectory() as folder:
            for index, (language, text) in enumerate(parts):
                path = Path(folder) / f'{index}.aiff'
                subprocess.run(['say', '-v', 'Vani' if language == 'ta' else 'Samantha', '-o', str(path), text], check=True)
                samples.append(decode_audio(str(path), sampling_rate=16000))
        with wave.open(str(args.output / filename), 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(16000)
            output.writeframes((np.concatenate(samples) * 32767).astype('<i2').tobytes())
        manifest.append(dict(path=filename, text=' '.join(p[1] for p in parts), language='mixed',
                             expected_books=[book], expected_references=[reference], category='reference',
                             source='concatenated macOS voices; not natural code-switching'))
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f'Created {len(manifest)} synthetic samples: {args.output / "manifest.json"}')


if __name__ == '__main__':
    main()
