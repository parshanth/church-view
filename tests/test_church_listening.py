import unittest
from types import SimpleNamespace
from backend.church_listening import reference_event, resolve_book_numbers, best_book
from backend.bible_store import BibleStore
from backend.reference_detection import Interpretation, interpret
from backend.reference_parser import Reference


class ChurchListeningTests(unittest.TestCase):
    def test_book_selection_does_not_require_number_agreement(self):
        matches = [SimpleNamespace(book='Genesis', language='ta', status='review',
                   evidence='approximate_keyword_needs_review', acoustic_gap=.2, similarity=80),
                   SimpleNamespace(book='Exodus', language='ta', status='review',
                   evidence='approximate_keyword_needs_review', acoustic_gap=.6, similarity=70)]
        self.assertEqual(best_book(matches, [dict(language='ta', decoded='garbled')]),
                         ('Genesis', 'suggestion'))

    def test_best_suggestion_is_visible_without_any_parsed_numbers(self):
        self.assertEqual(best_book([], [dict(language='ta', suggestion=dict(book='Judges'))]),
                         ('Judges', 'suggestion'))
        self.assertEqual(best_book([], []), (None, None))
        self.assertEqual(best_book([], [dict(language='ta', suggestion=dict(book='Judges')),
                                      dict(language='en', suggestion=dict(book='Genesis'))]),
                         (None, None))

    def test_acoustic_book_with_misspelled_transcript_and_mixed_numbers(self):
        model = dict(decoded='garbledbook four twenty five', suggestion=dict(
            book='Genesis', start_word=0, end_word=1, heard_text='garbledbook'))
        result = resolve_book_numbers('Genesis', [model], '', BibleStore())
        self.assertEqual(result.references, (Reference('Genesis', 4, 25),))
        self.assertIsNotNone(reference_event(result, [], 'Genesis'))

    def test_acoustic_book_with_numbers_only_second_pass(self):
        result = resolve_book_numbers('Genesis', [], '4 25', BibleStore())
        self.assertEqual(result.references, (Reference('Genesis', 4, 25),))

    def test_no_guessed_numbers_or_fished_out_sermon_numbers(self):
        for text in ['425', 'four', 'has four children and twenty five friends', '4 999']:
            self.assertFalse(resolve_book_numbers('Genesis', [], text, BibleStore()).references)

    def test_disagreement_does_not_choose_numbers(self):
        model = dict(decoded='garbledbook four twenty five', suggestion=dict(
            book='Genesis', start_word=0, end_word=1, heard_text='garbledbook'))
        result = resolve_book_numbers('Genesis', [model], '4 24', BibleStore())
        self.assertFalse(result.references)
        self.assertIn('disagree', result.message)

    def match(self, status='accepted', evidence='exact_acoustic_keyword'):
        return SimpleNamespace(book='John', status=status, evidence=evidence)

    def test_silence_book_only_and_sermon_do_not_select(self):
        for text in ['', 'John', 'John has three children and sixteen friends',
                     'Let us pray and thank God today']:
            self.assertIsNone(reference_event(interpret(text), [self.match()]))

    def test_complete_reference_inside_sermon(self):
        result = interpret('Please turn to John chapter three verse sixteen today')
        self.assertIsNotNone(reference_event(result, [self.match()]))

    def test_review_missing_evidence_and_conflicts_do_not_select(self):
        result = Interpretation((Reference('John', 3, 16),))
        for matches in [[], [self.match('review')],
                        [self.match(evidence='cross_language_conflict')]]:
            self.assertIsNone(reference_event(result, matches))
