"""Restricted CTC Bible keyword spotting using cached Tamil/English models.

CTC text is internal evidence, never a book identifier. Only canonical vocabulary
entries can leave this engine. A keyword is NOT a confirmed Bible reference.
"""
from dataclasses import asdict, dataclass, replace
import logging
import math
import time
import unicodedata

import numpy as np
import torch
from transformers import AutoModelForCTC, AutoProcessor

try:
    from .vocabulary import BIBLE_BOOKS, SPOKEN_BOOK_PREFIXES
    from .corrector import phonetic
    from .speech_forms import TAMIL_CARDINALS
except ImportError:
    from vocabulary import BIBLE_BOOKS, SPOKEN_BOOK_PREFIXES
    from corrector import phonetic
    from speech_forms import TAMIL_CARDINALS
from rapidfuzz.fuzz import ratio

LOGGER = logging.getLogger(__name__)
MODELS = {'ta': 'anuragshas/wav2vec2-xlsr-53-tamil', 'en': 'facebook/wav2vec2-base-960h'}
PREFIXES = SPOKEN_BOOK_PREFIXES
# Invalid numbered forms must not fall back to unnumbered John/Samuel etc.
NUMBER_WORDS = set('1 2 3 4 5 6 7 8 9 one two three four five six seven eight nine first second third fourth fifth sixth seventh eighth ninth ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது முதல் முதலாம் இரண்டாம் மூன்றாம் நான்காம் ஐந்தாம்'.split())
NUMBER_WORDS.update(word.casefold() for groups in PREFIXES.values() for variants in groups.values() for word in variants)
NUMBER_WORDS.update({'நாலு', 'அஞ்சு'})
NUMBER_WORDS.update(word for word, value in TAMIL_CARDINALS.items() if value < 10)


@dataclass(frozen=True)
class Candidate:
    book: str
    tamil: str
    alias: str
    ids: tuple[int, ...]


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class KeywordMatch:
    book: str
    tamil: str
    language: str
    start: float
    end: float
    status: str  # accepted or review; never a calibrated probability
    evidence: str
    similarity: float
    acoustic_gap: float


def aliases(language):
    """Natural spoken variants, not a dictionary of transcription mistakes."""
    for book, tamil in BIBLE_BOOKS.items():
        name = tamil if language == 'ta' else book.upper()
        head, _, tail = name.partition(' ')
        variants = [name]
        if head in PREFIXES[language]:
            variants = [f'{prefix} {tail}' for prefix in PREFIXES[language][head]]
        if book == 'Psalms':
            variants += ['PSALM'] if language == 'en' else ['சங்கீதங்கள்']
        if book == 'Song of Solomon' and language == 'en':
            variants.append('SONG OF SONGS')
        if book == 'Revelation' and language == 'ta':
            variants.append('வெளிப்படுத்துதல்')
        for variant in dict.fromkeys(variants):
            yield book, tamil, unicodedata.normalize('NFC', variant)


def word_spans(path, tokenizer, blank):
    """Collapse CTC repeats/blanks while keeping acoustic frame coordinates."""
    words, chars = [], []
    start = end = None
    last = None
    for frame, token_id in enumerate(path):
        if token_id == last:
            if chars and token_id != blank:
                end = frame + 1
            continue
        last = token_id
        if token_id == blank:
            continue
        token = tokenizer.convert_ids_to_tokens(int(token_id))
        if token == tokenizer.word_delimiter_token:
            if chars:
                words.append(Word(''.join(chars), start, end))
                chars, start, end = [], None, None
        elif token_id in tokenizer.all_special_ids:
            # Preserve unknown/special evidence as a barrier, not a dropped gap.
            if chars:
                words.append(Word(''.join(chars), start, end))
            words.append(Word('<unknown>', frame, frame + 1))
            chars, start, end = [], None, None
        else:
            if start is None:
                start = frame
            end = frame + 1
            chars.append(token)
    if chars:
        words.append(Word(''.join(chars), start, end))
    return words


