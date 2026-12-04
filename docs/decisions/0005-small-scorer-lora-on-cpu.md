# 0005. Scorer: Qwen2.5-1.5B with LoRA, served on CPU as a quantised GGUF file

Status: accepted (2026-12-04)

## Context

The brief asks for a 1B to 3B model fine-tuned with LoRA or QLoRA to apply the scoring rubrics, with a
comparison against the base model and a hosted model. Training hardware is one laptop GPU with 8 GB of
memory. The cluster has no GPU and little spare memory. Details and sources are in
`docs/research/01-fine-tuning.md`.

## Options

1. A 3B model trained with 4-bit QLoRA and served on CPU.
2. A 1.5B model trained with plain LoRA in bf16 and served on CPU.
3. No local model in the cluster: fine-tune, report the numbers, and score with the hosted model.

## Decision

Option 2. Base model `Qwen/Qwen2.5-1.5B-Instruct` (Apache-2.0, not gated). LoRA with r=16, alpha=32,
dropout 0.05 on all linear layers, three epochs, loss on the assistant turn only. The adapter is merged,
converted to GGUF and quantised to Q4_K_M (about 1.1 GB), and served by the llama.cpp server with output
constrained to the score JSON schema. Weights are published outside git.

The scorer service validates every answer (JSON, ranges, evidence ids taken from the evidence shown).
An invalid answer is retried once, then the hosted model is used and the fallback is counted and traced.
With no evidence the scorer abstains without calling any model.

## Consequences

- A 1.5B model in bf16 fits the 8 GB GPU without 4-bit loading, which avoids a Windows-only dependency
  problem and keeps training to an overnight run.
- The quantised file is small enough to serve from a pod with a 2 GB limit, at the cost of several seconds
  per score on CPU. Scores are cached per idea version, rubric version and evidence set.
- A model this small will be worse than the hosted model on some rubric levels. The comparison table and
  one written-up failure case report that openly, and the hosted fallback bounds the damage.
- The prompt format is one function shared by the service and the dataset builder, so training and serving
  cannot drift apart.
