# Church View development status

Updated 2026-12-13. Scope: Phase 1 of the supplied project brief.

## Current decision

A runnable, restricted CTC keyword baseline and repeatable diagnostics are implemented. **The Phase 1 accuracy gate has not passed.** Do not start frontend work or enable unattended projection based on this engine yet. Acoustic speed is promising on this Mac; Tamil recognition and complete-reference accuracy remain insufficient. No new model was downloaded, and no frontend, API server or installer was started.

The existing Whisper reference/verse demo remains available for comparison. It is not the chosen production architecture and is not evidence that unrestricted transcription is reliable enough for projection.

## Inspection and reproduced causes

- Project sources are already outside `backend/.venv`. Inspection found no application `.py` files directly in that environment; the IDE's old `.venv` tabs are stale. Installed dependencies were not moved or overwritten.
- Both existing CTC model checkpoints load from the local Hugging Face cache. Both cover all 66 canonical books. Tamil tokenizer NFC handling is compatible with the supplied vocabulary. Tamil blank ID is 49; English blank ID is 0; both agree with tokenizer pad IDs. These were not the cause of silence.
- The original code uses a whole-utterance CTC loss with a **book-only** target. A phrase such as “John chapter three verse sixteen” cannot align to just “JOHN” without penalizing the other spoken words. On the initial English sample the correct greedy decoding was `JOHN CHAPTER THREE VERSE SIXTEEN`, while every book-only score failed the rejection rule.
- Word boundaries matter even on isolated keywords. For the original English “John” sample, the collapsed CTC path was `J O H N |`. The old `JOHN` target scored **1.156944** and was rejected at 0.35. The `JOHN|` target scored **−0.043678**. This explains why correct acoustic evidence could still produce no output. Simply raising the threshold would also admit unrelated speech.
- The old minimum across two model scores compares unrelated acoustic distributions. Its score and margin are not calibrated confidence probabilities. The replacement gates each language separately and treats conflicting cross-language results as review-only.
- The original three-second clipper could split a book/reference with no overlap. Its single inference loop could fill and silently lose the microphone queue.
- Controlled tests also showed Tamil initial-vowel loss on unpadded clips and frequent spaces inserted inside words (e.g. `ஆதி யாகமம்`). Short zero-padding improves edge context; matching the same Tamil letters across internal spaces fixes that segmentation issue without a hand-written spelling-error dictionary.
- The original scorer is not universally silent: the synthetic benchmark measures some successful isolated-book detections. It fails especially on full phrases, boundary mismatches, and rejection decisions. Do not describe it as broken for every input.

The original implementation is preserved in `backend/diagnostics/legacy_keyword_engine.py` for comparison. The supported reproducible comparison tool is `backend.diagnostics.ctc --legacy`, which uses cached models only. Initial probe evidence is in `reports/ctc_original_probe.json`.

Model documentation consulted:
- Tamil model and 16 kHz input requirement: https://huggingface.co/anuragshas/wav2vec2-xlsr-53-tamil
- English model and 16 kHz input requirement: https://huggingface.co/facebook/wav2vec2-base-960h
- CTC API: https://docs.pytorch.org/docs/stable/generated/torch.nn.functional.ctc_loss.html

## Implemented Phase 1 baseline

`backend/keyword_engine.py`:
- Existing cached Wav2Vec2 models, CPU inference, eval/inference mode, configurable thread count; no automatic network downloads.
- Validation of input rate, channels, dtype, amplitude/finiteness, duration, processor rate, token IDs and complete canonical coverage.
- Natural ordinal/cardinal aliases generated for numbered books. No invented `3 Samuel`, `5 Corinthians` or `4 John` fallback.
- Internal greedy CTC character alignment supplies word timestamps; candidate CTC losses are computed on the matching span, not the whole sermon utterance.
- Canonical-only output objects. Arbitrary decoded words appear only in diagnostic output.
- Exact letter evidence can produce an accepted **keyword**, never an automatically confirmed verse. Tamil spacing is ignored, but letters are not silently corrected.
- Phonetic/fuzzy candidates require a lexical margin and acoustic support and remain **review-only**. The thresholds are conservative heuristics, not calibrated probabilities. Short ambiguous words are not fuzzy-corrected.
- A name inside ordinary speech without reference context remains review-only. A keyword alone is not enough to project anything.

