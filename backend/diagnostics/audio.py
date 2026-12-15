"""Microphone health probe: measures input without saving a recording."""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import webrtcvad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device')
    parser.add_argument('--seconds', type=float, default=5)
    parser.add_argument('--output', type=Path, default=Path('reports/microphone.json'))
    args = parser.parse_args()
    if not 0 < args.seconds <= 60:
        parser.error('--seconds must be in (0, 60]')
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    info = dict(sd.query_devices(device, 'input'))
    sd.check_input_settings(device=device, channels=1, dtype='int16', samplerate=16000)
    vad = webrtcvad.Vad(2)
    peaks, rms, voice, overflows = [], [], 0, 0
    start = time.monotonic()
    with sd.RawInputStream(device=device, channels=1, dtype='int16', samplerate=16000, blocksize=480) as stream:
        for _ in range(max(1, round(args.seconds / .03))):
            frame, overflow = stream.read(480)
            raw = bytes(frame)
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
            peaks.append(float(np.max(abs(samples))))
            rms.append(float(np.sqrt(np.mean(samples * samples))))
            voice += vad.is_speech(raw, 16000)
            overflows += bool(overflow)
    report = {'device': info, 'requested_sample_rate': 16000, 'frame_ms': 30,
              'frames': len(peaks), 'duration_seconds': time.monotonic() - start,
              'peak': max(peaks), 'median_frame_rms': float(np.median(rms)),
              'voiced_frames': voice, 'overflow_frames': overflows,
              'clipped_frames': sum(p >= .999 for p in peaks),
              'recording_saved': False,
              'note': 'Quiet input is not a recognition benchmark. Speak during this probe to test speech amplitude/VAD.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
