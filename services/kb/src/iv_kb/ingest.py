"""Ingestion (M6i): pending raw items become cards, chunks and vectors.

Repeatable by construction: the card id is a hash of the canonical key, the vector point id is
a UUIDv5 of the evidence id, and a raw item is processed once. A raw item whose key already has
a card is merged into it, which is what gives one idea sources on several platforms.
No model is called here; the card fields are filled by the heuristics below.
"""

from __future__ import annotations

import hashlib
import html
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from ivcommon.schemas import CardSource, IdeaCard, IngestionRun, RawItem

from .config import KBConfig
from .interfaces import Chunk, Embedder, Point, Repository, StoredRaw, VectorIndex

CARD_BATCH = 64  # cards chunked, embedded and written per step

_HN_PREFIX = re.compile(r"^\s*(?:show|launch|ask|tell)\s+hn\s*:\s*", re.I)
_YC_BATCH = re.compile(r"\s*\((?:YC\s+)?[WSFX]\d{2}\)", re.I)
_TITLE_SPLIT = re.compile(r"\s+[–—|-]\s+|:\s+")
_TAG = re.compile(r"<[^>]+>")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z0-9][a-z0-9+#.-]*")
_PROBLEM = re.compile(
    r"\b(problem|pain|painful|struggl\w*|frustrat\w*|tired of|hard to|difficult|annoy\w*|wast\w+|"
    r"manual(?:ly)?|time-consuming|tedious|error-prone|expensive|too slow|no (?:good|easy|simple) way|"
    r"couldn'?t find|can'?t find|lack of|lacks|missing|hate|broken|clunky|overkill)\b",
    re.I,
)
_CUSTOMER = re.compile(
    r"\bfor\s+([A-Za-z][\w/&'-]*(?:\s+[A-Za-z][\w/&'-]*){0,3}?)(?=\s+(?:who|that|to|so|with|and|by|in|on|at)\b|[.,;:!?)]|$)"
)
_CUSTOMER_STOP = {"a", "an", "the", "you", "your", "it", "this", "that", "free", "now", "example", "instance",
                  "everyone", "me", "us", "all", "more", "each", "any", "every", "people"}
_GITHUB_NOT_OWNER = {"orgs", "topics", "sponsors", "features", "marketplace", "about", "collections",
                     "trending", "search", "apps", "settings", "login", "pricing", "enterprise"}
_NUMERIC_SIGNALS = ("points", "score", "stars", "forks", "comments", "num_comments", "votes", "upvotes",
                    "team_size", "watchers", "open_issues", "answers", "views", "reactions")


# --------------------------------------------------------------------------- keys and ids


def _split(url: str) -> Any:
    url = url.strip()
    return urlsplit(url if "://" in url else f"https://{url}")


def base_host(url: str, config: KBConfig) -> str:
    """Lower-case host without the subdomains that do not change which product it is."""
    try:
        host = (_split(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    labels = host.split(".")
    while len(labels) > 2 and labels[0] in config.strip_subdomains:
        labels = labels[1:]
    return ".".join(labels) if len(labels) >= 2 else ""


def is_shared_host(host: str, config: KBConfig) -> bool:
    return any(host == shared or host.endswith("." + shared) for shared in config.shared_hosts)


def github_repo(url: str) -> str | None:
    """`github.com/owner/repo` when the URL points into a repository."""
    try:
        parts = _split(url)
    except ValueError:
        return None
    if (parts.hostname or "").lower() not in ("github.com", "www.github.com"):
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) < 2 or segments[0].lower() in _GITHUB_NOT_OWNER:
        return None
    return f"github.com/{segments[0].lower()}/{segments[1].lower().removesuffix('.git')}"


def normalise_url(url: str, config: KBConfig) -> str:
    """Host and path without scheme, `www.`, trailing slash, fragment or tracking parameters."""
    try:
        parts = _split(url)
    except ValueError:
        return ""
    host = (parts.hostname or "").lower().rstrip(".").removeprefix("www.")
    if "." not in host:
        return ""
    query = "&".join(
        f"{key}={value}"
        for key, value in sorted(parse_qsl(parts.query))
        if key.lower() not in config.tracking_params and not key.lower().startswith("utm_")
    )
    return host + re.sub(r"/+$", "", parts.path) + (f"?{query}" if query else "")


def canonical_key(item: RawItem, config: KBConfig) -> str:
    """The identity of the thing a raw item is about. Empty when the item has no usable URL.

    Products: `github.com/owner/repo` for repositories, the website host when there is a homepage,
    otherwise the normalised URL. Complaints are always keyed by their own normalised URL.
    """
    if item.kind != "product":
        return normalise_url(item.url, config)
    homepage = next(
        (str(item.extra[name]).strip() for name in config.homepage_fields
         if isinstance(item.extra.get(name), str) and str(item.extra[name]).strip()),
        "",
    )
    repo = github_repo(item.url) or (github_repo(homepage) if homepage else None)
    if repo:
        return repo
    target = homepage or item.url
    host = base_host(target, config)
    if host and not is_shared_host(host, config):
        return host
    return normalise_url(target, config) or normalise_url(item.url, config)


def card_id_for(key: str) -> str:
    return "card_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def evidence_id_for(card_id: str, n: int) -> str:
    return f"{card_id}#c{n}"


def point_id_for(evidence_id: str) -> str:
    """UUIDv5 of the evidence id, so indexing the same chunk again overwrites it."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"iv-kb:{evidence_id}"))


# --------------------------------------------------------------------------- heuristics


def clean_text(text: str) -> str:
    """Raw text as plain text: no tags, no entities, single spaces. Paragraph breaks are kept."""
    text = html.unescape(_TAG.sub(" ", text.replace("<p>", "\n\n")))
    paragraphs = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text)]
    return "\n\n".join(part for part in paragraphs if part)


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:- ") + "..."


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(" ".join(text.split())) if s.strip()]


def split_title(title: str, kind: str = "product") -> tuple[str, str]:
    """`Show HN: Foo – invoices for freelancers` becomes (`Foo`, `invoices for freelancers`)."""
    cleaned = " ".join(_YC_BATCH.sub("", _HN_PREFIX.sub("", html.unescape(title))).split()).strip(" -–—|:")
    if kind != "product":
        return _clip(cleaned, 160), ""
    parts = _TITLE_SPLIT.split(cleaned, maxsplit=1)
    if len(parts) == 2 and 0 < len(parts[0]) <= 60 and parts[1].strip():
        return parts[0].strip(), _clip(parts[1], 240)
    return _clip(cleaned, 120), ""


def find_problem(text: str) -> str:
    return next((_clip(s, 300) for s in _sentences(text)[:12] if _PROBLEM.search(s)), "")


def find_customer(text: str) -> str:
    """The audience named after `for`: `invoicing for freelancers who ...` gives `freelancers`."""
    for match in _CUSTOMER.finditer(text):
        words = match.group(1).strip().lower().split()
        if words and words[0] not in _CUSTOMER_STOP and not words[0].endswith("ing") and len(" ".join(words)) > 2:
            return " ".join(words)
    return ""


def _tag(tag: str) -> str:
    return re.sub(r"[^a-z0-9+#.]+", "-", tag.lower()).strip("-")


def niche_tags(tags: Sequence[str], text: str, config: KBConfig) -> list[str]:
    """The scout's topic tags plus every lexicon tag whose terms appear in the text."""
    ignored = {_tag(tag) for tag in config.ignore_tags}
    found = [tag for tag in map(_tag, tags) if tag not in ignored]
    lowered = text.lower()
    for tag, terms in config.niche_lexicon.items():
        if any(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lowered) for term in terms):
            found.append(tag)
    return list(dict.fromkeys(tag for tag in found if tag))[: config.max_tags]


def stage_of(item: RawItem) -> str:
    extra = item.extra
    status = str(extra.get("status") or "").strip().lower()
    if status in ("inactive", "dead", "acquired", "public", "archived"):
        return status
    if extra.get("archived") is True:
        return "archived"
    if isinstance(extra.get("stage"), str) and extra["stage"].strip():
        return re.sub(r"\s+", "_", extra["stage"].strip().lower())
    if item.kind != "product":
        return "unknown"
    source = item.source.lower()
    if source in ("yc", "ycombinator"):
        return "funded"
    if source == "github" or github_repo(item.url):
        return "open_source"
    launch_post = extra.get("post_type") in ("show_hn", "launch_hn") or re.match(r"\s*(show|launch)\s+hn", item.title, re.I)
    if source in ("producthunt", "ph") or launch_post:
        return "launched"
    return "unknown"


def _signals(extra: dict[str, Any]) -> dict[str, float]:
    return {
        name: float(extra[name])
        for name in _NUMERIC_SIGNALS
        if isinstance(extra.get(name), int | float) and not isinstance(extra.get(name), bool)
    }


def _funding(extra: dict[str, Any]) -> float | None:
    value = extra.get("funding_usd")
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def card_from_raw(item: RawItem, key: str, fetched_at: datetime, config: KBConfig) -> IdeaCard:
    name, tagline = split_title(item.title, item.kind)
    text = clean_text(item.text)[: config.max_text_chars]
    one_liner = next(
        (str(item.extra[f]).strip() for f in ("one_liner", "tagline", "description")
         if isinstance(item.extra.get(f), str) and str(item.extra[f]).strip()),
        "",
    )
    sentences = _sentences(text)
    summary = tagline or _clip(one_liner, 240) or (_clip(sentences[0], 240) if sentences else "")
    problem = find_problem(text) or (name if item.kind == "complaint" else "")
    return IdeaCard(
        id=card_id_for(key),
        name=name,
        summary=summary,
        problem=problem,
        customer=find_customer(f"{summary}. {' '.join(sentences[:4])}"),
        niche_tags=niche_tags(item.tags, f"{name}. {summary}. {text}", config),
        stage=stage_of(item),
        funding_usd=_funding(item.extra),
        source=item.source,
        url=item.url.strip(),
        published_at=item.published_at,
        fetched_at=fetched_at,
        text=text,
        kind=item.kind,
        sources=[CardSource(platform=item.source, url=item.url.strip(), fetched_at=fetched_at,
                            external_id=item.external_id)],
        signals=_signals(item.extra),
    )


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def adds_something(existing: str, new: str) -> bool:
    """True when `new` holds text the card does not have yet (not a repeat or a near copy)."""
    new_tokens = _tokens(new)
    if not new_tokens or " ".join(new.split()).lower() in " ".join(existing.split()).lower():
        return False
    return len(new_tokens - _tokens(existing)) / len(new_tokens) > 0.2


def merge_card(card: IdeaCard, item: RawItem, fetched_at: datetime, config: KBConfig) -> IdeaCard:
    """Fold a raw item into the card that already holds its key. Returns the updated copy."""
    fresh = card_from_raw(item, "merge", fetched_at, config)
    merged = card.model_copy(deep=True)
    if not any(s.platform == item.source and s.url == fresh.url for s in merged.sources):
        merged.sources.append(fresh.sources[0])
    have = f"{merged.name}. {merged.summary}. {merged.text}"
    have_flat = " ".join(have.split()).lower()
    # Only the sentences the card does not hold yet, so an edited repost does not repeat the old text.
    block = " ".join(
        sentence
        for sentence in _sentences(f"{fresh.summary}. {fresh.text}" if fresh.summary not in fresh.text else fresh.text)
        if sentence.lower().rstrip(".") not in have_flat
    )
    if adds_something(have, block):
        merged.text = "\n\n".join(part for part in (merged.text, block) if part)[: config.max_text_chars]
    merged.summary = merged.summary or fresh.summary
    merged.problem = merged.problem or fresh.problem
    merged.customer = merged.customer or fresh.customer
    merged.niche_tags = list(dict.fromkeys([*merged.niche_tags, *fresh.niche_tags]))[: config.max_tags]
    if merged.stage == "unknown":
        merged.stage = fresh.stage
    if merged.funding_usd is None:
        merged.funding_usd = fresh.funding_usd
    dates = [d for d in (merged.published_at, fresh.published_at) if d is not None]
    merged.published_at = min(dates) if dates else None  # the launch counts once, at its earliest date
    merged.fetched_at = max(t for t in (merged.fetched_at, fetched_at) if t is not None)
    merged.signals = {**fresh.signals, **{k: max(v, fresh.signals.get(k, v)) for k, v in merged.signals.items()}}
    return merged


# --------------------------------------------------------------------------- chunks and vectors


def chunk_card(card: IdeaCard, config: KBConfig) -> list[Chunk]:
    """c0 is name + summary + problem; c1.. are overlapping word windows of the text."""
    head = ". ".join(part.strip().rstrip(".") for part in (card.name, card.summary, card.problem) if part.strip())
    texts = [head + "."]
    words = card.text.split()
    start = 0
    if " ".join(words).lower().rstrip(".") in head.lower():
        words = []  # the text is already in c0 (a one-line description)
    while start < len(words) and len(texts) <= config.max_windows:
        end = start + config.window_words
        if len(words) - end < config.window_words // 3:
            end = len(words)  # a short tail joins this window instead of becoming a tiny chunk
        texts.append(" ".join(words[start:end]))
        start = end - config.overlap_words if end < len(words) else len(words)
    return [Chunk(evidence_id_for(card.id, n), card.id, n, text) for n, text in enumerate(texts)]


def passage_text(card_name: str, chunk: Chunk) -> str:
    """What is embedded and reranked: windows carry the card name so they keep their subject."""
    return chunk.text if chunk.n == 0 else f"{card_name}: {chunk.text}"


def platforms_of(card: IdeaCard) -> list[str]:
    return list(dict.fromkeys([card.source, *(s.platform for s in card.sources)]))


def published_ts(day: date | None) -> int | None:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) if day else None


