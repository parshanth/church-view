"""Assemble a portable Windows x64 folder on a Mac, Linux or Windows build host."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / 'installer'
PYTHON_URL = 'https://www.python.org/ftp/python/3.13.14/python-3.13.14-embed-amd64.zip'
PYTHON_HASH = '90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907'
MODEL_HASHES = {
    'model.int8.onnx': 'dfedd42ca1a143fa0f08808b6b5d8f03d1a86e904d68375b335e39417128c0de',
    'tokens.txt': '61c6ad5e1d4b28ebbd38853209cf169bdc4dcd62cc32d9ec5185f3530371636d',
}
MODULES = ('__init__ audio_stream bible_store correction_memory corrector desktop number_recovery '
           'recognition_display recognition_preview reference_detection reference_parser '
           'speech_engine speech_forms vocabulary web').split()


def verify(path, digest):
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'Unexpected SHA-256 for {path}')


def build(args, work):
    app = work / 'Church View'
    runtime = app / 'runtime'
    runtime.mkdir(parents=True)
    subprocess.run([args.zig, 'cc', '-target', 'x86_64-windows-gnu', '-Os', '-s', '-municode',
                    '-Wl,--subsystem,windows', str(INSTALLER / 'launcher.c'), '-luser32',
                    '-o', str(app / 'Church View.exe')], check=True)
    shutil.copy2(INSTALLER / 'START-HERE.txt', app)
    archive = args.python_zip or work / 'python.zip'
    if not args.python_zip:
        with urlopen(PYTHON_URL, timeout=90) as source, archive.open('wb') as target:
            shutil.copyfileobj(source, target)
    verify(archive, PYTHON_HASH)
    with ZipFile(archive) as bundle:
        bundle.extractall(runtime)
    wheels = work / 'wheels'
    offline = ['--no-index', '--find-links', str(args.wheels)] if args.wheels else []
    subprocess.run([sys.executable, '-m', 'pip', 'download', '--dest', str(wheels),
                    '--platform', 'win_amd64', '--python-version', '3.13', '--only-binary=:all:',
                    '--require-hashes', '--no-deps', *offline, '-r', str(INSTALLER / 'windows-requirements.txt')], check=True)
    for wheel in wheels.glob('*.whl'):
        with ZipFile(wheel) as bundle:
            # Binary libraries live beside their extensions. Skip duplicate CLI copies.
            for entry in bundle.namelist():
                if '.data/' not in entry:
                    bundle.extract(entry, runtime)
    (runtime / 'backend').mkdir()
    for module in MODULES:
        shutil.copy2(ROOT / 'backend' / (module + '.py'), runtime / 'backend')
    (runtime / 'frontend').mkdir()
    for name in ('app.js', 'style.css', 'index.html', 'attribution.html', 'projector.html', 'projector.js'):
        shutil.copy2(ROOT / 'frontend' / name, runtime / 'frontend')
    data = ROOT / 'bible_data'
    manifest = json.loads((data / 'manifest.json').read_text(encoding='utf-8'))
    (runtime / 'bible_data').mkdir()
    for name in ('en_kjv.json', 'ta_irvtam.json', 'ATTRIBUTION.md', 'SOURCE_LICENSE.txt', 'manifest.json'):
        if name.endswith('.json') and name != 'manifest.json':
            verify(data / name, manifest[name]['sha256'])
        shutil.copy2(data / name, runtime / 'bible_data')
    model = runtime / 'models' / 'indicconformer-ta'
    model.mkdir(parents=True)
    for name, digest in MODEL_HASHES.items():
        verify(args.model / name, digest)
        shutil.copy2(args.model / name, model)
    shutil.copy2(INSTALLER / 'MODEL-NOTICE.txt', model)
    output = ROOT / 'dist' / 'Church-View-Windows-x64-preview.zip'
    output.parent.mkdir(exist_ok=True)
    with ZipFile(work / 'package.zip', 'w', ZIP_DEFLATED, compresslevel=5) as package:
        for path in sorted(app.rglob('*')):
            if path.is_file():
                package.write(path, path.relative_to(work))
    with ZipFile(work / 'package.zip') as package:
        corrupt = package.testzip()
        if corrupt:
            raise ValueError(f'Corrupt ZIP member: {corrupt}')
    shutil.move(str(work / 'package.zip'), str(output))
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zig', default='zig')
    parser.add_argument('--wheels', type=Path)
    parser.add_argument('--python-zip', type=Path)
    parser.add_argument('--model', type=Path, default=Path.home() / '.church-view/models/indicconformer-ta')
    with TemporaryDirectory() as directory:
        build(parser.parse_args(), Path(directory))
