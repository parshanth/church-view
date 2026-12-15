"""Microphone segmentation on a producer thread, independent of slow ASR."""
from collections import deque
import queue
import threading
import logging
import time

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SIZE = SAMPLE_RATE * FRAME_MS // 1000


class Segmenter:
    def __init__(self, silence_ms=750, min_voice_ms=210, max_speech_ms=12000, overlap_ms=0):
        self.silence_ms = silence_ms
        self.min_voice_ms = min_voice_ms
        self.max_speech_ms = max_speech_ms
        if not 0 <= overlap_ms < max_speech_ms:
            raise ValueError('overlap must be nonnegative and shorter than the chunk')
        self.overlap_frames = overlap_ms // FRAME_MS
        self.pre_roll = deque(maxlen=6)
        self.reset()

    def reset(self):
        self.buffer = []
        self.flags = []
        self.voice = self.silence = 0
        self.pre_roll.clear()

    def feed(self, frame, speaking):
        if not self.buffer:
            self.pre_roll.append(frame)
            if not speaking:
                return None
            self.buffer = list(self.pre_roll)
            self.flags = [False] * (len(self.buffer) - 1) + [True]
            self.pre_roll.clear()
            self.voice = FRAME_MS
        else:
            self.buffer.append(frame)
            self.flags.append(speaking)
            self.voice += FRAME_MS if speaking else 0
        self.silence = 0 if speaking else self.silence + FRAME_MS
        if self.silence >= self.silence_ms or len(self.buffer) * FRAME_MS >= self.max_speech_ms:
            result = b''.join(self.buffer) if self.voice >= self.min_voice_ms else None
            overlap = self.overlap_frames if speaking and self.overlap_frames else 0
            frames = self.buffer[-overlap:] if overlap else []
            flags = self.flags[-overlap:] if overlap else []
            self.reset()
            if frames:
                self.buffer, self.flags = frames, flags
                self.voice = sum(flags) * FRAME_MS
            return result
        return None


def microphone_segments(device=None, stop=None, segmenter=None, on_level=None):
    import sounddevice as sd
    import webrtcvad
    stop = stop or threading.Event()
    frames = queue.Queue(maxsize=200)
    segments = queue.Queue(maxsize=3)
    dropped = threading.Event()
    failures = queue.Queue()
    last_frame = [time.monotonic()]

    def callback(indata, count, timing, status):
        last_frame[0] = time.monotonic()
        if status:
            dropped.set()
        try:
            frames.put_nowait(bytes(indata))
        except queue.Full:
            dropped.set()

    def produce():
        vad = webrtcvad.Vad(2)
        detector = segmenter or Segmenter()
        try:
            while not stop.is_set():
                try:
                    frame = frames.get(timeout=0.1)
                except queue.Empty:
                    continue
                if dropped.is_set():
                    # Never stitch across lost audio and accidentally make a reference.
                    detector.reset()
                    while True:
                        try:
                            frames.get_nowait()
                        except queue.Empty:
                            break
                    dropped.clear()
                    while not segments.empty():
                        try:
                            segments.get_nowait()
                        except queue.Empty:
                            break
                    segments.put_nowait(('warning', 'Audio overflow: skipped interrupted speech; please repeat.'))
                    continue
                if on_level:
                    import numpy as np
                    samples = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768
                    on_level(float(np.sqrt(np.mean(samples * samples))))
                result = detector.feed(frame, vad.is_speech(frame, SAMPLE_RATE))
                if result:
                    interrupted = segments.full()
                    if interrupted:
                        while not segments.empty():
                            try:
                                segments.get_nowait()
                            except queue.Empty:
                                break
                        logging.getLogger(__name__).warning('Inference queue full; skipped stale audio')
                    segments.put_nowait(('audio_reset' if interrupted else 'audio', result))
        except Exception as exc:
            failures.put(exc)

    worker = threading.Thread(target=produce, daemon=True)
    with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=FRAME_SIZE, channels=1,
                           dtype='int16', device=device, callback=callback) as stream:
        worker.start()
        try:
            while not stop.is_set():
                if not failures.empty():
                    raise failures.get()
                if not stream.active or time.monotonic() - last_frame[0] > 3:
                    raise RuntimeError('Microphone stopped delivering audio. Check the device connection and restart listening.')
                try:
                    yield segments.get(timeout=0.1)
                except queue.Empty:
                    continue
        finally:
            stop.set()
            worker.join(timeout=1)