`backend/listen.py` and `backend/audio_stream.py`:
- Automatic listening after one model load; continuous microphone/mixer device selection.
- Capture and segmentation run independently of inference, with bounded queues, 450 ms endpoint silence, three-second maximum windows and 600 ms overlap for the CTC listener.
- Overlap duplicate suppression; stale queues are discarded with a discontinuity notification.
- Audio-overflow notification, loss-of-callback/device-stop detection, Ctrl+C cleanup, and debug-only internal transcripts/timings.
- A hardware device that cannot supply 16 kHz mono gets an error. Native-rate resampling for arbitrary mixers is still a deployment task.

Diagnostics:
- `backend.diagnostics.audio`: input device, requested rate, RMS/peak, clipping, VAD and overflow counts. Does not save recordings.
- `backend.diagnostics.ctc`: internal decoding, canonical candidates, acoustic evidence, blank fraction, timings, rejection reasons, and optional original-score comparison. JSON reports support local labeled audio manifests.
- `backend.diagnostics.corpus`: reproducible synthetic audio from the Mac's installed Samantha/Vani voices, plus generated silence/noise/hum and clearly labeled concatenated mixed-language samples. Evaluation is cross-platform; this synthetic generator is macOS-only.

Tests cover all canonical aliases with deterministic CTC emissions, blank/repeat/separator behavior, unknown-token barriers, invalid numbered books, rejection, overlap, duplicates, input validation, and the existing text/reference/verse tests. The existing parser also now rejects numeric-prefix fallback such as `4 John 3:16`.

## Measured validation

Host confirmed as Apple M5, 16 GiB RAM. Both models use CPU, four Torch threads.

The source-of-truth measurement is `reports/ctc_synthetic_final.json`; `reports/ctc_synthetic_baseline.json` records the first conservative implementation for comparison. `reports/PHASE1_RESULTS.md` summarizes the final run.

- Corpus: all 66 isolated canonical names in each language, eight monolingual references, four concatenated mixed-language references, normal conversation/unrelated names/invalid numbered books, silence, white noise, and hum.
- The corpus is synthetic and was also used during development. It is **not a held-out test** and cannot establish real church accuracy.
- CPU measurements include diagnostics and the legacy comparison; 100% means one CPU core. Peak memory is process peak RSS, not total system memory.
- Inference latency excludes capture, endpoint silence, chunk waiting and queue delays. The 1–2 second end-to-end goal is not yet demonstrated under a continuous sermon.
- `reports/microphone.json`: 16 kHz capture succeeded on the MacBook microphone, zero overflow/clipped frames in the three-second probe. This was an ambient input-health test, not labeled spoken-reference evaluation.
- `reports/listener_smoke.json`: the actual listener started its stream and shut down cleanly on SIGINT with exit code 0 and no stderr.
- No physical cable-disconnection, church mixer, Windows, projector or long-duration sermon tests have been completed.

## Remaining work and next gate

1. Collect/label real Tamil, English and naturally mixed church audio, including different speakers, numbered books, short/long references, pauses, background worship/music, and unrelated sermon passages. Keep evaluation speakers separate from calibration speakers.
2. Measure recall, wrong-book acceptance, full-reference accuracy, false detections/hour over hours of negative audio, and actual microphone-to-detection latency. The current short negative corpus cannot establish a reliable hourly rate.
3. Improve acoustic recognition using the existing models and measured candidate evidence. Do not convert review candidates to automatic acceptance just to improve recall. Compare grammar/keyword-spotting alternatives on the same held-out set; any additional large model requires user approval.
4. Reference composition across languages/chunks, spoken-number ambiguity, confirmed context, next/previous verse commands, and duplicate reference handling belong to Phase 2. Current text parsing is an early baseline, not a complete implementation of that phase.
5. Only after recognition passes an agreed real-audio accuracy/latency gate: FastAPI/SQLite/WebSockets (Phase 3), Flutter operator/projector windows (Phase 4), then Windows packaging and Windows-only installer verification (Phase 5).

No production accuracy, zero-hallucination guarantee, Windows compatibility result or installer readiness is claimed.

## Follow-up: missing live book names (2026-12-13)

The user reported 32 review candidates and silence for other attempted names. Their messages do not identify the exact spoken input or confirm a language/device, so those outputs are not a labeled accuracy test.

