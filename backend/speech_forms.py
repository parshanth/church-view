"""Natural speech forms shared by reference parsing.

This is a finite grammar vocabulary, not a table of complete reference phrases
or guesses about arbitrary ASR errors. English book names remain unchanged.
"""
import re
import unicodedata

# Cardinal pronunciation variants, not approximate matches to arbitrary words.
# Shared by CTC, Whisper transcript parsing and typed examples.
TAMIL_CARDINAL_FORMS = {
    1: ('ஒன்று', 'ஒன்னு', 'ஒண்ணு', 'ஒனு', 'ஒண்டு', 'ஒன்டு'),
    2: ('இரண்டு', 'ரெண்டு', 'ரண்டு', 'இண்டு'),
    3: ('மூன்று', 'மூணு', 'மூனு', 'மோனு'),
    4: ('நான்கு', 'நாலு'),
    5: ('ஐந்து', 'அஞ்சு', 'அஞ்சி'),
    6: ('ஆறு', 'ஆரு'),
    7: ('ஏழு', 'ஏளு', 'ஏலு'),
    8: ('எட்டு',),
    9: ('ஒன்பது', 'ஒம்பது', 'ஒம்புது', 'ஒம்போது', 'ஒபது'),
    10: ('பத்து',),
    11: ('பதினொன்று', 'பதினொன்னு', 'பதுனொன்னு', 'அதனொன்னு'),
    12: ('பன்னிரண்டு', 'பன்னிரெண்டு', 'பன்னண்டு'),
    13: ('பதின்மூன்று', 'பதிமூணு', 'பதின்மூணு'),
    14: ('பதினான்கு', 'பதினாலு'),
    15: ('பதினைந்து', 'பதினஞ்சு', 'பதினஞ்சி'),
    16: ('பதினாறு', 'பதினாரு'),
    17: ('பதினேழு', 'பதினேளு'),
    18: ('பதினெட்டு',),
    19: ('பத்தொன்பது', 'பத்தொம்பது', 'பத்தொம்புது', 'பத்தொபபது', 'பத்தும்போது'),
    20: ('இருபது', 'இருவது'),
}
TAMIL_CARDINALS = {word: value for value, forms in TAMIL_CARDINAL_FORMS.items() for word in forms}

