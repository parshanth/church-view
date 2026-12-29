"""Conservative offline lyrics cleaning and untrusted document adapters."""
import csv
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

MAX_FILE = 64 * 1024 * 1024
MAX_TEXT = 1_000_000
MAX_SONGS = 12000
MAX_STANZAS = 200
LABELS = [
    (re.compile(r'^(?:verse|v)\s*\d+\s*[:.)-]?\s*$', re.I), 'Verse'),
    (re.compile(r'^(?:chorus|refrain|pre[- ]?chorus)\s*\d*\s*[:.)-]?\s*$', re.I), 'Chorus'),
    (re.compile(r'^bridge\s*\d*\s*[:.)-]?\s*$', re.I), 'Bridge'),
    (re.compile(r'^(?:pallavi|பல்லவி)\s*[:.)-]?\s*$', re.I), 'Pallavi'),
    (re.compile(r'^(?:saranam|சரணம்)\s*\d*\s*[:.)-]?\s*$', re.I), 'Saranam'),
    (re.compile(r'^\d+[.)]\s*$'), 'Verse'),
]
DISCARD = [
    re.compile(r'^https?://\S+$', re.I),
    re.compile(r'^(?:home|menu|about us|privacy policy|cookie policy|contact us|share|subscribe|advertisement|skip to content)$', re.I),
    re.compile(r'^(?:facebook|instagram|youtube|twitter|x\.com|tiktok)\s*[:@/]\s*\S*$', re.I),
]


class _TextHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','nav','footer'): self.skip += 1
        elif not self.skip and tag in ('br','p','div','li','h1','h2','h3'): self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','nav','footer') and self.skip: self.skip -= 1
        elif not self.skip and tag in ('p','div','li','h1','h2','h3'): self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip: self.parts.append(data)


def clean_lyrics(value):
    if not isinstance(value, str) or len(value) > MAX_TEXT: raise ValueError('Lyrics text is too large.')
    original = value
    if re.search(r'<(?:p|br|div|h[1-6]|html|body)\b', value, re.I):
        parser = _TextHTML(); parser.feed(value); value = ''.join(parser.parts)
    value = value.replace('\r\n','\n').replace('\r','\n').replace('\u00a0',' ')
    value = re.sub(r'[\t ]+', ' ', value)
    removed, lines, last_nonempty = [], [], ''
    for raw in value.splitlines():
        line = raw.strip()
        if line and any(rule.fullmatch(line) for rule in DISCARD):
            removed.append(line); continue
        if line and line == last_nonempty and not lines[-1:] == [''] and line.endswith(':'):
            removed.append(line); continue
        lines.append(line)
        if line: last_nonempty = line
    cleaned = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return dict(original=original,cleaned=cleaned,removed=removed)


def detect_stanzas(text):
    stanzas, lines, kind = [], [], 'Unlabelled stanza'
    def finish():
        nonlocal lines, kind
        if lines:
            stanzas.append(dict(lyrics='\n'.join(lines).strip(),stanza_type=kind))
            lines=[]; kind='Unlabelled stanza'
    for raw in text.replace('\r\n','\n').replace('\r','\n').split('\n'):
        line = raw.strip()
        if not line:
            finish(); continue
        label = next((type_ for pattern,type_ in LABELS if pattern.fullmatch(line)),None)
        if label:
            finish(); kind=label; continue
        lines.append(line)
    finish()
    if len(stanzas) > MAX_STANZAS: raise ValueError('Too many stanzas; split this document into songs.')
    return stanzas


def suggest_song(text, *, title='', source_url='', attribution=''):
    from .song_store import suggest_language
    review = clean_lyrics(text)
    stanzas = detect_stanzas(review['cleaned'])
    first = next((line for line in review['cleaned'].splitlines() if line.strip() and
                  not any(pattern.fullmatch(line.strip()) for pattern,_ in LABELS)), '')
    title = (title or first).strip()[:300]
    if not title or not stanzas: raise ValueError('No lyrics were found. Paste or enter the song manually.')
    return dict(title=title,language=suggest_language(review['cleaned']),stanzas=stanzas,
                original=review['original'],cleaned=review['cleaned'],removed=review['removed'],
                source_url=source_url,attribution=attribution)


def validate_url(value):
    if not isinstance(value,str) or len(value)>2048: raise ValueError('Enter a valid website URL.')
    parsed=urlsplit(value.strip())
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Enter an http or https website URL.')
    return parsed.geturl()


def _decode_text(data):
    for encoding in ('utf-8-sig','utf-16','cp1252'):
        try: return data.decode(encoding)
        except (UnicodeError,LookupError): pass
    raise ValueError('Could not decode text. Use UTF-8 or UTF-16.')