Changes:
- When greedy spelling matching finds nothing, short isolated utterances can be scored directly against eligible canonical CTC targets using the full acoustic probabilities. A candidate must compete with unrestricted decoding and the next canonical alternative. This path produces review-only candidates and does not relax automatic acceptance.
- Missing numbered-book prefixes now produce explicit canonical alternatives (for example, `Specify book number: 1 Samuel | 2 Samuel`). The engine does not choose a book number. Known invalid prefixes remain rejected.
- `backend.listen --diagnostics reports/live_keywords.jsonl` appends internal transcripts, evidence and final decisions without printing verbose debug data or saving recordings. These transcripts may contain unrelated speech, so diagnostic files should be treated as local user data.
- Added deterministic tests for missing-number prompts, invalid-prefix rejection and review-only acoustic recovery. 28 tests passed.

`reports/ctc_acoustic_review.json` contains the follow-up synthetic benchmark. These changes do not resolve the Phase 1 accuracy gate; actual missed utterances still need examination. The earlier final baseline report remains preserved for comparison.

## Follow-up: natural Tamil speech (2026-12-13)

The user clarified that church speakers use colloquial forms, not necessarily formal ordinals. Added shared natural spoken-prefix vocabulary: `ஒன்னு`, `ஒண்ணு`, `ஒனு` → 1; `ரெண்டு`, `ரெண்டாம்` → 2; `மூணு`, `மூனு` → 3, alongside the existing formal forms. Both the CTC acoustic candidate targets and the text/reference parser use the shared vocabulary. No per-book transcription error dictionary was added and no new model was downloaded.

Canonical names remain unchanged. Missing prefixes still request clarification. Impossible numbered books (e.g. `மூணு பேதுரு`, `நாலு யோவான்`) and contradictory consecutive prefixes are not converted to another book. Spoken colloquial chapter/verse numbers are also normalized in the existing parser.

31 automated tests cover the expanded aliases and invalid combinations. `reports/colloquial_tamil_smoke.json` records the separate six-clip macOS Vani synthetic acoustic check, including decoded evidence; this is not a real-speaker accuracy claim. Formal ordinals are not required, but acoustic uncertainty still produces review or abstention.

## Conversational reference grammar and live integration (2026-12-13)

Implemented the user's request to interpret everyday phrases such as `onu samuvel 2 aam athigaram moonam vasanam`, not just isolated book names.

- `backend/speech_forms.py` centralizes natural marker words, a bounded Romanized-Tamil vocabulary for typed/mixed-script examples, and Tamil ordinal inflection (`மூணு → மூணாம்`, `மூன்று → மூன்றாம்`, `பதினாறு → பதினாறாம்`). It composes number/book/chapter/verse components rather than storing complete phrases.
- The reference parser accepts digits, spoken numbers, separated/attached ordinal suffixes, prefix/postfix labels, Tamil/English mixtures within a transcript, gospel connectors, same-chapter ranges, and explicit verse lists. An extra unmarked number is rejected as ambiguous instead of silently discarded. Inverted/repeated chapter/verse labels are not swapped into a guessed reference.
- Number words can match a unique existing Tamil phonetic equivalence class; collisions between different numeric values abstain. Grammar-label normalization is bounded to chapter/verse roles with a margin. This does not arbitrarily fuzzy-match numbers to their nearest value.
- `backend/reference_detection.py` validates against the Bible database, explains missing/invalid numbered books, and maintains separate short-lived pending references for each acoustic model. A live reference additionally requires independent canonical keyword evidence. Cross-language conflicts, unrelated speech, timeout, and capture discontinuities do not supply confirmed context.
- `backend.listen` now emits `Reference candidate: ... (verify before projection)` and clarification messages. Internal CTC text is still not printed unless debug logging is requested. Diagnostic files include final candidate references. Text-only testing is available through `--text` without model/microphone loading.
- No automatic projection was added. Candidates, including those backed by review-only book evidence, still require operator verification. This is not an accuracy-gate pass.

42 test methods passed, including 96 combinations of natural reference components, examples supplied by the user, all existing keyword/reference tests, invalid references, pause continuation, and model-evidence/discontinuity guards. Synthetic audio smoke reports are `reports/natural_reference_smoke.json` and `reports/natural_reference_stream_smoke.json`; they are not real sermon benchmarks.

