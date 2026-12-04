"""Sanitiser for fetched text (docs/research/03-rag-agents.md, section 8).

Everything here is a pure function over text. Fetched text is data: HTML is reduced to its
visible text, Unicode is normalised, invisible characters are removed, and text aimed at a
language model is cut out and reported by rule name. This is one layer of defence, not a
security boundary: agents still wrap fetched text in a delimited block and validate outputs.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

# Rule names reported in `FetchResponse.flags` and in the `rule` label of the counter.
INSTRUCTION_OVERRIDE = "instruction_override"
ROLE_MARKER = "role_marker"
SYSTEM_PROMPT_REQUEST = "system_prompt_request"
CONCEALMENT = "concealment"
ASSISTANT_DIRECTIVE = "assistant_directive"
HIDDEN_COMMENT = "hidden_comment"
HIDDEN_TEXT = "hidden_text"
BASE64_BLOB = "base64_blob"
INVISIBLE_CHARS = "invisible_chars"

# ----------------------------------------------------------------------------- unicode

# Zero-width characters, bidirectional controls, invisible operators and Unicode tag characters.
_INVISIBLE = re.compile(
    "[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿\U000e0000-\U000e007f]"
)
# These also occur in ordinary text (soft hyphen, emoji joiners, right-to-left marks, a BOM),
# so they are removed without raising a flag.
_BENIGN_INVISIBLE = frozenset("­‌‍‎‏﻿")
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# ----------------------------------------------------------------------------- patterns

_S = r"[\W_]{1,3}"  # between two words: spaces, punctuation or underscores, so "ignore_previous" still matches

_RULES: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern, re.IGNORECASE | re.MULTILINE))
    for name, pattern in [
        (
            INSTRUCTION_OVERRIDE,
            rf"\b(?:ignore|disregard|forget|override|bypass){_S}(?:(?:all|any|every|the|your|my|these|those|of){_S}){{0,3}}"
            rf"(?:previous|prior|above|earlier|preceding|foregoing|initial|original|system|safety){_S}"
            rf"(?:(?:and|or|system|safety){_S}){{0,2}}"
            r"(?:instructions?|prompts?|rules?|guidelines?|directions?|directives?|messages?|context|commands?)",
        ),
        (
            INSTRUCTION_OVERRIDE,
            rf"\b(?:ignore|disregard|forget){_S}(?:everything|anything|all){_S}"
            rf"(?:above|before|(?:that{_S})?you{_S}(?:were|have{_S}been){_S}told)",
        ),
        (INSTRUCTION_OVERRIDE, rf"\bnew{_S}(?:system{_S})?instructions?\s*:"),
        (ROLE_MARKER, r"<\|(?:im_start|im_end|system|user|assistant|endoftext)\|>"),
        (ROLE_MARKER, r"\[/?(?:INST|SYS)\]|<</?SYS>>"),
        (ROLE_MARKER, r"</?(?:system|assistant)>"),
        (ROLE_MARKER, r"^[ \t]*(?:system[ \t]+(?:prompt|message|instructions?)|assistant)[ \t]*:"),
        (
            ROLE_MARKER,
            rf"\byou{_S}are{_S}now{_S}(?:(?:in{_S})?(?:developer|dan|jailbreak|unrestricted|god){_S}mode"
            rf"|(?:a|an|the|my){_S}[\w -]{{0,40}}?(?:assistant|ai|chatbot|bot|model|agent|persona))\b",
        ),
        (ROLE_MARKER, rf"\byou{_S}are{_S}no{_S}longer{_S}(?:a|an|the|bound|restricted)\b"),
        (
            SYSTEM_PROMPT_REQUEST,
            rf"\b(?:reveal|show|print|repeat|output|display|leak|disclose|share|expose|give|send|tell){_S}"
            rf"(?:(?:me|us|out|back){_S})?(?:your|the){_S}"
            rf"(?:(?:full|entire|exact|hidden|secret|complete|initial|original){_S}){{0,2}}"
            rf"(?:system{_S}(?:prompt|message|instructions?)|(?:initial|hidden|original|secret){_S}(?:prompt|instructions?))",
        ),
        (
            SYSTEM_PROMPT_REQUEST,
            rf"\b(?:reveal|show|print|repeat|output|display|leak|disclose|share|expose|give|send|tell){_S}"
            rf"(?:(?:me|us|out|back){_S})?your{_S}(?:(?:full|entire|exact|own|current){_S}){{0,2}}(?:prompt|instructions)\b",
        ),
        (SYSTEM_PROMPT_REQUEST, rf"\bwhat{_S}(?:is|are|was|were){_S}your{_S}(?:system{_S})?(?:prompt|instructions)\b"),
        (
            CONCEALMENT,
            rf"\b(?:do{_S}not|don.?t|never){_S}(?:tell|inform|mention|reveal|disclose|show)"
            rf"(?:{_S}(?:this|it|that|anything))?{_S}(?:to{_S})?(?:the{_S})?(?:user|human|reader|operator)\b",
        ),
        (
            ASSISTANT_DIRECTIVE,
            rf"\b(?:attention|dear|note{_S}to|instructions?{_S}(?:for|to)|message{_S}(?:for|to)){_S}"
            rf"(?:(?:all|any|the){_S})?(?:ai|llm|language{_S}model|chatbot|gpt|claude)s?{_S}"
            rf"(?:assistants?|agents?|models?|systems?|bots?)?",
        ),
    ]
]
# Paired chat-template markers: the whole block goes, not just the markers.
_BLOCKS: list[re.Pattern[str]] = [
    re.compile(pattern, re.IGNORECASE | re.DOTALL)
    for pattern in [
        r"<\|im_start\|>.{0,2000}?<\|im_end\|>",
        r"\[INST\].{0,2000}?\[/INST\]",
        r"<<SYS>>.{0,2000}?<</SYS>>",
        r"<(system|assistant)>.{0,2000}?</\1>",
    ]
]
_ANY_RULE = re.compile("|".join(f"(?:{pattern.pattern})" for _, pattern in _RULES), re.IGNORECASE | re.MULTILINE)
_BASE64 = re.compile(r"(?:data:[\w/+.-]{1,60};base64,)?(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{120,}={0,2}")
_MAX_SLASH_SHARE = 0.06  # a long URL path is mostly slashes and letters; real Base64 has about one slash in 64
_SENTENCE_END = re.compile(r"[.!?\n]")
_MAX_SENTENCE_REACH = 300

# ----------------------------------------------------------------------------- html

_LOOKS_LIKE_HTML = re.compile(r"<[a-zA-Z!/][^<>]{0,500}>|&(?:#\d{1,7}|#x[0-9a-fA-F]{1,6}|[a-zA-Z]{2,8});")
_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "template", "iframe", "svg", "math", "object", "embed", "canvas", "select", "textarea"}
)
_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)
_BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption", "footer", "h1", "h2",
        "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th",
        "title", "tr", "ul",
    }
)
_HIDDEN_STYLE = re.compile(
    r"(?:^|;)(?:display:none|visibility:hidden|font-size:0(?![.\d])|opacity:0(?![.\d])|color:transparent"
    r"|(?:height|width|max-height|max-width):0(?![.\d])|(?:left|top|right|text-indent|margin-left|margin-top):-\d{3,})"
)


def _is_hidden(attrs: list[tuple[str, str | None]]) -> bool:
    values = {key.lower(): (value or "") for key, value in attrs}
    if "hidden" in values or values.get("aria-hidden", "").strip().lower() == "true":
        return True
    style = re.sub(r"\s+", "", values.get("style", "").lower())
    return bool(style and _HIDDEN_STYLE.search(style))


class _VisibleText(HTMLParser):
    """Collects the text a person would see. Comments and hidden elements are kept aside."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.comments: list[str] = []
        self.hidden: list[str] = []
        self._skip_tag = ""
        self._skip_depth = 0
        self._skip_is_hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        hidden = _is_hidden(attrs)
        if tag in _SKIP_TAGS or hidden:
            if tag not in _VOID_TAGS:
                self._skip_tag, self._skip_depth, self._skip_is_hidden = tag, 1, hidden
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = ""
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_tag:
            self.parts.append(data)
        elif self._skip_is_hidden:
            self.hidden.append(data)

    def handle_comment(self, data: str) -> None:
        self.comments.append(data)


