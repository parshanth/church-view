
import torch
import unicodedata

from transformers import AutoProcessor, AutoModelForCTC
from vocabulary import BIBLE_BOOKS


class KeywordEngine:

    def __init__(self):

        self.engines = []

        self.load_engine(
            "anuragshas/wav2vec2-xlsr-53-tamil",
            "ta"
        )

        self.load_engine(
            "facebook/wav2vec2-base-960h",
            "en"
        )

    def load_engine(self, model_name, language):

        print(f"Loading {language} keyword engine...")

        processor = AutoProcessor.from_pretrained(
            model_name
        )

        model = AutoModelForCTC.from_pretrained(
            model_name
        )

        model.eval()

        tokenizer = processor.tokenizer

        candidates = []

        tamil_prefixes = {
            "1": "ஒன்று",
            "2": "இரண்டு",
            "3": "மூன்று"
        }

        english_prefixes = {
            "1": "ONE",
            "2": "TWO",
            "3": "THREE"
        }

        for english, tamil in BIBLE_BOOKS.items():

            name = tamil if language == "ta" else english.upper()

            words = name.split()

            if words[0] in ("1", "2", "3"):

                prefixes = (
                    tamil_prefixes
                    if language == "ta"
                    else english_prefixes
                )

                words[0] = prefixes[words[0]]
                name = " ".join(words)

            name = unicodedata.normalize("NFC", name)

            ids = tokenizer(
                name,
                add_special_tokens=False
            ).input_ids

            if not ids:
                continue

            if tokenizer.unk_token_id in ids:
                continue

            if model.config.pad_token_id in ids:
                continue

            candidates.append(
                (tamil, ids)
            )

        if not candidates:
            raise RuntimeError(
                f"No valid vocabulary for {language}"
            )

        targets = torch.tensor(
            [
                token
                for _, ids in candidates
                for token in ids
            ],
            dtype=torch.long
        )

        lengths = torch.tensor(
            [len(ids) for _, ids in candidates],
            dtype=torch.long
        )

        self.engines.append({
            "processor": processor,
            "model": model,
            "candidates": candidates,
            "targets": targets,
            "lengths": lengths
        })

        print(
            f"{language}: "
            f"{len(candidates)} keywords loaded."
        )

    @torch.inference_mode()
    def recognize(self, audio):

        results = {}

        for engine in self.engines:

            inputs = engine["processor"](
                audio,
                sampling_rate=16000,
                return_tensors="pt"
            )

            logits = engine["model"](
                inputs.input_values
            ).logits

            log_probs = logits.log_softmax(-1)

            frame_count = log_probs.shape[1]

            candidate_count = len(
                engine["candidates"]
            )

            expanded = (
                log_probs.transpose(0, 1)
                .expand(-1, candidate_count, -1)
                .contiguous()
            )

            input_lengths = torch.full(
                (candidate_count,),
                frame_count,
                dtype=torch.long
            )

            losses = torch.nn.functional.ctc_loss(
                expanded,
                engine["targets"],
                input_lengths,
                engine["lengths"],
                blank=engine["model"].config.pad_token_id,
                reduction="none",
                zero_infinity=False
            )

            best_path_cost = (
                -log_probs.max(dim=-1).values.sum()
            )

            scores = (
                losses - best_path_cost
            ) / frame_count

            for index, score in enumerate(scores):

                book = engine["candidates"][index][0]

                value = float(score)

                if value < results.get(book, float("inf")):
                    results[book] = value

        ranked = sorted(
            results.items(),
            key=lambda item: item[1]
        )

        if not ranked:
            return None

        book, score = ranked[0]

        # Experimental rejection threshold
        if score > 0.35:
            return None

        if len(ranked) > 1:

            margin = ranked[1][1] - score

            if margin < 0.03:
                return None

        return book