Limits remain: there is no guarantee for every dialect or arbitrary Roman transliteration; these acoustic models still mishear words and numbers. The parser can interpret a coherent mixed-language transcript but does not splice competing Tamil and English model hypotheses together. Persistent confirmed context, next/previous verse commands, cross-chapter ranges, and operator approval UI remain future work. No new AI model, cloud service, or frontend was introduced.

Live integration follow-up: the parser receives canonical replacements only for exact spans selected by the independent keyword detector (including review-only book candidates); chapter/verse words are not replaced with guesses. This resolves the synthetic streamed `சாகுவேல்` → Samuel case while retaining operator verification. Invalid/unrecognized numbers still abstain.

## Follow-up: show the best hypothesis instead of silence (2026-12-13)

The user explicitly requested best-confidence book output and chapter/verse when normal recognition stays silent. Implemented a separate display-only suggestion path, enabled by default in `backend.listen`; `--strict` restores the previous fallback-free display. Normal detector acceptance thresholds and `recognize()` behavior are unchanged (`detect(..., suggest=True)` opts into additional suggestion metadata).

The fallback takes a lexical/phonetic shortlist, compares CTC evidence within each language, and returns a canonical `status=guess` hypothesis. It preserves uniquely interpretable spoken numeric prefixes, skips pure-number/no-token input, and is not presented as a calibrated confidence percentage. Auto mode labels separate language hypotheses instead of comparing raw losses across models.

`backend/recognition_preview.py` displays chapter/verse from the unchanged surrounding transcript, validates complete pairs against Bible data, leaves unknown numbers as `?`, and marks invalid or ambiguous combinations. The suggestion is never supplied to `LiveReferenceDetector` as book evidence and never confirms context. Rejected speech, including unrelated speech, can still yield an incorrect suggestion; that behavior is exposed as **Best guess / low confidence / unconfirmed**, not hidden as successful recognition. No projection behavior was added.

50 automated tests passed, including suggestion isolation, numeric-prefix preservation, partial/invalid/ambiguous references, and unknown-number handling. A synthetic Tamil clip and its strict-mode comparison are recorded in `reports/best_guess_smoke.json`; this is a functionality check, not a new accuracy estimate. No models were downloaded.

## Follow-up: wrong competing books / duplicate output (2026-12-13)

The user reported saying “ondru smuvel 2 3” and seeing other books twice. No user `reports/live*.jsonl` file was present, so their exact acoustic input/output was not available. Code inspection identified multiple display paths: complete reference plus book-only output, separate language guesses, status/language-dependent duplicate keys, and weaker overlap-tail guesses. The previous unbounded best-guess display was too permissive.

Added `backend/recognition_display.py` to select a single display event:
- A database-validated complete reference suppresses keyword/guess lines; explicit verse lists are grouped into one line.
- A stronger canonical book takes precedence over weak candidates from the other model. Conflicts request repetition rather than displaying two competing books.
- At this stage best guesses required heuristic similarity >=80 and normalized acoustic gap <=1.0. The subsequent user-requested nearest-book display below supersedes these display gates; normal detector acceptance remains unchanged.
- Duplicate identity no longer depends on status/language. A four-second display cooldown suppresses repeated results and weaker overlap tails; new complete references can appear immediately. Capture discontinuities reset state.
- Conflicting complete chapter/verse readings from the models now produce clarification rather than two reference candidates.
- Diagnostic logs include `display_line`, distinguishing internal hypotheses from what the user actually saw.

58 automated tests passed, including the user's reference, one-output arbitration, agreement/disagreement, weak-guess suppression, overlap tails and duplicate status changes. `reports/single_result_smoke.json` records synthetic CLI checks. The short synthetic “ஒன்று சாமுவேல் இரண்டு மூன்று” retained 1 Samuel but decoded இரண்டு as இடண்டு, so numbers remained unknown. This is an unresolved acoustic limitation, not evidence that the user's microphone case is fixed. The full synthetic ordinal phrasing remains a separate check; no ASR accuracy improvement is claimed from display consolidation alone.

## Follow-up: book shown but numbers missing (2026-12-13)

