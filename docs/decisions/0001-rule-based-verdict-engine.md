# 0001. The verdict is computed by rules, never by a model

Status: accepted (2026-12-04)

## Context

The system ends every run with one of four verdicts: GO, PIVOT, NO-GO or INSUFFICIENT_EVIDENCE.
The brief asks for a rule-based Verdict Engine and marks the system on false GO verdicts, on a sensitivity
check and on "what would make this GO". A model that writes the verdict itself cannot be unit-tested,
gives different answers on repeat runs, and can be talked into a GO by text inside the idea or the evidence.

## Options

1. A hosted model reads the six scores and writes the verdict and its reasons.
2. A model proposes a verdict and rules may overrule it.
3. Rules only: models produce scores with evidence, code produces the verdict.

## Decision

Option 3. Module M11 (`services/verdict`) is a set of pure functions over six dimension scores and a
small set of facts (independent sources, platforms, effort hours, named risk blockers, duplicates).
Weights, thresholds, floors and gate limits live in `config/verdict.yaml`, mounted as a ConfigMap.

- Gates run in a fixed order: evidence, feasibility, risk, duplicate. A failed gate decides the verdict
  before any score is looked at.
- Score = sum(weight x score) / 5 on a 0 to 100 scale, compared with `T_go` and `T_no`, with a floor on
  the first five dimensions.
- Sensitivity re-runs the rules 14 times (each of the six weights moved up and down by 20 percent, and the
  least confident score moved up and down by one point) and reports the verdict as stable or borderline.
- "What would make this GO" searches single changes in code and reports the smallest ones.

No model output contains a verdict field, and the evaluation harness checks that.

## Consequences

- The same input always gives the same verdict, so the engine has plain unit tests (59 at the time of writing)
  and a worked example that can be checked by hand.
- A verdict can be explained line by line from the config file and the scores.
- Quality now depends on the thresholds and weights, so they are tuned on a labelled set and the
  before and after confusion matrices are reported.
- Text aimed at a model can still shift a score, but it cannot write the verdict or skip a gate.
