"""Word suggestions for the Media Tamil phonetic keyboard, using the bundled Bible."""
from collections import Counter, defaultdict
import re

from .song_search import romanize, phonetic

# Everyday and church spellings are useful even when absent from Bible verses.
COMMON = {
    'vanakkam': 'வணக்கம்',
    'nandri': 'நன்றி',
    'karthar': 'கர்த்தர்',
    'kartharai': 'கர்த்தரை',
    'thuthiyungal': 'துதியுங்கள்',
    'thuthiyungkal': 'துதியுங்கள்',
    'thuthi': 'துதி',
    'yesu': 'இயேசு',
    'jesus': 'இயேசு',
    'yesuvai': 'இயேசுவை',
    'sthothiram': 'ஸ்தோத்திரம்',
    'stothiram': 'ஸ்தோத்திரம்',
    'jeba': 'ஜெப',
    'jebam': 'ஜெபம்',
    'jebippom': 'ஜெபிப்போம்',
    'aarathanai': 'ஆராதனை',
    'arathanai': 'ஆராதனை',
    'anaivarukkum': 'அனைவருக்கும்',
    'ungal': 'உங்கள்',
    'ungkal': 'உங்கள்',
    'anbu': 'அன்பு',
    'sabaikku': 'சபைக்கு',
    'sabai': 'சபை',
    'magimai': 'மகிமை',
    'kiristhu': 'கிறிஸ்து',
    'kristu': 'கிறிஸ்து',
    'amen': 'ஆமென்',
    'aamen': 'ஆமென்',
    'varaverkirom': 'வரவேற்கிறோம்',
    'varaverkkirom': 'வரவேற்கிறோம்',
    'gnayiru': 'ஞாயிறு',
    'gnayitrukkizhamai': 'ஞாயிற்றுக்கிழமை',
    'indru': 'இன்று',
    'naalai': 'நாளை',
    'tamil': 'தமிழ்',
    'thamizh': 'தமிழ்',
    'tamizh': 'தமிழ்',
    'pirarthanai': 'பிரார்த்தனை',
    'prarthanai': 'பிரார்த்தனை',
    'vazhthukkal': 'வாழ்த்துக்கள்',
    'aaseervatham': 'ஆசீர்வாதம்',
    'aseervatham': 'ஆசீர்வாதம்',
    'aaseervathangal': 'ஆசீர்வாதங்கள்',
    'nigazhchi': 'நிகழ்ச்சி',
    'arivippu': 'அறிவிப்பு',
    'sagotharargale': 'சகோதரர்களே',
    'sagotharigale': 'சகோதரிகளே',
}


def keyboard_key(value):
    # Tamil velar nasal + stop is commonly written ng (rather than ngk).
    return phonetic(value).replace('ngk', 'ng').replace('njc', 'nj')


def build_keyboard_dictionary(books):
    words = Counter(word for book in books.values() for chapter in book['chapters']
                    for verse in chapter for word in re.findall(r'[\u0b85-\u0bfa]+', verse))
    exact, sounds = defaultdict(list), defaultdict(list)
    for word, _ in words.most_common():
        latin = romanize(word)
        key = keyboard_key(latin)
        if latin and len(exact[latin]) < 5:
            exact[latin].append(word)
        if key and len(sounds[key]) < 5:
            sounds[key].append(word)
    for latin, tamil in COMMON.items():
        for index, key in ((exact, latin), (sounds, keyboard_key(latin))):
            index[key] = [tamil] + [word for word in index[key] if word != tamil][:4]
    return {'exact': dict(exact), 'sounds': dict(sounds)}
