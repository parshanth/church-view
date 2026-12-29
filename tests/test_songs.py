import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.song_store import SongStore, split_lyrics
from backend.song_search import romanize, phonetic
from backend.web import Application, song_slides


class SongTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'user.sqlite3'
        self.source = Path(self.temp.name) / 'source.db'
        with sqlite3.connect(self.source) as conn:
            conn.execute('CREATE TABLE sm (id INTEGER PRIMARY KEY,name TEXT,cat TEXT,lyrics TEXT,lyrics2 TEXT,title2 TEXT)')
            conn.execute('INSERT INTO sm VALUES (1,?,?,?,?,?)', ('En Kirubai','VV Tamil 2021',
                'என் கிருபை<BR>நிலைக்கும்<slide>இரண்டாம் வரி<slide>மூன்றாம் கிருபை',
                'En kirubai<slide>irandam vari<slide>moondram kirubai','என் கிருபை'))
            conn.execute('INSERT INTO sm VALUES (2,?,?,?,?,?)', ('Amazing Grace','English1',
                'Amazing grace<BR>how sweet<slide>was blind<slide>now I see','',None))
        self.store = SongStore(self.db,self.source)
        self.store.import_thread.join()

    def test_import_and_restart_preserve_stanzas_and_transliteration(self):
        self.assertEqual(self.store.status()['count'],2)
        song=self.store.get(1)
        self.assertEqual(song['title'],'என் கிருபை')
        self.assertEqual(song['alternate_title'],'En Kirubai')
        self.assertEqual(song['stanzas'][2]['lyrics'],'மூன்றாம் கிருபை')
        self.assertEqual(song['stanzas'][2]['transliteration'],'moondram kirubai')
        reordered=self.store.save({'title':song['title'],'language':'Tamil','stanzas':[
            {'lyrics':song['stanzas'][2]['lyrics'],'stanza_type':'Verse'},
            {'lyrics':song['stanzas'][0]['lyrics'],'stanza_type':'Verse'}]},song['id'])
        self.assertEqual(reordered['stanzas'][0]['transliteration'],'moondram kirubai')
        again=SongStore(self.db,self.source);again.import_thread.join()
        self.assertEqual(again.status()['count'],2)
        self.assertEqual(again.status()['import_result']['skipped'],2)

    def test_search_edit_delete_and_tombstone(self):
        match=self.store.search('மூன்றாம் கிருபை')['songs'][0]
        self.assertEqual(match['match_stanza'],3)
        song=self.store.save({'title':'புதிய பாடல்','language':'Tamil','stanzas':[
            {'lyrics':'முதல்','stanza_type':'Pallavi'}, {'lyrics':'மூன்றாம்','stanza_type':'Saranam'},
            {'lyrics':'இரண்டாம்','stanza_type':'Verse'}]})
        self.assertEqual([s['lyrics'] for s in song['stanzas']],['முதல்','மூன்றாம்','இரண்டாம்'])
        self.store.save({'title':song['title'],'language':'Tamil','stanzas':[
            {'lyrics':'இரண்டாம்','stanza_type':'Verse'}, {'lyrics':'முதல்','stanza_type':'Pallavi'}]},song['id'])
        self.assertEqual(self.store.get(song['id'])['stanzas'][0]['lyrics'],'இரண்டாம்')
        self.store.delete(1)
        again=SongStore(self.db,self.source);again.import_thread.join()
        self.assertEqual(again.status()['count'],2)
        with self.assertRaises(ValueError): again.get(1)

    def test_paste_and_projection_are_independent_of_bible(self):
        self.assertEqual(split_lyrics(' First\r\nLine\r\n\r\n\r\nSecond\rThird '),['First\nLine','Second\nThird'])
        app=Application('ta',self.temp.name,tamil_model=self.temp.name,
                        song_database=self.db,song_source=self.source)
        app.songs.import_thread.join()
        app.choose('John',3,16);app.go_live()
        app.project_song(1,3)
        projected=app.projection
        app.songs.delete(1)
        self.assertIs(app.projection,projected)
        app.step_song(-1)
        self.assertEqual(app.projection['stanza_number'],2)
        app.step_song_stanza(-1)
        self.assertEqual((app.projection['stanza_number'],app.projection['slide_number']), (1,0))
        app.step_song_stanza(1)
        self.assertEqual((app.projection['stanza_number'],app.projection['slide_number']), (2,0))
        app.toggle_black();self.assertTrue(app.snapshot()['screen_black'])
        app.toggle_black();self.assertFalse(app.snapshot()['screen_black'])
        app.clear_lyrics();self.assertIsNone(app.projection)
        app.go_live();self.assertEqual(app.projection['title'],'யோவான் 3:16')

    def test_long_stanza_is_split_without_changing_storage(self):
        lyric='\n'.join(['தமிழ் பாடல் நீண்ட வரி '*7]*12)
        slides=song_slides(lyric)
        self.assertGreater(len(slides),1)
        self.assertTrue(all(len(slide.splitlines())<=5 for slide in slides))

    def test_legacy_tamil_is_repaired_without_overwriting_a_local_edit(self):
        encoded='Mde;j kfpo;r;rp mg;gh<BR>vg;NghJk; ,Uf;ifapNy<slide>fh;j;jh; ePh; nra;j ed;ik'
        with sqlite3.connect(self.source) as db:
            db.execute('INSERT INTO sm VALUES (3,?,?,?,?,?)',
                       ('Aanantha Magizhchi','VV Tamil 2021',encoded,'','ஆனந்த மகிழ்ச்சி'))
            db.execute('INSERT INTO sm VALUES (4,?,?,?,?,?)',
                       ('Dvrwq','VV Nyishi Songs','Dvrwq nam paql doo do','',''))
        self.store.import_source()
        song=self.store.search('ஆனந்த மகிழ்ச்சி',language='Tamil')['songs'][0]
        self.assertEqual(self.store.get(song['id'])['stanzas'][0]['lyrics'].splitlines()[0],
                         'ஆனந்த மகிழ்ச்சி அப்பா')
        self.assertEqual(self.store.search('Dvrwq',language='English')['total'],0)
        self.assertEqual(self.store.search('Dvrwq',language='Other')['total'],1)
        with self.store.connect() as db:
            db.execute('UPDATE stanzas SET lyrics=? WHERE song_id=? AND sort_order=0',
                       ('My corrected Tamil verse',song['id']))
            db.execute('UPDATE stanzas SET lyrics=? WHERE song_id=? AND sort_order=1',
                       ('fh;j;jh; ePh; nra;j ed;ik',song['id']))
            db.commit()
        self.store.import_source()
        repaired=self.store.get(song['id'])
        self.assertEqual(repaired['stanzas'][0]['lyrics'],'My corrected Tamil verse')
        self.assertIn('கர்த்தர் நீர்',repaired['stanzas'][1]['lyrics'])

    def test_ananthi_upgrade_repairs_previous_conversion_and_keeps_edits(self):
        from backend.song_store import decode_source_stanza, split_lyrics
        encoded = "Muhjpf;f Tondhk;<slide>njt thr!;jyk; ,';nf"
        category = 'VV Tamil 2021'
        with sqlite3.connect(self.source) as db:
            db.execute('ALTER TABLE sm ADD COLUMN font TEXT')
            db.execute('INSERT INTO sm VALUES (5,?,?,?,?,?,?)',
                       ('Arathika koodinom', category, encoded, '', '', 'Tamil-Ananthi'))
        self.store.import_source()
        with self.store.connect() as db:
            song_id = db.execute("SELECT id FROM songs WHERE source_id='5'").fetchone()[0]
            db.execute('UPDATE stanzas SET lyrics=? WHERE song_id=? AND sort_order=0',
                       ('எனது திருத்தம்', song_id))
            db.execute('UPDATE stanzas SET lyrics=? WHERE song_id=? AND sort_order=1',
                       (decode_source_stanza(split_lyrics(encoded)[1], category), song_id))
        self.store.import_source()
        lyrics = [stanza['lyrics'] for stanza in self.store.get(song_id)['stanzas']]
        self.assertEqual(lyrics, ['எனது திருத்தம்', 'தேவ வாசஸ்தலம் இங்கே'])

    def test_offline_transliteration_search_and_persistence(self):
        self.assertEqual(romanize('என்னை மறவா'), 'ennai maravaa')
        self.assertEqual(phonetic('marava'), phonetic('maravaa'))
        song=self.store.save({'title':'என்னை மறவா இயேசு நாதா','language':'Tamil','stanzas':[
            {'lyrics':'முதல் வரி'}, {'lyrics':'இரண்டாம் வரி'}, {'lyrics':'நன்றி இயேசுவே\nஎன்னை மறவா'}]})
        for query in ('என்னை மறவா','ennai marava','nanri yesuve','nandri iyesuve'):
            result=self.store.search(query)['songs']
            self.assertTrue(any(r['id']==song['id'] for r in result),query)
        matched=next(r for r in self.store.search('nanri yesuve')['songs'] if r['id']==song['id'])
        self.assertEqual(matched['match_stanza'],3)
        self.assertEqual(matched['matches'][0]['line_number'],1)
        restarted=SongStore(self.db,self.source);restarted.import_thread.join()
        self.assertTrue(any(r['id']==song['id'] for r in restarted.search('nanri yesuve')['songs']))
        self.assertEqual(restarted.status()['indexed_songs'],3)
        self.assertEqual(restarted.status()['indexed_stanzas'],9)

    def test_favourites_recent_and_index_updates(self):
        song=self.store.save({'title':'New song','language':'English','stanzas':[{'lyrics':'Unique final stanza'}]})
        self.assertEqual(self.store.search('unique final')['songs'][0]['id'],song['id'])
        self.store.favourite(song['id'],True)
        self.store.projected(song['id'])
        self.assertEqual(self.store.search(filter='favourites')['total'],1)
        self.assertEqual(self.store.search(filter='recent')['songs'][0]['projection_count'],1)
        self.store.save({'title':'New song','language':'English','stanzas':[{'lyrics':'Changed final stanza'}]},song['id'])
        self.assertEqual(self.store.search('unique final')['total'],0)
        self.assertEqual(self.store.search('changed final')['songs'][0]['id'],song['id'])
        restarted=SongStore(self.db,self.source);restarted.import_thread.join()
        self.assertTrue(restarted.get(song['id'])['favourite'])
        self.assertEqual(restarted.search(filter='recent')['total'],1)
        restarted.delete(song['id'])
        self.assertEqual(restarted.search('changed final')['total'],0)
        self.assertEqual(restarted.search(filter='favourites')['total'],0)

    def test_duplicate_review_and_explicit_add_anyway(self):
        data={'title':'Shared hymn','language':'English','stanzas':[{'lyrics':'A distinctive refrain'}]}
        first=self.store.save(data)
        self.assertEqual(self.store.duplicates(data['title'],data['stanzas'])[0]['id'],first['id'])
        with self.assertRaises(ValueError): self.store.save(data)
        second=self.store.save(data | {'allow_duplicate':True})
        self.assertNotEqual(first['id'],second['id'])
        ids={song['id'] for song in self.store.search('A distinctive refrain')['songs']}
        self.assertTrue({first['id'],second['id']} <= ids)