def lexical_score(text, alias, language):
    text, alias = text.casefold(), alias.casefold()
    if language == 'ta':
        # This CTC model inserts spaces inside Tamil words. Spaces are not
        # phonemes; compare the letters, while checking number prefixes above.
        text, alias = text.replace(' ', ''), alias.replace(' ', '')
    direct = ratio(text, alias)
    if language == 'en':
        return direct
    return 0.6 * direct + 0.4 * ratio(phonetic(text), phonetic(alias))


def rank_aliases(text, candidates, language):
    """Never convert one numbered family to another or infer a missing prefix."""
    parts = text.casefold().split()
    prefix = next((number for number, variants in PREFIXES[language].items()
                   if parts and parts[0] in [v.casefold() for v in variants]), None)
    ranked = {}
    for candidate in candidates:
        number = candidate.book.split()[0] if candidate.book[0].isdigit() else None
        if number != prefix:
            continue
        score = lexical_score(text, candidate.alias, language)
        if score > ranked.get(candidate.book, (-1, None))[0]:
            ranked[candidate.book] = score, candidate
    return sorted(ranked.values(), key=lambda item: item[0], reverse=True)


def ctc_cost(log_probs, ids, blank):
    if not ids:
        return float('inf')
    targets = torch.tensor(ids, dtype=torch.long)
    loss = torch.nn.functional.ctc_loss(
        log_probs[:, None, :].contiguous(), targets,
        torch.tensor([len(log_probs)]), torch.tensor([len(ids)]),
        blank=blank, reduction='sum', zero_infinity=False,
    )
    return float(loss)


