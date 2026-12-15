"""Generate recording prompts independently of correction memory."""
import json
from pathlib import Path
from backend.vocabulary import BIBLE_BOOKS
from backend.reference_parser import EN_ONES, TA_ONES, TA_TENS, TA_STEMS

def number(value, language):
    if value < 20:
        return (EN_ONES if language == 'en' else TA_ONES)[value]
    if value >= 100:
        prefix = 'one hundred' if language == 'en' else 'நூறு'
        if value == 100:
            return prefix
        prefix = 'one hundred and' if language == 'en' else 'நூற்றி'
        return prefix + ' ' + number(value - 100, language)
    tens, unit = divmod(value, 10)
    if language == 'en':
        stem = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()[tens - 2]
    else:
        stem = (TA_STEMS if unit else TA_TENS)[tens - 2]
    return stem + (' ' + number(unit, language) if unit else '')

def main():
    rows = []
    for language in ('ta', 'en'):
        for book, tamil in BIBLE_BOOKS.items():
            name = tamil if language == 'ta' else book
            if name[0].isdigit():
                prefix, tail = name.split(' ', 1)
                name = number(int(prefix), language) + ' ' + tail
            for text, category in [(name, 'book'), (name + ' ' + number(1, language) + ' ' + number(2, language), 'reference')]:
                rows.append(dict(language=language, text=text, category=category, book=book))
        for value in range(1, 151):
            rows.append(dict(language=language, text=number(value, language), category='number', number=value))
    for row_id, row in enumerate(rows):
        row['id'] = f'prompt-{row_id:04d}'
    target = Path('training/prompts.jsonl')
    target.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))
    print(f'Wrote {len(rows)} prompts to {target}')

if __name__ == '__main__':
    main()
