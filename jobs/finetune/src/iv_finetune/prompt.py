"""The one place that touches the scorer's prompt code (`services/scorer/src/iv_scorer`).

Training examples must be rendered by the same function the service uses at inference time, so
this module only forwards to it. If the scorer's signature changes, the call in `build_messages`
is the single line to edit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from iv_scorer import prompting as _prompting
from iv_scorer import rubrics as _rubrics

from .common import LEVELS, PipelineError

PROMPT_VERSION: str = str(getattr(_prompting, "PROMPT_VERSION", "score@v1"))
MAX_QUOTE_CHARS: int = int(getattr(_prompting, "MAX_QUOTE_CHARS", 320))  # how much of a quote the prompt shows


def load_rubric(dimension: str) -> dict[str, Any]:
    """The rubric in force for one dimension (`rubrics/<dimension>@v<n>.yaml`, highest version)."""
    return dict(_rubrics.load_rubric(dimension))


def rubric_version(rubric: Mapping[str, Any]) -> str:
    return f"{rubric['dimension']}@v{rubric['version']}"


def anchors(rubric: Mapping[str, Any]) -> dict[int, str]:
    found = {int(level): str(text).strip() for level, text in (rubric.get("anchors") or {}).items()}
    return {level: found.get(level, "") for level in LEVELS}


def build_messages(
    dimension: str,
    rubric: Mapping[str, Any],
    idea_text: str,
    evidence: Sequence[Mapping[str, Any]],
    features: Mapping[str, Any] | None,
    profile: Mapping[str, Any] | None,
) -> list[dict[str, str]]:
    """The system and user messages exactly as the scorer service builds them."""
    messages = _prompting.build_messages(dimension, rubric, idea_text, evidence, features, profile)
    result = [{"role": str(m["role"]), "content": str(m["content"])} for m in messages]
    if [m["role"] for m in result] != ["system", "user"]:
        raise PipelineError("the scorer prompt is expected to be one system and one user message")
    return result


def shown_evidence_ids(evidence: Sequence[Mapping[str, Any]], messages: Sequence[Mapping[str, str]]) -> list[str]:
    """Ids the model can see: the prompt prints each one in square brackets. An item the prompt
    builder dropped (a repeat, or beyond its limit) is not in the list."""
    user = messages[-1]["content"]
    shown: list[str] = []
    for item in evidence:
        evidence_id = str(item.get("evidence_id", ""))
        if evidence_id and evidence_id not in shown and f"[{evidence_id}]" in user:
            shown.append(evidence_id)
    return shown


def render_row(row: Mapping[str, Any]) -> list[dict[str, str]]:
    """Messages for a dataset row, from the inputs stored on it."""
    return build_messages(
        row["dimension"], load_rubric(row["dimension"]), row["idea_text"],
        row.get("evidence") or [], row.get("features") or {}, row.get("profile"),
    )
