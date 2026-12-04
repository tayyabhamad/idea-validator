"""The input rail for user text and the budget guard. Plain code, no model."""

from __future__ import annotations

import re
import unicodedata

from prometheus_client import Counter

from ivcommon.schemas import BudgetGuardRequest, BudgetGuardResponse, InputGuardRequest, InputGuardResponse

from .config import CriticConfig

INPUTS = Counter("iv_critic_inputs_total", "User inputs seen by the input rail", ["kind", "outcome"])
INJECTIONS = Counter("iv_critic_injections_flagged_total", "Instruction-style phrases neutralised in user input", ["rule"])
BUDGET_DECISIONS = Counter("iv_critic_budget_decisions_total", "Budget guard decisions", ["decision"])

# Control characters (tab and newline are kept), zero-width and bidirectional marks, Unicode tag characters.
_CONTROL = re.compile(
    "[\u0000-\u0008\u000b-\u001f\u007f-\u009f­​-‏‪-‮⁠-⁤﻿\U000e0000-\U000e007f]"
)
_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_WORD = re.compile(r"[^\W\d_]+")
_CONSONANT_RUN = re.compile(r"[bcdfghjklmnpqrstvwxz]{6,}")
_STUCK_KEY = re.compile(r"(.)\1{3,}")


def clean(text: str) -> tuple[str, bool]:
    """Normalised text without control or invisible characters, and whether any were removed."""
    normalised = unicodedata.normalize("NFKC", text.replace("\r\n", "\n").replace("\r", "\n"))
    stripped = _CONTROL.sub("", normalised)
    return stripped, stripped != normalised


def tidy(text: str) -> str:
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def _looks_like_word(word: str, max_chars: int) -> bool:
    if len(word) > max_chars or _STUCK_KEY.search(word):
        return False
    if not word.isascii():
        return True  # the vowel test below only knows the Latin alphabet
    lower = word.lower()
    if len(lower) >= 3 and not any(letter in "aeiouy" for letter in lower):
        return False
    return not _CONSONANT_RUN.search(lower)


def nonsense_reason(text: str, min_words: int, cfg: CriticConfig) -> str | None:
    """Why the text is not usable, or None if it reads like language."""
    visible = [char for char in text if not char.isspace()]
    words = _WORD.findall(text)
    if min_words == 0:  # an answer may be a number or a single word
        return None if any(char.isalnum() for char in visible) else "it has no letters or digits"
    if sum(char.isalpha() for char in visible) / len(visible) < cfg.min_letter_ratio:
        return "it is mostly digits or symbols"
    if len(words) < min_words:
        return f"it needs at least {min_words} words"
    wordlike = sum(_looks_like_word(word, cfg.max_word_chars) for word in words)
    if wordlike / len(words) < cfg.min_wordlike_ratio:
        return "it does not read as words"
    if len(words) >= 6 and len({word.lower() for word in words}) / len(words) < cfg.min_distinct_ratio:
        return "it repeats the same words"
    return None


def guard_input(request: InputGuardRequest, cfg: CriticConfig) -> InputGuardResponse:
    """Length limit, control characters out, instruction-style phrases neutralised, empty or nonsense refused."""
    limit = cfg.limits[request.kind]
    flags: list[str] = []

    def refuse(flag: str, reason: str) -> InputGuardResponse:
        INPUTS.labels(request.kind, "blocked").inc()
        return InputGuardResponse(allowed=False, flags=[*flags, flag], cleaned_text="", reason=reason)

    # The length limit comes first, so nothing below runs on an unbounded string.
    if len(request.text) > limit.max_chars * 2:
        return refuse("too_long", f"The {request.kind} is too long: at most {limit.max_chars} characters.")
    text, removed = clean(request.text)
    if removed:
        flags.append("control_chars_removed")

    for name, pattern in cfg.patterns:
        text, hits = pattern.subn(cfg.replacement, text)
        if hits:
            INJECTIONS.labels(name).inc(hits)
            if f"injection:{name}" not in flags:
                flags.append(f"injection:{name}")
    text = tidy(text)

    if len(text) > limit.max_chars:
        return refuse("too_long", f"The {request.kind} is too long: at most {limit.max_chars} characters.")
    flagged = any(flag.startswith("injection:") for flag in flags)
    remainder = tidy(text.replace(cfg.replacement, " "))  # what the user wrote, apart from what was neutralised
    if not remainder:
        return refuse("empty", f"The {request.kind} is empty.")
    if flagged and not any(char.isalnum() for char in remainder):
        return refuse("empty", f"Nothing is left of the {request.kind} once instructions aimed at the model are removed.")
    if len(remainder) < limit.min_chars:
        return refuse("too_short", f"The {request.kind} is too short: at least {limit.min_chars} characters.")
    problem = nonsense_reason(remainder, limit.min_words, cfg)
    if problem:
        return refuse("nonsense", f"The {request.kind} cannot be used: {problem}.")

    INPUTS.labels(request.kind, "flagged" if flagged else "allowed").inc()
    reason = "Instruction-style text aimed at the model was removed." if flagged else ""
    return InputGuardResponse(allowed=True, flags=flags, cleaned_text=text, reason=reason)


# --------------------------------------------------------------------------- budget guard


def usd(amount: float) -> str:
    """Dollars as a person reads them: $0.02, and $0.0040 rather than $0.00."""
    return f"${amount:.2f}" if amount == 0 or amount >= 0.01 else f"${amount:.4f}"


def guard_budget(request: BudgetGuardRequest) -> BudgetGuardResponse:
    """`allow` while spent plus estimate stays inside the caps. Otherwise `ask`: the user decides, never the system."""
    spent, caps = request.spent, request.spent.caps
    cost = max(0.0, request.estimate_cost_usd)
    pages = max(0, request.estimate_pages)
    action = request.action.replace("_", " ").strip().capitalize() or "This step"
    estimate = f"about {usd(cost)} and fetch {pages} page{'' if pages == 1 else 's'}"

    cost_cap, page_cap = caps.get("cost_usd"), caps.get("pages")
    if cost_cap is None or page_cap is None:
        why = "No spending limit is set for this run, so it needs your approval."
    else:
        over: list[str] = []
        if spent.cost_usd + cost > cost_cap + 1e-9:
            over.append(f"the cost budget ({usd(spent.cost_usd)} spent of {usd(cost_cap)})")
        if spent.pages + pages > page_cap:
            over.append(f"the page budget ({spent.pages} fetched of {int(page_cap)})")
        if not over and spent.exceeded:
            over.append(f"a budget that is already used up ({', '.join(spent.exceeded)})")
        if not over:
            BUDGET_DECISIONS.labels("allow").inc()
            return BudgetGuardResponse(decision="allow", message=f"{action} fits the budget: it would cost {estimate}.")
        why = f"That goes over {' and '.join(over)}."

    BUDGET_DECISIONS.labels("ask").inc()
    return BudgetGuardResponse(
        decision="ask",
        message=f"{action} would cost {estimate}. {why} Approve to continue, or decline to keep the evidence found so far.",
    )
