"""Explain rejection, compare the legacy score, and evaluate labeled local audio."""
import argparse
import os
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sys
import time

import numpy as np
import torch
from faster_whisper.audio import decode_audio
from backend.bible_store import BibleStore
from backend.keyword_engine import KeywordEngine
from backend.reference_parser import parse_references
from backend.vocabulary import BIBLE_BOOKS


def peak_rss_mb():
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value / (1024 * 1024 if sys.platform == 'darwin' else 1024)
    except ImportError:
        return None


@torch.inference_mode()
def legacy_scores(engine, audio):
    """The original whole-utterance, one-alias-per-book formula, unchanged."""
    outputs, pooled = [], {}
    for e in engine.engines:
        begin = time.perf_counter()
        inputs = e['processor'](audio, sampling_rate=16000, return_tensors='pt')
        lp = e['model'](inputs.input_values).logits.log_softmax(-1)
        candidates = list({c.book: next(x for x in e['candidates'] if x.book == c.book)
                           for c in e['candidates']}.values())
        lengths = torch.tensor([len(c.ids) for c in candidates], dtype=torch.long)
        targets = torch.tensor([t for c in candidates for t in c.ids], dtype=torch.long)
        losses = torch.nn.functional.ctc_loss(
            lp.transpose(0, 1).expand(-1, len(candidates), -1).contiguous(), targets,
            torch.full((len(candidates),), lp.shape[1], dtype=torch.long), lengths,
            blank=e['blank'], reduction='none', zero_infinity=False,
        )
        scores = (losses + lp.max(dim=-1).values.sum()) / lp.shape[1]
        ranking = sorted(zip([c.book for c in candidates], scores.tolist()), key=lambda pair: pair[1])
        for book, score in ranking:
            pooled[book] = min(score, pooled.get(book, float('inf')))
        outputs.append({'language': e['language'], 'blank_id': e['blank'],
                        'tokenizer_pad_id': e['processor'].tokenizer.pad_token_id,
                        'canonical_books': len(candidates),
                        'decoded': e['processor'].batch_decode(lp.argmax(-1))[0],
                        'top': ranking[:3], 'latency': time.perf_counter() - begin})
    ranking = sorted(pooled.items(), key=lambda pair: pair[1])
    score = ranking[0][1]
    margin = ranking[1][1] - score
    return {'models': outputs, 'accepted': ranking[0][0] if score <= .35 and margin >= .03 else None,
            'score': score, 'margin': margin, 'reason': 'score_above_0.35' if score > .35 else
            ('margin_below_0.03' if margin < .03 else 'accepted')}


