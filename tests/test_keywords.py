"""Deterministic CTC decoding, vocabulary, rejection and streaming tests."""
from types import SimpleNamespace
import unittest

import numpy as np
import torch

from backend.keyword_engine import Candidate, KeywordEngine, aliases, word_spans
from backend.audio_stream import Segmenter
from backend.acoustic_preview import number_suggestion
from backend.listen import DuplicateFilter
from backend.vocabulary import BIBLE_BOOKS


class Tokenizer:
    def __init__(self, texts):
        self.tokens = ['<pad>', '<unk>', '|'] + sorted(set(''.join(texts).replace(' ', '')))
        self.ids = {token: index for index, token in enumerate(self.tokens)}
        self.word_delimiter_token = '|'
        self.all_special_ids = [0, 1]

    def convert_ids_to_tokens(self, index):
        return self.tokens[index]

    def __call__(self, text, **kwargs):
        return SimpleNamespace(input_ids=[self.ids.get(c, 1) for c in text.replace(' ', '|')])


def fixture(language):
    entries = list(aliases(language))
    tokenizer = Tokenizer([entry[2] for entry in entries] + ['THREE SAMUEL FOUR JOHN FIVE CORINTHIANS மழை இன்று நான்காம் ஐந்து நாலு அஞ்சு கஞ்சி'])
    candidates = [Candidate(book, tamil, alias, tuple(tokenizer(alias).input_ids)) for book, tamil, alias in entries]
    return dict(language=language, processor=SimpleNamespace(tokenizer=tokenizer), candidates=candidates, blank=0)


def evidence(text, tokenizer):
    path = [0]
    for token in tokenizer(text).input_ids:
        path.extend([token, token, 0])
    logits = torch.full((len(path), len(tokenizer.tokens)), -10.0)
    for frame, token in enumerate(path):
        logits[frame, token] = 10.0
    return logits.log_softmax(-1), word_spans(path, tokenizer, 0)