def payload_for(card: IdeaCard, chunk: Chunk) -> dict[str, Any]:
    return {
        "card_id": card.id,
        "evidence_id": chunk.evidence_id,
        "source": platforms_of(card),  # every platform the card was seen on, so a source filter finds it
        "kind": card.kind,
        "niche_id": card.niche_id,
        "published_ts": published_ts(card.published_at),
    }


def index_cards(
    repo: Repository, index: VectorIndex, embedder: Embedder, config: KBConfig, cards: Sequence[IdeaCard]
) -> int:
    """(Re)build chunks and vectors for the given cards. Returns the number of chunks written."""
    written = 0
    for start in range(0, len(cards), CARD_BATCH):
        batch = cards[start : start + CARD_BATCH]
        chunked = [(card, chunk) for card in batch for chunk in chunk_card(card, config)]
        texts = [passage_text(card.name, chunk) for card, chunk in chunked]
        embeddings = [
            embedding
            for offset in range(0, len(texts), config.embed_batch)
            for embedding in embedder.embed_documents(texts[offset : offset + config.embed_batch])
        ]
        index.upsert([
            Point(chunk.evidence_id, card.id, embedding, payload_for(card, chunk))
            for (card, chunk), embedding in zip(chunked, embeddings, strict=True)
        ])
        stale: list[str] = []
        for card in batch:
            stale += repo.replace_chunks(card.id, [chunk for owner, chunk in chunked if owner.id == card.id])
        if stale:
            index.delete(stale)
        written += len(chunked)
    return written