def existing_parser_references(diagnostics, matches, store):
    """Measure the existing parser separately; never project from a diagnostic."""
    accepted = {(m.language, m.book) for m in matches if m.status == 'accepted'}
    refs = set()
    for item in diagnostics['models']:
        for ref in parse_references(item.get('decoded', '')):
            if (item['language'], ref.book) not in accepted:
                continue
            try:
                store.lookup(ref)
            except ValueError:
                continue
            refs.add(str(ref))
    return sorted(refs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--audio', type=Path)
    source.add_argument('--manifest', type=Path, help='JSON list; paths relative to manifest; expected_books and expected_references')
    parser.add_argument('--language', choices=['auto', 'ta', 'en'], default='auto')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--legacy', action='store_true', help='Also measure the old scoring formula')
    parser.add_argument('--output', type=Path, default=Path('reports/ctc_diagnostic.json'))
    args = parser.parse_args()
    from transformers.utils import logging as hf_logging
    hf_logging.disable_progress_bar()
    hf_logging.set_verbosity_error()
    if args.manifest:
        rows = json.loads(args.manifest.read_text())
        root = args.manifest.parent
    else:
        rows = [{'path': str(args.audio.resolve()), 'category': 'unlabeled'}]
        root = Path('.')
    if not rows:
        parser.error('The evaluation manifest is empty')
    for row in rows:
        if not (root / row['path']).is_file():
            parser.error(f'Audio file not found: {root / row["path"]}')
    began = time.perf_counter()
    engine = KeywordEngine(args.language, threads=args.threads)
    load_seconds = time.perf_counter() - began
    store = BibleStore()
    results = []
    cpu_start, wall_start = time.process_time(), time.perf_counter()
    for index, row in enumerate(rows):
        audio = decode_audio(str(root / row['path']), sampling_rate=16000)
        matches = engine.detect(audio, debug=True)
        diagnostics = engine.last_diagnostics
        result = dict(row, matches=[asdict(m) for m in matches], diagnostics=diagnostics,
                      references=existing_parser_references(diagnostics, matches, store))
        if args.legacy:
            result['legacy'] = legacy_scores(engine, audio)
        results.append(result)
        if args.audio:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif (index + 1) % 20 == 0:
            print(f'Evaluated {index + 1}/{len(rows)} clips', flush=True)
    elapsed = time.perf_counter() - wall_start
    cpu_seconds = time.process_time() - cpu_start
    latencies = [r['diagnostics']['latency'] for r in results]
    negatives = [r for r in results if r['category'].startswith('negative')]
    negative_seconds = sum(r['diagnostics']['duration'] for r in negatives)
    false_positives = sum(sum(m['status'] == 'accepted' for m in r['matches']) for r in negatives)
    summary = {'platform': platform.platform(), 'python': platform.python_version(), 'torch': torch.__version__,
               'threads': args.threads, 'language': args.language, 'samples': len(results), 'model_load_seconds': load_seconds,
               'median_inference_seconds': float(np.median(latencies)),
               'p95_inference_seconds': float(np.percentile(latencies, 95)),
               'peak_process_rss_mb': peak_rss_mb(),
               'mean_process_cpu_percent_one_core_100': 100 * cpu_seconds / elapsed,
               'negative_seconds': negative_seconds, 'false_accepted_keywords': false_positives,
               'false_keyword_rate_per_hour_observed': false_positives * 3600 / negative_seconds if negative_seconds else None,
               'false_references': sum(len(r['references']) for r in negatives),
               'limitations': ['Synthetic speech if using generated corpus; not a real-sermon accuracy estimate.',
                              'Latency excludes VAD endpoint wait and microphone queueing; first inference included.',
                              'CPU and peak RSS include diagnostics and legacy comparison when enabled.',
                              'Short negative exposure cannot establish a production false-detections/hour rate.',
                              'Review candidates are not accepted detections or automatic projections.',
                              'Reference score measures the existing parser on accepted CTC evidence, not a completed Phase 2 engine.']}
    for lang in ['en', 'ta', 'mixed']:
        subset = [r for r in results if r.get('language') == lang and r.get('expected_books')]
        def accepted_books(row):
            return {m['book'] for m in row['matches'] if m['status'] == 'accepted'}
        exact = sum(accepted_books(r) == set(r['expected_books']) for r in subset)
        reference_rows = [r for r in subset if r.get('expected_references')]
        refs = sum(r['references'] == sorted(r['expected_references']) for r in reference_rows)
        summary[lang] = {'positive_samples': len(subset), 'correct_book_samples': exact,
                         'correct_book_rate': exact / len(subset) if subset else None,
                         'correct_book_including_review_samples': sum(set(r['expected_books']).issubset({m['book'] for m in r['matches']}) for r in subset),
                         'reference_samples': len(reference_rows), 'correct_reference_samples': refs,
                         'correct_reference_rate': refs / len(reference_rows) if reference_rows else None,
                         'wrong_accepted_book_samples': sum(bool(accepted_books(r) - set(r['expected_books'])) for r in subset)}
        if args.legacy:
            summary[lang]['legacy_correct_book_samples'] = sum(r['legacy']['accepted'] in r['expected_books'] for r in subset)
    report = {'summary': summary, 'results': results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'Report: {args.output}')


if __name__ == '__main__':
    main()
