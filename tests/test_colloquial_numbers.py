import unittest
from types import SimpleNamespace

from backend.bible_store import BibleStore
from backend.number_recovery import NumberRecovery
from backend.reference_detection import Interpretation, LiveReferenceDetector, interpret
from backend.reference_parser import Reference, ReferenceSession, number_at, tokenize, parse_references
from backend.speech_forms import TAMIL_CARDINAL_FORMS


class ColloquialNumberTest(unittest.TestCase):
    def test_requested_spoken_number_vocabulary(self):
        phrases = ['onu', 'rendu', 'moonu', 'naalu', 'anji', 'aaru', 'Aelu', 'etu',
                   'ombothu', 'pathu', 'pathinonu', 'panendu', 'pathimoonu',
                   'pathi naalu', 'pathi nanju', 'pathinarru', 'pathinelu',
                   'pathinetu', 'pathombothu', 'iruvathu']
        for value, phrase in enumerate(phrases, 1):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_references(f'Psalms {phrase} chapter one verse'),
                                 [Reference('Psalms', value, 1)])
                self.assertEqual(interpret(f'Psalms 119 chapter {phrase} verse').references,
                                 (Reference('Psalms', 119, value),))

    def test_requested_tens_and_hundred_combinations(self):
        units = ['onu', 'rendu', 'moonu', 'naalu', 'anji', 'aaru', 'Aelu', 'etu', 'ombothu']
        for base, stem in [(20, 'irvathi'), (30, 'mupathi'), (40, 'napathi'),
                           (50, 'ambathi'), (60, 'arubathi'), (70, 'elubathi'),
                           (80, 'embathi'), (90, 'thonathi'), (100, 'noothi')]:
            for unit, word in enumerate(units, 1):
                for join in [' ', '']:
                    phrase = stem + join + word
                    with self.subTest(phrase=phrase):
                        self.assertEqual(interpret(f'Psalms 119 chapter {phrase} verse').references,
                                         (Reference('Psalms', 119, base + unit),))

    def test_iruvathu_as_chapter_or_verse(self):
        for word in ['iruvathu', 'iruvadhu', 'இருவது']:
            self.assertEqual(interpret(f'Psalms {word} one').references,
                             (Reference('Psalms', 20, 1),))
            self.assertEqual(interpret(f'Genesis one {word}').references,
                             (Reference('Genesis', 1, 20),))

    def test_numbered_thessalonians_with_tamil_numbers(self):
        for phrase in ['ondru theslnokiyar aindhu pathinaru',
                       'ஒன்று தெசலோனிக்கேயர் ஐந்து பதினாறு']:
            self.assertEqual(interpret(phrase).references,
                             (Reference('1 Thessalonians', 5, 16),))
        self.assertEqual(interpret('rendu theslnokiyar rendu pathinaru').references,
                         (Reference('2 Thessalonians', 2, 16),))
        self.assertFalse(interpret('moonu theslnokiyar aindhu pathinaru').references)

    def test_requested_psalms_ninety_four(self):
        for text in ['sangetham thonooru nanku',
                     'sangeetham thonnooru naanku',
                     'சங்கீதம் தொண்ணூறு நான்கு']:
            self.assertEqual(interpret(text).references, (Reference('Psalms', 90, 4),))

    def test_colloquial_teens_combine_with_every_unit(self):
        for teen, forms in TAMIL_CARDINAL_FORMS.items():
            if not 11 <= teen <= 19:
                continue
            for form in forms:
                for unit, units in TAMIL_CARDINAL_FORMS.items():
                    if not 1 <= unit <= 9:
                        continue
                    for word in units:
                        with self.subTest(chapter=form, verse=word):
                            self.assertEqual(parse_references(f'Psalms {form} {word}'),
                                             [Reference('Psalms', teen, unit)])
                            self.assertEqual(parse_references(f'Psalms {word} {form}'),
                                             [Reference('Psalms', unit, teen)])

    def test_every_registered_form_has_the_expected_value(self):
        for value, words in TAMIL_CARDINAL_FORMS.items():
            for word in words:
                with self.subTest(word=word):
                    self.assertEqual(number_at(tokenize(word), 0), (value, 1))

    def test_requested_tamil_and_roman_forms_in_complete_references(self):
        for words, expected in [
            ('naalu anju', (4, 5)), ('naalu anji', (4, 5)),
            ('moonu rendu', (3, 2)), ('onu pathombuthu', (1, 19)),
            ('pathombuthu onu', (19, 1)), ('நாலு அஞ்சி', (4, 5)),
            ('மூணு ரெண்டு', (3, 2)), ('ஒனு பத்தொம்புது', (1, 19)),
            ('பத்தொம்பது ஒன்னு', (19, 1)),
        ]:
            with self.subTest(words=words):
                self.assertEqual(interpret(f'Genesis {words}').references, (Reference('Genesis', *expected),))

    def test_real_logged_genesis_number_failure(self):
        # Actual saved ASR text, not a claim about the unsaved microphone audio.
        self.assertEqual(interpret('ஆதியாகமும் நாலு அஞ்சி').references, (Reference('Genesis', 4, 5),))
        model = {'language': 'ta', 'decoded': 'அதியாகமம் நாளு அஞ்சி',
                 'decisions': [{'selected_book': 'Genesis', 'start_word': 0, 'end_word': 1,
                                'heard_text': 'அதியாகமம்'}]}
        match = SimpleNamespace(book='Genesis', language='ta', status='review', evidence='approximate_keyword_needs_review')
        result = LiveReferenceDetector().feed([model], [match], now=0)
        self.assertEqual(result.references, (Reference('Genesis', 4, 5),))

    def test_second_pass_uses_the_same_number_vocabulary(self):
        recognizer = SimpleNamespace(transcribe=lambda audio: 'ஆதியாகமும் நாலு அஞ்சி')
        result = NumberRecovery(recognizer, BibleStore()).recover(None, Interpretation(), [], now=0)
        self.assertEqual(result.references, (Reference('Genesis', 4, 5),))

    def test_colloquial_ordinal_forms(self):
        self.assertEqual(parse_references('ஆதியாகமம் நாலாம் அதிகாரம் அஞ்சாம் வசனம்'), [Reference('Genesis', 4, 5)])
        self.assertEqual(parse_references('யோவான் மூணாம் அதிகாரம் பத்தொம்பதாம் வசனம்'), [Reference('John', 3, 19)])

    def test_requested_fourth_chapter_fifth_verse(self):
        phrases = ['naankam athigaram ainthaam vasanam',
                   'naangaam adhigaram aindhaam vasanam',
                   'naalaam athikaram anjaam vasanam',
                   'நான்காம் அதிகாரம் ஐந்தாம் வசனம்',
                   'நான்கு ஆம் அதிகாரம் ஐந்து ஆம் வசனம்',
                   '4ஆம் அதிகாரம் 5ஆம் வசனம்']
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                expected = Reference('2 Samuel', 4, 5)
                self.assertEqual(interpret('rendu samuvel ' + phrase).references, (expected,))
                self.assertFalse(interpret(phrase).references)
                session = ReferenceSession()
                session.feed('rendu samuvel', now=0)
                self.assertEqual(session.feed(phrase, now=1), [expected])

    def test_compound_and_separate_numbers_do_not_merge(self):
        cases = {
            'சங்கீதம் இருபது ஒன்னு': Reference('Psalms', 20, 1),
            'சங்கீதம் இருபத்தி அஞ்சி ஒன்னு': Reference('Psalms', 25, 1),
            'சங்கீதம் இருபத்தஞ்சி ஒன்னு': Reference('Psalms', 25, 1),
            'சங்கீதம் இருபத்தொன்னு அஞ்சி': Reference('Psalms', 21, 5),
            'Genesis பத்து ஒம்பது': Reference('Genesis', 10, 9),
            'சங்கீதம் நூறு ஒன்னு': Reference('Psalms', 100, 1),
            'சங்கீதம் நூற்றி அஞ்சி ஒன்னு': Reference('Psalms', 105, 1),
            'சங்கீதம் நூற்று பத்தொம்பது ஒன்னு': Reference('Psalms', 119, 1),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_references(text), [expected])

    def test_unrelated_or_invalid_numbers_not_repaired_to_fit(self):
        for text in ['நாலு அஞ்சி', 'Genesis நாலு அஞ்சி மூணு', 'Jude pathombuthu onu',
                     'மூணு பேதுரு நாலு அஞ்சி', 'John unknownnumber anju']:
            with self.subTest(text=text):
                self.assertFalse(interpret(text).references)

    def test_split_number_is_not_truncated_to_wrong_verse(self):
        self.assertEqual(parse_references('யோவான் மூனு பத்து ன்பது'), [])
        self.assertEqual(parse_references('John three six teen'), [])
        self.assertEqual(parse_references('John 3:5 to 10 ன்பது'), [])
        self.assertEqual(parse_references('John three ten amen'), [Reference('John', 3, 10)])


if __name__ == '__main__':
    unittest.main()