class KeywordEngine:
    def __init__(self, language='auto', threads=4, model_paths=None):
        if language not in ('auto', 'ta', 'en'):
            raise ValueError('language must be auto, ta or en')
        if threads < 1:
            raise ValueError('threads must be positive')
        torch.set_num_threads(threads)
        self.engines = []
        self.last_diagnostics = {}
        for lang in (('ta', 'en') if language == 'auto' else (language,)):
            self.load_engine((model_paths or {}).get(lang, MODELS[lang]), lang)

    def load_engine(self, model_name, language):
        # No network fallback: downloading models is a separate approved setup step.
        processor = AutoProcessor.from_pretrained(model_name, local_files_only=True)
        model = AutoModelForCTC.from_pretrained(model_name, local_files_only=True).eval()
        self.engines.append(self.acoustic_engine(processor, model, language))

    @staticmethod
    def acoustic_engine(processor, model, language):
        tokenizer = processor.tokenizer
        blank = model.config.pad_token_id
        if blank != tokenizer.pad_token_id or not 0 <= blank < model.config.vocab_size:
            raise ValueError(f'{language}: tokenizer/model blank token mismatch')
        if processor.feature_extractor.sampling_rate != 16000:
            raise ValueError(f'{language}: expected a 16 kHz model')
        candidates = []
        for book, tamil, alias in aliases(language):
            ids = tokenizer(alias, add_special_tokens=False).input_ids
            if not ids or blank in ids or tokenizer.unk_token_id in ids or max(ids) >= model.config.vocab_size:
                raise ValueError(f'{language}: incompatible candidate tokens: {alias}')
            candidates.append(Candidate(book, tamil, alias, tuple(ids)))
        if {c.book for c in candidates} != set(BIBLE_BOOKS):
            raise ValueError(f'{language}: incomplete canonical book coverage')
        LOGGER.debug('%s: %d spoken aliases for 66 books loaded', language, len(candidates))
        return dict(language=language, processor=processor, model=model,
                    candidates=candidates, blank=blank)

    @torch.inference_mode()
    def detect(self, audio, sample_rate=16000, debug=False, suggest=False):
        start = time.perf_counter()
        self.last_acoustics = {}
        audio = np.asarray(audio)
        if sample_rate != 16000 or audio.ndim != 1 or not np.issubdtype(audio.dtype, np.floating):
            raise ValueError('Expected mono float PCM at 16000 Hz, normalized to [-1, 1]')
        if not np.isfinite(audio).all() or (audio.size and np.max(np.abs(audio)) > 1.01):
            raise ValueError('Invalid/non-normalized audio samples')
        if len(audio) > 16000 * 15:
            raise ValueError('Split audio into chunks of at most 15 seconds')
        rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
        diagnostics = {'duration': len(audio) / 16000, 'rms': rms,
                       'peak': float(abs(audio).max()) if audio.size else 0.0, 'models': []}
        if len(audio) < 3200 or rms < 0.001:
            diagnostics.update(reason='too_short_or_quiet', latency=time.perf_counter() - start)
            self.last_diagnostics = diagnostics
            return []
        all_matches = []
        for engine in self.engines:
            began = time.perf_counter()
            # Give edge phonemes the same context as microphone pre-roll.
            padded = np.pad(audio.astype(np.float32), (3200, 3200))
            inputs = engine['processor'](padded, sampling_rate=16000, return_tensors='pt')
            # Includes the Tamil attention mask requested by its processor.
            lp = engine['model'](**inputs).logits[0].log_softmax(-1).cpu()
            path = lp.argmax(-1).tolist()
            words = word_spans(path, engine['processor'].tokenizer, engine['blank'])
            if debug:
                self.last_acoustics[engine['language']] = (lp, words, engine)
            matches, decisions = self._spot(lp, words, engine, len(padded) / 16000)
            if not matches:
                matches.extend(self._family_review(lp, words, engine, len(padded) / 16000))
            if not matches:
                fallback, evidence = self._acoustic_review(lp, words, engine, len(padded) / 16000)
                matches.extend(fallback)
                decisions.extend(evidence)
            matches = [replace(m, start=max(0.0, m.start - .2),
                               end=min(len(audio) / 16000, m.end - .2)) for m in matches]
            all_matches.extend(matches)
            item = {'language': engine['language'], 'latency': time.perf_counter() - began,
                    'blank_fraction': sum(i == engine['blank'] for i in path) / len(path),
                    'frames': len(path), 'matches': [asdict(m) for m in matches]}
            if suggest and not matches:
                item['suggestion'] = self._best_guess(lp, words, engine)
                item['latency'] = time.perf_counter() - began
            if debug:
                item.update(decoded=' '.join(w.text for w in words), decisions=decisions)
            diagnostics['models'].append(item)
        # Models are independently gated. Never minimize raw losses across languages.
        for i, first in enumerate(all_matches):
            for second in all_matches[i + 1:]:
                overlap = min(first.end, second.end) - max(first.start, second.start)
                if first.language != second.language and first.book != second.book and overlap > 0:
                    all_matches = [replace(m, status='review', evidence='cross_language_conflict')
                                   if m in (first, second) else m for m in all_matches]
        matches = []
        for match in sorted(all_matches, key=lambda m: (m.status != 'accepted', m.start)):
            if any(m.book == match.book and min(m.end, match.end) > max(m.start, match.start) for m in matches):
                continue
            matches.append(match)
        matches.sort(key=lambda m: m.start)
        diagnostics['latency'] = time.perf_counter() - start
        diagnostics['reason'] = 'matched' if matches else 'no_supported_keyword'
        self.last_diagnostics = diagnostics
        return matches

    def _spot(self, lp, words, engine, duration):
        matches, decisions = [], []
        lang, tokenizer, blank = engine['language'], engine['processor'].tokenizer, engine['blank']
        i = 0
        while i < len(words):
            # An invalid numeric prefix cannot expose an unnumbered suffix.
            if i and (words[i - 1].text.casefold() in NUMBER_WORDS or words[i - 1].text == '<unknown>'):
                i += 1
                continue
            if (i + 1 < len(words) and words[i].text.casefold() in NUMBER_WORDS
                    and words[i + 1].text.casefold() in NUMBER_WORDS):
                i += 1
                continue
            options = []
            for size in range(1, min(4, len(words) - i) + 1):
                text = ' '.join(w.text for w in words[i:i + size])
                if '<unknown>' in text:
                    continue
                ranked = rank_aliases(text, engine['candidates'], lang)
                if not ranked:
                    continue
                # Compare acoustic costs before choosing among plausible spellings.
                for similarity, candidate in ranked[:3]:
                    runner_up = next((score for score, other in ranked if other.book != candidate.book), 0)
                    exact = (text.replace(' ', '').casefold() == candidate.alias.replace(' ', '').casefold()
                             if lang == 'ta' else text.casefold() == candidate.alias.casefold())
                    # Short names are too ambiguous to fuzzy-correct safely.
                    if not exact and (similarity < 85 or len(text.replace(' ', '')) < 5):
                        continue
                    first, last = words[i].start, words[i + size - 1].end
                    window = lp[first:last]
                    greedy_ids = tokenizer(text, add_special_tokens=False).input_ids
                    candidate_ids = candidate.ids
                    if lang == 'ta':
                        delimiter = tokenizer(tokenizer.word_delimiter_token, add_special_tokens=False).input_ids[0]
                        # Ignore separator emissions without deleting acoustic letters.
                        window = window.clone()
                        separators = window.argmax(-1) == delimiter
                        window[separators] = -100.0
                        window[separators, blank] = 0.0
                        candidate_ids = tuple(t for t in candidate_ids if t != delimiter)
                        greedy_ids = [t for t in greedy_ids if t != delimiter]
                    gap = max(0.0, (ctc_cost(window, candidate_ids, blank) - ctc_cost(window, greedy_ids, blank)) / len(candidate_ids))
                    if not math.isfinite(gap):
                        continue
                    # A heuristic evidence gate, not a calibrated confidence estimate.
                    status = 'accepted' if exact else 'review'
                    reason = 'exact_acoustic_keyword' if exact else 'approximate_keyword_needs_review'
                    from backend.reference_parser import MARKERS, NUMBERS
                    following = [w.text.casefold() for w in words[i + size:i + size + 3]]
                    isolated = size == len(words)
                    reference_hint = any(w in MARKERS or w in NUMBERS or w.isdigit() for w in following)
                    gospel_suffix = following and following[0] in ('சுவிசேஷம்', 'சுவிசேஷத்தில்')
                    if exact and not (isolated or reference_hint or gospel_suffix):
                        status, reason = 'review', 'name_without_reference_context'
                    # Fuzzy candidates stay review-only until real-speaker calibration.
                    decisions.append({'text': text, 'book': candidate.book, 'similarity': similarity,
                                      'margin': similarity - runner_up, 'acoustic_gap': gap, 'status': status})
                    if not exact and gap > 2.0:
                        continue
                    options.append((exact, gap, similarity, size, candidate, status, reason))
            if not options:
                i += 1
                continue
            exact, gap, similarity, size, candidate, status, reason = max(
                options, key=lambda row: (row[0], -row[1], row[2], row[3]))
            if not exact and any(other.book != candidate.book and cost - gap < 0.25
                                 for _, cost, _, _, other, _, _ in options):
                i += 1
                continue
            decisions.append({'selected_book': candidate.book, 'start_word': i,
                              'end_word': i + size,
                              'heard_text': ' '.join(w.text for w in words[i:i + size])})
            matches.append(KeywordMatch(candidate.book, candidate.tamil, lang,
                                        words[i].start / len(lp) * duration,
                                        words[i + size - 1].end / len(lp) * duration,
                                        status, reason, similarity, gap))
            i += size
        return matches, decisions

    @staticmethod
    def _best_guess(lp, words, engine):
        """Display-only best available hypothesis, independent of acceptance.

        Shortlist by spelling/phonetics, rank by within-model acoustic evidence.
        There is deliberately no confidence percentage: these are not calibrated
        probabilities. Callers must not feed this result into confirmed context.
        """
        from backend.reference_parser import MARKERS, number_word_value
        if not words:
            return None
        lang, tokenizer, blank = engine['language'], engine['processor'].tokenizer, engine['blank']
        shortlist = []
        for start in range(len(words)):
            if start and (words[start - 1].text.casefold() in NUMBER_WORDS
                          or number_word_value(words[start - 1].text.casefold()) is not None):
                continue
            for size in range(1, min(4, len(words) - start) + 1):
                parts = words[start:start + size]
                if any(w.text == '<unknown>' for w in parts):
                    continue
                if all(w.text.casefold() in MARKERS or number_word_value(w.text.casefold()) is not None
                       or w.text.isdigit() for w in parts):
                    continue
                first = parts[0].text.casefold()
                prefixes = {p.casefold() for variants in PREFIXES[lang].values() for p in variants}
                if first in NUMBER_WORDS and first not in prefixes:
                    continue
                if len(parts) > 1 and first in NUMBER_WORDS and parts[1].text.casefold() in NUMBER_WORDS:
                    continue
                text = ' '.join(w.text for w in parts)
                prefix_number = number_word_value(first)
                if prefix_number is not None:
                    # Preserve a uniquely understood spoken book number even
                    # when its vowel spelling differs (e.g. ரேண்டு / ரெண்டு).
                    by_book = {}
                    for candidate in engine['candidates']:
                        if candidate.book.startswith(f'{prefix_number} '):
                            score = lexical_score(text, candidate.alias, lang)
                            if score > by_book.get(candidate.book, (-1, None))[0]:
                                by_book[candidate.book] = (score, candidate)
                    ranked = sorted(by_book.values(), key=lambda row: row[0], reverse=True)
                else:
                    ranked = rank_aliases(text, engine['candidates'], lang)
                for similarity, candidate in ranked[:2]:
                    shortlist.append((similarity, candidate, start, start + size, text))
        shortlist.sort(key=lambda row: row[0], reverse=True)
        scored = []
        delimiter = tokenizer(tokenizer.word_delimiter_token, add_special_tokens=False).input_ids[0]
        for similarity, candidate, start, end, text in shortlist[:8]:
            window = lp[words[start].start:words[end - 1].end].clone()
            ids = candidate.ids
            greedy = tokenizer(text, add_special_tokens=False).input_ids
            if lang == 'ta':
                separators = window.argmax(-1) == delimiter
                window[separators] = -100.0
                window[separators, blank] = 0.0
                ids = tuple(t for t in ids if t != delimiter)
                greedy = [t for t in greedy if t != delimiter]
            gap = max(0.0, (ctc_cost(window, ids, blank) - ctc_cost(window, greedy, blank)) / len(ids))
            if math.isfinite(gap):
                scored.append((gap, -similarity, candidate, start, end, text))
        if not scored:
            return None
        gap, negative_similarity, candidate, start, end, text = min(scored, key=lambda row: row[:2])
        return dict(book=candidate.book, tamil=candidate.tamil, language=lang,
                    start_word=start, end_word=end, heard_text=text,
                    similarity=-negative_similarity, acoustic_gap=gap, status='guess')

    def _family_review(self, lp, words, engine, duration):
        """A spoken family without its required number prompts, never guesses."""
        if not words or len(words) > 4 or any(w.text.casefold() in NUMBER_WORDS or w.text == '<unknown>' for w in words):
            return []
        lang, tokenizer, blank = engine['language'], engine['processor'].tokenizer, engine['blank']
        text = ' '.join(w.text for w in words)
        families = {}
        for book, tamil in BIBLE_BOOKS.items():
            if not book[0].isdigit():
                continue
            stem = (tamil if lang == 'ta' else book.upper()).split(' ', 1)[1]
            families.setdefault(stem, []).append((book, tamil))
        ranked = sorted([(lexical_score(text, stem, lang), stem) for stem in families], reverse=True)
        similarity, stem = ranked[0]
        if similarity < 85 or similarity - ranked[1][0] < 8:
            return []
        window = lp[words[0].start:words[-1].end].clone()
        ids = tokenizer(stem, add_special_tokens=False).input_ids
        greedy = tokenizer(text, add_special_tokens=False).input_ids
        if lang == 'ta':
            delimiter = tokenizer(tokenizer.word_delimiter_token, add_special_tokens=False).input_ids[0]
            separators = window.argmax(-1) == delimiter
            window[separators] = -100.0
            window[separators, blank] = 0.0
            ids = [t for t in ids if t != delimiter]
            greedy = [t for t in greedy if t != delimiter]
        gap = max(0.0, (ctc_cost(window, ids, blank) - ctc_cost(window, greedy, blank)) / len(ids))
        if not math.isfinite(gap) or gap > .6:
            return []
        return [KeywordMatch(book, tamil, lang, words[0].start / len(lp) * duration,
                             words[-1].end / len(lp) * duration, 'review',
                             'missing_book_number', similarity, gap)
                for book, tamil in families[stem]]

    def _acoustic_review(self, lp, words, engine, duration):
        """Recover isolated keyword hypotheses from full CTC probabilities.

        Unlike greedy spelling correction, this considers alternative acoustic
        labels. It is review-only and competes with unrestricted speech evidence.
        It deliberately does not scan arbitrary sermon substrings.
        """
        if not words or len(words) > 5 or duration > 3.5 or any(w.text == '<unknown>' for w in words):
            return [], []
        text = ' '.join(w.text for w in words)
        lang, tokenizer, blank = engine['language'], engine['processor'].tokenizer, engine['blank']
        if len(words) > 1 and all(w.text.casefold() in NUMBER_WORDS for w in words[:2]):
            return [], []
        first_word = words[0].text.casefold()
        known_prefix = any(first_word in [v.casefold() for v in variants] for variants in PREFIXES[lang].values())
        if first_word in NUMBER_WORDS and not known_prefix:
            return [], []
        candidates = [candidate for _, candidate in rank_aliases(text, engine['candidates'], lang)]
        if len(candidates) < 2:
            return [], []
        window = lp[words[0].start:words[-1].end].clone()
        greedy_ids = tokenizer(text, add_special_tokens=False).input_ids
        delimiter = tokenizer(tokenizer.word_delimiter_token, add_special_tokens=False).input_ids[0]
        if lang == 'ta':
            separators = window.argmax(-1) == delimiter
            window[separators] = -100.0
            window[separators, blank] = 0.0
            greedy_ids = [t for t in greedy_ids if t != delimiter]
        free_cost = ctc_cost(window, greedy_ids, blank)
        scores = []
        for candidate in candidates:
            ids = tuple(t for t in candidate.ids if lang != 'ta' or t != delimiter)
            # Extreme length discrepancies are not an isolated spoken keyword.
            if not .6 <= len(ids) / max(1, len(greedy_ids)) <= 1.6:
                continue
            gap = max(0.0, (ctc_cost(window, ids, blank) - free_cost) / len(ids))
            if math.isfinite(gap):
                scores.append((gap, candidate))
        scores.sort(key=lambda x: x[0])
        if len(scores) < 2:
            return [], []
        gap, candidate = scores[0]
        margin = scores[1][0] - gap
        supported = gap <= .6 and margin >= .2
        evidence = dict(text=text, book=candidate.book, acoustic_gap=gap,
                        acoustic_margin=margin, status='review' if supported else 'rejected',
                        reason='isolated_ctc_alternative' if supported else 'insufficient_acoustic_separation')
        if not supported:
            return [], [evidence]
        return [KeywordMatch(candidate.book, candidate.tamil, lang,
                             words[0].start / len(lp) * duration,
                             words[-1].end / len(lp) * duration,
                             'review', 'isolated_ctc_alternative_needs_review',
                             lexical_score(text, candidate.alias, lang), gap)], [evidence]

    def recognize(self, audio):
        """Compatibility with the original book-only API; uncertain results abstain."""
        accepted = [m for m in self.detect(audio) if m.status == 'accepted']
        books = {m.tamil for m in accepted}
        return next(iter(books)) if len(books) == 1 else None