class KeywordTest(unittest.TestCase):
    def test_matthew_partial_checks_unclear_verse_against_audio(self):
        from backend.web import Application
        from backend.reference_parser import Reference, ReferenceSession
        engine = fixture('ta')
        tokenizer = engine['processor'].tokenizer
        tokenizer.unk_token_id = 1
        text = 'மத்தையு நாலு கஞ்சி'
        scores, words = evidence(text, tokenizer)
        # A near-tied initial vowel supports அஞ்சி even though கஞ்சி won
        # the unrestricted transcript. Preserve that transcript in the UI.
        verse = words[-1]
        window = scores[verse.start:verse.end]
        window[window.argmax(-1) == tokenizer.ids['க'], tokenizer.ids['அ']] = -.1
        app = Application()
        for previous in ('', 'Matthew 4', 'John 3'):
            session = ReferenceSession()
            if previous:
                session.feed(previous)
            event, heard, live = app.acoustic_preview((scores, words, engine), session, 'Matthew')
            self.assertEqual(event.key, ('references', (Reference('Matthew', 4, 5),)))
            self.assertEqual(heard, text)
            self.assertFalse(live)

    def test_numbers_after_pause_use_pending_book(self):
        from backend.web import Application
        from backend.reference_parser import Reference, ReferenceSession
        engine = fixture('ta')
        tokenizer = engine['processor'].tokenizer
        tokenizer.unk_token_id = 1
        scores, words = evidence('நாலு அஞ்சு', tokenizer)
        session = ReferenceSession()
        session.feed('Matthew')
        event, _, _ = Application().acoustic_preview((scores, words, engine), session, None)
        self.assertEqual(event.key, ('references', (Reference('Matthew', 4, 5),)))

    def test_number_preview_uses_acoustic_evidence(self):
        engine = fixture('en')
        tokenizer = engine['processor'].tokenizer
        tokenizer.unk_token_id = 1
        lp, words = evidence('THREE SIXTEAN', tokenizer)
        # The greedy path chose A, but E has almost equal acoustic support.
        wrong = tokenizer.ids['A']
        self.assertIsNone(number_suggestion((lp, words, engine), 0))
        lp[lp.argmax(-1) == wrong, tokenizer.ids['E']] = -.1
        self.assertEqual(number_suggestion((lp, words, engine), 0), 'three SIXTEEN')

    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)

    def test_all_canonical_books_and_natural_aliases(self):
        detector = KeywordEngine.__new__(KeywordEngine)
        for language in ['ta', 'en']:
            engine = fixture(language)
            self.assertEqual({c.book for c in engine['candidates']}, set(BIBLE_BOOKS))
            for candidate in engine['candidates']:
                with self.subTest(language=language, alias=candidate.alias):
                    lp, words = evidence(candidate.alias, engine['processor'].tokenizer)
                    matches, _ = detector._spot(lp, words, engine, 1.0)
                    self.assertEqual([m.book for m in matches if m.status == 'accepted'], [candidate.book])

    def test_trailing_word_delimiter_is_not_part_of_keyword(self):
        engine = fixture('en')
        lp, words = evidence('JOHN ', engine['processor'].tokenizer)
        matches, _ = KeywordEngine.__new__(KeywordEngine)._spot(lp, words, engine, 1.0)
        self.assertEqual(matches[0].book, 'John')
        self.assertEqual(matches[0].acoustic_gap, 0)

    def test_invalid_numbered_books_do_not_expose_suffix(self):
        detector = KeywordEngine.__new__(KeywordEngine)
        for language, phrases in [('en', ['THREE SAMUEL', 'FOUR JOHN', 'FIVE CORINTHIANS']),
                                  ('ta', ['மூன்று சாமுவேல்', 'நான்காம் யோவான்', 'ஐந்து கொரிந்தியர்'])]:
            engine = fixture(language)
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    lp, words = evidence(phrase, engine['processor'].tokenizer)
                    matches, _ = detector._spot(lp, words, engine, 1.0)
                    self.assertFalse([m for m in matches if m.status == 'accepted'])

    def test_unknown_tokens_are_barriers(self):
        engine = fixture('en')
        tokenizer = engine['processor'].tokenizer
        _, words = evidence('JOHN @ MARK', tokenizer)
        self.assertEqual([w.text for w in words], ['JOHN', '<unknown>', 'MARK'])

    def test_blank_separates_repeated_characters(self):
        tokenizer = Tokenizer(['LL'])
        token = tokenizer.ids['L']
        self.assertEqual(word_spans([token, token, 0, token], tokenizer, 0)[0].text, 'LL')
        self.assertEqual(word_spans([token, token], tokenizer, 0)[0].text, 'L')

    def test_silence_and_input_validation_without_models(self):
        engine = KeywordEngine.__new__(KeywordEngine)
        engine.engines = []
        self.assertEqual(engine.detect(np.zeros(16000, dtype=np.float32)), [])
        self.assertEqual(engine.last_diagnostics['reason'], 'too_short_or_quiet')
        for audio, rate in [(np.ones(16000, dtype=np.int16), 16000),
                            (np.zeros((16000, 2), dtype=np.float32), 16000),
                            (np.zeros(16000, dtype=np.float32), 48000),
                            (np.full(16000, np.nan), 16000)]:
            with self.assertRaises(ValueError):
                engine.detect(audio, sample_rate=rate)

    def test_low_evidence_does_not_force_a_book(self):
        engine = fixture('en')
        lp, words = evidence('FOUR FIVE', engine['processor'].tokenizer)
        matches, _ = KeywordEngine.__new__(KeywordEngine)._spot(lp, words, engine, 1.0)
        self.assertEqual(matches, [])

    def test_numbered_book_is_not_emitted_twice(self):
        engine = fixture('en')
        lp, words = evidence('FIRST JOHN', engine['processor'].tokenizer)
        matches, _ = KeywordEngine.__new__(KeywordEngine)._spot(lp, words, engine, 1.0)
        self.assertEqual([m.book for m in matches], ['1 John'])

    def test_unnumbered_family_requests_number_without_guessing(self):
        engine = fixture('en')
        lp, words = evidence('SAMUEL', engine['processor'].tokenizer)
        matches = KeywordEngine.__new__(KeywordEngine)._family_review(lp, words, engine, 1.0)
        self.assertEqual([m.book for m in matches], ['1 Samuel', '2 Samuel'])
        self.assertTrue(all(m.status == 'review' and m.evidence == 'missing_book_number' for m in matches))

    def test_family_and_acoustic_fallback_reject_invalid_prefix(self):
        engine = fixture('en')
        lp, words = evidence('FOUR JOHN', engine['processor'].tokenizer)
        detector = KeywordEngine.__new__(KeywordEngine)
        self.assertEqual(detector._family_review(lp, words, engine, 1.0), [])
        self.assertEqual(detector._acoustic_review(lp, words, engine, 1.0)[0], [])

    def test_colloquial_tamil_prefixes(self):
        engine = fixture('ta')
        detector = KeywordEngine.__new__(KeywordEngine)
        for phrase, book in [('ஒனு சாமுவேல்', '1 Samuel'), ('ஒன்னு சாமுவேல்', '1 Samuel'),
                             ('ஒண்ணு பேதுரு', '1 Peter'), ('ரெண்டு பேதுரு', '2 Peter'),
                             ('மூணு யோவான்', '3 John'), ('மூனு யோவான்', '3 John')]:
            with self.subTest(phrase=phrase):
                lp, words = evidence(phrase, engine['processor'].tokenizer)
                matches, _ = detector._spot(lp, words, engine, 1.0)
                self.assertEqual([(m.book, m.status) for m in matches], [(book, 'accepted')])

    def test_colloquial_invalid_or_ambiguous_prefixes_abstain(self):
        engine = fixture('ta')
        detector = KeywordEngine.__new__(KeywordEngine)
        for phrase in ['மூணு பேதுரு', 'மூனு சாமுவேல்', 'ரெண்டு மூணு பேதுரு', 'நாலு யோவான்']:
            with self.subTest(phrase=phrase):
                lp, words = evidence(phrase, engine['processor'].tokenizer)
                self.assertEqual(detector._spot(lp, words, engine, 1.0)[0], [])
                self.assertEqual(detector._family_review(lp, words, engine, 1.0), [])
                self.assertEqual(detector._acoustic_review(lp, words, engine, 1.0)[0], [])

    def test_acoustic_fallback_never_automatically_accepts(self):
        engine = fixture('en')
        lp, words = evidence('JOHN', engine['processor'].tokenizer)
        matches, _ = KeywordEngine.__new__(KeywordEngine)._acoustic_review(lp, words, engine, 1.0)
        self.assertEqual([m.book for m in matches], ['John'])
        self.assertTrue(all(m.status == 'review' for m in matches))

    def test_tamil_internal_spaces_preserve_canonical_letters(self):
        engine = fixture('ta')
        lp, words = evidence('ஆதி யாகமம்', engine['processor'].tokenizer)
        matches, _ = KeywordEngine.__new__(KeywordEngine)._spot(lp, words, engine, 1.0)
        self.assertEqual([(m.book, m.status) for m in matches], [('Genesis', 'accepted')])

    def test_spelling_edits_remain_review_only(self):
        engine = fixture('ta')
        lp, words = evidence('யோபான்', engine['processor'].tokenizer)
        # Strong logits make the wrong consonant acoustically unambiguous;
        # neither a fuzzy candidate nor the top vocabulary entry may override it.
        matches, _ = KeywordEngine.__new__(KeywordEngine)._spot(lp, words, engine, 1.0)
        self.assertFalse([m for m in matches if m.status == 'accepted'])


class StreamingTest(unittest.TestCase):
    def test_overlap_preserves_audio_across_chunk_boundaries(self):
        segmenter = Segmenter(max_speech_ms=300, overlap_ms=90)
        outputs = []
        for i in range(17):
            result = segmenter.feed(bytes([i]), True)
            if result:
                outputs.append(result)
        self.assertEqual(outputs, [bytes(range(10)), bytes(range(7, 17))])

    def test_duplicate_filter_expires_and_does_not_block_different_books(self):
        duplicate = DuplicateFilter(seconds=3)
        self.assertTrue(duplicate.accept('John', now=0))
        self.assertFalse(duplicate.accept('John', now=1))
        self.assertTrue(duplicate.accept('Romans', now=1))
        self.assertTrue(duplicate.accept('John', now=4))


if __name__ == '__main__':
    unittest.main()
