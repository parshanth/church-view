"""Local multilingual transcription. Models are loaded only for audio modes."""
import re


def transcript_with_number_boundaries(segment):
    """Recover separated digits only when the decoder supplies word boundaries.

    A bare 425 cannot safely be guessed as 4:25 instead of 42:5.
    """
    text = segment.text.strip()
    run = []

    def restore():
        nonlocal text
        if len(run) < 2:
            return
        joined = ''.join(run)
        pattern = r'(?<!\d)' + re.escape(joined) + r'(?!\d)'
        if len(re.findall(pattern, text)) == 1:
            text = re.sub(pattern, ' '.join(run), text, count=1)

    for word in getattr(segment, 'words', None) or []:
        token = word.word.strip()
        if re.fullmatch(r'\d+', token):
            run.append(token)
        else:
            restore()
            run = []
    restore()
    return text


class SpeechEngine:
    def __init__(self, model='small', language='auto', offline=False, beam_size=5, vad_filter=True):
        from faster_whisper import WhisperModel
        self.language = None if language == 'auto' else language
        self.model = WhisperModel(model, device='cpu', compute_type='int8', local_files_only=offline)
        self.last_segments = []
        self.beam_size = beam_size
        self.vad_filter = vad_filter

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=getattr(self, 'beam_size', 5),
            condition_on_previous_text=False, vad_filter=getattr(self, 'vad_filter', True),
            # Do not feed a long Bible vocabulary prompt: it can invent references
            # in noise. Parsing below requires an actual book + chapter + verse.
            temperature=0.0,
        )
        # faster-whisper already applies the joint silence/log-probability rule.
        # Its high no_speech score alone must not veto a confident transcript.
        # Keep the independent quality floor; do not promote low-quality output.
        segments = list(segments)
        self.last_segments = [dict(text=s.text, avg_logprob=s.avg_logprob,
                                   no_speech_prob=s.no_speech_prob) for s in segments]
        return ' '.join(transcript_with_number_boundaries(s) for s in segments if s.avg_logprob > -1.0).strip()


class TamilIndicConformer:
    """Offline Tamil transcription for the local microphone stream."""

    def __init__(self, directory):
        import sherpa_onnx
        self.model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(directory / 'model.int8.onnx'),
            tokens=str(directory / 'tokens.txt'),
            num_threads=4,
        )

    def transcribe(self, audio):
        stream = self.model.create_stream()
        stream.accept_waveform(16000, audio)
        self.model.decode_stream(stream)
        return stream.result.text.strip()


class TamilCTC:
    """Hugging Face CTC checkpoint used by the optional training experiment."""

    def __init__(self, directory):
        import torch
        from transformers import AutoModelForCTC, AutoProcessor
        self.torch = torch
        self.processor = AutoProcessor.from_pretrained(str(directory), local_files_only=True)
        self.model = AutoModelForCTC.from_pretrained(str(directory), local_files_only=True).eval()
        from .keyword_engine import KeywordEngine
        self.engine = KeywordEngine.acoustic_engine(self.processor, self.model, 'ta')
        self.last_acoustics = {}

    def transcribe(self, audio):
        from .keyword_engine import word_spans
        inputs = self.processor(audio, sampling_rate=16000, return_tensors='pt')
        with self.torch.no_grad():
            scores = self.model(**inputs).logits.log_softmax(-1)
            ids = scores.argmax(-1)
        spans = word_spans(ids[0].tolist(), self.processor.tokenizer, self.engine['blank'])
        self.last_acoustics = {'ta': (scores[0], spans, self.engine)}
        return self.processor.batch_decode(ids)[0].strip()
