# Phase 1 measured results

2026-12-13 · Apple M5 · 16 GiB RAM · CPU · four Torch threads.

Source: [full JSON report](ctc_synthetic_final.json). This is a development smoke corpus, not a held-out accuracy benchmark. Models were loaded from the existing local cache.

| Metric | English | Tamil | Mixed synthetic |
|---|---:|---:|---:|
| Correct accepted book | 38/70 (54.3%) | 22/70 (31.4%) | 0/4 (0.0%) |
| Correct book available including review | 48/70 | 56/70 | 2/4 |
| Wrong accepted book samples | 0 | 0 | 0 |
| Complete reference through existing parser | 1/4 (25.0%) | 0/4 (0.0%) | 0/4 (0.0%) |
| Original whole-utterance scorer: correct book | 19/70 | 43/70 | 0/4 |

- Samples: 166; 66 isolated names per language, full references, negatives, and four mixed clips made by joining different synthetic voices.
- Inference latency: median **0.111 s**, p95 **0.194 s**. This includes both language models and keyword matching, but not microphone capture, VAD endpoint waiting or queueing.
- Peak process RSS: **2369 MiB**. Mean process CPU: **137.4%**, where 100% is one core; these measurements include diagnostic/legacy scoring work.
- Negative exposure: **48.98 seconds**. Observed accepted false keywords: **0**; false references: **0**. The arithmetic observed hourly rate is 0 for this sample, but this brief exposure cannot establish a production false-detections/hour rate.

The restricted engine is runnable and explains its abstentions, but recall is not yet sufficient for automatic projection. In particular, the original scorer still recognizes more isolated Tamil examples; its whole-utterance formulation fails on reference phrases and has no calibrated background rejection. The replacement deliberately leaves spelling corrections for operator review rather than trading precision for an apparently higher acceptance rate.

The complete-reference metric uses the pre-existing parser on CTC evidence. Number recognition, cross-language composition and confirmed context are not finished. Review candidates are not counted as correct accepted results. Natural mixed speech has not been measured.

The microphone health probe and actual listener startup/SIGINT shutdown passed. 25 automated tests passed. No Windows, long-sermon, actual mixer or physical-disconnection results are claimed.

Next gate: held-out real-speaker recordings with hours of negative sermon audio and measured end-to-end latency. Frontend work remains deferred.
