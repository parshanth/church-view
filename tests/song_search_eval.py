"""Curated real songs.db search probes. Run with: python tests/song_search_eval.py DB_PATH"""
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.song_store import SongStore, SOURCE

# ID and stanza refer to the imported local database, not source sm IDs.
CASES = [
    ('Exact Tamil title','என்னை மறவா இயேசு நாதா',[1467,1481],1),
    ('Partial Tamil title','என்னை மறவா',[1467,1481],1),
    ('Tamil title in Latin','ennai marava yesu natha',[1467,1481],1),
    ('Repeated vowel','ennai maravaa yesu naathaa',[1467,1481],1),
    ('Misspelling','ennay maravaa',[1467,1481],1),
    ('Exact English title','Alas And Did My Savior Bleed',[7],1),
    ('Partial English title','Savior Bleed',[7],1),
    ('Second stanza English','Would He devote that sacred head',[7],2),
    ('Third stanza English','Was it for crimes that I have done',[7],3),
    ('Final stanza English','Here Lord I give myself away',[7],10),
    ('Second stanza Tamil','வல்ல ஜீவ வாக்குத்தத்தங்கள்',[1467,1481],2),
    ('Third stanza Tamil','பயப்படாதே வலக்கரத்தாலே',[1467,1481],3),
    ('Final stanza Tamil','என்னை முற்றும் ஒப்புவித்தேனே',[1467,1481],8),
    ('Tamil lyrics in Latin','payapadathe valakarathale',[1467,1481],3),
    ('Mixed query','என்னை marava',[1467,1481],1),
    ('Tamil phrase','என் கிருபை உனக்குப் போதும்',[1345],1),
    ('English stanza three','Shepherds why this jubilee',[8],3),
    ('English stanza final','See within a manger laid',[8],5),
    ('Shared title','ஆத்துமாவே நன்றி சொல்லு',[967,970,971],1),
]


def evaluate(path):
    store = SongStore.__new__(SongStore)
    store.path = Path(path)
    store.source = SOURCE
    store.import_thread = None
    store.indexed = 0
    store.index_total = 0
    with store.connect() as db:
        store.fts = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='song_search_fts'").fetchone())
    output = []
    for label, query, ids, stanza in CASES:
        start = perf_counter()
        result = store.search(query)
        latency = (perf_counter()-start)*1000
        top = result['songs'][:5]
        output.append(dict(label=label,query=query,expected_ids=ids,expected_stanza=stanza,
                           top_ids=[r['id'] for r in top],top_stanza=top[0]['match_stanza'] if top else None,
                           top1=bool(top and top[0]['id'] in ids),top5=any(r['id'] in ids for r in top),
                           stanza_correct=bool(top and top[0]['id'] in ids and top[0]['match_stanza']==stanza),
                           latency_ms=round(latency,2)))
    return dict(index=store.status(), cases=output,
                top1=sum(c['top1'] for c in output),top5=sum(c['top5'] for c in output),
                stanza_correct=sum(c['stanza_correct'] for c in output),count=len(output))


if __name__ == '__main__':
    print(json.dumps(evaluate(sys.argv[1]),ensure_ascii=False,indent=2))
