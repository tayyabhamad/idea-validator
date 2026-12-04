"""The scoring prompt. One function, `build_messages`, used by the service and by the fine-tuning
pipeline (M10t) to build training data, so the format here must stay stable: a change is a new
prompt version and a new training run.

Layout (prompt file `prompts/scorer/score@v1.md` is the system message):

    system:  Score the idea on <dimension> using rubric <dimension>@v<n>. Reply with JSON only.
             <anchors 0 to 5> <rules about the data block> <reply format>
    user:    IDEA:
             <idea text, one line>
             EVIDENCE:
             <<<EVIDENCE
             [<evidence_id>] <quote, one line>
             EVIDENCE>>>
             FEATURES:
             <compact JSON, sorted keys>
             PROFILE:                      (feasibility and learning only)
             <compact JSON, sorted keys>

Expected answer: {"score": number, "confidence": number, "evidence_ids": [...], "reason": "..."}
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

from ivcommon.schemas import EvidenceItem, StudentProfile
from ivcommon.settings import settings

from .config import find_file

PROMPT_VERSION = "score@v1"
DATA_OPEN = "<<<EVIDENCE"
DATA_CLOSE = "EVIDENCE>>>"
# Dimensions whose score depends on who the student is.
PROFILE_DIMENSIONS = ("feasibility", "learning")
MAX_EVIDENCE = 8
MAX_QUOTE_CHARS = 320
MAX_IDEA_CHARS = 1200
MAX_FIELD_CHARS = 60
_MARKERS = re.compile(r"<{3,}|>{3,}")


@lru_cache(maxsize=4)
def load_template(version: str = PROMPT_VERSION) -> str:
    path = find_file(settings.prompts_dir, "prompts", f"scorer/{version}.md")
    return path.read_text(encoding="utf-8").strip()


def clean(text: Any, limit: int) -> str:
    """One line of bounded length that cannot contain a look-alike of the data block markers."""
    flat = _MARKERS.sub(" ", " ".join(str(text).split()))
    return " ".join(flat.split())[:limit].rstrip()


def _plain(value: Any) -> Any:
    """Features and profile values as compact, stable JSON values."""
    if isinstance(value, bool) or value is None or isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, Mapping):
        return {clean(key, MAX_FIELD_CHARS): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        items = sorted(value, key=str) if isinstance(value, set | frozenset) else value
        return [_plain(item) for item in items][:20]
    return clean(value, MAX_FIELD_CHARS)


def _compact(value: Any) -> str:
    return json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _field(item: Any, name: str) -> Any:
    return item.get(name, "") if isinstance(item, Mapping) else getattr(item, name, "")


def prompt_evidence(evidence: Sequence[EvidenceItem | Mapping[str, Any]]) -> list[tuple[str, str]]:
    """The (id, quote) pairs that go into the prompt: no repeats, at most MAX_EVIDENCE."""
    seen: set[str] = set()
    pairs: list[tuple[str, str]] = []
    for item in evidence:
        evidence_id = str(_field(item, "evidence_id"))
        if not evidence_id or evidence_id in seen:
            continue
        seen.add(evidence_id)
        pairs.append((evidence_id, clean(_field(item, "quote"), MAX_QUOTE_CHARS)))
        if len(pairs) == MAX_EVIDENCE:
            break
    return pairs


def _profile_view(profile: StudentProfile | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(profile, Mapping):
        hours = profile.get("total_hours")
        if hours is None:
            hours = (
                float(profile.get("hours_per_week", 0))
                * float(profile.get("weeks_available", 0))
                * float(profile.get("team_size", 1))
            )
    else:
        hours = profile.total_hours
    return {
        "skills": list(_field(profile, "skills") or []),
        "total_hours": hours,
        "compute": _field(profile, "compute"),
        "goal": _field(profile, "goal"),
        "interests": list(_field(profile, "interests") or []),
    }


def build_messages(
    dimension: str,
    rubric: Mapping[str, Any],
    idea_text: str,
    evidence: Sequence[EvidenceItem | Mapping[str, Any]],
    features: Mapping[str, Any] | None = None,
    profile: StudentProfile | Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    """The chat messages for one (idea, dimension) pair: a system and a user message."""
    anchors = {int(level): str(text) for level, text in rubric["anchors"].items()}
    system = (
        load_template()
        .replace("{{dimension}}", dimension)
        .replace("{{rubric}}", f"{dimension}@v{rubric['version']}")
        .replace("{{anchors}}", "\n".join(f"{level}: {clean(anchors[level], 400)}" for level in sorted(anchors)))
        .replace("{{open}}", DATA_OPEN)
        .replace("{{close}}", DATA_CLOSE)
    )
    lines = ["IDEA:", clean(idea_text, MAX_IDEA_CHARS), "EVIDENCE:", DATA_OPEN]
    lines += [f"[{clean(evidence_id, 120)}] {quote}" for evidence_id, quote in prompt_evidence(evidence)]
    lines += [DATA_CLOSE, "FEATURES:", _compact(dict(features or {}))]
    if dimension in PROFILE_DIMENSIONS and profile is not None:
        lines += ["PROFILE:", _compact(_profile_view(profile))]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]
