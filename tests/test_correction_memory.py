import tempfile
import unittest
import wave
from pathlib import Path

from backend.correction_memory import CorrectionMemory
from backend.reference_parser import Reference
from backend.web import Application


class CorrectionTests(unittest.TestCase):
    def test_saved_example_survives_restart_and_preserves_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = CorrectionMemory(directory)
            ref = Reference('Exodus', 4, 5)
            key = memory.save('yathragam naalu anji', b'\0\0' * 160, 'ta', ref)
            self.assertEqual(CorrectionMemory(directory).recall('yathragam naalu anji', 'ta'), ref)
            self.assertIsNone(memory.recall('yathragam naalu aaru', 'ta'))
            self.assertIsNone(memory.recall('yathragam naalu anji', 'en'))
            with wave.open(str(Path(directory) / (key + '.wav'))) as audio:
                self.assertEqual(audio.getframerate(), 16000)
                self.assertEqual(audio.readframes(160), b'\0\0' * 160)

    def test_conflicting_corrections_do_not_guess(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = CorrectionMemory(directory)
            for verse in (5, 6):
                memory.save('unclear speech', b'\0\0', 'ta', Reference('Exodus', 4, verse))
            self.assertIsNone(memory.recall('unclear speech', 'ta'))

    def test_correction_requires_current_sample_and_valid_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Application('ta', correction_directory=directory)
            app.capture_sample(b'\0\0', 'yathragam naalu anji')
            sample = app.snapshot()['sample_id']
            with self.assertRaises(ValueError):
                app.correct('stale', 'Exodus', 4, 5)
            with self.assertRaises(ValueError):
                app.correct(sample, 'Exodus', 4, 999)
            app.correct(sample, 'Exodus', 4, 5)
            self.assertEqual(app.snapshot()['verse'], 5)
            self.assertEqual(app.memory.recall('yathragam naalu anji', 'ta'), Reference('Exodus', 4, 5))


if __name__ == '__main__':
    unittest.main()
