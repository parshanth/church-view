"""Decode the alternate Tamil-Ananthi glyph layout found in the song library."""
import re

from .bamini import tamil_bamini_to_unicode
from .tables.bamini import CONSONANTS, U_FORMS

# Several rows name this font but contain the regular Bamini layout.
VARIANT_MARKERS = re.compile(r"'[;pP]|\$[pPh]|!;|H;|(?<!\w)(?:njt|,naR|bra;|kfpikna)")
KEYS = str.maketrans({
    'n': 'N', 'b': 'n', 'H': 'o', 'o': 'lp', "'": 'q',
    '$': '[', '\\': '%', '#': '\\', 'T': '$',
})
U_KEYS = {letter: key for letter, consonant in CONSONANTS.items()
          for key, unicode_text in U_FORMS.items() if unicode_text == consonant + 'ு'}
U_SUFFIX = re.compile(r'([' + re.escape(''.join(U_KEYS)) + r'])\[')


def decode_ananthi(text):
    def normalize_line(line):
        # '[' is the u sign here, while '$' is the consonant ஜ.
        line = line.replace('!;', '];')
        chunks = []
        start = 0
        for match in U_SUFFIX.finditer(line):
            chunks.append(line[start:match.start()].translate(KEYS))
            base = match[1].translate(KEYS)
            chunks.append(U_KEYS.get(base, U_KEYS[match[1]]))
            start = match.end()
        chunks.append(line[start:].translate(KEYS))
        return tamil_bamini_to_unicode(''.join(chunks))

    return '\n'.join(normalize_line(line) for line in text.split('\n'))
