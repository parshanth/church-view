# Speech training data

Run commands from the Church View project directory.

Generate the 564 prompts with:

```sh
backend/.venv/bin/python -m training.prepare
```

The prompts cover each of the 66 books alone and in a reference, plus numbers 1–150, in Tamil and English. Record natural pronunciation and transcribe what the speaker actually says. Add colloquial pronunciations, mixed language references, and ordinary sermon sentences as recordings become available. Each recording needs a distinct audio file.

Create a JSONL manifest with one recording per line. Audio paths are relative to the manifest directory. Use different speakers for training and validation.

```json
{"audio":"audio/speaker-a-001.wav","text":"லேவியராகமம் ஒன்று ஒன்று","speaker":"speaker-a","split":"train"}
{"audio":"audio/speaker-b-001.wav","text":"ஆதியாகமம் ஒன்று இரண்டு","speaker":"speaker-b","split":"validation"}
```

Run CTC fine-tuning with a checkpoint whose tokenizer supports the transcript language:

```sh
backend/.venv/bin/python -m training.finetune training/recordings.jsonl --model anuragshas/wav2vec2-xlsr-53-tamil --output training/checkpoints/tamil-run-1
```

The script trains on CPU, saves each epoch, and prints validation loss. It rejects shared speakers across training and validation and unsupported transcript tokens. Use a compatible English or multilingual checkpoint for English recordings. The inference-only IndicConformer ONNX file is unsuitable as this script's starting checkpoint.

This workflow never reads saved corrections. No recordings or trained weights are supplied here. Training has not run. Validate reference accuracy, ordinary speech behavior, and latency on additional unseen speakers before integrating a resulting checkpoint into the live app.