# Romanized Tamil is useful for typed examples and mixed-script transcripts.
ROMAN_FORMS = {
    'ebreyar': 'எபிரெயர்', 'ebireyar': 'எபிரெயர்',
    'aposthalar': 'அப்போஸ்தலர்', 'apposthalar': 'அப்போஸ்தலர்',
    'nadapadigal': 'நடபடிகள்', 'eelu': 'ஏழு',
    'aelu': 'ஏழு', 'etu': 'எட்டு', 'ombothu': 'ஒம்பது',
    'pathinonu': 'பதினொன்று', 'panendu': 'பன்னிரண்டு',
    'pathinarru': 'பதினாறு',
    'pathinelu': 'பதினேழு', 'pathinetu': 'பதினெட்டு',
    'pathombothu': 'பத்தொன்பது',
    'iruvathu': 'இருபது', 'iruvadhu': 'இருபது',
    'theslnokiyar': 'தெசலோனிக்கேயர்', 'thesalonikkiyar': 'தெசலோனிக்கேயர்',
    'thesalonikkeyar': 'தெசலோனிக்கேயர்', 'thesalonikeyar': 'தெசலோனிக்கேயர்',
    'pathinaru': 'பதினாறு', 'padhinaaru': 'பதினாறு', 'padhinaru': 'பதினாறு',
    'leviyaragamam': 'லேவியராகமம்', 'aathiyagamam': 'ஆதியாகமம்',
    'mathuyu': 'மத்துயு', 'matheyu': 'மத்தேயு', 'maththeyu': 'மத்தேயு',
    'nyayibathigal': 'நியாயாதிபதிகள்',
    'nyayathibathigal': 'நியாயாதிபதிகள்', 'niyayathibathigal': 'நியாயாதிபதிகள்',
    'nyaayaathibathigal': 'நியாயாதிபதிகள்',
    'sangetham': 'சங்கீதம்', 'sangeetham': 'சங்கீதம்', 'sangeedham': 'சங்கீதம்',
    'yakobu': 'யாக்கோபு', 'yaakobu': 'யாக்கோபு',
    'nanku': 'நான்கு', 'naanku': 'நான்கு', 'nangu': 'நான்கு',
    'aindhu': 'ஐந்து', 'aindu': 'ஐந்து',
    'yelu': 'ஏழு', 'elu': 'ஏழு', 'onbadhu': 'ஒன்பது', 'ombadhu': 'ஒம்பது',
    'padhinonnu': 'பதினொன்னு', 'pathinonnu': 'பதினொன்னு',
    'pathinanju': 'பதினஞ்சு', 'pathinanji': 'பதினஞ்சி',
    'yathragam': 'யாத்திராகமம்', 'yaathragam': 'யாத்திராகமம்',
    'yathiragamam': 'யாத்திராகமம்', 'yaathiraagamam': 'யாத்திராகமம்',
    'onu': 'ஒனு', 'onnu': 'ஒன்னு',
    'ondru': 'ஒன்று', 'onru': 'ஒன்று',
    'rendu': 'ரெண்டு', 'irandu': 'இரண்டு', 'irandam': 'இரண்டாம்',
    'rendam': 'ரெண்டாம்', 'moonu': 'மூணு', 'moonru': 'மூன்று', 'moondru': 'மூன்று',
    'moonam': 'மூணாம்', 'moonram': 'மூன்றாம்', 'moondram': 'மூன்றாம்',
    'naalu': 'நாலு', 'nalu': 'நாலு', 'naangu': 'நான்கு', 'naangam': 'நான்காம்',
    'naankam': 'நான்காம்', 'naankaam': 'நான்காம்', 'naangaam': 'நான்காம்',
    'naalam': 'நாலாம்', 'naalaam': 'நாலாம்',
    'anji': 'அஞ்சி', 'aanji': 'அஞ்சி', 'anju': 'அஞ்சு', 'ainthu': 'ஐந்து',
    'aintham': 'ஐந்தாம்', 'ainthaam': 'ஐந்தாம்', 'aindham': 'ஐந்தாம்', 'aindhaam': 'ஐந்தாம்',
    'anjam': 'அஞ்சாம்', 'anjaam': 'அஞ்சாம்',
    'aaru': 'ஆறு', 'ezhu': 'ஏழு', 'ettu': 'எட்டு', 'onbathu': 'ஒன்பது', 'pathu': 'பத்து',
    'ombathu': 'ஒம்பது', 'ombodhu': 'ஒம்போது', 'ombuthu': 'ஒம்புது',
    'pathombuthu': 'பத்தொம்புது', 'pathombathu': 'பத்தொம்பது',
    'pathonbathu': 'பத்தொன்பது', 'paththonbathu': 'பத்தொன்பது',
    'irubathi': 'இருபத்தி', 'irupathi': 'இருபத்தி', 'irubathu': 'இருபது',
    'aam': 'ஆம்', 'am': 'ஆம்', 'aavathu': 'ஆவது', 'aavadhu': 'ஆவது',
    'athigaram': 'அதிகாரம்', 'adhigaram': 'அதிகாரம்', 'athikaram': 'அதிகாரம்',
    'athigarathil': 'அதிகாரத்தில்', 'vasanam': 'வசனம்', 'vasanangal': 'வசனங்கள்',
    'samuvel': 'சாமுவேல்', 'saamuvel': 'சாமுவேல்', 'samuel': 'samuel', 'pethuru': 'பேதுரு', 'pedhuru': 'பேதுரு',
    'yovaan': 'யோவான்', 'yovan': 'யோவான்',
    'muthal': 'முதல்', 'mudhal': 'முதல்', 'varai': 'வரை',
    'adutha': 'அடுத்த', 'munthaya': 'முந்தைய',
}

# Compose Roman-Tamil numbers from a finite vocabulary, including attached
# ordinal endings. This avoids adding a separate complete phrase for each verse.
ROMAN_NUMBER_GROUPS = {
    'பதினொன்று': ('pathinonru', 'pathinondru'),
    'பன்னிரண்டு': ('pannirandu', 'pannirendu'),
    'பதின்மூன்று': ('pathimoonu', 'pathinmoondru', 'pathinmoonru'),
    'பதினான்கு': ('pathinaalu', 'pathinaangu', 'pathinanku'),
    'பதினைந்து': ('pathinainthu', 'pathinainju'),
    'பதினாறு': ('pathinaaru',), 'பதினேழு': ('pathinezhu',),
    'பதினெட்டு': ('pathinettu',),
    'இருபது': ('irupathu', 'irubathu'), 'முப்பது': ('muppathu',),
    'நாற்பது': ('naarpathu', 'narpathu'), 'ஐம்பது': ('aimpathu',),
    'அறுபது': ('arupathu',), 'எழுபது': ('ezhupathu',),
    'எண்பது': ('enpathu', 'embathu'), 'தொண்ணூறு': ('thonnooru', 'thonnuru', 'thonooru', 'thonuru'),
    'நூறு': ('nooru', 'nuru'),
}
for _tamil, _variants in ROMAN_NUMBER_GROUPS.items():
    ROMAN_FORMS.update(dict.fromkeys(_variants, _tamil))
