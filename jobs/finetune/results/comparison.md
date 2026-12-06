# Scoring model comparison

Test set: 74 hand-checked rows from 20 ideas (checked by: R1). The human-corrected score is the reference.

| Model | Rows | MAE | Within 1 point | Valid JSON | Real evidence ids | Latency per score | Cost per score |
|---|---|---|---|---|---|---|---|
| Base model: `Qwen/Qwen2.5-1.5B-Instruct` | 72/74 | 2.06 | 38.9% | 97.3% | 37.2% | 11.48 s | $0.000000 |
| Fine-tuned model (LoRA): `Qwen/Qwen2.5-1.5B-Instruct + run-20261205-051731/adapter` | 73/74 | 0.96 | 78.1% | 98.6% | 100.0% | 28.71 s | $0.000000 |
| Hosted model: `anthropic/claude-haiku-5.5` | 55/74 | 0.51 | 96.4% | 74.3% | 100.0% | 1.92 s | $0.000209 |

- MAE and within-1 are taken over the rows with a valid reply; read them next to the valid-JSON rate.
- Local latency was measured on NVIDIA GeForce RTX 5060 Laptop GPU with greedy decoding, one row at a time, after a warm-up call.
- Local cost per score is 0: no provider is paid, and electricity is not counted.
- Hosted model: tier `agent` of config/models.yaml through OpenRouter. Latency includes the network; cost is the provider's figure.

## A case where fine-tuning did not help

Row `ft_7ee18f572f:feasibility` (feasibility): the fine-tuned model did worse than the base model.

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Human score:** 3 (Effort (175h) fits well within 600h (70.8% margin) and compute fits a laptop, with half of the needed skills new.)

| Model | Score | Error | Evidence ids cited | Reason |
|---|---|---|---|---|
| Base model | 4 | 1 | none | The features and profile suggest a feasible project as the total hours required (600) fit within the available hours (600), skill coverage is moderate but not perfect, and there's room for improvement in computing resources. |
| Fine-tuned model (LoRA) | invalid | n/a | n/a | `{"score":2,"confidence":0.6,"evidence_ids":["card_4d4e4106#c0","card_eac79053#c0"],"reason":"Effort estimate is 175h against 600h available (~29%), but skill co` |
| Hosted model | 4 | 1 | card_4d4e4106#c0, card_eac79053#c0 | Effort of about 175 hours fits within 600 available hours with a margin of roughly 71 percent, well above the 40 percent threshold for a 4 or 5. Skill coverage is 0.5, so about half the needed skills are new, which argues against a 5. Compute is a laptop, which fits a typical web tool. The evidence is only a complaint about hand-coding websites and does not clarify the technical scope, so confidence is moderate. |

What the numbers show:

- The fine-tuned model's reply was not valid JSON in the answer format.
- The training set holds 8 example(s) of feasibility at score 3 (44 for the whole dimension).
- The row was built as scenario `complaint` with `thin` evidence (2 item(s) shown).