Inspected the user's five actual `reports/live_keywords.jsonl` entries. The CTC decoded several book/number phrases incorrectly; its only displayed book in that log was Titus with chapter 1 and unknown verse (`தீர்த்து ஒன்று இண்டு`). No audio was saved, so the actual user recording cannot be replayed to certify a fix.

Found a separate concrete filter bug in `backend/speech_engine.py`. On three synthetic Tamil reference samples, cached Whisper Small returned correct complete text with average log probabilities around -0.17 to -0.25, but no-speech scores of 0.63–0.82. Faster-whisper's own joint silence/log-probability rule retained those confident segments. Our extra `no_speech_prob < 0.6` condition then discarded all of them. Removed that redundant veto while retaining the independent average-log-probability quality floor; VAD and the library's built-in silence logic still run. Local installed `faster_whisper/transcribe.py` lines 1215–1224 document that joint behavior.

Compared the already-cached models (no downloads): Small correctly transcribed all three probes in approximately 1.3–1.4 seconds each. Cached large-v3-turbo took approximately 4.6–4.9 seconds and produced an invalid `9 Samuel` on one sample. It was evaluated only, not added to the listener. Detailed probe results: `reports/number_model_probe.json`.

Implemented `backend/number_recovery.py`, wired into the listener:
- Loads cached Whisper Small once at startup, CPU/int8, `offline=True`. Missing cache produces a visible CTC-only warning; there is no automatic download. `--ctc-only` opts out.
- Runs only on incomplete, non-clarification CTC input with acoustic data. A completed primary reference skips the extra inference.
- Uses canonical reference parsing and Bible bounds validation. Numbers-only input needs an independently accepted book from this chunk or an unexpired spoken-book context. Best guesses never seed this context.
- Conflicts with a confidently recognized CTC book and existing invalid/missing-book clarifications are not overwritten. Recovered references are still reviewable candidates, not automatic projection.
- Clears pending state on capture interruption, reset, empty recovery and complete results. Logs the second-pass text, segment quality and timing separately.
- Live segmentation now waits 750 ms of silence and caps uninterrupted chunks at six seconds with 900 ms overlap, reducing the old three-second mid-reference cutoff. End-to-end latency is correspondingly not guaranteed to meet the original 1–2 second target.

67 automated tests passed. The previous failing synthetic `ஒன்று சாமுவேல் இரண்டு மூன்று` now displays **1 Samuel 2:3** through the CLI. Seven synthetic negative checks (silence, white noise, hum and four unrelated Tamil utterances) produced no reference: `reports/number_recovery_negatives.json`. Live-segmentation simulation results are in `reports/number_recovery_stream.json`. These are bounded regression checks, not a real-sermon accuracy benchmark or proof of correct recognition of the user's unsaved recording.

## Follow-up: colloquial Tamil numbers (2026-12-13)

The user identified `naalu`, `anju`, `moonu`, `rendu`, `onu`, and `pathombuthu` as problematic. Inspected the expanded 78-line live log. Lines 71–72 contain the concrete failure `நாலு அஞ்சி`: both CTC and the secondary transcript supplied the number words, but the parser had `அஞ்சு` and not the spoken variant `அஞ்சி`. The display consequently left the verse unknown.

Added shared `TAMIL_CARDINAL_FORMS` / `TAMIL_CARDINALS` in `speech_forms.py`. These cover natural spoken variants, including `அஞ்சி` → 5, `ஒம்பது/ஒம்புது/ஒம்போது` → 9, and `பத்தொம்பது/பத்தொம்புது` → 19; the existing colloquial 1–4 forms remain supported. Romanized examples normalize through the same vocabulary, including `pathombuthu` → 19. Ordinal and hundred forms are generated from that vocabulary, as are joined/spaced tens using vowel sandhi (e.g. `இருபத்தஞ்சி` → 25).

Corrected Tamil number composition: a standalone cardinal such as `இருபது ஒன்னு` is preserved as 20 then 1, while the connector `இருபத்தி ஒன்னு` means 21. Similarly `நூறு ஒன்னு` is 100 then 1, while `நூற்றி ஒன்னு` is 101. English compound-number parsing is unchanged. No arbitrary approximate-number matching or splitting merged digits was added.

