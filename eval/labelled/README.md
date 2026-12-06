# Labelled set for verdict quality

The evaluation harness (`jobs/evaluation`) sends every idea in `ideas.jsonl` through the system
and compares the system's verdict with the verdict two people gave by hand.

| File | What it is |
|---|---|
| `candidates.jsonl` | 40 candidate ideas with a profile each and **no verdict**. Written once, edited by hand if an idea needs changing. |
| `ideas.jsonl` | The labelled set the harness reads. Written by `labelling import`, never by hand. It does not exist until the labelling below is done. |
| `sheets/` | The two labellers' sheets and `disagreements.csv`. Commit them: they are the record that the labelling was independent. |

## Who labelled the set in this repository

**The verdicts in `ideas.jsonl` were given by an AI assistant, not by people.** The team did not
get to the hand labelling before the deadline, so on 6 December 2026 the procedure below was run
with AI labellers in place of the two team members:

- `A1` and `A2` are two separate passes of Claude (a Sonnet and an Opus sub-agent of Claude Code),
  each in its own context. Each saw only its own sheet: the idea text and the profile, with the
  ideas numbered in sheet order, so neither the `lab_` ids nor the `category` column were visible.
  Neither saw the other's verdicts, the system's output or the knowledge base.
- They agreed on 28 of the 40 ideas (70 %, Cohen's kappa 0.56).
- A third separate pass read the 12 ideas they differed on, with both verdicts and reasons, and
  decided each one (`sheets/disagreements.csv`). Those ideas carry `agreed: false`.

So `human_verdict` is the field's name, not a description of these labels: every number computed
from this set measures agreement with an AI reference. The empty sheets `labels_L1.csv` and
`labels_L2.csv` are kept for two people to fill in; importing them replaces `ideas.jsonl`, and a
new baseline is needed after that.

## Format of `ideas.jsonl`

One JSON object per line:

| Field | Meaning |
|---|---|
| `id` | Stable id, `lab_001` ... |
| `title` | Idea title, at most 120 characters |
| `text` | Idea text, 20 to 2000 characters (the limits of `POST /validate`) |
| `profile` | The student the idea is judged for: `skills`, `hours_per_week`, `weeks_available`, `team_size`, `compute`, `goal`, `interests` |
| `human_verdict` | `GO`, `PIVOT`, `NO-GO` or `INSUFFICIENT_EVIDENCE` |
| `category` | Why the idea is in the set: `clear_go`, `clear_no_go`, `borderline`, `thin_evidence` (10 of each) |
| `labelled_by` | The two labeller ids, for example `["L1", "L2"]`. Ids, not names. |
| `agreed` | `true` when both labellers gave this verdict independently; `false` when they differed at first and settled it together |

`candidates.jsonl` has the same fields with `human_verdict`, `labelled_by` and `agreed` set to `null`.
A line without a verdict is skipped by the harness and counted as "unlabelled" in its report.

## What the verdicts mean

Judge the idea **for the student in the profile**, as a project to start now:

- `GO`: worth building as written, and this student can finish a first version in the hours they have.
- `PIVOT`: there is something in it, but the scope, the audience or the angle must change first.
- `NO-GO`: should not be built by this student: no real need, already solved well, far out of reach, or a legal or privacy problem.
- `INSUFFICIENT_EVIDENCE`: nobody could judge it without evidence that is unlikely to exist (too new, too niche, too vague).

## Procedure: two labellers, independently, then resolve the differences

1. Export one sheet per labeller. Use ids (`L1`, `L2`), not names.

   ```
   python -m iv_evaluation.labelling export --labellers L1 L2
   ```

   This writes `eval/labelled/sheets/labels_L1.csv` and `labels_L2.csv`. The ideas are in a
   different order on each sheet and the `category` column is left out, so neither the order
   nor the intended category steers a verdict.

2. Each labeller fills the `verdict` column of **their own sheet only** (and `notes` if they want).
   - Do not look at the other sheet, do not discuss the ideas, and do not run the system on them first.
   - Use only the idea text and the profile on the row. Searching the web for existing products is allowed.
   - Every row needs a verdict.

3. Merge the two sheets.

   ```
   python -m iv_evaluation.labelling import --a eval/labelled/sheets/labels_L1.csv --b eval/labelled/sheets/labels_L2.csv
   ```

   It prints how often the labellers agree (with Cohen's kappa), writes the ideas they agree on to
   `ideas.jsonl`, and lists the others in `sheets/disagreements.csv`. The exit code is 1 while a
   disagreement is open or a row has no verdict.

4. The two labellers go through `disagreements.csv` **together**, fill `resolved_verdict` for every
   row and one sentence in `resolution_note`. If they cannot agree, the idea is ambiguous: rewrite
   it in `candidates.jsonl` and label it again, or leave `resolved_verdict` empty and it stays out
   of the set.

5. Merge again with the resolved file.

   ```
   python -m iv_evaluation.labelling import --a eval/labelled/sheets/labels_L1.csv --b eval/labelled/sheets/labels_L2.csv --resolved eval/labelled/sheets/disagreements.csv
   ```

   Resolved ideas are written with `agreed: false`, so the report can be read with or without them.

6. Commit `ideas.jsonl` and `sheets/`. Changing a label later means repeating steps 3 to 5, and a
   changed labelled set needs a new baseline (`python -m iv_evaluation.run ... --update-baseline`).

The sheets open in Excel or LibreOffice (UTF-8 with a byte-order mark, every cell quoted). A sheet
saved with `;` as separator or in the Windows code page is read as well.

## Keep this set out of training

The fine-tuning pipeline (`jobs/finetune`) reads `ideas.jsonl` and refuses to put any of its ideas,
by id or by text, into the training, validation or test data. Do not copy ideas from here into the
knowledge base or into prompts.