ROMAN_NUMBER_CONNECTORS = {
    'இருபத்தி': ('irupathi', 'irubathi', 'irupaththi', 'irvathi'),
    'முப்பத்தி': ('muppathi', 'muppaththi', 'mupathi'),
    'நாற்பத்தி': ('naarpathi', 'narpathi', 'napathi'), 'ஐம்பத்தி': ('aimpathi', 'ambathi'),
    'அறுபத்தி': ('arupathi', 'arubathi'), 'எழுபத்தி': ('ezhupathi', 'elubathi'),
    'எண்பத்தி': ('enpathi', 'embathi'), 'தொண்ணூற்றி': ('thonnootri', 'thonathi'),
    'நூற்றி': ('nootri', 'nootru', 'noothi'),
}
for _tamil, _variants in ROMAN_NUMBER_CONNECTORS.items():
    ROMAN_FORMS.update(dict.fromkeys(_variants, _tamil))

_number_words = set(TAMIL_CARDINALS) | set(ROMAN_NUMBER_GROUPS)
_roman_numbers = {r: t for r, t in ROMAN_FORMS.items() if t in _number_words}
_roman_numeric_tokens = set(_roman_numbers)
for _roman, _tamil in list(_roman_numbers.items()):
    if _roman.endswith('u') and _tamil.endswith('ு'):
        for _ending, _ta_ending in [('am', 'ாம்'), ('aam', 'ாம்'),
                                    ('avathu', 'ாவது'), ('avadhu', 'ாவது'),
                                    ('aavathu', 'ாவது'), ('aavadhu', 'ாவது')]:
            ROMAN_FORMS.setdefault(_roman[:-1] + _ending, _tamil[:-1] + _ta_ending)
            _roman_numeric_tokens.add(_roman[:-1] + _ending)
# Include explicitly listed ordinal spellings (naankam, ainthaam, etc.).
_roman_numeric_tokens.update(r for r, t in ROMAN_FORMS.items()
                             if t.endswith(('ாம்', 'ாவது')) and t not in {'ஆம்'})
_tamil_numeric_tokens = {ROMAN_FORMS[r] for r in _roman_numeric_tokens} | set(ROMAN_NUMBER_CONNECTORS)


def roman_word(word):
    if word in ROMAN_FORMS:
        return ROMAN_FORMS[word]
    # Joined compounds such as irupathianju and nootriirupathiaaru.
    for tamil, variants in ROMAN_NUMBER_CONNECTORS.items():
        prefixes = [(p, False) for p in variants] + [(p[:-1], True) for p in variants if p.endswith(('i', 'u'))]
        for prefix, vowel_join in prefixes:
            if word.startswith(prefix) and len(word) > len(prefix):
                tail = word[len(prefix):]
                if vowel_join and tail[0] not in 'aeiou':
                    continue
                translated = roman_word(tail)
                compound = ' ' in translated and all(w in _tamil_numeric_tokens for w in translated.split())
                if translated != tail and (tail in _roman_numeric_tokens or compound):
                    return tamil + ' ' + translated
    # Adjacent spoken chapter and verse numbers can be transcribed as one word.
    pairs = {(ROMAN_FORMS[word[:i]], ROMAN_FORMS[word[i:]])
             for i in range(1, len(word))
             if word[:i] in _roman_numeric_tokens and word[i:] in _roman_numeric_tokens}
    if len(pairs) == 1:
        return ' '.join(next(iter(pairs)))
    return word

CHAPTER_WORDS = {'chapter', 'chapters', 'சாப்டர்', 'சேப்டர்', 'அதிகாரம்', 'அதிகாரத்தில்', 'அதிகாரத்திலே', 'அதிகாரத்தை'}
VERSE_WORDS = {'verse', 'verses', 'வெர்ஸ்', 'வர்ஸ்', 'வசனம்', 'வசனங்கள்', 'வசனத்தை', 'வசனத்தில்', 'வசனத்திலே', 'வசனத்திலிருந்து'}
# Tamil compound stems can occur without the final ம் in connected speech.
CHAPTER_WORDS.add('அதிகாரம்'[:-2])
VERSE_WORDS.add('வசனம்'[:-2])
ORDINAL_SUFFIXES = {'ஆம்', 'ம்', 'ஆவது', 'வது'}
BOOK_CONNECTORS = {'சுவிசேஷம்', 'சுவிசேஷத்தில்', 'நிருபம்', 'நிருபத்தில்'}