75 automated tests passed. Replaying the two real saved transcript failures now produces **Genesis 4:5** in both cases (`reports/colloquial_number_log_replay.json`). This verifies a parser fix against actual logged text, not a replay of the unsaved user audio. `reports/colloquial_number_audio.json` records separate synthetic Whisper-only probes; these reveal continuing acoustic failures, including merging spoken 3 and 19 into `319`. The two-pass audio probe before the final split-number guard is preserved in `reports/colloquial_number_pipeline_before_guard.json`; it exposed a false John 3:10 when spoken 19 was split into `பத்து ன்பது`. Such malformed/merged recognition is not silently split into invented chapter/verse values. Real speech accuracy remains an open issue; no new models or confidence-threshold changes were introduced.

Added a split-number suffix guard: an unknown suffix that is part of known numeric vocabulary (`ன்பது`, English `teen`) makes the parse ambiguous rather than silently accepting the preceding partial number. This prevents `பத்து ன்பது` from becoming verse 10, without inventing verse 19 from uncertain text. Regression tests cover plain references and range endings. Synthetic acoustic examples are still not reliably recognized; the verified improvement is the two real logged `நாலு அஞ்சி` parses plus rejection of the discovered truncated-number error.

## Nearest-book display follow-up (2026-12-13)

The user requested nearest-confidence book output because too many books showed unclear. The live log contains a Nahum hypothesis (heard `க்ஷும்`, similarity 59.09, acoustic gap 3.235) hidden by the display gates. Removed those gates for display-only suggestions. Strong canonical matches and complete references still take precedence; model conflicts, absent hypotheses, strict mode, and overlap suppression retain their existing handling. Suggestions retain parsed chapter/verse, unknown placeholders, and the low-confidence/unconfirmed label. No guesses feed recognition context or projection. This changes visibility, not acoustic accuracy. All 77 tests pass, including the logged Nahum case, weak guesses with numbers, strict mode, absent hypotheses, and protection of recognized Samuel.

## Numbered book-only recovery (2026-12-13)

The user reported rendu samuvel appearing as Joel/Daniel. Actual live diagnostics confirm CTC decoded distorted prefixes and selected an unnumbered suffix guess, while Whisper decoded இரண்டு சாமுவில் / இரண்டு சாமவில். Book-only secondary results previously had no display path. Added a display-only secondary preview before weak CTC suggestions, after existing recognized matches. It uses canonical parser matches or constrained fuzzy matching with an explicit valid numbered prefix; Tamil book fragments may be joined. No prefix is inferred, no numbers are generated, and previews never update reference sessions. Strict mode hides these previews.

All 80 tests pass. reports/samuel_book_recovery_replay.json replays the saved transcripts and shows the three failing second-Samuel entries now displaying 2 Samuel, plus the split first-Samuel entry displaying 1 Samuel. This is saved-text validation; microphone audio was not saved and acoustic accuracy has not been remeasured.

## Full numeric-range grammar coverage (2026-12-13)

Expanded numeric grammar in response to the request to catch every type of chapter/verse number. English ordinals now include teens, tens and hundredth, with compound ordinals and standalone hundred/a hundred supported. Ordinal tens/hundreds stop composition so twentieth first remains 20:1 and one hundredth first remains 100:1. Mixed word/digit compounds (one hundred and 19, twenty 5) work without merging adjacent bare digits.

Tamil coverage now includes both இ/உ tens connectors, joined consonant and vowel-sandhi forms, and joined hundreds such as நூற்றொன்று, நூற்றிருபத்தாறு, நூற்றைம்பது. The existing ordinal generator applies to these forms. Roman-Tamil teens/tens/hundreds, attached ordinal endings, joined/spaced compounds and vowel joins use shared finite component vocabularies rather than full-reference phrase tables. No new approximate numeric matching, model download, acoustic thresholds or projection behavior was introduced.

All 86 tests pass. tests/test_number_coverage.py checks over 3,500 numeric reference cases: English and Tamil cardinals/ordinals for every chapter 1–150 and verse 1–176, digit suffixes/Tamil digits, and joined/spaced Roman-Tamil components with ordinal suffixes. These limits are checked against bundled data; every reference still uses per-book bounds validation. Additional checks cover mixed scripts, ranges, pause continuation, ambiguous and invalid input. CLI text mode still returns 2 Samuel 4:5 for the user's naankam/ainthaam example. This proves bounded parser coverage, not recognition of all dialects or live speech; merged or distorted ASR numbers remain unresolved acoustic limitations.
