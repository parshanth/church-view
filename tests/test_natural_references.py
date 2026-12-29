import itertools
from types import SimpleNamespace
import unittest

from backend.reference_parser import Reference, ReferenceSession, parse_references
from backend.reference_detection import LiveReferenceDetector, interpret


class NaturalReferencesTest(unittest.TestCase):
    def test_user_phrasings(self):
        cases = {
            'onu samuvel 2 aam athigaram moonam vasanam': Reference('1 Samuel', 2, 3),
            'onu samuvel 2aam athigaram moondram vasanam': Reference('1 Samuel', 2, 3),
            'ஒன்னு சாமுவேல் ரெண்டாம் அதிகாரம் மூணாம் வசனம்': Reference('1 Samuel', 2, 3),
            'ஒன்னு சாமுவேல் ரெண்டு மூணு': Reference('1 Samuel', 2, 3),
            'ரெண்டு பேதுரு ஒன்னாம் அதிகாரம் அஞ்சாம் வசனம்': Reference('2 Peter', 1, 5),
            'rendu pethuru onu aanji': Reference('2 Peter', 1, 5),
            'John மூன்றாம் அதிகாரம் பதினாறாம் வசனம்': Reference('John', 3, 16),
            'யோவான் chapter three verse sixteen': Reference('John', 3, 16),
            'யோவான் சுவிசேஷம் மூணு பதினாறு': Reference('John', 3, 16),
            'yaakobu rendurendu': Reference('James', 2, 2),
            'yakobu rendu rendu': Reference('James', 2, 2),
            'யாக்கோபு ரெண்டுரெண்டு': Reference('James', 2, 2),
            'ஏ கோபு ரெண்டு ரெண்டு': Reference('James', 2, 2),
            'Romans 8:28–30': Reference('Romans', 8, 28, 30),
            'ஒன்னு சாமுவேல் 2 ஆம் அதிகாரம் மூணாம் வசனம் முதல் அஞ்சாம் வசனம் வரை': Reference('1 Samuel', 2, 3, 5),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(interpret(text).references, (expected,))

    def test_unique_phonetic_number_evidence(self):
        self.assertEqual(parse_references('ஒன்னு சாமுவேல் ரேண்டாம் அதிகார மூநாம் பசனம்'), [Reference('1 Samuel', 2, 3)])
        self.assertEqual(parse_references('ஒன்னு சாமுவேல் தெரியாத அதிகாரம் மூணாம் வசனம்'), [])

    def test_combinations_of_natural_components(self):
        # 6 x 4 x 4 independent combinations, not a table of full phrases.
        for prefix, chapter, verse in itertools.product(
            ['ஒன்று', 'ஒன்னு', 'ஒண்ணு', 'ஒனு', 'முதல்', 'முதலாம்'],
            ['2ஆம் அதிகாரம்', '2 ஆம் அதிகாரம்', 'ரெண்டாம் அதிகாரம்', 'chapter two'],
            ['மூணாம் வசனம்', 'மூன்றாம் வசனம்', '3வது வசனம்', 'verse three'],
        ):
            text = f'{prefix} சாமுவேல் {chapter} {verse}'
            with self.subTest(text=text):
                self.assertEqual(parse_references(text), [Reference('1 Samuel', 2, 3)])

    def test_invalid_ambiguous_and_unrelated_speech(self):
        for text in ['moonu pethuru naalu aanji', 'rendu pethuru naalu aanji',
                     'pethuru naalu aanji', 'John 3 16 18', 'John verse 3 chapter 16',
                     'John verse 3 verse 16', 'John chapter 3 chapter 16',
                     'John chapter 99 verse 16', 'John has three children and sixteen friends']:
            with self.subTest(text=text):
                result = interpret(text)
                self.assertFalse(result.references)
                self.assertTrue(result.message)

    def test_pause_between_components(self):
        session = ReferenceSession()
        self.assertEqual(session.feed('ஒன்னு சாமுவேல்', now=0), [])
        self.assertEqual(session.feed('2 aam athigaram', now=1), [])
        self.assertEqual(session.feed('moonam vasanam', now=2), [Reference('1 Samuel', 2, 3)])

    def test_explicit_verse_list_is_not_a_range(self):
        self.assertEqual(parse_references('John three sixteen and twenty'), [Reference('John', 3, 16), Reference('John', 3, 20)])
        self.assertEqual(parse_references('ஒன்னு சாமுவேல் ரெண்டு மூணு மற்றும் அஞ்சு'), [Reference('1 Samuel', 2, 3), Reference('1 Samuel', 2, 5)])


class LiveReferencesTest(unittest.TestCase):
    def match(self, book='1 Samuel', lang='ta', reason='exact_acoustic_keyword'):
        return SimpleNamespace(book=book, language=lang, evidence=reason)

    def test_live_reference_requires_independent_book_evidence(self):
        detector = LiveReferenceDetector()
        models = [{'language': 'ta', 'decoded': 'ஒன்னு சாமுவேல் 2 ஆம் அதிகாரம் மூணாம் வசனம்'}]
        self.assertEqual(detector.feed(models, [], now=0).references, ())
        self.assertEqual(detector.feed(models, [self.match()], now=1).references, (Reference('1 Samuel', 2, 3),))

    def test_live_pause_and_discontinuity(self):
        detector = LiveReferenceDetector()
        detector.feed([{'language': 'ta', 'decoded': 'ஒன்னு சாமுவேல்'}], [self.match()], now=0)
        self.assertEqual(detector.feed([{'language': 'ta', 'decoded': 'ரெண்டாம் அதிகாரம் மூணாம் வசனம்'}], [], now=1).references, (Reference('1 Samuel', 2, 3),))
        detector.feed([{'language': 'ta', 'decoded': 'ஒன்னு சாமுவேல்'}], [self.match()], now=2)
        detector.reset()
        self.assertEqual(detector.feed([{'language': 'ta', 'decoded': 'ரெண்டாம் அதிகாரம் மூணாம் வசனம்'}], [], now=3).references, ())

    def test_live_uses_only_selected_book_span_not_guessed_numbers(self):
        detector = LiveReferenceDetector()
        model = {'language': 'ta', 'decoded': 'ஒன்னு சாகுவேல் ரேண்டாம் அதிகார மூநாம் பசனம்',
                 'decisions': [{'selected_book': '1 Samuel', 'start_word': 0, 'end_word': 2,
                                'heard_text': 'ஒன்னு சாகுவேல்'}]}
        self.assertEqual(detector.feed([model], [self.match(reason='approximate_keyword_needs_review')], now=0).references,
                         (Reference('1 Samuel', 2, 3),))
        model['decoded'] = 'ஒன்னு சாகுவேல் தெரியாத அதிகாரம் மூநாம் பசனம்'
        self.assertEqual(detector.feed([model], [self.match()], now=1).references, ())

    def test_live_does_not_merge_languages_or_conflicting_books(self):
        detector = LiveReferenceDetector()
        detector.feed([{'language': 'ta', 'decoded': 'ஒன்னு சாமுவேல்'}], [self.match()], now=0)
        self.assertEqual(detector.feed([{'language': 'en', 'decoded': 'chapter two verse three'}], [], now=1).references, ())
        result = detector.feed([{'language': 'ta', 'decoded': 'ஒன்னு சாமுவேல் ரெண்டு மூணு'}], [self.match(reason='cross_language_conflict')], now=2)
        self.assertEqual(result.references, ())

    def test_live_invalid_reference_requests_clarification(self):
        detector = LiveReferenceDetector()
        result = detector.feed([{'language': 'ta', 'decoded': 'மூணு பேதுரு நாலு அஞ்சு'}], [], now=0)
        self.assertFalse(result.references)
        self.assertIn('book number does not exist', result.message)


if __name__ == '__main__':
    unittest.main()
