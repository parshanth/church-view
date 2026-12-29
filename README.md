# Church View

Church View is an offline Bible presenter with separate operator and projector windows. The portable Windows x64 preview includes Tamil speech recognition and both Tamil and English Bible text. Recognition is experimental. Check the selected verse before showing it on the projector.

## Start Church View

On this Mac, double-click **Open Church View.command** in the project folder. It opens the operator window and starts the local backend. Choose a verse and click **Go live** to open the projector window. Close the operator window to stop the app. If macOS asks for microphone access, allow it for Terminal.

To start the same app from Terminal instead, run `./Open\ Church\ View.command` from the project folder. The existing `backend/.venv` is required; see [Setup](#setup) if it is missing.

On Windows, send `dist/Church-View-Windows-x64-preview-2026-12-19-r10.zip` to the other laptop, extract the entire ZIP, and double-click **Church View.exe**.
If Windows blocks the desktop window, use **Open Church View in Browser.cmd** from the extracted folder. The browser option keeps a command window open until you press Enter to exit.

For frontend changes, start with `frontend/index.html` (main screen), `frontend/style.css` (appearance), and `frontend/app.js` (interactions). The second screen uses `frontend/projector.html` and `frontend/projector.js`.

The commands below are for development and diagnostics; the launcher above is the normal way to run the app.

## Windows portable preview

In **Settings → Bible screen background**, choose **Add image or video** and select a local JPEG, PNG, WebP, MP4, or WebM file. The selection appears on the operator preview and the second screen. Videos play silently and loop. Select a saved thumbnail to switch backgrounds, or choose **Use default background** for the ash-to-black design. The app copies chosen files into `media/` beside the source code, or into `runtime/media/` in the extracted Windows package. New Windows ZIP builds include the project's `media/` folder and its selected background. Keep the extracted Windows folder writable to add backgrounds there.

Church View now uses native desktop windows through pywebview. No external
browser is launched. The projector opens as a second application window.
The Church View logo is used for the Windows executable and browser tab.
Native desktop mode needs WebView2 Runtime and .NET Framework 4.6.2 or newer. The browser option uses the laptop's default browser.
Closing the operator window closes the projector and stops the backend.

Extract the Windows ZIP and double-click **Church View.exe**. Connect the projector, choose a verse, and click **Go live**. The desktop app tries to switch Windows to Extend if needed, then opens the projector window full screen on the other display. If Windows cannot detect it, press Windows + P, choose Extend, and try again.

Listening starts automatically. A spoken book focuses Chapter, then entering a chapter focuses Verse. Type multi-digit numbers in one burst. Choose a verse and press **Go live** to start projection. While the Bible projector is live, choosing another complete verse updates it automatically. A book or chapter alone leaves the current projected verse in place. The button becomes **Go black**; press it to make the projector black. Press **Go live** again to show the currently selected verse. **Close** shuts the projector window without closing the operator app.

To build the preview from source, install Zig 0.14.1 on PATH, use Python 3.11+ with pip and install the Tamil model described below. Run `python installer/build_windows.py`. The build downloads the pinned embedded Python and Windows wheels. The archive excludes recordings, corrections and reports. Windows hardware testing and signing are pending. For a local desktop preview run `backend/.venv/bin/python -m backend.desktop`. The original full recognition pipeline remains available through `backend.web`.

See [development status](DEVELOPMENT.md) and [measured results](reports/PHASE1_RESULTS.md).

## Open the Church View screen

```sh
backend/.venv/bin/python -m backend.web --language ta
```

Open **http://127.0.0.1:8765**. Listening starts automatically and stays active while the page is open. The app uses the microphone on the computer running Python and the same cached offline recognizers as the CLI. Allow microphone access for the terminal/editor on macOS. The status indicates model loading, active listening, or a microphone error; interrupted listening retries automatically with a bounded delay. Correcting a reference pauses listening; saving or cancelling resumes it. Stop the Python server to end microphone capture completely.

The top row selects the book, chapter and verse as recognition arrives. A complete reference displays only that verse below. A new book clears the previous verse until its numbers arrive. Ranges or multiple references display their first verse only. Low-confidence results retain the recognizer's review label; check the selection and correct it with the dropdowns if needed. Recognition accuracy is unchanged by this UI.

Choose Tamil IRV, English KJV or both. Once a verse appears, click **Only verse** to show just the reference and text. Tap the screen or press **Escape** to restore the controls. Listening continues if it was already on. The full-screen icon works independently.

Manual selection works without loading speech models. Use `--language en` for English or `--language auto` for both recognizers. The web server binds only to this computer's loopback interface; no frontend dependencies or internet connection are required.

## Run the restricted CTC listener

From the project directory:

```sh
backend/.venv/bin/python -m backend.listen
```

The existing cached CTC models and Whisper Small number-recovery model load once, then listening begins automatically. No model is downloaded. Say a Bible book or reference. Ctrl+C stops cleanly.

- `Keyword: John / யோவான்`: acoustic letters matched a canonical book. This is a **keyword**, not a confirmed verse or projection command.
- `Reference candidate: 1 Samuel 2:3`: a parsed reference validated against the local Bible database; verify it before projection.
- `Needs review: …`: ambiguous/spelling-corrected evidence; must not be automatically projected.
- When normal recognition rejects speech, the listener shows a separately labelled low-confidence best guess when possible. Unrelated speech can also produce a guess, so it is never treated as confirmed. Use `--strict` to hide these guesses; normal mode does not print arbitrary decoded words or inference timings.

```sh
backend/.venv/bin/python -m backend.listen --language ta
backend/.venv/bin/python -m backend.listen --list-devices
backend/.venv/bin/python -m backend.listen --device 1 --debug
backend/.venv/bin/python -m backend.listen --audio recording.wav --language en --debug
```

`--language auto` runs both existing models and handles disagreements conservatively; a coherent mixed-language transcript can be parsed, but conflicting hypotheses from separate models are not spliced together. Use a short audio clip of at most 15 seconds for `--audio`. The live listener ends chunks after 750 ms of silence, with a six-second maximum and 900 ms overlap during uninterrupted speech. Capture/inference queues remain bounded; it does not wait a fixed six seconds before processing.

On macOS, allow microphone access for your terminal/editor in System Settings → Privacy & Security → Microphone. Input devices must support 16 kHz mono; unsupported rates produce an error. Native-rate mixer resampling is still pending.

## Setup

Use the existing `backend/.venv` on this development machine. On another machine, Python 3.11+ and dependencies are required until desktop packaging is implemented:

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

On Windows, use `backend\.venv\Scripts\python.exe`. Windows runtime/installer testing is still pending.

The listener uses these existing local model caches (no runtime downloads):

- `anuragshas/wav2vec2-xlsr-53-tamil`
- `facebook/wav2vec2-base-960h`
- `Systran/faster-whisper-small` for incomplete-reference recovery (optional with `--ctc-only`).

Models are loaded with `local_files_only=True`; the listener also sets offline environment flags. No download fallback is attempted. A controlled model installation/bundling process is a later deployment task. Application code belongs under `backend/`, not `backend/.venv/`.

## Diagnostics and tests

```sh
# Speak during this test; it reports input health without saving audio.
backend/.venv/bin/python -m backend.diagnostics.audio --seconds 5

# Explain decoding, alignment, rejection, and the original CTC scoring behavior.
backend/.venv/bin/python -m backend.diagnostics.ctc --audio recording.wav --legacy

# macOS-only synthetic corpus generator; no downloads.
backend/.venv/bin/python -m backend.diagnostics.corpus

# Evaluation is cross-platform and can use real labeled recordings too.
backend/.venv/bin/python -m backend.diagnostics.ctc --manifest tests/audio/synthetic/manifest.json --legacy --output reports/ctc_synthetic_final.json

backend/.venv/bin/python -m unittest discover -s tests -v
```

An evaluation manifest is a JSON list with paths relative to the manifest:

```json
[
  {
    "path": "john.wav",
    "language": "en",
    "category": "reference",
    "expected_books": ["John"],
    "expected_references": ["John 3:16"]
  },
  {
    "path": "conversation.wav",
    "language": "ta",
    "category": "negative",
    "expected_books": [],
    "expected_references": []
  }
]
```

Each clip must be at most 15 seconds. Negative categories must begin with `negative` for exposure/rate reporting. Generated samples and large models are ignored by Git. Synthetic results are development checks, not estimates of actual church accuracy. A measured zero false detections in a short corpus does not establish a zero hourly rate.

## Existing Whisper comparison demo

The earlier Whisper → text parser → Bible lookup demo remains available:

```sh
backend/.venv/bin/python -m backend.test_speech --text 'John chapter three verse sixteen'
backend/.venv/bin/python -m backend.test_speech --text 'யோவான் 3:16-18'
backend/.venv/bin/python -m backend.test_speech --offline --language ta
backend/.venv/bin/python -m backend.test_speech --audio recording.wav --offline --language en
```

`--text` does not load models. `--offline` requires the existing cached Whisper `small` model. The demo displays locally stored English KJV/Tamil IRV text; it is separate from the restricted CTC listener and is not a production projection engine. Direct `python backend/test_speech.py` also works. Translation selection: `--translation en`, `ta`, or `both`.

## Code

- `backend/keyword_engine.py`: restricted CTC span recognition and canonical candidates.
- `backend/listen.py`: live CTC CLI, review indicators and duplicate suppression.
- `backend/audio_stream.py`: capture thread, VAD, overlap, queue limits and shutdown.
- `backend/diagnostics/`: microphone probe, original scorer comparison, corpus generation and benchmarks.
- `backend/diagnostics/legacy_keyword_engine.py`: preserved original source; use the supported diagnostics command for comparisons.
- `backend/reference_parser.py`, `bible_store.py`, `speech_engine.py`, `test_speech.py`: existing reference/Whisper comparison baseline.
- `backend/vocabulary.py`, `corrector.py`: canonical 66-book vocabulary and phonetic helpers.
- `tests/`: deterministic automated checks; `reports/`: measured diagnostics and limitations.

See [Bible attribution](bible_data/ATTRIBUTION.md) for sources and translation licenses. Model distribution and Windows deployment requirements must be verified before releasing an installer.

## If some book names are missed

For Tamil speech, run:

```sh
backend/.venv/bin/python -m backend.listen --language ta --diagnostics reports/live_keywords.jsonl
```

Everyday spoken prefixes are supported: `ஒன்னு சாமுவேல்`, `ஒண்ணு சாமுவேல்`, `ரெண்டு பேதுரு`, `மூணு யோவான்`. Formal forms such as `முதலாம்` also work; they are not required. These are vocabulary/grammar mappings, not a guarantee that the acoustic model will hear every pronunciation correctly. If only the family name is recognized, the app asks you to specify the number rather than guessing. “Needs review” is a candidate, not a confirmed recognition. The diagnostic file contains transcripts and scores, including rejected segments, but no audio. Stop with Ctrl+C before sharing or inspecting the file.

## Conversational references

Formal speech is not required. For example, these transcript forms resolve to **1 Samuel 2:3**:

- `ஒன்னு சாமுவேல் 2 ஆம் அதிகாரம் மூணாம் வசனம்`
- `ஒன்று சாமுவேல் ரெண்டாம் அதிகாரம் மூன்றாம் வசனம்`
- `onu samuvel 2 aam athigaram moondram vasanam`
- `1 Samuel chapter two verse three`

Test the grammar without a microphone or model:

```sh
backend/.venv/bin/python -m backend.listen --text 'onu samuvel 2 aam athigaram moonam vasanam'
```

The live listener also attempts complete reference candidates automatically, including short pauses within a reference. Numbers and verses are checked against the database. `moonu pethuru naalu aanji` requests clarification because there is no 3 Peter; it is not silently changed to a different book. `John 3 16 18` is ambiguous, while `John 3:16–18` is an explicit range and `John three sixteen and twenty` is a verse list.

Speech-model accuracy is separate from grammar coverage: a valid phrase may still be misheard. This implementation does not claim to cover every dialect or phrasing, and does not project automatically.

## Best-guess display

The listener shows one display-only fallback when the normal detector finds no book and the fallback has basic acoustic and lexical support. A weak or conflicting winner produces a repeat request instead:

```text
Best guess (low confidence): 2 Samuel / 2 சாமுவேல் | Chapter: 2 | Verse: 3 (unconfirmed)
```

Chapter and verse come only from heard numbers. Unknown values appear as `?`; invalid or ambiguous values are labelled. Book matches and review candidates also show chapter/verse fields where available. Guesses are not fed into reference context, do not change the normal acceptance thresholds, and never project automatically. Silence still does not produce a book.

Use the normal command to enable guesses, or opt out:

```sh
backend/.venv/bin/python -m backend.listen --language ta
backend/.venv/bin/python -m backend.listen --language ta --strict
```

In `--language auto`, results are consolidated into one display decision. Agreeing models are merged; conflicting readings request repetition. A complete reference suppresses book-only and guess lines. Uncalibrated losses from different models are not pooled into a misleading confidence percentage. The fallback ranks a small lexical/phonetic shortlist using within-model acoustic evidence; it can be wrong, especially on unrelated speech. `--diagnostics` saves the suggestion scores alongside normal recognition evidence. An audio-file run that produces only a guess still returns exit code 1, because no normal keyword was accepted.

## Duplicate or wrong competing book outputs

The display now chooses one result instead of printing every model's candidate. Complete references take priority; a matching book is not printed again beneath them. Identical results are suppressed across overlapping chunks for four seconds, and an overlap tail cannot replace a stronger reference with a weak guess. A genuinely new complete reference can still appear immediately.

When normal recognition cannot identify a book, the default display now shows the nearest available candidate as `Best guess (low confidence)`, even with weak similarity. Chapter and verse appear when parsed; missing numbers remain `?`. This suggestion can be wrong and does not confirm a reference. `--strict` hides these guesses. Missing candidates and conflicting readings still request repetition.

Book-only evidence from the second recognizer now takes priority over a weak nearest-book guess. For example, its `இரண்டு சாமுவில்` is displayed for review as **2 Samuel**, instead of a weak Joel/Daniel guess from the first model. Approximate numbered names must preserve a clearly decoded book number. These previews do not seed reference context.

For a Tamil-speaking test, use:

```sh
backend/.venv/bin/python -m backend.listen --language ta --diagnostics reports/live_keywords.jsonl
```

Say the problematic phrase once, then stop with Ctrl+C. The local diagnostic file records what was decoded, the internal candidates, and the line actually displayed. `ondru samuvel 2 3` parses as `1 Samuel 2:3`, but the acoustic model can still mishear numbers; absent numbers are not invented.

## Chapter and verse recovery

The listener now uses cached Whisper Small as a second pass **only if CTC cannot produce a complete reference**. It recovers spoken numbers and applies the same canonical book grammar and database validation. A confidently recognized conflicting book or an already-invalid reference is not silently replaced. All output remains a candidate for verification.

Run normally:

```sh
backend/.venv/bin/python -m backend.listen --language ta --diagnostics reports/live_keywords.jsonl
```

Wait for `Listening for Bible references`, then speak naturally, for example `ஒன்று சாமுவேல் இரண்டு மூன்று`. The second pass adds processing time (roughly 1–2 seconds in the local synthetic checks, not an end-to-end guarantee). A longer pause allowance also reduces mid-reference splits. If the cached Small model is missing, the app reports that number recovery is unavailable and continues in CTC-only mode without downloading it.

`--ctc-only` disables this second pass for comparison. Diagnostic JSONL now includes `number_recovery.decoded`, quality scores, timing and recovered references; microphone audio is still not saved. `--strict` only hides best guesses—it does not disable validated reference recovery.

## Colloquial Tamil numbers

Both recognition paths use the same spoken-number parser:

| Spoken form | Number |
|---|---:|
| onu / ஒன்னு / ஒண்ணு | 1 |
| rendu / ரெண்டு | 2 |
| moonu / மூணு | 3 |
| naalu / நாலு | 4 |
| anju / anji / அஞ்சு / அஞ்சி | 5 |
| pathombuthu / பத்தொம்பது / பத்தொம்புது | 19 |

Examples: `Genesis naalu anji` → **Genesis 4:5**; `John moonu pathombuthu` → **John 3:19**. `இருபது ஒன்னு` means separate numbers 20 and 1; `இருபத்தொன்னு` is 21. A correctly heard spoken form is now parsed consistently, but an acoustic model can still distort or merge numbers. A transcript such as `John 319` is not silently changed to `John 3:19`.

Number grammar is tested through all chapter numbers **1–150** and verse numbers **1–176**, with per-book bounds still validated. Coverage includes English/Tamil cardinals and ordinals, Tamil and Arabic digits with ordinal suffixes, Tamil tens/hundreds (joined or spaced), Roman-Tamil compounds, mixed-language labels, ranges, and incomplete references continued within the session timeout.

Examples: `rendu samuvel naankam athigaram ainthaam vasanam` → **2 Samuel 4:5**; `Psalms nootrirupathaaru athigaram ainthaam vasanam` → **Psalms 126:5**; `Psalms one hundred and nineteenth chapter one hundred and seventy-sixth verse` → **Psalms 119:176**. This is transcript/parser coverage, not a guarantee for every dialect or microphone recording. Unknown words and ambiguous merged numbers still require repetition.

### Tamil live recognition

The browser listener uses Tamil IndicConformer first in Tamil and automatic language modes when its local files are installed. It validates recognized references against the Bible and publishes them to the existing verse display. Incomplete speech also goes through the existing recognition pipeline.

Install the backend requirements, then download the Tamil model once on each computer:

```sh
model_dir="$HOME/.church-view/models/indicconformer-ta"
mkdir -p "$model_dir"
for file in model.int8.onnx tokens.txt; do
  curl --fail --location "https://huggingface.co/csndhanasekar/sherpa-onnx-indicconformer-ta-int8/resolve/main/$file" -o "$model_dir/$file" || exit 1
done
```

Start the local server with `backend/.venv/bin/python -m backend.web --language ta`.

## Songs (Phase 1)

Open **Songs** in the main navigation. Search by title or a phrase from the original lyrics, then choose a song. Click a stanza to project it; browsing other songs leaves the current projection in place. Projector controls sit at the right of the top header, and the lyrics area shows compact stanza cards. The live stanza has a gold outline.

Songs opens with the Tamil filter selected; choose **All languages** to browse the full library. The projector shows song lyrics without a title. Left and Right move to the previous and next projected stanza, and **Close Projector** closes the second window. Up and Down move the operator's stanza selection; Enter projects it, and Space advances the presentation slide.

**Add Song** accepts a complete pasted song, using one or more blank lines between stanzas. The preview lets you edit, label, reorder, split, merge, add and remove stanzas before saving. The song library is stored in the operating system's user data directory (`~/Library/Application Support/Church View/songs.sqlite3` on macOS, `%APPDATA%\Church View\songs.sqlite3` on Windows, or `$XDG_DATA_HOME/church-view/songs.sqlite3` on Linux). Back up that file to preserve local changes when moving computers.

The bundled `songs.db` is an immutable source library. At startup Church View imports new source IDs in the background into the writable database. Existing edits, locally added songs and deletions survive restarts and application updates. The Windows portable package includes `runtime/songs.db`; the macOS source launcher uses the copy beside `backend/` in the project folder. No internet connection is needed for the song library.

### Legacy Tamil song text

Some rows in the supplied library were stored in TamilBible/Tamil-Ananthi Bamini-style font codes. Church View converts clearly encoded stanzas to Unicode Tamil during import, and repairs matching, unedited imported stanzas on the next launch. The source `songs.db` is unchanged. Rows from the Nyishi, Hindi, Malayalam, Bengali, Kannada and Spanish collections are marked **Other**; use the Songs language filter to narrow the library. The offline converter is vendored from `tamil-legacy-fonts` 0.1.0 (MIT); its license is in `tamil_legacy_fonts/LICENSE`.

## Smart song importing (Phase 3)

The Quick Add Song, Import Clipboard and Import File controls are temporarily hidden from the Songs sidebar to keep it compact. The clipboard shortcut and image OCR language selector are also removed from the visible interface. Manual song entry and Search Online remain available.

Search the local library first. **Search Online** uses the current search text only when you click it. In the native desktop app, a separate Church View browser window opens external pages without the application's Python bridge. Its Back, Forward, Refresh, address and Import Selected Text controls stay in the Songs panel. Select only lyrics you have permission to use; the import preview records the page URL. Some sites block embedded browsers or scripted selection. In the browser fallback, the site opens externally and you can copy text into **Import Clipboard**.

**Quick Add Song** accepts pasted lyrics and offers Save and Open, Save and Project, or Use Temporarily. Save and Open and Use Temporarily leave the current projection alone. Temporary songs are kept in memory for this session, appear in their own library section, and can be saved permanently later. **Import Clipboard** reads the clipboard only when clicked; its shortcut defaults to Ctrl/Cmd + Shift + V and can be changed or turned off in Songs.

**Import File** accepts TXT, text based PDF, DOCX, CSV, JSON, compatible SQLite song databases, and PNG/JPG/WEBP images. Text based documents with explicit `Song:` or `Title:` headings can contain several songs. CSV requires `title` and `lyrics` columns. JSON accepts a song object or a `songs` list, including Church View stanza records. The bulk review shows detected songs, duplicates and selection; you can review, split or merge before importing. Imported songs are indexed by the existing offline search immediately.

The review editor shows the original text beside the cleaned text and lets you undo cleaning. Cleaning removes only clear navigation, URL and social link lines. It recognises common Verse, Chorus, Bridge, Pallavi and Saranam headings while preserving repeated lyrics. Check every imported stanza before saving; document extraction and OCR can be incomplete. The original `songs.db` and existing user edits are never overwritten by a file preview.

Image OCR uses Tesseract with Tamil and English language data if it is available locally. On macOS, English-only OCR also works through the local Vision framework. The current Windows portable ZIP does not contain a Tesseract binary or Tamil language data; Tamil image import reports that limitation and leaves manual entry available. No OCR result is projected or saved without review.
# Phone connection (Windows desktop)

Start the Windows desktop application, connect the PC and phone to the same Wi-Fi, and choose **Connect phone** in the desktop window. Scan the displayed QR code with the phone camera. Allow Church View through Windows Firewall on **private networks** if Windows asks. The phone opens the mobile interface in its browser; the Windows application remains responsible for the projector.

The phone uses the same Bible, Songs, Media, and projection state as the desktop. Pairing is valid for the current desktop session. The desktop's original localhost server remains local; a separate authenticated listener accepts paired phones. Restarting Church View changes the pairing code.

The phone downloads song content into browser storage for offline browsing. Connected edits and uploads go directly to the Windows application. Keep the tab open for offline browsing. Song saves and deletions, media uploads and library edits queue while disconnected. Review conflicts in Pending changes. Download individual media from Options. Browser storage belongs to the current PC address and port. The phone browser must remain connected to control the projector, and the PC must stay open.