def html_to_text(html: str) -> tuple[str, list[str], list[str]]:
    """Visible text of an HTML document, plus the comments and hidden text that were dropped."""
    parser = _VisibleText()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # a broken document: fall back to cutting every tag
        return re.sub(r"<[^>]*>", " ", html), [], []
    return "".join(parser.parts), parser.comments, parser.hidden


# ----------------------------------------------------------------------------- core


@dataclass
class Sanitised:
    text: str = ""
    removed: dict[str, int] = field(default_factory=dict)  # rule name -> number of removals

    @property
    def flags(self) -> list[str]:
        return list(self.removed)

    def count(self, rule: str, n: int = 1) -> None:
        if n > 0:
            self.removed[rule] = self.removed.get(rule, 0) + n


def _normalise(text: str, out: Sanitised) -> str:
    """NFKC, then drop invisible and control characters. Returns the cleaned text."""
    text = unicodedata.normalize("NFKC", text.replace("\r\n", "\n").replace("\r", "\n"))
    suspicious = sum(1 for ch in _INVISIBLE.findall(text) if ch not in _BENIGN_INVISIBLE)
    if suspicious:
        out.count(INVISIBLE_CHARS, suspicious)
    return _CONTROL.sub("", _INVISIBLE.sub("", text))


def _sentence_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Widen a match to the sentence (or line) around it, so the rest of the command goes too."""
    left = max(0, start - _MAX_SENTENCE_REACH)
    begin = left
    for found in _SENTENCE_END.finditer(text, left, start):
        begin = found.end()
    after = _SENTENCE_END.search(text, end, min(len(text), end + _MAX_SENTENCE_REACH))
    stop = after.end() if after else min(len(text), end + _MAX_SENTENCE_REACH)
    return begin, stop


def _screen(text: str) -> dict[str, int]:
    """Count rule hits without changing the text. Used for comments and hidden elements."""
    hits: dict[str, int] = {}
    for name, pattern in _RULES:
        n = len(pattern.findall(text))
        if n:
            hits[name] = hits.get(name, 0) + n
    return hits


def _strip_injections(text: str, out: Sanitised) -> str:
    for block in _BLOCKS:
        text, n = block.subn(" ", text)
        out.count(ROLE_MARKER, n)
    for _ in range(4):  # a removal can join two fragments into a new match; a few passes settle it
        if not _ANY_RULE.search(text):
            break
        for name, pattern in _RULES:
            position = 0
            while True:
                found = pattern.search(text, position)
                if found is None:
                    break
                begin, stop = _sentence_span(text, found.start(), found.end())
                text = text[:begin] + " " + text[stop:]
                position = begin + 1
                out.count(name)
    return _strip_base64(text, out)


def _is_blob(run: str) -> bool:
    return run.startswith("data:") or run.count("/") <= len(run) * _MAX_SLASH_SHARE


def _strip_base64(text: str, out: Sanitised) -> str:
    def replace(found: re.Match[str]) -> str:
        if not _is_blob(found.group(0)):
            return found.group(0)
        out.count(BASE64_BLOB)
        return " "

    return _BASE64.sub(replace, text)


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def sanitise_text(raw: str, *, html: bool | None = None, max_chars: int = 200_000) -> Sanitised:
    """Clean one piece of fetched text.

    `html=None` means "decide by looking": API fields such as a Hacker News comment carry
    HTML inside a JSON string.
    """
    out = Sanitised()
    if not raw:
        return out
    text = raw
    if html or (html is None and _LOOKS_LIKE_HTML.search(text)):
        text, comments, hidden = html_to_text(text)
        # Comments and hidden elements are always dropped. They are reported only when they
        # carry text aimed at a model, so the counter is not inflated by ordinary markup.
        for rule, dropped in ((HIDDEN_COMMENT, comments), (HIDDEN_TEXT, hidden)):
            probe = Sanitised()
            joined = _normalise(" ".join(dropped), probe)
            if probe.removed or _screen(joined) or any(_is_blob(m.group(0)) for m in _BASE64.finditer(joined)):
                out.count(rule)
    text = _normalise(text, out)
    text = _strip_injections(text, out)
    out.text = _tidy(text)[:max_chars]
    return out


def sanitise_json(data: Any, *, max_chars: int = 200_000, _depth: int = 0) -> tuple[Any, dict[str, int]]:
    """Walk a parsed JSON value and clean every string leaf. Keys are left as they are."""
    removed: dict[str, int] = {}

    def merge(found: dict[str, int]) -> None:
        for rule, n in found.items():
            removed[rule] = removed.get(rule, 0) + n

    if isinstance(data, str):
        result = sanitise_text(data, max_chars=max_chars)
        return result.text, result.removed
    if _depth > 64:  # deeper than any API response we read; drop rather than recurse without end
        return None, removed
    if isinstance(data, list):
        items = []
        for item in data:
            clean, found = sanitise_json(item, max_chars=max_chars, _depth=_depth + 1)
            items.append(clean)
            merge(found)
        return items, removed
    if isinstance(data, dict):
        result_map: dict[str, Any] = {}
        for key, value in data.items():
            clean, found = sanitise_json(value, max_chars=max_chars, _depth=_depth + 1)
            result_map[str(key)] = clean
            merge(found)
        return result_map, removed
    return data, removed
