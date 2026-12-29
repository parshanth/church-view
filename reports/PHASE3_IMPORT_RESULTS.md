# Phase 3 smart song importing — 2026-12-19

## Implemented

- Local song search remains first. **Search Online** explicitly opens the current query; it never sends each keystroke online. The native app opens an owned pywebview window for the external site with no Church View Python bridge. The Songs panel keeps Back, Forward, Refresh, address, Import Selected Text, Open Externally and Close controls. The current projector state is untouched. Browser-only mode opens the external browser and supports clipboard import.
- **Quick Add Song** suggests title, language and stanzas as lyrics are pasted. Save and Open, Save and Project, and Use Temporarily share the existing editor and projector formatter. Temporary songs live only in memory, have their own library section, support stanza navigation, and can be saved permanently later.
- Clipboard import reads only on click or the configurable Ctrl/Cmd + Shift + V shortcut. The operator can turn the shortcut off or choose Ctrl/Cmd + Alt + V.
- The shared import preview shows original text, cleaned lyrics, editable stanza cards, source URL, attribution, duplicate choices and an undo cleaning action. Existing song editing still works. Importing or browsing does not project until Save and Project or a stanza click.
- File import supports TXT, text based PDF, DOCX, CSV (`title` and `lyrics` columns), JSON song records, Church View SQLite databases, the inspected `sm` schema from `songs.db`, and PNG/JPG/WEBP image OCR where an offline engine supports the selected language. Explicit `Song:` or `Title:` headings can split a document into multiple reviewable songs. Bulk review supports selection, per-song review, split, merge, duplicate choices and progress.
- New permanent songs use the existing song store and Phase 2 index immediately. The original `songs.db`, prior edits, favourites and recent history are preserved. New local song columns store `source_url`, `attribution` and `import_format`.

## Cleaning and stanza detection

The backend normalizes whitespace and simple HTML line breaks, removes only clear navigation, standalone URLs, social links and advertisement labels, and keeps a copy of the original. It recognizes Verse, Chorus, Bridge, Pre-Chorus, Pallavi, Saranam, பல்லவி, சரணம் and numbered stanza headings. It preserves intentional repeated lyric lines and lets the operator correct all structure in the existing stanza cards. No website is scraped or saved automatically.

## Verification

- **162 automated tests passed.** Added tests cover conservative cleaning, Tamil labels, repeated lyrics, TXT/CSV/JSON/DOCX/PDF/SQLite parsing, English image OCR, temporary projection, source metadata persistence, bulk duplicate review, third-stanza transliteration search, and isolation of the native song browser from the projector.
- The live local HTTP server returned reviewed Tamil/English stanza metadata, two-song TXT previews and session-only songs. A request with an external Origin was rejected with HTTP 403. A DOM-based smoke check opened Quick Add, created a two-stanza temporary song and confirmed projection was unchanged.
- The actual **23 MiB** bundled `songs.db` produced **9,823 detected rows**, **9,822 valid previews**, **one invalid row** in **1.45 seconds**. A bulk duplicate pass against an already imported copy matched **9,822/9,822** in **1.67 seconds**. These figures cover preview and duplicate detection, not saving 9,822 songs through the operator UI.
- Synthetic English image text `Amazing Grace` was recognized locally with macOS Vision and marked for review. macOS Vision on this machine did not list Tamil among its recognition languages. No real Tamil songbook image was available, so **Tamil OCR accuracy is unmeasured**.
- The **170.6 MiB** Windows portable ZIP passed archive integrity checks and contains `song_import.py`, pypdf, the updated UI and the original `songs.db`. Windows launch and a physical projector were not available for hands-on testing.

## Limits and incomplete functionality

- Online search URL generation and native browser controls were unit tested, but real lyrics websites, blocked WebView pages and internet failures were not tested end to end. The user can open a site externally and import copied text. Automatic site specific lyrics extraction is not implemented; the user must select or paste permitted lyrics.
- Tamil image OCR requires a local Tesseract binary and Tamil language data. The Windows ZIP **does not bundle either**, so Tamil image import there reports an actionable error. English-only OCR works on this Mac through Vision; it is not available in the Windows ZIP without Tesseract. OCR always requires review and never projects automatically.
- PDF extraction handles text layers only; scanned PDFs need OCR or manual entry. DOCX and PDF page layout can lose reading order. Document splitting uses explicit song headings and allows manual split/merge because ambiguous boundaries cannot be inferred reliably.
- Bulk saves run as individual indexed song saves with visible progress; no atomic all-or-nothing import or resume journal is provided. The full 9,822-song bulk save was not run. Duplicate similarity checks may require per-song review and are intentionally conservative.
- The browser toolbar resides in the operator Songs panel while the external page is shown in a separate owned native window. Page selection can fail on sites with restrictive script policies; clipboard import is the fallback.

## Files

Core: `backend/song_import.py`, `backend/song_store.py`, `backend/web.py`, `backend/desktop.py`.

UI: `frontend/index.html`, `frontend/songs.js`, `frontend/style.css`.

Packaging: `backend/requirements.txt`, `installer/windows-requirements.txt`, `installer/build_windows.py`, `dist/Church-View-Windows-x64-phase3-import.zip`.

Verification and docs: `tests/test_song_import.py`, `tests/test_desktop.py`, `README.md`, this report.
