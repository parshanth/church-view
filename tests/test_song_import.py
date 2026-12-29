import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from backend.song_import import clean_lyrics, detect_stanzas, read_import, suggest_song, validate_url
from backend.web import Application


class SongImportTests(unittest.TestCase):
    def test_cleaning_preserves_repeated_lyrics_and_original(self):
        raw='Home\nhttps://example.org\n\nபல்லவி\nநன்றி இயேசுவே\nநன்றி இயேசுவே\n\nVerse 2\nGrace, grace!'
        review=clean_lyrics(raw)
        self.assertEqual(review['original'],raw)
        self.assertEqual(review['removed'],['Home','https://example.org'])
        song=suggest_song(raw)
        self.assertEqual(song['title'],'நன்றி இயேசுவே')
        self.assertEqual([s['stanza_type'] for s in song['stanzas']],['Pallavi','Verse'])
        self.assertEqual(song['stanzas'][0]['lyrics'].count('நன்றி இயேசுவே'),2)
        self.assertEqual(detect_stanzas('Chorus\nSing\n\nBridge\nMore')[0]['stanza_type'],'Chorus')

    def test_txt_csv_json_and_docx_import(self):
        txt=b'Song: First Hymn\nLine one\n\nChorus\nLine two\nSong: Second Hymn\nLast line'
        result=read_import('songs.txt',txt)
        self.assertEqual([x['title'] for x in result['songs']],['First Hymn','Second Hymn'])
        self.assertEqual(result['songs'][0]['stanzas'][1]['stanza_type'],'Chorus')
        csv_data=b'title,lyrics\nCSV Hymn,"First line\n\nSecond line"\n'
        self.assertEqual(read_import('songs.csv',csv_data)['songs'][0]['title'],'CSV Hymn')
        json_data=json.dumps({'songs':[{'title':'JSON Hymn','stanzas':[{'lyrics':'Line 1','stanza_type':'Verse'},
            {'lyrics':'Line 2','stanza_type':'Chorus'}]}]}).encode()
        self.assertEqual(read_import('songs.json',json_data)['songs'][0]['stanzas'][1]['stanza_type'],'Chorus')
        doc=io.BytesIO()
        with ZipFile(doc,'w') as archive:
            archive.writestr('word/document.xml','''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
                <w:p><w:r><w:t>Title: தமிழ் பாடல்</w:t></w:r></w:p>
                <w:p><w:r><w:t>நன்றி இயேசுவே</w:t></w:r></w:p></w:body></w:document>''')
        self.assertEqual(read_import('songs.docx',doc.getvalue())['songs'][0]['stanzas'][0]['lyrics'],'நன்றி இயேசுவே')

    def test_pdf_and_legacy_sqlite_import(self):
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
        writer=PdfWriter();page=writer.add_blank_page(300,300)
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
        stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 40 250 Td (Amazing grace) Tj ET')
        page[NameObject('/Contents')]=writer._add_object(stream)
        pdf=io.BytesIO();writer.write(pdf)
        self.assertEqual(read_import('song.pdf',pdf.getvalue())['songs'][0]['title'],'Amazing grace')
        with TemporaryDirectory() as temp:
            path=Path(temp)/'legacy.db'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE sm (name TEXT,cat TEXT,lyrics TEXT,lyrics2 TEXT,title2 TEXT)')
                db.execute('INSERT INTO sm VALUES (?,?,?,?,?)',('Roman title','VV Tamil 2021','தமிழ் வரி<slide>இரண்டாம் வரி','','தமிழ் பாடல்'))
            result=read_import('legacy.db',path.read_bytes())
            self.assertEqual(result['songs'][0]['title'],'தமிழ் பாடல்')
            self.assertEqual(len(result['songs'][0]['stanzas']),2)

    def test_temporary_song_projects_without_persisting(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            app=Application('ta',temp,tamil_model=temp,song_database=root/'songs.sqlite3',song_source=root/'missing.db')
            app.songs.import_thread.join()
            app.choose('John',3,16);app.go_live();before=app.projection
            song=app.create_temporary_song({'title':'Temporary Hymn','language':'English','stanzas':[
                {'lyrics':'Opening line'},{'lyrics':'Final line'}]})
            self.assertIs(app.projection,before)
            self.assertEqual(app.songs.search('Temporary Hymn')['total'],0)
            app.project_song(song['id'],1)
            app.step_song_stanza(1)
            self.assertEqual(app.projection['texts']['en'],'Final line')
            app.discard_temporary_song(song['id'])
            self.assertEqual(app.projection['texts']['en'],'Final line')
            permanent=app.songs.save(song)
            self.assertEqual(app.songs.search('Temporary Hymn')['songs'][0]['id'],permanent['id'])

    def test_import_source_attribution_survives_edit_and_restart(self):
        with TemporaryDirectory() as temp:
            from backend.song_store import SongStore
            root=Path(temp)
            store=SongStore(root/'songs.sqlite3',root/'missing.db');store.import_thread.join()
            song=store.save({'title':'Source Hymn','language':'English','stanzas':[{'lyrics':'First line'}],
                'source_url':'https://example.org/hymn','attribution':'Used with permission','import_format':'website'})
            store.save({'title':'Source Hymn','language':'English','stanzas':[{'lyrics':'Edited line'}]},song['id'])
            again=SongStore(root/'songs.sqlite3',root/'missing.db');again.import_thread.join()
            loaded=again.get(song['id'])
            self.assertEqual((loaded['source_url'],loaded['attribution'],loaded['import_format']),
                             ('https://example.org/hymn','Used with permission','website'))

    def test_bulk_preview_duplicates_and_third_stanza_search(self):
        from backend.song_store import SongStore
        with TemporaryDirectory() as temp:
            root=Path(temp);store=SongStore(root/'songs.sqlite3',root/'missing.db');store.import_thread.join()
            data='Song: தமிழ் பாடல்\nVerse 1\nமுதல் வரி\n\nVerse 2\nஇரண்டாம் வரி\n\nVerse 3\nநன்றி இயேசுவே'
            preview=read_import('book.txt',data.encode())['songs'][0]
            self.assertEqual(store.bulk_duplicates([preview]),[None])
            saved=store.save(preview)
            self.assertEqual(store.bulk_duplicates([preview]),[saved['id']])
            found=store.search('nanri yesuve')['songs'][0]
            self.assertEqual((found['id'],found['match_stanza']),(saved['id'],3))

    def test_invalid_inputs_and_ocr_dependency_failure(self):
        with self.assertRaises(ValueError): validate_url('file:///private/etc/passwd')
        with self.assertRaises(ValueError): read_import('bad.db',b'not a database')
        with self.assertRaises(ValueError): read_import('bad.docx',b'not a zip')
        with self.assertRaises(ValueError): read_import('image.png',b'not an image')

    def test_english_ocr_requires_review_when_available(self):
        try:
            from PIL import Image,ImageDraw,ImageFont
            import Vision
        except ImportError:
            self.skipTest('macOS Vision and Pillow test tools are unavailable')
        font_path=Path('/System/Library/Fonts/Supplemental/Arial.ttf')
        if not font_path.is_file(): self.skipTest('Test font unavailable')
        image=Image.new('RGB',(1000,220),'white')
        ImageDraw.Draw(image).text((40,45),'Amazing Grace',font=ImageFont.truetype(str(font_path),58),fill='black')
        data=io.BytesIO();image.save(data,format='PNG')
        import shutil
        if not shutil.which('tesseract'):
            with self.assertRaisesRegex(ValueError,'Tamil OCR is unavailable'):
                read_import('song.png',data.getvalue())
        result=read_import('song.png',data.getvalue(),ocr_language='eng')
        self.assertIn('Amazing Grace',result['songs'][0]['cleaned'])
        self.assertTrue(result['songs'][0]['ocr_review'])


if __name__=='__main__': unittest.main()