def normalize_spoken_text(text):
    text = unicodedata.normalize('NFC', text).casefold()
    # The offline Tamil recognizer sometimes splits compound names or
    # duplicates a vowel mark. Keep the corrections limited to known forms.
    text = re.sub(r'(?<![\w\u0b80-\u0bff])ஆதி\s+ஆகமம்(?![\w\u0b80-\u0bff])', 'ஆதியாகமம்', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])(?:சமவேல்|சாமு\s+வேல்|சாமுவில்|சாமவில்)(?![\w\u0b80-\u0bff])',
                  'சாமுவேல்', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])(?:லாவிய|லேவிய)\s+ராகம(?:ம்)?(?![\w\u0b80-\u0bff])',
                  'லேவியராகமம்', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])ஆதி\s+ஆாகமான்(?![\w\u0b80-\u0bff])',
                  'ஆதியாகமம்', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])(?:மத்தையு|மத்தேோ|மத்தேயோ|மத்தேவு|மத்தேயு)(?![\w\u0b80-\u0bff])', 'மத்தேயு', text)
    text = re.sub(r'இருபத்(?:த)?\s+ஒன்ன(?=\s|$)', 'இருபத்தி ஒன்னு', text)
    text = re.sub(r'இருபத்(?:த)?\s+', 'இருபத்தி ', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])யோ\s+வன்(?=\s|$)', 'யோவான்', text)
    text = re.sub(r'(?<![\w\u0b80-\u0bff])(ஒன்ற|இரண்ட|மூன்ற)ி(?=யோவான்)', r'\1ு ', text)
    text = text.replace('யுூதா', 'யூதா')
    for joined, separated in {
        'ஒன்றுரெண்டு': 'ஒன்று இரண்டு', 'ஒன்றிரண்டு': 'ஒன்று இரண்டு',
        'ஒன்றொன்னு': 'ஒன்று ஒன்னு', 'மூணுநாலு': 'மூணு நாலு',
        'மூன்றுநான்கு': 'மூன்று நான்கு', 'ஒண்ணுரெண்டு': 'ஒண்ணு ரெண்டு',
    }.items():
        text = text.replace(joined, separated)
    text = text.replace('கொறிந்தியர்', 'கொரிந்தியர்').replace('பதிின்மூன்று', 'பதின்மூன்று')
    text = re.sub(r'யோவான்\s+சுபசேஷ(?=\s)', 'யோவான் சுவிசேஷம்', text)
    # Spoken teen prefixes sometimes arrive as separate words. Only join a
    # registered teen/unit combination, never arbitrary adjacent numbers.
    text = re.sub(r'\bpathi\s+(naalu|nanju)\b',
                  lambda match: 'pathinaalu' if match[1] == 'naalu' else 'pathinanju', text)
    # Optional spoken labels are grammar, not part of the number itself.
    text = re.sub(r'\b(chapters?|verses?)\s+number\b', r'\1', text)
    text = re.sub(r'\bcolon\b', ':', text)
    text = re.sub(r'(?<!\d)(\d+)\.(\d+)(?!\d)', r'\1:\2', text)
    text = text.replace('–', '-').replace('—', '-')
    text = re.sub(r'\b(?:a|an)\s+hundred\b', 'one hundred', text)
    # Preserve English compound numbers; handle Roman suffixes attached to digits.
    text = re.sub(r'(\d+)(?:aam|aavathu|aavadhu)\b', r'\1 ஆம்', text)
    return re.sub(r'[a-z]+', lambda match: roman_word(match[0]), text)


def tamil_ordinals(numbers):
    """Derive ordinal inflections such as மூன்று → மூன்றாம் / மூன்றாவது."""
    forms = {}
    for word, value in numbers.items():
        if word.endswith('ு'):
            stem = word[:-1]
            forms[stem + 'ாம்'] = value
            forms[stem + 'ாவது'] = value
    return forms


def tamil_tens_forms(stems):
    """Compose units after a Tamil tens connector, including vowel sandhi."""
    vowels = {'அ': '', 'ஆ': 'ா', 'இ': 'ி', 'ஈ': 'ீ', 'உ': 'ு', 'ஊ': 'ூ',
              'எ': 'ெ', 'ஏ': 'ே', 'ஐ': 'ை', 'ஒ': 'ொ', 'ஓ': 'ோ'}
    result = {}
    for stem, base in stems.items():
        for value, variants in TAMIL_CARDINAL_FORMS.items():
            if value >= 10:
                continue
            for unit in variants:
                result[stem + unit] = base + value
                if stem.endswith(('ி', 'ு')) and unit[0] in vowels:
                    result[stem[:-1] + vowels[unit[0]] + unit[1:]] = base + value
    return result