def _docx_text(data):
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            names=archive.namelist()
            if len(names)>3000 or any(x.file_size>MAX_FILE for x in archive.infolist()):
                raise ValueError('Document is too large.')
            if 'word/document.xml' not in names: raise ValueError('Unsupported Word document.')
            root=ET.fromstring(archive.read('word/document.xml'))
    except (BadZipFile,ET.ParseError,KeyError) as exc:
        raise ValueError('Could not read the DOCX document.') from exc
    ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    lines=[]
    for paragraph in root.iter(ns+'p'):
        parts=[]
        for item in paragraph.iter():
            if item.tag==ns+'t' and item.text: parts.append(item.text)
            elif item.tag in (ns+'br',ns+'cr'): parts.append('\n')
        lines.append(''.join(parts))
    return '\n'.join(lines)


def _pdf_text(data):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError('PDF text extraction is unavailable in this installation.') from exc
    try:
        reader=PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted or len(reader.pages)>100: raise ValueError('Encrypted or oversized PDF is unsupported.')
        value='\n\n'.join(page.extract_text() or '' for page in reader.pages)
    except ValueError: raise
    except Exception as exc:
        raise ValueError('Could not extract text from this PDF. Try copying the lyrics manually.') from exc
    if not value.strip(): raise ValueError('This PDF has no extractable text. Try image import or manual entry.')
    return value


