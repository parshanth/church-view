"""Assemble a portable Windows x64 folder on a Mac, Linux or Windows build host."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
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
PYPDF_HASH = '50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7'
MODULES = ('__init__ acoustic_preview audio_stream bible_store browser_desktop correction_memory corrector desktop '
           'keyword_engine number_recovery recognition_display recognition_preview reference_detection '
           'reference_parser song_import song_search song_store speech_engine speech_forms vocabulary web').split()


def verify(path, digest):
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'Unexpected SHA-256 for {path}')


def build(args, work):
    app = work / 'Church View'
    runtime = app / 'runtime'
    if args.base_zip:
        with ZipFile(args.base_zip) as bundle:
            corrupt = bundle.testzip()
            if corrupt:
                raise ValueError(f'Corrupt base ZIP member: {corrupt}')
            if any(not name.startswith('Church View/') or '..' in Path(name).parts
                   for name in bundle.namelist()):
                raise ValueError('Base ZIP contains an unexpected path.')
            bundle.extractall(work)
        for required in (app / 'Church View.exe', runtime / 'pythonw.exe', runtime / 'python313._pth'):
            if not required.is_file():
                raise ValueError(f'Base ZIP is missing {required.relative_to(work)}')
    else:
        runtime.mkdir(parents=True)
    icon_resource = work / 'church-view-icon.o'
    subprocess.run([args.zig, 'rc', '/fo', str(icon_resource), '/:output-format', 'coff',
                    '/:target', 'x86_64-windows-gnu', 'church-view.rc'],
                   cwd=INSTALLER, check=True)
    subprocess.run([args.zig, 'cc', '-target', 'x86_64-windows-gnu', '-Os', '-s', '-municode',
                    '-Wl,--subsystem,windows', str(INSTALLER / 'launcher.c'), str(icon_resource),
                    '-luser32', '-o', str(app / 'Church View.exe')], check=True)
    shutil.copy2(INSTALLER / 'START-HERE.txt', app)
    shutil.copy2(INSTALLER / 'Open Church View in Browser.cmd', app)
    shutil.copy2(INSTALLER / 'pythonw.exe.config', runtime)
    shutil.copy2(INSTALLER / 'church-view.ico', runtime / 'bethel-view.ico')
    if not args.base_zip:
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
                        '--no-binary=proxy_tools',
                        '--require-hashes', '--no-deps', *offline, '-r', str(INSTALLER / 'windows-requirements.txt')], check=True)
        for wheel in wheels.glob('*.whl'):
            with ZipFile(wheel) as bundle:
                # Binary libraries live beside their extensions. Skip duplicate CLI copies.
                for entry in bundle.namelist():
                    if '.data/' not in entry:
                        bundle.extract(entry, runtime)
        for source in wheels.glob('proxy_tools-*.tar.gz'):
            with tarfile.open(source, 'r:gz') as bundle:
                for member in bundle.getmembers():
                    parts = Path(member.name).parts
                    if len(parts) < 2 or parts[1] != 'proxy_tools':
                        continue
                    if Path(member.name).is_absolute() or '..' in parts:
                        raise ValueError(f'Unexpected path in {source.name}: {member.name}')
                    target = runtime.joinpath(*parts[1:])
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with bundle.extractfile(member) as content, target.open('wb') as output_file:
                            shutil.copyfileobj(content, output_file)
    elif not (runtime / 'pypdf' / '__init__.py').is_file():
        candidates=list(args.wheels.glob('pypdf-7.4.2-*.whl')) if args.wheels else []
        if candidates:
            wheel=candidates[0]
        else:
            wheels=work / 'wheels';wheels.mkdir(exist_ok=True)
            subprocess.run([sys.executable,'-m','pip','download','--no-deps','--dest',str(wheels),
                            'pypdf==7.4.2'],check=True)
            wheel=next(wheels.glob('pypdf-7.4.2-*.whl'))
        verify(wheel,PYPDF_HASH)
        with ZipFile(wheel) as bundle:
            bundle.extractall(runtime)
    (runtime / 'backend').mkdir(exist_ok=True)
    for module in (*MODULES, 'media_module', 'media_transliteration', 'mobile_bridge'):
        shutil.copy2(ROOT / 'backend' / (module + '.py'), runtime / 'backend')
    shutil.copytree(ROOT / 'tamil_legacy_fonts', runtime / 'tamil_legacy_fonts',
                    dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (runtime / 'frontend').mkdir(exist_ok=True)
    for name in ('app.js', 'songs.js', 'style.css', 'index.html', 'icon.png', 'attribution.html', 'projector.html', 'projector.js', 'verse_fit.js', 'theme.js', 'media.js', 'media.css', 'media_projector.js', 'media_keyboard.js', 'mobile.html', 'mobile.css', 'mobile.js', 'mobile_pair.js', 'qrcode.js'):
        shutil.copy2(ROOT / 'frontend' / name, runtime / 'frontend')
    if (ROOT / 'songs.db').is_file():
        shutil.copy2(ROOT / 'songs.db', runtime / 'songs.db')
    media = runtime / 'media'
    media.mkdir(exist_ok=True)
    for source in (ROOT / 'media').glob('*'):
        if source.is_file() and (source.name == 'selected.json' or source.suffix.lower() in ('.jpg', '.png', '.webp', '.mp4', '.webm')):
            shutil.copy2(source, media)
    data = ROOT / 'bible_data'
    manifest = json.loads((data / 'manifest.json').read_text(encoding='utf-8'))
    (runtime / 'bible_data').mkdir(exist_ok=True)
    for name in ('en_kjv.json', 'ta_irvtam.json', 'ATTRIBUTION.md', 'SOURCE_LICENSE.txt', 'CHURCH_APP_BIBLE_LICENSE', 'manifest.json'):
        if name.endswith('.json') and name != 'manifest.json':
            verify(data / name, manifest[name]['sha256'])
        shutil.copy2(data / name, runtime / 'bible_data')
    model = runtime / 'models' / 'indicconformer-ta'
    model.mkdir(parents=True, exist_ok=True)
    for name, digest in MODEL_HASHES.items():
        verify(args.model / name, digest)
        shutil.copy2(args.model / name, model)
    shutil.copy2(INSTALLER / 'MODEL-NOTICE.txt', model)
    if args.setup:
        build_setup(app, work, args)
        return
    output = args.output or ROOT / 'dist' / 'Church-View-Windows-x64-preview.zip'
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(work / 'package.zip', 'w', ZIP_DEFLATED, compresslevel=5) as package:
        package.writestr('Church View/runtime/media/', '')
        for path in sorted(app.rglob('*')):
            if path.is_file():
                package.write(path, path.relative_to(work))
    with ZipFile(work / 'package.zip') as package:
        corrupt = package.testzip()
        if corrupt:
            raise ValueError(f'Corrupt ZIP member: {corrupt}')
    shutil.move(str(work / 'package.zip'), str(output))
    print(output)


def build_setup(app, work, args):
    output = (args.output or ROOT / 'dist' / 'Bethel-View-Setup-x64.exe').resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    commands = []
    for path in sorted(app.rglob('*'), reverse=True):
        relative = path.relative_to(app)
        if relative.parts[:2] == ('runtime', 'media'):
            continue
        # NSIS interpolates dollars even inside quoted path strings.
        name = '\\'.join(relative.parts).replace('$', '$$')
        command = 'Delete' if path.is_file() else 'RMDir'
        commands.append(f'    {command} "$INSTDIR\\{name}"')
    uninstall_files = work / 'uninstall-files.nsh'
    uninstall_files.write_text('\n'.join(commands) + '\n', encoding='utf-8')
    setup = work / 'Bethel-View-Setup-x64.exe'
    subprocess.run([args.makensis, '-V2', f'-DPAYLOAD={app}', f'-DSETUP_OUTPUT={setup}',
                    f'-DUNINSTALL_FILES={uninstall_files}', 'setup.nsi'], cwd=INSTALLER, check=True)
    shutil.move(str(setup), str(output))
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zig', default='zig')
    parser.add_argument('--setup', action='store_true', help='Build an installable Windows EXE')
    parser.add_argument('--makensis', default='makensis')
    parser.add_argument('--wheels', type=Path)
    parser.add_argument('--python-zip', type=Path)
    parser.add_argument('--base-zip', type=Path, help='Refresh an existing portable Windows ZIP without downloading its runtime')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--model', type=Path, default=Path.home() / '.church-view/models/indicconformer-ta')
    with TemporaryDirectory() as directory:
        build(parser.parse_args(), Path(directory))
