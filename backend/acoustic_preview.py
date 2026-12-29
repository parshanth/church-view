"""Display-only alternatives from the current utterance's CTC scores."""
from functools import lru_cache

from .keyword_engine import KeywordEngine, ctc_cost, lexical_score
from .reference_parser import (EN_ONES, TA_ONES, TA_TENS, TA_CONNECTORS, MARKERS,
                               number_word_value, tokenize)
from .speech_forms import TAMIL_CARDINALS, tamil_tens_forms


def book_suggestion(acoustics):
    scores, words, engine = acoustics
    if not words or len(words) > 9:
        return None
    guess = KeywordEngine._best_guess(scores, words, engine)
    if not guess or guess['start_word'] or guess['similarity'] < 65 or guess['acoustic_gap'] > 3.5:
        return None
    return guess


@lru_cache(maxsize=2)
def number_vocabulary(language):
    # Score the individual spoken parts; the existing grammar composes tens,
    # hundreds, chapters and verses. Never enumerate chapter/verse pairs.
    if language == 'en':
        return tuple(word.upper() for word in EN_ONES[1:] +
                     'twenty thirty forty fifty sixty seventy eighty ninety hundred'.split())
    return tuple(sorted(set(TA_ONES[1:] + TA_TENS + ['நூறு', 'நூற்றி', 'நூற்று'])
                        | TAMIL_CARDINALS.keys() | TA_CONNECTORS.keys()
                        | tamil_tens_forms(TA_CONNECTORS).keys()))


def best_number(acoustics, index):
    scores, words, engine = acoustics
    word = words[index]
    lang = engine['language']
    tokenizer = engine['processor'].tokenizer
    blank = engine['blank']
    if len(word.text) < 3 or word.text == '<unknown>':
        return None
    ranked = sorted(((lexical_score(word.text, name, lang), name)
                     for name in number_vocabulary(lang)), reverse=True)
    window = scores[word.start:word.end]
    greedy = tokenizer(word.text, add_special_tokens=False).input_ids
    baseline = ctc_cost(window, greedy, blank)
    alternatives = {}
    for similarity, name in ranked[:12]:
        if similarity < 64:
            break
        ids = tokenizer(name, add_special_tokens=False).input_ids
        if tokenizer.unk_token_id in ids:
            continue
        gap = (ctc_cost(window, ids, blank) - baseline) / len(ids)
        if gap <= 3.5:
            value = number_word_value(name.casefold())
            score = gap + (100 - similarity) / 25
            if value is not None and (value not in alternatives or score < alternatives[value][0]):
                alternatives[value] = score, name
    choices = sorted(alternatives.values())
    if not choices or (len(choices) > 1 and choices[1][0] - choices[0][0] < .25):
        return None
    return choices[0][1]


def number_suggestion(acoustics, start):
    """Only consider a short numeric utterance after an identified book."""
    _, words, _ = acoustics
    if not 1 <= len(words) - start <= 8:
        return None
    result = []
    changed = 0
    for i in range(start, len(words)):
        tokens = tokenize(words[i].text)
        if tokens and all(t in MARKERS or t.isdigit() or t == 'and'
                          or number_word_value(t) is not None for t in tokens):
            result.extend(tokens)
            continue
        if changed >= 2:
            return None
        candidate = best_number(acoustics, i)
        if not candidate:
            return None
        result.append(candidate)
        changed += 1
    return ' '.join(result) if changed else None
