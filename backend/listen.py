"""Restricted CTC keyword/reference candidates; does not auto-project verses."""
import argparse
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import sys
import time

# Offline is a requirement, not an opportunistic network fallback.
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'


class DuplicateFilter:
    def __init__(self, seconds=3.0):
        self.seconds = seconds
        self.seen = {}

    def accept(self, key, now=None):
        now = time.monotonic() if now is None else now
        self.seen = {k: t for k, t in self.seen.items() if now - t < self.seconds}
        if key in self.seen:
            return False
        self.seen[key] = now
        return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', type=Path, help='Evaluate a short audio file instead of listening')
    parser.add_argument('--text', help='Check a natural spoken-reference transcript without loading models')
    parser.add_argument('--language', choices=['auto', 'ta', 'en'], default='auto')
    parser.add_argument('--device', help='Input device ID or name')
    parser.add_argument('--list-devices', action='store_true')
    parser.add_argument('--debug', action='store_true', help='Show internal evidence, rejection reasons and timings')
    parser.add_argument('--diagnostics', type=Path, help='Append diagnostic transcripts/scores to JSONL; does not save audio')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--strict', action='store_true', help='Hide low-confidence best guesses; retain normal rejection behavior')
    parser.add_argument('--ctc-only', action='store_true', help='Disable the cached Whisper Small number-recovery pass')
    args = parser.parse_args(argv)
    if args.text is not None and (args.audio or args.list_devices):
        parser.error('--text cannot be combined with --audio or --list-devices')
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.ERROR)
    try:
        from .reference_detection import LiveReferenceDetector, interpret
        if args.text is not None:
            result = interpret(args.text)
            for ref in result.references:
                print(f'Reference candidate: {ref}')
            if result.message:
                print(result.message)
            return 0 if result.references else 1
        import sounddevice as sd
        if args.list_devices:
            print(sd.query_devices())
            return 0
        from transformers.utils import logging as hf_logging
        hf_logging.disable_progress_bar()
        hf_logging.set_verbosity_error()
        import numpy as np
        from .keyword_engine import KeywordEngine
        from .audio_stream import Segmenter, microphone_segments
        from .recognition_display import present, DisplayState
        print('Loading local Bible keyword models...', flush=True)
        engine = KeywordEngine(args.language, threads=args.threads)
        display_state = DisplayState()
        reference_detector = LiveReferenceDetector()
        number_recovery = None
        if not args.ctc_only:
            from .number_recovery import NumberRecovery
            from .speech_engine import SpeechEngine
            print('Loading cached number/reference recognizer...', flush=True)
            try:
                number_recovery = NumberRecovery(SpeechEngine('small', args.language, offline=True), reference_detector.store)
            except (OSError, ValueError, RuntimeError) as exc:
                print(f'Number recovery unavailable; continuing with CTC only: {exc}', file=sys.stderr)

        def process(audio):
            # Internal text is needed for number grammar; only canonical results
            # are printed unless diagnostic logging is explicitly requested.
            matches = engine.detect(audio, debug=True, suggest=not args.strict)
            result = reference_detector.feed(engine.last_diagnostics['models'], matches)
            if number_recovery:
                result = number_recovery.recover(audio, result, matches, has_speech=bool(engine.last_diagnostics['models']))
            if result.references or result.message:
                reference_detector.reset()
            event = present(result, matches, engine.last_diagnostics['models'], reference_detector.store, strict=args.strict,
                            recovery=number_recovery.last_diagnostics if number_recovery else None)
            display_line = display_state.emit(event)
            if display_line:
                print(display_line, flush=True)
            if args.diagnostics:
                args.diagnostics.parent.mkdir(parents=True, exist_ok=True)
                with args.diagnostics.open('a', encoding='utf-8') as output:
                    output.write(json.dumps(dict(engine.last_diagnostics, final_matches=[asdict(m) for m in matches], reference_candidates=[str(r) for r in result.references], number_recovery=number_recovery.last_diagnostics if number_recovery else None, clarification=result.message, display_line=display_line), ensure_ascii=False) + '\n')
            if args.debug:
                print(json.dumps(engine.last_diagnostics, ensure_ascii=False), flush=True)
            return bool(result.references) or any(m.status == 'accepted' for m in matches)

        if args.audio:
            from faster_whisper.audio import decode_audio
            return 0 if process(decode_audio(str(args.audio), sampling_rate=16000)) else 1
        device = int(args.device) if args.device and args.device.isdigit() else args.device
        print('Listening for Bible references. Candidates need verification; no automatic projection. Ctrl+C stops.', flush=True)
        # A spoken book + chapter + verse often exceeds three seconds. Finish
        # at a natural pause rather than cutting off the number at that boundary.
        stream = microphone_segments(device, segmenter=Segmenter(silence_ms=750, max_speech_ms=6000, overlap_ms=900))
        try:
            for kind, data in stream:
                if kind == 'warning':
                    if number_recovery:
                        number_recovery.reset()
                    reference_detector.reset()
                    display_state.reset()
                    print(data, file=sys.stderr, flush=True)
                    continue
                if kind == 'audio_reset':
                    if number_recovery:
                        number_recovery.reset()
                    reference_detector.reset()
                    display_state.reset()
                    print('Audio backlog skipped. Please repeat the reference.', file=sys.stderr, flush=True)
                process(np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768)
        finally:
            stream.close()
        return 0
    except KeyboardInterrupt:
        print('\nChurch View stopped.')
        return 0
    except Exception as exc:
        if args.debug:
            logging.exception('Keyword listener failed')
        print(f'Church View: {exc}', file=sys.stderr)
        print('Check --list-devices, microphone access, and locally cached CTC models. No model is downloaded automatically.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
