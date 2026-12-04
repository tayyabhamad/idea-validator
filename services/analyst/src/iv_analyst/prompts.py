"""Versioned prompt files and the delimited block that carries retrieved text.

A prompt file is `prompts/analyst/<name>@<version>.md` with a `## system` and a `## user` section.
The user section is a template with `{{placeholders}}`. Text that came from the knowledge base goes
through `data_block`, never straight into the template.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import cache
from typing import Any

from ivcommon.settings import settings

from .config import ConfigError, find_file

SERVICE = "analyst"
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
# Control characters (except tab, newline, carriage return), zero-width and bidirectional marks, Unicode tags.
_INVISIBLE = re.compile(
    "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f​-‏‪-‮⁠-⁤﻿\U000e0000-\U000e007f]"
)
_OPENERS = re.compile(r"<{3,}")
_CLOSERS = re.compile(r">{3,}")


@dataclass(frozen=True)
class Prompt:
    ref: str  # "analyst/niche_namer@v1", recorded in the trace
    system: str
    user: str

    def render(self, **values: Any) -> str:
        """Fill the placeholders in one pass, so a value can never introduce a new placeholder."""
        return _PLACEHOLDER.sub(lambda match: str(values[match.group(1)]), self.user)


@cache
def load_prompt(name: str, version: str = "v1") -> Prompt:
    path = find_file(settings.prompts_dir, "prompts", f"{SERVICE}/{name}@{version}.md")
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        heading = line.strip().lower()
        if heading in ("## system", "## user"):
            current = heading[3:]
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    if not {"system", "user"} <= sections.keys():
        raise ConfigError(f"{path.name} needs a '## system' and a '## user' section")
    return Prompt(
        ref=f"{SERVICE}/{name}@{version}",
        system="\n".join(sections["system"]).strip(),
        user="\n".join(sections["user"]).strip(),
    )


def scrub(value: Any, limit: int) -> Any:
    """Make retrieved values safe to quote: no invisible characters, no delimiter look-alikes, bounded length."""
    if isinstance(value, str):
        cleaned = _INVISIBLE.sub("", value)
        cleaned = _CLOSERS.sub("»", _OPENERS.sub("«", cleaned))
        return cleaned[:limit]
    if isinstance(value, dict):
        return {str(key): scrub(item, limit) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [scrub(item, limit) for item in value]
    return value


def data_block(payload: Any, limit: int = 600) -> str:
    """Retrieved text as JSON between delimiters that the text itself cannot contain.

    The tag is a hash of the content, so it differs per request but is the same on a replay.
    """
    body = json.dumps(scrub(payload, limit), ensure_ascii=False, indent=1, default=str)
    tag = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
    return f"<<<UNTRUSTED_DATA {tag}>>>\n{body}\n<<<END_UNTRUSTED_DATA {tag}>>>"