# --------------------------------------------------------------------------- the run


def run_ingestion(
    repo: Repository, index: VectorIndex, embedder: Embedder, config: KBConfig, limit: int | None = None
) -> IngestionRun:
    """Turn up to `limit` pending raw items into cards. Safe to run again at any point."""
    started = datetime.now(UTC)
    pending: list[StoredRaw] = repo.pending_raw(limit or config.batch_limit)
    run = IngestionRun(run_id=f"ing_{started:%Y%m%dT%H%M%S}_{uuid.uuid4().hex[:6]}", seen=len(pending))
    changed: dict[str, tuple[IdeaCard, str]] = {}
    outcomes: list[tuple[StoredRaw, str, str | None]] = []
    for raw in pending:
        key = canonical_key(raw.item, config)
        if not key or not split_title(raw.item.title, raw.item.kind)[0]:
            run.dropped += 1
            outcomes.append((raw, "dropped", None))
            continue
        card_id = card_id_for(key)
        existing = changed[card_id][0] if card_id in changed else repo.get_cards([card_id]).get(card_id)
        if existing is None:
            changed[card_id] = (card_from_raw(raw.item, key, raw.fetched_at, config), key)
            run.added += 1
            outcomes.append((raw, "added", card_id))
        else:
            merged = merge_card(existing, raw.item, raw.fetched_at, config)
            if merged != existing:
                changed[card_id] = (merged, key)
            run.merged += 1
            outcomes.append((raw, "merged", card_id))
    for card, key in changed.values():
        repo.upsert_card(card, key)
    run.chunks = index_cards(repo, index, embedder, config, [card for card, _ in changed.values()])
    # Raw items are marked last: a crash before this line repeats the batch, and repeating is a no-op merge.
    for raw, status, target in outcomes:
        repo.mark_raw(raw.item.source, raw.item.external_id, status, target)
    repo.add_run(run, started, datetime.now(UTC))
    return run
