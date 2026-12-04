-- Postgres schema `kb` (architecture section 6). Run at every start-up: every statement is idempotent.
CREATE SCHEMA IF NOT EXISTS kb;

CREATE TABLE IF NOT EXISTS kb.cards (
    id            text PRIMARY KEY,                -- card_<first 8 hex of sha1(canonical_key)>
    canonical_key text NOT NULL,
    name          text NOT NULL,
    summary       text NOT NULL DEFAULT '',
    problem       text NOT NULL DEFAULT '',
    customer      text NOT NULL DEFAULT '',
    niche_tags    jsonb NOT NULL DEFAULT '[]'::jsonb,
    stage         text NOT NULL DEFAULT 'unknown',
    funding_usd   double precision,
    source        text NOT NULL,
    url           text NOT NULL,
    published_at  date,
    fetched_at    timestamptz,
    text          text NOT NULL DEFAULT '',
    kind          text NOT NULL DEFAULT 'product',
    niche_id      text,
    signals       jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cards_kind_idx ON kb.cards (kind);
CREATE INDEX IF NOT EXISTS cards_source_idx ON kb.cards (source);
CREATE INDEX IF NOT EXISTS cards_key_idx ON kb.cards (canonical_key);

CREATE TABLE IF NOT EXISTS kb.card_sources (
    card_id     text NOT NULL REFERENCES kb.cards (id) ON DELETE CASCADE,
    platform    text NOT NULL,
    url         text NOT NULL,
    external_id text,
    fetched_at  timestamptz,
    PRIMARY KEY (card_id, platform, url)
);

CREATE TABLE IF NOT EXISTS kb.chunks (
    evidence_id text PRIMARY KEY,                  -- <card_id>#c<n>
    card_id     text NOT NULL REFERENCES kb.cards (id) ON DELETE CASCADE,
    n           integer NOT NULL,
    text        text NOT NULL,
    UNIQUE (card_id, n)
);

CREATE TABLE IF NOT EXISTS kb.raw_items (
    source       text NOT NULL,
    external_id  text NOT NULL,
    item         jsonb NOT NULL,                   -- the RawItem as the scout sent it
    fingerprint  text NOT NULL,
    fetched_at   timestamptz NOT NULL,
    status       text NOT NULL DEFAULT 'pending',  -- pending, added, merged, dropped
    card_id      text,
    seq          bigserial,
    processed_at timestamptz,
    PRIMARY KEY (source, external_id)
);
CREATE INDEX IF NOT EXISTS raw_items_pending_idx ON kb.raw_items (seq) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS kb.ingestion_runs (
    run_id      text PRIMARY KEY,
    source      text NOT NULL DEFAULT 'all',
    seen        integer NOT NULL DEFAULT 0,
    added       integer NOT NULL DEFAULT 0,
    merged      integer NOT NULL DEFAULT 0,
    dropped     integer NOT NULL DEFAULT 0,
    chunks      integer NOT NULL DEFAULT 0,
    started_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL
);
