
BIBLE_BOOKS = {
    # Old Testament
    "Genesis": "ஆதியாகமம்",
    "Exodus": "யாத்திராகமம்",
    "Leviticus": "லேவியராகமம்",
    "Numbers": "எண்ணாகமம்",
    "Deuteronomy": "உபாகமம்",
    "Joshua": "யோசுவா",
    "Judges": "நியாயாதிபதிகள்",
    "Ruth": "ரூத்",
    "1 Samuel": "1 சாமுவேல்",
    "2 Samuel": "2 சாமுவேல்",
    "1 Kings": "1 இராஜாக்கள்",
    "2 Kings": "2 இராஜாக்கள்",
    "1 Chronicles": "1 நாளாகமம்",
    "2 Chronicles": "2 நாளாகமம்",
    "Ezra": "எஸ்றா",
    "Nehemiah": "நெகேமியா",
    "Esther": "எஸ்தர்",
    "Job": "யோபு",
    "Psalms": "சங்கீதம்",
    "Proverbs": "நீதிமொழிகள்",
    "Ecclesiastes": "பிரசங்கி",
    "Song of Solomon": "உன்னதப்பாட்டு",
    "Isaiah": "ஏசாயா",
    "Jeremiah": "எரேமியா",
    "Lamentations": "புலம்பல்",
    "Ezekiel": "எசேக்கியேல்",
    "Daniel": "தானியேல்",
    "Hosea": "ஓசியா",
    "Joel": "யோவேல்",
    "Amos": "ஆமோஸ்",
    "Obadiah": "ஒபதியா",
    "Jonah": "யோனா",
    "Micah": "மீகா",
    "Nahum": "நாகூம்",
    "Habakkuk": "ஆபகூக்",
    "Zephaniah": "செப்பனியா",
    "Haggai": "ஆகாய்",
    "Zechariah": "சகரியா",
    "Malachi": "மல்கியா",

    # New Testament
    "Matthew": "மத்தேயு",
    "Mark": "மாற்கு",
    "Luke": "லூக்கா",
    "John": "யோவான்",
    "Acts": "அப்போஸ்தலர்",
    "Romans": "ரோமர்",
    "1 Corinthians": "1 கொரிந்தியர்",
    "2 Corinthians": "2 கொரிந்தியர்",
    "Galatians": "கலாத்தியர்",
    "Ephesians": "எபேசியர்",
    "Philippians": "பிலிப்பியர்",
    "Colossians": "கொலோசெயர்",
    "1 Thessalonians": "1 தெசலோனிக்கேயர்",
    "2 Thessalonians": "2 தெசலோனிக்கேயர்",
    "1 Timothy": "1 தீமோத்தேயு",
    "2 Timothy": "2 தீமோத்தேயு",
    "Titus": "தீத்து",
    "Philemon": "பிலேமோன்",
    "Hebrews": "எபிரெயர்",
    "James": "யாக்கோபு",
    "1 Peter": "1 பேதுரு",
    "2 Peter": "2 பேதுரு",
    "1 John": "1 யோவான்",
    "2 John": "2 யோவான்",
    "3 John": "3 யோவான்",
    "Jude": "யூதா",
    "Revelation": "வெளிப்படுத்தின விசேஷம்"
}


REFERENCE_WORDS = [
    "வேதாகமம்",
    "பரிசுத்த வேதாகமம்",
    "அதிகாரம்",
    "வசனம்",
    "திருவசனம்",
    "சுவிசேஷம்",
    "நிருபம்",
    "முதலாம்",
    "இரண்டாம்",
    "மூன்றாம்",
    "அடுத்த வசனம்",
    "முதல் வசனம்"
]


# Remove numeric prefixes and duplicate book names
TAMIL_BOOKS = list(dict.fromkeys(
    name.lstrip("123 ").strip()
    for name in BIBLE_BOOKS.values()
))


# Tamil-only speech recognition hints
HOTWORDS = ", ".join(
    REFERENCE_WORDS + TAMIL_BOOKS
)

# Natural spoken number/ordinal forms, shared by acoustic and text parsing.
# These are pronunciation variants, not guesses for missing book numbers.
SPOKEN_BOOK_PREFIXES = {
    'en': {
        '1': ('ONE', 'FIRST'),
        '2': ('TWO', 'SECOND'),
        '3': ('THREE', 'THIRD'),
    },
    'ta': {
        '1': ('ஒன்று', 'முதல்', 'முதலாம்', 'ஒன்னு', 'ஒண்ணு', 'ஒனு'),
        '2': ('இரண்டு', 'இரண்டாம்', 'ரெண்டு', 'ரெண்டாம்'),
        '3': ('மூன்று', 'மூன்றாம்', 'மூணு', 'மூனு'),
    },
}
