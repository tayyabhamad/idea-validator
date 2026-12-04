"""Ingestion: keys, merge, chunking, heuristics, and that running it again adds nothing."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from iv_kb import ingest
from iv_kb.config import KBConfig
from iv_kb.kb import KnowledgeBase

from ivcommon.schemas import IdeaCard, RawItem

LEDGERLY = ingest.card_id_for("ledgerly.app")
KUBECOST = ingest.card_id_for("github.com/acme/kubecost-lite")


def item(url: str, kind: str = "product", source: str = "hn", **extra: str) -> RawItem:
    return RawItem(source=source, external_id="x", title="Thing", url=url, kind=kind, extra=extra)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- keys


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        (item("https://www.Foo.dev/pricing?utm_source=hn"), "foo.dev"),  # homepage: the host
        (item("https://app.foo.dev/login"), "foo.dev"),  # app. is the same product
        (item("https://www.ycombinator.com/companies/foo", source="yc", website="https://foo.dev/"), "foo.dev"),
        (item("https://github.com/Owner/Repo/", source="github", homepage="https://foo.dev"), "github.com/owner/repo"),
        (item("https://github.com/owner/repo/blob/main/README.md"), "github.com/owner/repo"),
        (item("https://www.ycombinator.com/companies/foo", source="yc", website="https://github.com/o/r.git"),
         "github.com/o/r"),
        (item("https://news.ycombinator.com/item?id=77&ref=front"), "news.ycombinator.com/item?id=77"),
        (item("https://www.ycombinator.com/companies/foo/", source="yc"), "ycombinator.com/companies/foo"),
        (item("https://someone.github.io/project/"), "someone.github.io/project"),  # shared host: the URL
        (item("https://github.com/owner/repo/issues/9", kind="complaint"), "github.com/owner/repo/issues/9"),
        (item("https://foo.dev/blog/why", kind="complaint"), "foo.dev/blog/why"),
        (item("not a url"), ""),
        (item(""), ""),
    ],
)
def test_canonical_key(raw: RawItem, key: str, config: KBConfig) -> None:
    assert ingest.canonical_key(raw, config) == key


def test_card_id_is_first_8_hex_of_sha1_of_the_key() -> None:
    assert ingest.card_id_for("foo.dev") == "card_" + hashlib.sha1(b"foo.dev").hexdigest()[:8]


def test_point_id_is_a_stable_uuid5_of_the_evidence_id() -> None:
    point_id = ingest.point_id_for("card_ab12cd34#c0")
    assert uuid.UUID(point_id).version == 5
    assert point_id == ingest.point_id_for("card_ab12cd34#c0") != ingest.point_id_for("card_ab12cd34#c1")


# --------------------------------------------------------------------------- repeatability


def test_second_run_adds_nothing(kb: KnowledgeBase, items: list[RawItem]) -> None:
    assert kb.add_raw(items) == (6, 6)
    first = kb.ingest()
    assert (first.seen, first.added, first.merged, first.dropped) == (6, 4, 2, 0)
    before = (kb.stats().cards, kb.stats().chunks, kb.index.count())

    second = kb.ingest()
    assert (second.seen, second.added, second.merged, second.chunks) == (0, 0, 0, 0)
    assert kb.add_raw(items) == (6, 0)  # the scouts send the same items again: nothing is queued
    third = kb.ingest()
    assert (third.seen, third.added) == (0, 0)
    assert (kb.stats().cards, kb.stats().chunks, kb.index.count()) == before
    assert first.chunks == kb.stats().chunks == kb.index.count()


def test_a_changed_item_is_merged_into_its_own_card_not_added(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items)
    kb.ingest()
    changed = items[4].model_copy(update={"text": items[4].text + " Now with shared decks for study groups."})
    assert kb.add_raw([changed]) == (1, 1)
    run = kb.ingest()
    assert (run.seen, run.added, run.merged) == (1, 0, 1)
    card = kb.card(ingest.card_id_for("studypal.io"))
    assert card is not None and len(card.sources) == 1
    assert card.text == "Spaced repetition decks made from lecture slides.\n\nNow with shared decks for study groups."
    assert kb.stats().cards == 4


def test_every_run_is_recorded(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items)
    run = kb.ingest()
    kb.ingest()
    recorded = [stored for stored, _, _ in kb.repo.runs]  # type: ignore[attr-defined]
    assert recorded[0] == run and recorded[0].run_id.startswith("ing_")
    assert (recorded[1].seen, recorded[1].added) == (0, 0)
    assert kb.stats().last_ingestion_at is not None


def test_limit_bounds_one_run(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items)
    assert kb.ingest(limit=2).seen == 2
    assert kb.stats().pending_raw == 4
    assert kb.ingest().seen == 4


def test_items_without_a_title_or_url_are_dropped(kb: KnowledgeBase) -> None:
    kb.add_raw([
        RawItem(source="hn", external_id="a", title="Show HN: ", url="https://foo.dev"),
        RawItem(source="hn", external_id="b", title="Foo", url=""),
        RawItem(source="hn", external_id="c", title="Foo", url="https://foo.dev"),
    ])
    run = kb.ingest()
    assert (run.seen, run.added, run.dropped) == (3, 1, 2)
    assert kb.stats().pending_raw == 0


def test_seeing_an_unchanged_item_again_refreshes_the_card(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.repo.add_raw(items, datetime.now(UTC) - timedelta(days=30))
    kb.ingest()
    stale = kb.stats().newest_fetched_at
    kb.add_raw(items)  # fetched again today, nothing changed
    fresh = kb.stats().newest_fetched_at
    assert stale is not None and fresh is not None and fresh - stale > timedelta(days=29)
    assert kb.stats().pending_raw == 0


# --------------------------------------------------------------------------- merge


def test_one_product_on_two_platforms_becomes_one_card_with_two_sources(
    kb: KnowledgeBase, items: list[RawItem]
) -> None:
    kb.add_raw(items[:2])  # Show HN linking to ledgerly.app, and the YC company with the same website
    run = kb.ingest()
    assert (run.added, run.merged) == (1, 1)
    assert kb.stats().cards == 1
    card = kb.card(LEDGERLY)
    assert card is not None
    assert {(s.platform, s.external_id) for s in card.sources} == {("hn", "hn-1"), ("yc", "yc-ledgerly")}
    assert card.source == "hn" and card.name == "Ledgerly"
    assert card.published_at == date(2026, 1, 15)  # the earliest date is the launch
    assert "Stripe and QuickBooks" in card.text  # the second source added text
    assert card.signals == {"points": 120.0, "team_size": 4.0}
    assert kb.stats().multi_platform_cards == 1 and kb.stats().by_platform == {"hn": 1, "yc": 1}


def test_a_post_linking_to_a_repository_merges_with_the_repository(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items[2:4])
    kb.ingest()
    card = kb.card(KUBECOST)
    assert card is not None and [s.platform for s in card.sources] == ["github", "hn"]
    assert card.stage == "open_source" and "kubernetes" in card.niche_tags


def test_merge_does_not_repeat_text_the_card_already_has(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items[:1])
    kb.ingest()
    before = kb.card(LEDGERLY)
    repost = items[0].model_copy(update={"source": "producthunt", "external_id": "ph-9",
                                         "url": "https://ledgerly.app/launch"})
    kb.add_raw([repost])
    kb.ingest()
    after = kb.card(LEDGERLY)
    assert before is not None and after is not None
    assert after.text == before.text and len(after.sources) == 2


def test_items_shaped_like_the_scouts_send_them(kb: KnowledgeBase) -> None:
    """The scouts put the HN item page in `url` and the product link in `extra.website` (services/scouts)."""
    kb.add_raw([
        RawItem(source="hn", external_id="401", url="https://news.ycombinator.com/item?id=401",
                title="Show HN: Tallybird – usage-based billing for small SaaS", tags=["show_hn"],
                text="Metering and invoices in one Go binary.",
                extra={"post_type": "show_hn", "points": 88, "num_comments": 12, "repo": "tally/tallybird",
                       "website": "https://github.com/tally/tallybird"}),
        RawItem(source="github", external_id="tally/tallybird", url="https://github.com/tally/tallybird",
                title="tally/tallybird", text="Usage-based billing engine.", tags=["billing", "saas", "go"],
                extra={"repo": "tally/tallybird", "stars": 950, "website": "https://tallybird.dev",
                       "website_host": "tallybird.dev"}),
        RawItem(source="hn", external_id="402", url="https://news.ycombinator.com/item?id=402", kind="complaint",
                title="Ask HN: What do you use for billing?", tags=["hn_comment"],
                text="We could not find a billing tool that handles usage tiers without a week of glue code.",
                extra={"post_type": "comment", "story_id": "400", "phrase": "is there a tool"}),
    ])
    run = kb.ingest()
    assert (run.added, run.merged, run.dropped) == (2, 1, 0)
    card = kb.card(ingest.card_id_for("github.com/tally/tallybird"))
    assert card is not None and [s.platform for s in card.sources] == ["hn", "github"]
    assert card.url == "https://news.ycombinator.com/item?id=401" and card.stage == "launched"
    assert {"billing", "saas", "go", "fintech"} <= set(card.niche_tags) and "show-hn" not in card.niche_tags
    assert card.signals == {"points": 88.0, "num_comments": 12.0, "stars": 950.0}
    complaint = kb.card(ingest.card_id_for("news.ycombinator.com/item?id=402"))
    assert complaint is not None and complaint.kind == "complaint" and "hn-comment" not in complaint.niche_tags


def test_adds_something() -> None:
    assert ingest.adds_something("Invoices for freelancers.", "Integrates with Stripe and QuickBooks.")
    assert not ingest.adds_something("Invoices for freelancers. Integrates with Stripe.", "integrates  with stripe.")
    assert not ingest.adds_something("anything", "")


# --------------------------------------------------------------------------- chunks


def test_chunk_ids_keep_the_card_id(kb: KnowledgeBase, items: list[RawItem], config: KBConfig) -> None:
    kb.add_raw(items)
    kb.ingest()
    cards, total = kb.repo.list_cards(0, 100)
    assert total == 4
    for card in cards:
        chunks = ingest.chunk_card(card, config)
        assert [c.evidence_id for c in chunks] == [f"{card.id}#c{n}" for n in range(len(chunks))]
        assert all(c.card_id == card.id for c in chunks)
        assert set(kb.repo.get_chunks(c.evidence_id for c in chunks)) == {c.evidence_id for c in chunks}
        assert chunks[0].text.startswith(card.name)


def test_c0_is_name_summary_problem_and_windows_overlap(config: KBConfig) -> None:
    words = [f"w{n}" for n in range(330)]
    card = IdeaCard(id="card_00000001", name="Foo", summary="Invoices for freelancers", source="hn",
                    problem="Chasing payments is tedious.", url="https://foo.dev", text=" ".join(words))
    chunks = ingest.chunk_card(card, config)
    assert chunks[0].text == "Foo. Invoices for freelancers. Chasing payments is tedious."
    windows = [c.text.split() for c in chunks[1:]]
    assert [len(w) for w in windows] == [120, 120, 130]  # the 30-word tail joins the last window
    assert windows[0][-config.overlap_words :] == windows[1][: config.overlap_words]
    assert windows[0][0] == "w0" and windows[-1][-1] == "w329"


def test_a_one_line_description_is_not_chunked_twice(config: KBConfig) -> None:
    card = IdeaCard(id="card_00000002", name="acme/tool", summary="A fast invoicing tool.", source="github",
                    url="https://github.com/acme/tool", text="A fast invoicing tool.")
    assert [c.evidence_id for c in ingest.chunk_card(card, config)] == ["card_00000002#c0"]


def test_long_text_is_capped(config: KBConfig) -> None:
    card = IdeaCard(id="card_00000003", name="Foo", source="hn", url="https://foo.dev",
                    text=" ".join(["word"] * 5000))
    assert len(ingest.chunk_card(card, config)) == 1 + config.max_windows


def test_reindexing_removes_chunks_that_no_longer_exist(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items[:1])
    kb.ingest()
    card = kb.card(LEDGERLY)
    assert card is not None and kb.index.count() == 4
    kb.import_cards([("ledgerly.app", card.model_copy(update={"text": "Short now."}))])
    assert kb.index.count() == kb.stats().chunks == 2
    assert kb.lookup([f"{LEDGERLY}#c3"]).missing == [f"{LEDGERLY}#c3"]


# --------------------------------------------------------------------------- heuristics


def test_card_fields_are_filled_without_a_model(kb: KnowledgeBase, items: list[RawItem]) -> None:
    kb.add_raw(items)
    kb.ingest()
    ledgerly = kb.card(LEDGERLY)
    assert ledgerly is not None
    assert ledgerly.summary == "invoicing for freelancers who hate spreadsheets"
    assert ledgerly.problem == "Freelancers waste hours every month chasing late invoices by email."
    assert ledgerly.customer == "freelancers"
    assert ledgerly.stage == "launched" and "fintech" in ledgerly.niche_tags
    assert ledgerly.kind == "product" and ledgerly.url == "https://www.ledgerly.app/?utm_source=hn"

    studypal = kb.card(ingest.card_id_for("studypal.io"))
    assert studypal is not None
    assert (studypal.name, studypal.customer) == ("StudyPal", "medical students")
    assert "education" in studypal.niche_tags

    complaint = kb.card(ingest.card_id_for("news.ycombinator.com/item?id=4242"))
    assert complaint is not None and complaint.kind == "complaint"
    assert complaint.name == "Why is chasing late invoices still so painful?"
    assert "wastes a day a month" in complaint.problem


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Launch HN: Foo (YC W25) – AI bookkeeping for dentists", ("Foo", "AI bookkeeping for dentists")),
        ("Show HN: Foo: a tiny database", ("Foo", "a tiny database")),
        ("owner/repo", ("owner/repo", "")),
        ("Tell HN: Bar | notes that link themselves", ("Bar", "notes that link themselves")),
    ],
)
def test_split_title(title: str, expected: tuple[str, str]) -> None:
    assert ingest.split_title(title) == expected


def test_stage_and_text_cleaning() -> None:
    yc = RawItem(source="yc", external_id="1", title="Foo", url="https://foo.dev", extra={"status": "Acquired"})
    assert ingest.stage_of(yc) == "acquired"
    assert ingest.stage_of(yc.model_copy(update={"extra": {}})) == "funded"
    assert ingest.clean_text("Hello&nbsp;<b>world</b><p>Second &amp; last") == "Hello world\n\nSecond & last"
