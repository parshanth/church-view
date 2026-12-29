"""Fine-tune a trainable CTC checkpoint on separately transcribed recordings."""
import argparse
import json
from pathlib import Path
import random

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--model', required=True, help='Trainable Hugging Face CTC checkpoint')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--allow-same-speaker-validation', action='store_true',
                        help='Experimental mode for a same-speaker holdout. Audio files remain in one split only.')
    args = parser.parse_args()
    import torch
    from transformers import AutoModelForCTC, AutoProcessor
    from faster_whisper.audio import decode_audio
    rows = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    train = [r for r in rows if r['split'] == 'train']
    validation = [r for r in rows if r['split'] == 'validation']
    if not train or not validation:
        parser.error('Provide train and validation recordings.')
    if not args.allow_same_speaker_validation and {r['speaker'] for r in train} & {r['speaker'] for r in validation}:
        parser.error('Use different speakers for training and validation.')
    if args.output.exists():
        parser.error('Choose a new output directory to preserve existing checkpoints.')
    processor = AutoProcessor.from_pretrained(args.model)
    model = AutoModelForCTC.from_pretrained(args.model)
    model.freeze_feature_encoder()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=1e-5)
    samples = []
    for row in rows:
        audio = decode_audio(str(args.manifest.parent / row['audio']), sampling_rate=16000)
        labels = processor.tokenizer(row['text']).input_ids
        if not labels or processor.tokenizer.unk_token_id in labels:
            parser.error(f"Transcript contains unsupported tokens: {row['audio']}")
        inputs = processor(audio, sampling_rate=16000, return_tensors='pt')
        samples.append((row['split'], inputs, torch.tensor([labels])))
    args.output.mkdir(parents=True)
    for epoch in range(args.epochs):
        model.train()
        random.Random(epoch).shuffle(samples)
        for split, inputs, labels in samples:
            if split != 'train':
                continue
            optimizer.zero_grad()
            loss = model(**inputs, labels=labels).loss
            if not torch.isfinite(loss):
                raise ValueError('Nonfinite loss. Check recording length and transcript alignment.')
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
        model.eval()
        with torch.no_grad():
            losses = [model(**inputs, labels=labels).loss.item()
                      for split, inputs, labels in samples if split == 'validation']
        print(json.dumps(dict(epoch=epoch + 1, validation_loss=sum(losses) / len(losses))), flush=True)
        checkpoint = args.output / f'epoch-{epoch + 1}'
        model.save_pretrained(checkpoint)
        processor.save_pretrained(checkpoint)

if __name__ == '__main__':
    main()