def _ocr(data, suffix, language='tam+eng'):
    if language not in ('tam+eng','eng'): raise ValueError('Choose a supported OCR language.')
    bundled=Path(__file__).resolve().parents[1]/'ocr'/'tesseract.exe'
    executable=str(bundled) if bundled.is_file() else shutil.which('tesseract')
    if not executable:
        if language!='eng':
            raise ValueError('Tamil OCR is unavailable on this computer. English OCR can be selected for English images; Tamil lyrics need manual entry or a Tesseract installation with Tamil data.')
        try:
            from Foundation import NSData
            import Vision
            request=Vision.VNRecognizeTextRequest.alloc().init()
            supported,_=request.supportedRecognitionLanguagesAndReturnError_(None)
            if 'en-US' not in supported: raise ValueError('Offline English OCR is unavailable.')
            request.setRecognitionLanguages_(['en-US'])
            request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
            image=NSData.dataWithBytes_length_(data,len(data))
            handler=Vision.VNImageRequestHandler.alloc().initWithData_options_(image,None)
            success,error=handler.performRequests_error_([request],None)
            if not success: raise ValueError('Could not read this image. Try a clearer photo.')
            lines=[item.topCandidates_(1)[0].string() for item in request.results() if item.topCandidates_(1)]
            if not lines: raise ValueError('OCR found no text. Try a clearer image.')
            return '\n'.join(lines),'macOS Vision (English only; Tamil requires Tesseract)'
        except ImportError as exc:
            raise ValueError('Offline OCR is unavailable on this computer. Paste or type the lyrics manually.') from exc
    with TemporaryDirectory() as temp:
        path=Path(temp)/('image'+suffix)
        path.write_bytes(data)
        try:
            command=[executable,str(path),'stdout','-l',language]
            tessdata=bundled.parent/'tessdata'
            if bundled.is_file() and tessdata.is_dir():command+=['--tessdata-dir',str(tessdata)]
            result=subprocess.run(command,capture_output=True,
                                  text=True,timeout=45,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise ValueError('OCR failed. Try a clearer image or enter the lyrics manually.') from exc
    if result.returncode: raise ValueError('Tamil and English OCR language data are unavailable.')
    if not result.stdout.strip(): raise ValueError('OCR found no text. Try a clearer image.')
    return result.stdout,'Tesseract Tamil and English' if language=='tam+eng' else 'Tesseract English'


def _records_from_json(data):
    try: value=json.loads(_decode_text(data))
    except (ValueError,TypeError) as exc: raise ValueError('Invalid JSON song file.') from exc
    if isinstance(value,dict): value=value.get('songs',[value])
    if not isinstance(value,list) or len(value)>MAX_SONGS: raise ValueError('Unsupported JSON song structure or too many songs.')
    return value


def _split_document_songs(value):
    """Split only explicit song headings; never infer a song from each page."""
    marker=re.compile(r'^(?:Song|Title)\s*:\s*(.+)$|^#{1,2}\s+(.+)$',re.I)
    records=[];title='';lines=[]
    for line in value.replace('\r\n','\n').replace('\r','\n').split('\n'):
        match=marker.fullmatch(line.strip())
        if match:
            if any(x.strip() for x in lines): records.append(dict(title=title,lyrics='\n'.join(lines)))
            title=(match[1] or match[2]).strip();lines=[]
        else: lines.append(line)
    if any(x.strip() for x in lines):records.append(dict(title=title,lyrics='\n'.join(lines)))
    return records or [dict(lyrics=value)]


def _records_from_csv(data):
    reader=csv.DictReader(io.StringIO(_decode_text(data)))
    if not reader.fieldnames or not {'title','lyrics'} <= {x.lower() for x in reader.fieldnames}:
        raise ValueError('CSV needs title and lyrics columns.')
    rows=list(reader)
    if len(rows)>MAX_SONGS: raise ValueError('Too many songs in this file.')
    return [{k.lower():v for k,v in row.items()} for row in rows]


def _records_from_sqlite(data):
    if not data.startswith(b'SQLite format 3\x00'): raise ValueError('Invalid SQLite database.')
    try:
        return _read_sqlite_checked(data)
    except sqlite3.Error as exc:
        raise ValueError('Unsupported or damaged SQLite song database.') from exc


def _read_sqlite_checked(data):
    from .song_store import split_lyrics, decode_source_song
    with TemporaryDirectory() as temp:
        path=Path(temp)/'source.sqlite3';path.write_bytes(data)
        with sqlite3.connect(f'file:{path}?mode=ro&immutable=1',uri=True) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'sm' in tables:
                columns={r[1] for r in db.execute('PRAGMA table_info(sm)')}
                if not {'name','cat','lyrics','lyrics2','title2'} <= columns:
                    raise ValueError('Unsupported legacy song database schema.')
                if db.execute('SELECT count(*) FROM sm').fetchone()[0]>MAX_SONGS:
                    raise ValueError('Select a smaller database batch (up to 12,000 songs).')
                result=[]
                font = 'font' if 'font' in columns else "'' AS font"
                for row in db.execute(f'SELECT name,cat,lyrics,lyrics2,title2,{font} FROM sm'):
                    title=(row['title2'] or '').strip()
                    if title.lower()=='null':title=''
                    title=title or (row['name'] or '').strip()
                    parts=split_lyrics(row['lyrics'])
                    parts=decode_source_song(parts,row['cat'],title,row['font'])
                    result.append(dict(title=title,lyrics='\n\n'.join(parts)))
                return result
            if {'songs','stanzas'} <= tables:
                columns={r[1] for r in db.execute('PRAGMA table_info(songs)')}
                if not {'id','title','language'} <= columns:
                    raise ValueError('Unsupported Church View song database schema.')
                if db.execute('SELECT count(*) FROM songs').fetchone()[0]>MAX_SONGS:
                    raise ValueError('Select a smaller database batch (up to 12,000 songs).')
                return [dict(title=row['title'],language=row['language'],
                    stanzas=[dict(lyrics=s['lyrics'],stanza_type=s['stanza_type']) for s in db.execute(
                        'SELECT lyrics,stanza_type FROM stanzas WHERE song_id=? ORDER BY sort_order,id',(row['id'],))])
                    for row in db.execute('SELECT id,title,language FROM songs')]
    raise ValueError('Unsupported SQLite song database.')


def read_import(name, data, *, ocr_language='tam+eng'):
    if not isinstance(name,str) or not isinstance(data,bytes) or len(data)>MAX_FILE:
        raise ValueError('Invalid or oversized import file (64 MiB maximum).')
    suffix=Path(name).suffix.lower()
    if suffix=='.txt': records=_split_document_songs(_decode_text(data))
    elif suffix=='.docx': records=_split_document_songs(_docx_text(data))
    elif suffix=='.pdf': records=_split_document_songs(_pdf_text(data))
    elif suffix=='.csv': records=_records_from_csv(data)
    elif suffix=='.json': records=_records_from_json(data)
    elif suffix in ('.sqlite3','.sqlite','.db'): records=_records_from_sqlite(data)
    elif suffix in ('.png','.jpg','.jpeg','.webp'):
        if not (data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff') or
                data.startswith(b'RIFF') and data[8:12]==b'WEBP'):
            raise ValueError('The selected image format is invalid.')
        lyrics,engine=_ocr(data,suffix,ocr_language)
        records=[dict(lyrics=lyrics,ocr_review=True,ocr_engine=engine)]
    else: raise ValueError('Supported files: TXT, PDF, DOCX, CSV, JSON, SQLite, PNG, JPG and WEBP.')
    songs=[]; invalid=[]
    for index,record in enumerate(records[:MAX_SONGS]):
        try:
            if not isinstance(record,dict): raise ValueError('Expected a song record.')
            if isinstance(record.get('stanzas'),list):
                raw='\n\n'.join(str(x.get('lyrics','')) for x in record['stanzas'] if isinstance(x,dict))
            else: raw=record.get('lyrics','')
            song=suggest_song(raw,title=str(record.get('title') or ''),source_url=str(record.get('source_url') or ''),
                              attribution=str(record.get('attribution') or ''))
            if isinstance(record.get('stanzas'),list):
                song['stanzas']=[dict(lyrics=str(x.get('lyrics','')).strip(),stanza_type=x.get('stanza_type','Unlabelled stanza'))
                                 for x in record['stanzas'] if isinstance(x,dict) and str(x.get('lyrics','')).strip()]
            if record.get('language') in ('Tamil','English','Mixed','Other'): song['language']=record['language']
            if record.get('ocr_review'): song['ocr_review']=True
            if record.get('ocr_engine'): song['ocr_engine']=record['ocr_engine']
            songs.append(song)
        except (ValueError,TypeError) as exc: invalid.append(dict(index=index+1,error=str(exc)))
    return dict(songs=songs,invalid=invalid,total=len(records),format=suffix.lstrip('.'))
