# Phase 2 offline song search

Measured on 2026-12-19 with the bundled `songs.db`, a local SQLite database, and the project's Python virtual environment. See [the case results](PHASE2_SEARCH_EVAL.json) and [the reproducible evaluator](../tests/song_search_eval.py).

## Indexed library and migration

- Imported **9,822 songs** and **49,156 stanzas**; one source row lacked usable content.
- First import and index: **15.34 seconds** on this Mac. Indexing runs in the library worker thread and reports indexed song counts. Search documents are rebuilt only when the index version changes or records are missing; adding, editing, repairing, and deleting a song updates its documents in the same transaction.
- Local database schema version **2** adds `song_search_docs`, trigram FTS5 `song_search_fts` when supported, `song_search_meta` with search index version **4**, `song_favourites`, and `song_recent`. If FTS5 is unavailable, search uses the stored normalized documents.
- The original source database and source transliterations remain unchanged. The local indexed database measured **336 MiB** after import; the distributed ZIP contains the source database and builds the local index on first run.

## Search method

Tamil Unicode is converted locally to practical Latin spellings, including each title and stanza. Existing source transliterations are indexed alongside generated forms. Case, Unicode presentation forms, punctuation, long vowels, repeated letters, and selected Tamil phonetic variants are normalized for a separate phonetic signal. Original Tamil remains in the UI and projector.

FTS5 trigram substring searches retrieve a bounded set of stanza candidates; a three-character fallback retrieves candidates for misspellings. Ranking combines exact original title, alias and lyric phrases; romanized title and lyric phrases; and RapidFuzz phonetic similarity. Weak fuzzy candidates are rejected. Results group matches by song while retaining stanza number, line snippet, and the original stanza ID. Recent and favourite status break score ties only.

## Evaluation

The 19 curated queries use actual song titles and stanzas from the bundled library. They cover Tamil and English titles, partial titles, romanized Tamil, a misspelling, repeated vowels, mixed script, second, third, and final stanzas, and a shared title. Top-1 song: **19/19**; top-5 song: **19/19**; top result's stanza: **19/19**. These are curated cases, not a representative estimate of all typing patterns or all source languages.

Latency for these 19 queries: median **70.44 ms**, mean **94.26 ms**, p95 **136.33 ms**, maximum **154.22 ms**, excluding the 120 ms UI debounce. The 100 ms target was missed on several queries. Broad phrases and typo candidate expansion remain slower. An unknown query returned no songs in 92.78 ms in a separate benchmark.

## Verification and limits

- Eight focused song tests pass, including search after add/edit/delete, duplicate review, persisted favourites and recents, index restart, transliteration variants, source preservation, and Bible/projector independence.
- The full test suite passed **152/152** with loopback permission. An earlier sandboxed run blocked the browser fallback test from binding a local port; that same test passed in the final run.
- The Windows portable ZIP passed archive validation and contains `songs.db`, `song_search.py`, the updated frontend, and RapidFuzz. Windows launch and a physical projector were not available for hands-on verification.
- The phonetic rules are deliberately conservative. Novel spelling variants, short one or two character misspellings, and languages outside Tamil and English can still miss. The 19 cases showed no failures, but this does not establish general search accuracy. The FTS5 fallback scans indexed document text and has not been benchmarked on the full library.
