from types import SimpleNamespace
import unittest

from backend.bible_store import BibleStore
from backend.number_recovery import NumberRecovery
from backend.reference_detection import Interpretation
from backend.reference_parser import Reference
from backend.speech_engine import SpeechEngine, transcript_with_number_boundaries


class Recognizer:
    def __init__(self, text):
        self.text = text
        self.calls = 0

    def transcribe(self, audio):
        self.calls += 1
        return self.text


def matched(book='1 Samuel', status='accepted', reason='exact_acoustic_keyword'):
    return SimpleNamespace(book=book, status=status, evidence=reason)


class NumberRecoveryTest(unittest.TestCase):
    def test_judges_spoken_compounds_and_dotted_numbers(self):
        for transcript, verse in [('nyayathibathigal irubathi onu irubathi naalu', 24),
                                  ('21.25', 25)]:
            recovery = NumberRecovery(Recognizer(transcript), BibleStore())
            result = recovery.recover(None, Interpretation(), [matched('Judges')], now=0)
            self.assertEqual(result.references, (Reference('Judges', 21, verse),))

    def test_accepted_book_survives_missed_second_pass_spelling(self):
        recognizer = Recognizer('unrecognized book spelling')
        recovery = NumberRecovery(recognizer, BibleStore())
        recovery.recover(None, Interpretation(), [matched('Judges')], now=0)
        recognizer.text = '21.25'
        self.assertEqual(recovery.recover(None, Interpretation(), [], now=1).references,
                         (Reference('Judges', 21, 25),))
        recovery.reset()
        self.assertFalse(recovery.recover(None, Interpretation(), [], now=2).references)
        recognizer.text = 'unrecognized book spelling'
        recovery.recover(None, Interpretation(), [matched('Judges')], now=3)
        recognizer.text = '21.25'
        self.assertFalse(recovery.recover(None, Interpretation(), [], now=30).references)

    def test_spoken_exodus_four_five(self):
        recovery = NumberRecovery(Recognizer('yathragam naalu anji'), BibleStore())
        result = recovery.recover(None, Interpretation(), [matched('Exodus')], now=0)
        self.assertEqual(result.references, (Reference('Exodus', 4, 5),))

    def setUp(self):
        self.store = BibleStore()

    def test_recovers_same_book_with_heard_numbers(self):
        recognizer = Recognizer('ஒன்று சாமுவேல் இரண்டு மூன்று')
        recovery = NumberRecovery(recognizer, self.store)
        result = recovery.recover(None, Interpretation(), [matched()], now=0)
        self.assertEqual(result.references, (Reference('1 Samuel', 2, 3),))
        self.assertEqual(recovery.last_diagnostics['references'], ['1 Samuel 2:3'])

    def test_complete_canonical_reference_can_recover_missed_ctc_book(self):
        recovery = NumberRecovery(Recognizer('தீத்து ஒன்று இரண்டு'), self.store)
        self.assertEqual(recovery.recover(None, Interpretation(), [], now=0).references, (Reference('Titus', 1, 2),))

    def test_does_not_overwrite_a_conflicting_recognized_book(self):
        recovery = NumberRecovery(Recognizer('John three sixteen'), self.store)
        result = recovery.recover(None, Interpretation(), [matched()], now=0)
        self.assertFalse(result.references)
        self.assertIn('disagree', result.message)

    def test_invalid_numbers_and_nonexistent_book_rejected(self):
        for text in ['1 Samuel 99:99', 'மூணு பேதுரு ஒன்று இரண்டு', 'John 3 16 18', 'We have three children']:
            with self.subTest(text=text):
                recovery = NumberRecovery(Recognizer(text), self.store)
                self.assertFalse(recovery.recover(None, Interpretation(), [], now=0).references)

    def test_numbers_only_require_independent_book_or_unexpired_context(self):
        recovery = NumberRecovery(Recognizer('இரண்டு மூன்று'), self.store)
        self.assertFalse(recovery.recover(None, Interpretation(), [], now=0).references)
        self.assertEqual(recovery.recover(None, Interpretation(), [matched()], now=1).references, (Reference('1 Samuel', 2, 3),))
        self.assertFalse(recovery.recover(None, Interpretation(), [], now=2).references)
        self.assertFalse(recovery.recover(None, Interpretation(), [matched(status='review')], now=3).references)

    def test_pause_continuation_and_reset(self):
        recognizer = Recognizer('ஒன்று சாமுவேல்')
        recovery = NumberRecovery(recognizer, self.store)
        recovery.recover(None, Interpretation(), [], now=0)
        recognizer.text = 'இரண்டு மூன்று'
        self.assertEqual(recovery.recover(None, Interpretation(), [], now=1).references, (Reference('1 Samuel', 2, 3),))
        recognizer.text = 'ஒன்று சாமுவேல்'
        recovery.recover(None, Interpretation(), [], now=2)
        recovery.reset()
        recognizer.text = 'இரண்டு மூன்று'
        self.assertFalse(recovery.recover(None, Interpretation(), [], now=3).references)

    def test_skip_silence_complete_primary_and_existing_clarification(self):
        recognizer = Recognizer('John 3:16')
        recovery = NumberRecovery(recognizer, self.store)
        primary = Interpretation((Reference('1 Samuel', 2, 3),))
        self.assertEqual(recovery.recover(None, primary, []), primary)
        recovery.recover(None, Interpretation(), [], has_speech=False)
        message = Interpretation(message='Please specify the book number.')
        self.assertEqual(recovery.recover(None, message, []), message)
        self.assertEqual(recognizer.calls, 0)


class SpeechFilterTest(unittest.TestCase):
    def test_separate_decoded_digits_are_not_concatenated(self):
        segment = SimpleNamespace(text='நியாயாதிபதிகள் 425', words=[
            SimpleNamespace(word='நியாயாதிபதிகள்'),
            SimpleNamespace(word='4'), SimpleNamespace(word='25')])
        self.assertEqual(transcript_with_number_boundaries(segment), 'நியாயாதிபதிகள் 4 25')
        segment.words = [SimpleNamespace(word='425')]
        self.assertEqual(transcript_with_number_boundaries(segment), 'நியாயாதிபதிகள் 425')

    def test_tamil_book_with_english_numbers(self):
        from backend.reference_detection import interpret
        for text in ['ஆதியாகமம் four twenty five',
                     'ஆதியாகமம் 4 25', 'ஆதியாகமம் chapter four verse twenty-five']:
            self.assertEqual(interpret(text).references, (Reference('Genesis', 4, 25),))

    def test_retains_confident_segment_already_kept_by_whisper(self):
        speech = SpeechEngine.__new__(SpeechEngine)
        speech.language = 'ta'
        segment = SimpleNamespace(text=' ஒன்று சாமுவேல் இரண்டு மூன்று', avg_logprob=-.17, no_speech_prob=.82)
        speech.model = SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([segment]), None))
        self.assertEqual(speech.transcribe(None), 'ஒன்று சாமுவேல் இரண்டு மூன்று')
        self.assertEqual(speech.last_segments[0]['no_speech_prob'], .82)

    def test_low_quality_segment_and_empty_audio_still_rejected(self):
        speech = SpeechEngine.__new__(SpeechEngine)
        speech.language = 'ta'
        segment = SimpleNamespace(text='John 3:16', avg_logprob=-1.3, no_speech_prob=.1)
        speech.model = SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([segment]), None))
        self.assertEqual(speech.transcribe(None), '')
        speech.model = SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([]), None))
        self.assertEqual(speech.transcribe(None), '')


if __name__ == '__main__':
    unittest.main()
