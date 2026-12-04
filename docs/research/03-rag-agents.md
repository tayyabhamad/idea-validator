# 03 - RAG, agents, streaming and observability: research notes

Research date: 2026-12-04. Read-only research; nothing was installed or changed.

How to read this file

- Every version number was read on 2026-12-04 from the package's own registry or repo (PyPI JSON API, GitHub releases, Docker Hub API, official docs). The URL follows each claim.
- "ESTIMATE" means a figure I derived myself, not a published number. "UNVERIFIED" means I could not confirm it against a primary source in this session. Both are collected again at the end.
- Docs pages were read through a fetch tool that summarises long pages; a few long pages were truncated, which is noted where it matters.

---

## 1. Vector store: Qdrant versus pgvector + Postgres full-text search

### 1.1 Qdrant - verified facts

Version and image

- Latest server release is v1.20.3 (1 Dec 2026). v1.20.2 was 16 Nov, v1.20.1 13 Nov, v1.20.0 22 Oct. v1.20.3 lists faster sparse-vector search and faster BM25 scans, plus security fixes for deeply nested filters. https://github.com/qdrant/qdrant/releases
- Docker image `qdrant/qdrant:v1.20.3`, 74.4 MB compressed for linux/amd64. A non-root variant `v1.20.3-unprivileged` exists at the same size. https://hub.docker.com/v2/repositories/qdrant/qdrant/tags?page_size=10&name=v1.20
- Ports: 6333 HTTP, 6334 gRPC, 6335 cluster p2p. Data directory inside the container is `/qdrant/storage`. https://qdrant.tech/documentation/installation/
- Python client `qdrant-client` 1.20.0, Python >= 3.10. Core deps: grpcio, httpx[http2], numpy, portalocker, protobuf, pydantic, urllib3. Optional extra `qdrant-client[fastembed]` pins `fastembed>=0.9,<0.10`. https://pypi.org/pypi/qdrant-client/json

Memory at this scale

- Official sizing formula for dense vectors: points x dimensions x bytes per dimension (4 bytes for float32). Payloads sit on disk by default and need no up-front RAM; payload indexes are held in RAM at roughly 2x the indexed field size. https://qdrant.tech/documentation/capacity-planning/
- Applied here: 20,000 chunks x 384 dims x 4 bytes = 30.7 MB of raw vectors (5,000 chunks = 7.7 MB). ESTIMATE from the formula above.
- Historical data point: Qdrant's own 2022 experiment needed about 1.2 GB to serve 1 million 100-dim vectors fully in RAM, and 135 MB with vectors and graph on disk. Old version, so indicative only. 20,000 vectors is 2 percent of that workload. https://qdrant.tech/articles/memory-consumption/
- Whole-process footprint for this project: ESTIMATE 150 to 400 MB resident. Suggested pod resources: request 256Mi, limit 1Gi. The idle baseline of the Qdrant process itself is UNVERIFIED (no published figure found).

Native hybrid search

- The Query API (since v1.10.0) takes a list of `prefetch` sub-queries and then applies a main query to their combined results. Prefetches can be nested. Each prefetch limit must be at least the main `limit + offset`. https://qdrant.tech/documentation/concepts/hybrid-queries/
- Fusion methods: Reciprocal Rank Fusion (RRF; constant `k` configurable since v1.16.0, per-prefetch weights since v1.17.0) and Distribution-Based Score Fusion (DBSF, since v1.11.0). The docs recommend plain RRF as the default and weighted RRF only when there is an evaluation set to tune on. https://qdrant.tech/documentation/concepts/hybrid-queries/
- Formula queries (since v1.14.0) can wrap a fused prefetch to add, for example, a recency decay on top of the score. https://qdrant.tech/documentation/concepts/hybrid-queries/
- A dense vector and a sparse vector can live on the same point as named vectors in one collection. https://qdrant.tech/documentation/concepts/vectors/
- Sparse vectors use an exact inverted-index-like structure (no approximation), dot-product only. The IDF modifier (`modifier=models.Modifier.IDF`, since v1.10.0) makes the server apply inverse document frequency at query time, which is what turns term-frequency sparse vectors into BM25-style scoring. https://qdrant.tech/documentation/concepts/indexing/
- New in v1.20.0: BM25 scoring directly on a full-text payload index (`TextIndexParams(type=TEXT, scoring=True)`), queried with `models.TextQuery(text=...)` and usable as a prefetch next to a dense prefetch with RRF. No client-side sparse embedding is needed for this path. https://qdrant.tech/documentation/search/text-search/ and https://github.com/qdrant/qdrant/releases/tag/v1.20.0

Payload filtering (date, source, niche)

- Filters combine `must`, `should`, `must_not`. Conditions include exact match, match-any (an IN list), numeric range and datetime range in RFC 3339 format (since v1.8.0). https://qdrant.tech/documentation/concepts/filtering/
- Payload index types: keyword, integer, float, bool, geo, datetime, text, uuid. Filters are applied during HNSW traversal, but the extra filter-aware graph edges are only built if the payload indexes exist before the vector index is built, so create payload indexes right after creating the collection and before ingesting. https://qdrant.tech/documentation/concepts/indexing/
- The docs' hybrid example places the filter inside the prefetch. Put the same filter object in every prefetch. https://qdrant.tech/documentation/concepts/hybrid-queries/
- Chunk ids for citations: store `chunk_id` and `card_id` in the payload and request `with_payload=True`. https://qdrant.tech/documentation/search/text-search/

Persistence under a Kubernetes StatefulSet

- Qdrant needs block-level storage with a POSIX filesystem. Network filesystems such as NFS and object storage are not supported. The docs also warn that Docker/WSL on Windows with mounted folders is known to cause filesystem problems and data loss. https://qdrant.tech/documentation/installation/
- The official Helm chart (chart 1.20.3, appVersion v1.20.3) deploys a `StatefulSet` with a `volumeClaimTemplates` entry named `qdrant-storage` mounted at `/qdrant/storage`. Defaults: 1 replica, ReadWriteOnce, 10Gi, cluster-default storage class, no resource requests or limits, readiness probe on. Snapshots go to `/qdrant/snapshots`, which is an `emptyDir` unless `snapshotPersistence.enabled` is set. https://raw.githubusercontent.com/qdrant/qdrant-helm/main/charts/qdrant/values.yaml , https://raw.githubusercontent.com/qdrant/qdrant-helm/main/charts/qdrant/templates/statefulset.yaml , https://raw.githubusercontent.com/qdrant/qdrant-helm/main/charts/qdrant/Chart.yaml
- The Helm chart is community-supported and does not provide zero-downtime upgrades or automated backups. https://qdrant.tech/documentation/installation/
- Consequence for this project: one replica, one ReadWriteOnce PVC of 1 to 2 Gi. A pod restart re-attaches the same PVC, so the index survives. Keep the PVC on the cluster node's own filesystem (default storage class); never back it with a hostPath that points at a Windows-mounted folder.

### 1.2 pgvector + Postgres full-text search - verified facts

- pgvector v0.8.7. Docker image `pgvector/pgvector` with tags for Postgres 15 to 19 (for example `pg19-trixie`). Index types HNSW and IVFFlat. https://github.com/pgvector/pgvector (README: https://raw.githubusercontent.com/pgvector/pgvector/master/README.md)
- Hybrid search is not a built-in feature. The README says to combine vector search with Postgres full-text search yourself and merge with Reciprocal Rank Fusion or a cross-encoder. https://raw.githubusercontent.com/pgvector/pgvector/master/README.md
- With an HNSW index, WHERE filters are applied after the index scan, so selective filters can return too few rows. Iterative index scans (since 0.8.0, `hnsw.iterative_scan`) keep scanning until enough rows are found. https://raw.githubusercontent.com/pgvector/pgvector/master/README.md
- A `sparsevec` type exists (up to 16,000 non-zero elements stored, 1,000 for HNSW indexing). https://raw.githubusercontent.com/pgvector/pgvector/master/README.md
- Postgres full-text search: `to_tsvector`, `websearch_to_tsquery` (never raises a syntax error, so safe for raw user input), ranking with `ts_rank` (term frequency) or `ts_rank_cd` (cover density / proximity). The ranking functions use no global corpus information, so this is not BM25, and ranking has to read the tsvector of every matching row. PostgreSQL 19 is the current release. https://www.postgresql.org/docs/current/textsearch-controls.html

### 1.3 Comparison

| Aspect | Qdrant v1.20.3 | pgvector 0.8.7 + Postgres FTS |
|---|---|---|
| Extra pod | Yes: one StatefulSet, 74 MB image, ESTIMATE 150-400 MB RAM | No: reuses the existing Postgres pod |
| Matches the course diagram ("vector store" with its own volume) | Yes, one to one | No, needs a written justification for deviating |
| Hybrid query | One server-side call: prefetch dense + prefetch sparse, RRF or DBSF fusion | Hand-written SQL: two CTEs plus an RRF expression |
| Keyword scoring | BM25-style (term frequency in the sparse vector, IDF on the server) | `ts_rank` / `ts_rank_cd`, no global IDF |
| Filters | Payload filters applied during graph traversal; datetime range native | Plain WHERE, but post-filtering with HNSW; needs iterative scans |
| Consistency with card metadata | Two stores: cards in Postgres, chunks in Qdrant; needs idempotent upsert and a re-index job | One transaction |
| At 20,000 chunks | Both are far below any performance limit | Same |

### 1.4 Recommendation for question 1

Use Qdrant.

- It satisfies the diagram's separate vector store with its own persistent volume without any argument.
- Dense + keyword + fusion + filters run in a single server-side query, which keeps the knowledge-base service small and makes the hybrid stage easy to demonstrate and to ablate (dense only, keyword only, fused) in the evaluation.
- The keyword leg gets real IDF weighting; Postgres ranking does not.
- Cost: one more pod and a two-store consistency problem. Handle it by making Postgres the source of truth, using the chunk id as the Qdrant point key, and writing an idempotent "re-index card" job.

Keyword leg: use sparse vectors with the `Qdrant/bm25` model plus the IDF modifier (in Qdrant since v1.10, well documented). The v1.20 payload-index BM25 is simpler but was released six weeks ago; treat it as an optional simplification to try in a spike, not the baseline.

Sketch of the query (own composition from the verified API pieces above):

```python
from qdrant_client import models

flt = models.Filter(must=[
    models.FieldCondition(key="niche", match=models.MatchValue(value=niche)),
    models.FieldCondition(key="source", match=models.MatchAny(any=sources)),
    models.FieldCondition(key="published_at",
                          range=models.DatetimeRange(gte=date_from, lte=date_to)),
])
hits = client.query_points(
    collection_name="idea_chunks",
    prefetch=[
        models.Prefetch(query=dense_vec, using="dense", filter=flt, limit=40),
        models.Prefetch(query=models.SparseVector(indices=idx, values=vals),
                        using="bm25", filter=flt, limit=40),
    ],
    query=models.FusionQuery(fusion=models.Fusion.RRF),
    limit=30,              # candidates handed to the reranker
    with_payload=True,     # payload carries chunk_id and card_id
)
```

---

## 2. CPU embeddings and reranking without PyTorch

### 2.1 fastembed - verified facts

- Latest version 0.9.1 (24 Oct 2026); 0.9.0 was 7 Oct 2026, 0.8.1 22 Sep 2026. Python >= 3.10. https://pypi.org/pypi/fastembed/json
- Dependencies: numpy, onnxruntime, tokenizers, huggingface-hub, requests, tqdm, loguru, pillow, mmh3, py-rust-stemmers. No PyTorch and no transformers package. https://pypi.org/pypi/fastembed/json
- It runs models on ONNX Runtime and is designed to need neither PyTorch nor a GPU. https://github.com/qdrant/fastembed (README: https://raw.githubusercontent.com/qdrant/fastembed/main/README.md)
- onnxruntime 1.32.0 (13 Nov 2026); the CPython 3.12 manylinux x86_64 wheel is 27.8 MB. https://pypi.org/pypi/onnxruntime/1.32.0/json
- Imports: `from fastembed import TextEmbedding`, `from fastembed import SparseTextEmbedding`, `from fastembed.rerank.cross_encoder import TextCrossEncoder`; reranking is `encoder.rerank(query, documents)` and returns one score per document. https://raw.githubusercontent.com/qdrant/fastembed/main/README.md
- Model files are downloaded on first use into the directory given by the `FASTEMBED_CACHE_PATH` environment variable; the default is a `fastembed_cache` folder under the system temp directory. https://raw.githubusercontent.com/qdrant/fastembed/main/fastembed/common/utils.py
  - Consequence: in a container the default cache is lost on every restart. Download the three models at image build time (or mount a small volume) and set `FASTEMBED_CACHE_PATH`, so pods start without internet access to Hugging Face.

Dense text models (selection; full list at the source) https://qdrant.github.io/fastembed/examples/Supported_Models/

| Model | Dim | Size on disk | Notes |
|---|---|---|---|
| BAAI/bge-small-en-v1.5 | 384 | 0.067 GB | English, 512-token input, MIT; library default |
| snowflake/snowflake-arctic-embed-xs | 384 | 0.090 GB | English, 512 tokens, Apache-2.0 |
| sentence-transformers/all-MiniLM-L6-v2 | 384 | 0.090 GB | English, 256 tokens, Apache-2.0 |
| snowflake/snowflake-arctic-embed-s | 384 | 0.130 GB | English, 512 tokens |
| nomic-ai/nomic-embed-text-v1.5-Q | 768 | 0.130 GB | quantised |
| BAAI/bge-base-en-v1.5 | 768 | 0.210 GB | English, 512 tokens, MIT |
| sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 | 384 | 0.220 GB | multilingual |
| BAAI/bge-large-en-v1.5 | 1024 | 1.200 GB | too heavy here |

Sparse models https://qdrant.github.io/fastembed/examples/Supported_Models/

| Model | Size | Needs IDF on the server | Notes |
|---|---|---|---|
| Qdrant/bm25 | 0.010 GB | Yes | Classic BM25 term weights, no neural network |
| Qdrant/bm42-all-minilm-l6-v2-attentions | 0.090 GB | Yes | Attention-based weights |
| prithivida/Splade_PP_en_v1 | 0.532 GB | No | SPLADE++, learned expansion |

- `Qdrant/bm25` details: defaults k = 1.2, b = 0.75, avg_len = 256, English Snowball stemmer and stop words. Documents get BM25 term-frequency weights; `query_embed()` gives each unique query token weight 1.0. Token ids are a MurmurHash3 hash of the stemmed token. The class docstring says it is meant to be used with the IDF modifier on the Qdrant sparse index. https://raw.githubusercontent.com/qdrant/fastembed/main/fastembed/sparse/bm25.py

Cross-encoder rerankers https://qdrant.github.io/fastembed/examples/Supported_Models/

| Model | Size | License |
|---|---|---|
| Xenova/ms-marco-MiniLM-L-6-v2 | 0.08 GB | Apache-2.0 |
| Xenova/ms-marco-MiniLM-L-12-v2 | 0.12 GB | Apache-2.0 |
| jinaai/jina-reranker-v1-tiny-en | 0.13 GB | Apache-2.0 |
| jinaai/jina-reranker-v1-turbo-en | 0.15 GB | Apache-2.0 |
| BAAI/bge-reranker-base | 1.04 GB | MIT |
| jinaai/jina-reranker-v2-base-multilingual | 1.11 GB | CC-BY-NC-4.0 (non-commercial) |

Late-interaction models also exist (for example answerdotai/answerai-colbert-small-v1, 96-dim, 0.13 GB) but are not needed here. https://qdrant.github.io/fastembed/examples/Supported_Models/

### 2.2 Latency

- No published CPU latency or throughput numbers exist in the fastembed README or in Qdrant's fastembed article (both checked; they make only qualitative speed claims). https://raw.githubusercontent.com/qdrant/fastembed/main/README.md , https://qdrant.tech/articles/fastembed/
- Published reference for the reranker family (GPU, not CPU): MiniLM-L6-v2 scores NDCG@10 74.30 at 1,800 docs/s, MiniLM-L12-v2 scores 74.31 at 960 docs/s, measured on a V100 GPU. The 12-layer model is half the speed for no measurable quality gain. https://sbert.net/docs/cross_encoder/pretrained_models.html and https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2 (22.7M parameters, V100 note)

ESTIMATES for a laptop CPU with a 2-core pod limit (not from a published benchmark; measure in the cluster before quoting them):

| Operation | ESTIMATE |
|---|---|
| Embed one short query, bge-small-en-v1.5 | 5 to 25 ms |
| BM25 sparse vector for one query | under 1 ms (hashing and stemming only) |
| Rerank 20 to 30 candidates of about 200-300 tokens each, MiniLM-L-6 | 150 to 600 ms |
| Same with MiniLM-L-12 | roughly double |
| One-off indexing of 20,000 chunks (dense) | 2 to 10 minutes |
| Model load at pod start (from local cache) | 1 to 3 s |

Things that move these numbers: the pod CPU limit (ONNX threads above the limit get throttled), passage length (cross-encoder cost grows with tokens per pair), and batch size.

### 2.3 Lighter alternatives

- model2vec 0.12.0 (4 Dec 2026): static embeddings, models of about 8 to 30 MB, no ONNX Runtime needed; its own description claims large CPU speed-ups over the source model. Core deps: numpy, tokenizers, safetensors, huggingface-hub, jinja2, tqdm, model2vec-rs. Retrieval quality relative to bge-small is UNVERIFIED (no benchmark checked); expect lower. https://pypi.org/pypi/model2vec/json
- FlashRank 0.2.10: ONNX reranker with a 4 MB TinyBERT default and a 34 MB MiniLM-L-12 option, no torch. Last release was 6 Jan 2025, so it is effectively unmaintained; not recommended as a pinned dependency. https://pypi.org/pypi/FlashRank/json
- Lightest keyword path: Qdrant v1.20 payload-index BM25, which removes the sparse model from the service entirely. https://qdrant.tech/documentation/search/text-search/

### 2.4 Recommendation for question 2

fastembed 0.9.1 with three models, about 160 MB of model files in total:

- dense: `BAAI/bge-small-en-v1.5` (384-dim, 0.067 GB)
- sparse: `Qdrant/bm25` (0.010 GB) with the IDF modifier on the collection
- reranker: `Xenova/ms-marco-MiniLM-L-6-v2` (0.08 GB), reranking the top 30 fused candidates down to the 5 to 8 that go to the agent

---

## 3. Retrieval evaluation

### 3.1 Definitions

For one query, let R be the set of relevant items and let the system return a ranked list.

- Recall@k: the share of the relevant items that appear in the top k. `|top_k ∩ R| / |R|`. Some papers use "recall@k" for the yes/no variant "is any relevant item in the top k", which the TREC convention calls Success@k (also hit rate). State which one you report. https://ir-measur.es/en/latest/measures.html
- MRR (mean reciprocal rank): for each query take 1 / rank of the first relevant item (0 if none within the cut-off), then average over queries. It rewards putting a correct item first. Original reference: Kantor and Voorhees, TREC-5 Confusion Track, 2000. https://ir-measur.es/en/latest/measures.html
- nDCG@k (normalised discounted cumulative gain): add up the relevance grades of the top k results with a logarithmic discount by rank, then divide by the same sum for the ideal ordering, giving 0 to 1. It is the only one of the three that uses graded relevance. Original reference: Järvelin and Kekäläinen, 2002. https://scikit-learn.org/stable/modules/generated/sklearn.metrics.ndcg_score.html and https://ir-measur.es/en/latest/measures.html
  - Usual formula: DCG@k = sum over ranks i = 1..k of grade_i / log2(i + 1); nDCG@k = DCG@k / ideal DCG@k. The fetched pages describe the logarithmic discount but do not print the base-2 formula, so the exact formula is from the cited paper and UNVERIFIED against a page in this session.

### 3.2 Which metrics for a 20-query hand-written set

- Gate on Recall@k at card level, with k equal to the number of chunks actually handed to the agent after reranking (for example 8 or 10). It answers the question that matters for the product: did the evidence the agent needs reach the prompt.
- Track MRR@10 as the second number. It catches ranking and reranker regressions that Recall@k hides.
- Skip nDCG unless you write graded labels. With binary labels and one to three expected cards per query it adds little over Recall + MRR and is harder to explain.
- Granularity warning (own reasoning): with 20 queries and one expected card each, one query flipping changes Recall@k by 0.05. Set the gate at baseline minus one query (0.05), keep the pipeline deterministic (pinned model versions, frozen corpus, no LLM in the loop) and fail only below that.

### 3.3 Storage layout and pytest gate

```
eval/retrieval/
  corpus.jsonl     # frozen fixture: 200-500 cards incl. every expected card plus distractors
  golden.jsonl     # the >= 20 hand-written queries
  baseline.json    # committed numbers the gate compares against
```

`golden.jsonl`, one object per line:

```json
{"qid": "q01", "query": "tools for freelancers to chase late invoices",
 "filters": {"niche": "fintech", "source": null, "date_from": null, "date_to": null},
 "expected_card_ids": ["card_0142", "card_0977"],
 "note": "paraphrase, no keyword overlap with the card title"}
```

`baseline.json`:

```json
{"recall@10": 0.85, "mrr@10": 0.62, "tolerance": 0.05,
 "embedding_model": "BAAI/bge-small-en-v1.5", "reranker": "Xenova/ms-marco-MiniLM-L-6-v2",
 "corpus_sha256": "<hash of corpus.jsonl>"}
```

Gate design

- Expected ids are card ids, not chunk ids. Chunk ids change whenever chunking changes; card ids do not. Map each returned chunk to its card and de-duplicate while keeping order before scoring.
- A session-scoped pytest fixture indexes `corpus.jsonl` into an empty Qdrant (a service container in CI), then one test runs all queries, computes Recall@10 and MRR@10, prints a per-query table, and asserts `metric >= baseline - tolerance`.
- A second test asserts citation integrity: every returned chunk id exists and belongs to the returned card id.
- Mix query types in the 20: exact keyword, paraphrase, filter-dependent (date, source, niche) and at least two "nothing relevant" queries.
- Report an ablation (dense only, BM25 only, fused, fused + rerank) once; it justifies the hybrid design in the viva.
- The baseline file is changed only by a deliberate script run and reviewed in the pull request.
- The three metrics are about ten lines of Python each; no evaluation library is needed.

---

## 4. OpenRouter API

All items below were read from openrouter.ai/docs on 2026-12-04 unless marked.

Request shape

- `POST https://openrouter.ai/api/v1/chat/completions`, header `Authorization: Bearer <key>`, JSON body. Optional attribution headers `HTTP-Referer` and `X-OpenRouter-Title` (`X-Title` still accepted). https://openrouter.ai/docs/api-reference/overview
- Body fields: `messages` (role-based), `model`, `models` (OpenRouter-only fallback list), `response_format`, `provider` (routing preferences), `stream`, `max_tokens`, `temperature` (0 to 2), `tools`, `tool_choice`, `plugins`, `seed`, `user` and the usual sampling parameters. https://openrouter.ai/docs/api-reference/overview
- Response: `id`, `model` (the model that actually answered), `choices[]` with `message` and a normalised `finish_reason` (`stop`, `length`, `tool_calls`, `content_filter`, `error`; the provider's raw value is in `native_finish_reason`), and `usage`. https://openrouter.ai/docs/api-reference/overview

Structured outputs

- Send `response_format: {"type": "json_schema", "json_schema": {"name": ..., "strict": true, "schema": {...}}}`. https://openrouter.ai/docs/features/structured-outputs
- Support is per provider endpoint, not per model, and enforcement strength varies by provider even with `strict: true`. https://openrouter.ai/docs/features/structured-outputs
- To route only to providers that support every parameter in the request, set `provider: {"require_parameters": true}` (default is false). https://openrouter.ai/docs/features/provider-routing and https://openrouter.ai/docs/features/structured-outputs
- If no provider meets the routing requirements the request fails with 503. https://openrouter.ai/docs/api-reference/errors
- Optional "response healing" plugin (`plugins: [{"id": "response-healing"}]`) repairs malformed JSON (missing brackets, code fences, trailing commas). Non-streaming only, needs a JSON response format, and cannot repair output cut off by the token limit. https://openrouter.ai/docs/guides/features/plugins/response-healing
- Consequence: still validate every response locally (Pydantic) and treat a validation failure as a retryable error.

Usage and cost

- `usage` is included automatically in every response. The old `usage: {include: true}` and `stream_options: {include_usage: true}` are deprecated and have no effect. With streaming it arrives once, in the final chunk. https://openrouter.ai/docs/use-cases/usage-accounting and https://openrouter.ai/docs/api-reference/overview
- Fields: `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost`, `is_byok`, `prompt_tokens_details.cached_tokens`, `prompt_tokens_details.cache_write_tokens`, `completion_tokens_details.reasoning_tokens`, `cost_details.upstream_inference_cost`. https://openrouter.ai/docs/api-reference/overview
- `usage.cost` is documented as cost in credits. The FAQ states the base currency is US dollars and all pricing is in dollars. An explicit "1 credit = 1 USD" sentence was not found (UNVERIFIED wording, but the two statements together imply it). https://openrouter.ai/docs/faq
- `GET /api/v1/generation?id=<gen-id>` returns `total_cost` in USD, token counts (`tokens_prompt`, `tokens_completion`, plus provider-native counts), `latency` and `generation_time` in milliseconds, `provider_name`, `model` and `cache_discount`. https://openrouter.ai/docs/api/api-reference/generations/get-generation
- Latency: record wall-clock time around the HTTP call in your own client (that is what the user experiences); the generation endpoint is a cross-check.

Model fallbacks

- Pass `models`, an array of model ids in priority order. If the first returns an error, the next is tried. Triggers: context-length errors, moderation flags, rate limiting, downtime. https://openrouter.ai/docs/guides/routing/model-fallbacks
- Billing is for the model that actually ran; read `model` in the response to know which one. A `:free` model that falls back to a paid model is billed at the paid rate. https://openrouter.ai/docs/guides/routing/model-fallbacks
- With the OpenAI SDK, the primary goes in `model` and the list in `extra_body={"models": [...]}`. https://openrouter.ai/docs/guides/routing/model-fallbacks
- No documented limit on the length of `models` (UNVERIFIED either way).
- Separate from model fallback, provider-level fallback is on by default (`provider.allow_fallbacks: true`). https://openrouter.ai/docs/features/provider-routing
- Recording a fallback: compare the response `model` with the requested primary and increment a counter.

Errors worth handling

- Codes: 400 bad request, 401 bad key, 402 out of credits, 403 moderation or guardrail, 408 timeout, 429 rate limited (honour `Retry-After`), 502 model down or invalid response, 503 no provider matches. https://openrouter.ai/docs/api-reference/errors
- A failure during generation can arrive with HTTP 200 and a body that contains only an `error` object (or, when streaming, an error event with `finish_reason: "error"`). Always check for `error` even on 200. https://openrouter.ai/docs/api-reference/errors

Rate limits

- Paid models: no platform-level request cap. Upstream providers can still return 429, and Cloudflare blocks traffic far beyond reasonable use. https://openrouter.ai/docs/api-reference/limits
- Free variants (`:free`): 20 requests per minute; 50 per day with under 10 credits ever purchased, 1,000 per day with at least 10. https://openrouter.ai/docs/api-reference/limits
- A negative balance gives 402, including on free models. https://openrouter.ai/docs/api-reference/limits
- `GET https://openrouter.ai/api/v1/key` returns the key's limit, remaining limit, usage (daily, weekly, monthly) and free-tier status. https://openrouter.ai/docs/api-reference/limits
- Buying credits carries a 5.5 percent fee (0.80 USD minimum); there is no markup on inference prices. https://openrouter.ai/docs/faq

Live prices

- `GET https://openrouter.ai/api/v1/models` lists the catalogue without authentication. Each model has `id`, `canonical_slug`, `context_length`, `supported_parameters`, `top_provider` and `pricing`, where `pricing.prompt` and `pricing.completion` are strings in USD per token (optional `input_cache_read`, `input_cache_write`, `request`, `image`, `web_search`, `internal_reasoning`). Filter with `?supported_parameters=structured_outputs`. https://openrouter.ai/docs/api-reference/models/get-models
- Checked live on 2026-12-04 (no key sent): 470 models, 407 of them list `structured_outputs` in `supported_parameters`; a sample entry had `pricing.prompt = "0.00000006"` and `pricing.completion = "0.00000036"`. https://openrouter.ai/api/v1/models
- Cost formula for a pre-call budget check: `prompt_tokens x pricing.prompt + completion_tokens x pricing.completion`. Use `usage.cost` from the response as the recorded truth, because the fallback model or cache discounts change the real figure.
- Cache the models list in the LLM-client service (for example for one hour) rather than fetching per call.

Prompt caching

- Automatic, no configuration: OpenAI (prompts of at least 1,024 tokens), DeepSeek, Grok, Moonshot, Groq (Kimi K2 models) and Gemini 2.5+ implicit caching. https://openrouter.ai/docs/features/prompt-caching
- Not automatic: Anthropic Claude needs `cache_control` breakpoints (up to four; 5-minute default TTL, 1-hour optional; cache writes cost 1.25x or 2x, reads 0.1x), or one top-level `cache_control` field that places the breakpoint automatically. Gemini explicit caching and Alibaba Qwen also need breakpoints. https://openrouter.ai/docs/features/prompt-caching
- OpenRouter keeps follow-up requests on the same provider to keep the cache warm ("sticky routing"); setting `provider.order` manually disables that. Cache use shows up as `prompt_tokens_details.cached_tokens` and as `cache_discount`. https://openrouter.ai/docs/features/prompt-caching
- Consequence: caching depends on which model and provider served the call. Put the long, stable part of every prompt (system prompt, schema) first, and report cache hits from `cached_tokens` rather than assuming them.

Example request body (own composition from the verified fields):

```json
{
  "model": "<primary-model-id>",
  "models": ["<primary-model-id>", "<fallback-model-id>"],
  "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
  "response_format": {"type": "json_schema",
    "json_schema": {"name": "verdict", "strict": true,
      "schema": {"type": "object", "properties": {"...": {}}, "required": ["..."], "additionalProperties": false}}},
  "provider": {"require_parameters": true},
  "temperature": 0,
  "max_tokens": 1200
}
```

Both the primary and the fallback model must list `structured_outputs` in `supported_parameters`, otherwise the fallback cannot be used while `require_parameters` is true.

---

## 5. Orchestration: hand-written asyncio state machine versus LangGraph

### 5.1 LangGraph - verified facts

- Version 1.2.25 (1 Dec 2026), Python >= 3.10. Direct deps: langchain-core, langgraph-checkpoint, langgraph-prebuilt, langgraph-sdk, pydantic, xxhash. https://pypi.org/pypi/langgraph/1.2.25/json
- langchain-core 1.9.0 in turn requires httpx, jsonpatch, jsonpointer, langchain-protocol, langsmith, packaging, pydantic, pyyaml, tenacity, typing-extensions, uuid-utils, certifi. https://pypi.org/pypi/langchain-core/json
- Model: a `StateGraph` over a typed state; nodes are functions returning partial state updates; edges and conditional edges route; several outgoing edges (or the `Send` API for a runtime-sized fan-out) run in parallel in one "super-step"; reducers merge parallel updates. https://docs.langchain.com/oss/python/langgraph/graph-api
- Human in the loop: call `interrupt(payload)` inside a node (`from langgraph.types import interrupt`). It needs a checkpointer and a `thread_id`. Resume by invoking again with `Command(resume=value)`. On resume the node restarts from its first line, so anything before the interrupt must be idempotent. Compile-time `interrupt_before` / `interrupt_after` exist but the docs steer them towards debugging. https://docs.langchain.com/oss/python/langgraph/interrupts
- Checkpointing: a checkpoint is written at every super-step boundary. `get_state` and `get_state_history` read snapshots; invoking from an older checkpoint skips the nodes before it and re-runs the ones after it; `update_state` writes a new checkpoint. If one node of a parallel step fails, the outputs of the nodes that succeeded are kept and are not re-run on resume. Durability modes are `exit`, `async` and `sync`. https://docs.langchain.com/oss/python/langgraph/checkpointers
- Checkpointer packages: in-memory saver ships with LangGraph; `langgraph-checkpoint-sqlite`; `langgraph-checkpoint-postgres` 3.2.1 (14 Nov 2026; needs psycopg, psycopg-pool, orjson) with `PostgresSaver.from_conn_string(...)` and a one-time `setup()` that creates its tables. https://docs.langchain.com/oss/python/langgraph/persistence and https://pypi.org/pypi/langgraph-checkpoint-postgres/json
- Retries: `RetryPolicy` (defaults: 3 attempts, 0.5 s initial interval, backoff factor 2, max interval 128 s, jitter on) attached with `add_node(..., retry_policy=...)`. https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- Timeouts: `add_node(..., timeout=...)` or `TimeoutPolicy(run_timeout, idle_timeout)`; needs langgraph >= 1.2 and applies to async nodes only. https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- Node caching: `add_node(..., cache_policy=CachePolicy(ttl=...))` plus `compile(cache=InMemoryCache())` (a SQLite cache also exists). The default cache key is a hash of the node input via pickle. https://docs.langchain.com/oss/python/langgraph/graph-api-nodes
- Streaming: `stream` / `astream` with modes `values`, `updates`, `custom`, `messages`, `tasks`, `checkpoints`, `debug`; nodes emit their own progress events through `get_stream_writer()`. https://docs.langchain.com/oss/python/langgraph/streaming
- Testing guidance: build a fresh graph and in-memory checkpointer per test; run one node with `compiled_graph.nodes["name"].invoke(state)` (this bypasses the checkpointer); test a section by seeding state with `update_state(..., as_node=...)` and stopping with `interrupt_after`. The page says nothing about mocking model responses. https://docs.langchain.com/oss/python/langgraph/test

### 5.2 Hand-written asyncio - verified building blocks

- `asyncio.TaskGroup` (Python 3.11+): when one task fails, the remaining tasks are cancelled and the failures are raised together as an `ExceptionGroup`. `asyncio.gather(..., return_exceptions=True)` instead collects failures as results without cancelling siblings. `asyncio.timeout()` cancels the enclosed work and raises `TimeoutError`. https://docs.python.org/3.12/library/asyncio-task.html
- httpx 0.29.0 (Python >= 3.10) for the HTTP calls to agent containers. https://pypi.org/pypi/httpx/json
- tenacity 9.2.1 (Python >= 3.10) for retry with backoff, or a ten-line loop. https://pypi.org/pypi/tenacity/json
- respx 0.23.1 (8 Apr 2026; requires httpx >= 0.25) mocks httpx calls, which is how recorded agent or model responses are replayed in tests. https://pypi.org/pypi/respx/json

### 5.3 Comparison against the requirements

| Requirement | Hand-written asyncio | LangGraph 1.2.25 |
|---|---|---|
| Parallel agent calls | `gather(return_exceptions=True)` or `TaskGroup` | parallel edges / `Send` in one super-step |
| Retries, timeouts | tenacity + `asyncio.timeout` + httpx timeouts | `RetryPolicy`, `TimeoutPolicy` (>= 1.2, async only) |
| Stop at budget, ask for approval | persist run state `AWAITING_APPROVAL`; a resume endpoint continues | `interrupt()` + `Command(resume=...)`; needs a checkpointer; node restarts from its top |
| Re-run only steps whose inputs changed | store a hash of each step's inputs; skip when unchanged | `CachePolicy` (pickle hash of node input) or replay from a checkpoint |
| Trace of every decision | write one JSON line per transition (you control the schema) | checkpoints and stream events exist, but the required JSONL schema still has to be written |
| Durable state | one `run_steps` table in the existing Postgres | extra package and its own tables in Postgres |
| Live progress | publish each transition to Redis | `astream` modes + `get_stream_writer()`, then publish to Redis anyway |
| Unit tests with recorded responses | transition function is pure; HTTP replayed with respx | per-node `invoke`, fresh graph per test; no documented LLM-mocking pattern |
| New dependencies | none beyond httpx and tenacity | about a dozen transitive packages including langsmith |
| Viva | every line is yours; the transition table is the explanation | you must explain channels, reducers, super-steps and resume semantics you did not write |

### 5.4 Recommendation for question 5

Hand-written asyncio state machine.

Reasons

- Both workflows are fixed graphs with one approval gate, not open-ended agent loops. The framework's main value (dynamic graphs, built-in agent tooling) is not used.
- The agents and the model calls live in other containers; orchestrator steps are plain HTTP calls, so there is nothing LangChain-specific to integrate.
- The assignment grades a testable state machine. An explicit transition table with pure transition functions is easier to test and to defend than framework semantics such as "the node re-executes from the top after an interrupt".
- Dependency weight: zero new packages versus about a dozen.

Design to copy from LangGraph (these ideas are sound and verified above)

- Checkpoint after every step group, not only at the end.
- Keep the results of the parallel steps that succeeded when a sibling fails; retry only the failed one.
- Step cache keyed by a hash of the step's inputs plus prompt and model version.
- Approval as a persisted pause with an explicit resume command.

Minimal shape (own design):

```
states:  PENDING -> RUNNING -> (AWAITING_APPROVAL -> RUNNING)* -> SUCCEEDED | FAILED | CANCELLED
table run_steps(run_id, step, input_hash, status, attempt, output_json,
                tokens_in, tokens_out, cost_usd, latency_ms, started_at, ended_at)
loop:    next_steps = plan(run_state)            # pure function, unit-tested with no I/O
         if spent + estimate(next_steps) > budget: persist AWAITING_APPROVAL; emit event; return
         results = await gather(*[call_agent(s) for s in next_steps], return_exceptions=True)
         persist results; emit one trace line per step; repeat
```

Costs of this choice: persistence, resume, idempotency and cancellation handling are your own code and your own bugs. If time runs short, LangGraph 1.2.25 with `langgraph-checkpoint-postgres` 3.2.1 covers the same requirements; it is the fallback, not the plan.

---

## 6. Live progress: SSE, event transport, ingress

### 6.1 SSE from FastAPI

- FastAPI has native SSE since 0.135.0: `from fastapi.sse import EventSourceResponse, ServerSentEvent`; the path operation is an async generator with `response_class=EventSourceResponse`. `ServerSentEvent` has `data` (JSON-encoded), `raw_data`, `event`, `id`, `retry`, `comment`. https://fastapi.tiangolo.com/tutorial/server-sent-events/
- Out of the box it sends a keep-alive comment every 15 seconds when idle and sets `Cache-Control: no-cache` and `X-Accel-Buffering: no`. https://fastapi.tiangolo.com/tutorial/server-sent-events/
- Resumption is manual: the browser sends the last received `id` in the `Last-Event-ID` header on reconnect; the endpoint reads it as a header parameter and decides where to resume. https://fastapi.tiangolo.com/tutorial/server-sent-events/
- Current FastAPI is 0.165.1 (3 Dec 2026), Python >= 3.11, requires starlette >= 1.6.0. https://pypi.org/pypi/fastapi/0.165.1/json and https://pypi.org/pypi/fastapi/json
- sse-starlette 3.7.1 (22 Nov 2026), Python >= 3.11, requires starlette >= 0.49.1. Extras over the native class: configurable ping interval and ping message, `send_timeout` for hung clients, client-disconnect detection, graceful-shutdown hooks. https://pypi.org/pypi/sse-starlette/3.7.1/json
- Plain `StreamingResponse` works but you write the wire format, headers and pings yourself.
- Browser side: the stream must be `text/event-stream`; a line starting with a colon is a comment and can be used as a keep-alive; the browser reconnects automatically. Over HTTP/1.1 a browser allows only 6 open SSE connections per domain; over HTTP/2 the default is 100 streams. https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events

Recommendation: native `fastapi.sse` in the gateway (no extra dependency). Use sse-starlette only if `send_timeout` or shutdown hooks turn out to be needed. SSE rather than WebSocket: progress is one-way, and approval is an ordinary POST.

### 6.2 Orchestrator to gateway: Redis Pub/Sub versus Redis Streams

- Pub/Sub is at-most-once: a message is delivered to currently connected subscribers and is otherwise lost for good; the Redis docs point to Streams when stronger guarantees are needed. https://redis.io/docs/latest/develop/pubsub/
- Streams are an append-only log: `XADD` assigns monotonically increasing ids; `XREAD ... BLOCK` waits for new entries; reading from id `0` replays history, `$` means only new entries; `MAXLEN ~ N` caps the length. Several independent readers each see every entry without consumer groups; consumer groups are for splitting work between workers. https://redis.io/docs/latest/develop/data-types/streams/

Trade-off for late-joining clients

| | Pub/Sub | Streams |
|---|---|---|
| Client opens the page after the run started | sees nothing that happened before | replays from id 0 |
| Browser reconnects after a network blip | events during the gap are lost | resumes after `Last-Event-ID` |
| Gateway pod restarts | gap | resumes |
| Housekeeping | none | cap with `MAXLEN ~`, expire the key after the run ends |
| Complexity | lowest | slightly higher (track last id) |

Recommendation: Redis Streams, one stream per run (for example `run:<run_id>:events`). The orchestrator does `XADD ... MAXLEN ~ 2000`; the gateway does `XREAD BLOCK` starting from the client's `Last-Event-ID` or from `0`, and uses the stream entry id as the SSE `id`. That makes replay and reconnect the same code path. Postgres remains the durable trace; the stream is only the live feed.

- Redis server latest GA is 8.12.1. https://github.com/redis/redis/releases
- redis-py 8.2.0, Python >= 3.11, includes the asyncio client. https://pypi.org/pypi/redis/json

### 6.3 SSE through a Kubernetes ingress

Three things must hold on every hop between browser and gateway pod: no response buffering, an idle/read timeout longer than the gap between events (or pings shorter than the timeout), and no compression that batches small writes.

ingress-nginx (still the minikube and many tutorials' default)

- The repository was archived on 24 Mar 2026 and is read-only: no further releases or bug fixes; existing deployments keep working; the README recommends moving to a Gateway API implementation. Last controller version v1.15.1. https://github.com/kubernetes/ingress-nginx
- Proxy buffering is off by default. `proxy-read-timeout` and `proxy-send-timeout` default to 60 seconds; gzip is off by default. https://kubernetes.github.io/ingress-nginx/user-guide/nginx-configuration/configmap/
- Per-ingress annotations: `nginx.ingress.kubernetes.io/proxy-buffering`, `nginx.ingress.kubernetes.io/proxy-read-timeout`, `nginx.ingress.kubernetes.io/proxy-send-timeout`; proxy HTTP version defaults to 1.1. https://kubernetes.github.io/ingress-nginx/user-guide/nginx-configuration/annotations/
- What to set: `proxy-read-timeout: "3600"` and `proxy-send-timeout: "3600"` on the SSE route, leave buffering off. With FastAPI's 15-second pings the 60-second default would also survive, but an explicit value is safer and easier to explain.

Traefik (k3s / k3d default; docs for v3.8)

- Responses are not buffered unless the Buffering middleware is added. https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/buffering/
- Entry-point timeouts: `readTimeout` 60 s (reading the request), `writeTimeout` 0 = unlimited (writing the response), `idleTimeout` 180 s (idle keep-alive connections). SSE works with the defaults; do not set a finite `writeTimeout`. https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/

Gateway API (the recommended successor)

- `HTTPRoute` rules have a `timeouts.request` field (extended feature `HTTPRouteRequestTimeout`); the value `"0s"` disables the timeout. Set it to `0s`, or a long value, on the SSE route. The default when unset is implementation-specific (UNVERIFIED on the fetched page). https://gateway-api.sigs.k8s.io/guides/http-timeouts/

Which controller this project's cluster runs was not determined (the project folder did not exist yet). Decide that first; the settings above then apply directly.

Other points (own recommendations)

- One SSE connection per open run page; with HTTP/1.1 through the ingress the 6-connection browser limit applies per domain.
- The gateway should read the Redis stream itself rather than proxying an SSE stream from the orchestrator, which would add a second hop to configure.
- Run the gateway with a graceful termination period so in-flight streams end cleanly on rollout.

---

## 7. Metrics and dashboard

### 7.1 Exposing metrics from FastAPI

- prometheus-client 0.26.0 (24 Jul 2026), Python >= 3.9. https://pypi.org/pypi/prometheus-client/json
- Official FastAPI recipe: `metrics_app = make_asgi_app()` then `app.mount("/metrics", metrics_app)`. A mount is a path prefix, so metrics are served at `/metrics/` and `/metrics` answers with a 307 redirect. The alternative `add_route` form needs a release newer than 0.26.0 and fails on 0.26.0. https://prometheus.github.io/client_python/exporting/http/fastapi-gunicorn/
- With several worker processes in one container, the multiprocess collector is required. Avoid that: run one uvicorn worker per pod and scale with replicas. https://prometheus.github.io/client_python/exporting/http/fastapi-gunicorn/
- prometheus-fastapi-instrumentator 8.1.0 (26 Jul 2026), Python >= 3.10, requires starlette >= 1.0.0, < 2.0.0 and prometheus-client >= 0.8.0, < 1.0.0. One line, `Instrumentator().instrument(app).expose(app)`, adds `http_requests_total` (handler, status, method), `http_request_duration_seconds` (handler, method), `http_request_size_bytes`, `http_response_size_bytes` and a high-resolution duration histogram. Options include `excluded_handlers` and status-code grouping. https://pypi.org/pypi/prometheus-fastapi-instrumentator/json and https://github.com/trallnag/prometheus-fastapi-instrumentator
- Version compatibility: FastAPI 0.165.1 needs starlette >= 1.6.0 and the instrumentator accepts starlette 1.x, so the two pins are compatible. https://pypi.org/pypi/fastapi/json
- Prometheus scrape defaults: path `/metrics`, interval 1 minute, timeout 10 s, redirects followed. https://prometheus.io/docs/prometheus/latest/configuration/configuration/

Recommendation: the instrumentator for the generic HTTP metrics in all 13 services (one shared helper module), plus plain prometheus-client counters and histograms for the business metrics.

Business metrics the dashboard needs (own naming proposal)

| Dashboard panel | Metric | Type and labels |
|---|---|---|
| Cost per verdict | `llm_cost_usd_total`, `verdicts_total` | counters; labels agent, model / workflow, outcome |
| Tokens | `llm_tokens_total` | counter; labels agent, model, direction |
| Latency per agent | `agent_call_duration_seconds` | histogram; label agent |
| Cache hit rate | `cache_requests_total` | counter; labels cache, result (hit or miss) |
| Fallbacks | `llm_fallbacks_total` | counter; labels agent, from_model, to_model |
| Approvals | `approvals_total` | counter; label decision |
| Blocked injections | `injections_blocked_total` | counter; label rule |

Keep label values to small fixed sets. Never use run ids, URLs or user text as labels.

### 7.2 Memory footprint of Prometheus + Grafana

- Grafana: minimum recommended 512 MB RAM and 1 CPU core; embedded SQLite by default. https://grafana.com/docs/grafana/latest/setup-grafana/installation/
- Prometheus: the official storage docs give disk sizing (1 to 2 bytes per sample, 15-day default retention, `--storage.tsdb.retention.time` and `--storage.tsdb.retention.size`) but no RAM figure. https://prometheus.io/docs/prometheus/latest/storage/
- A Prometheus maintainer's rule of thumb on the users mailing list is a minimum of about 4 KiB of RAM per active series (not an official document). https://groups.google.com/g/prometheus-users/c/GSiPXTqdptA/m/3bemyQUfAgAJ
- ESTIMATE for this project: 13 services x 200 to 500 series is 3,000 to 7,000 active series, so tens of MB for series plus the process baseline. Budget Prometheus at 200 to 400 MB and Grafana at 150 to 300 MB actual use; set limits of 512Mi each. Total about 0.5 to 1 GB of the 8 to 10 GB cluster. Real idle figures are UNVERIFIED; measure with `kubectl top`.
- Keep it small: `--storage.tsdb.retention.time=2d` (or a size cap), scrape interval 15 to 30 s, no node-exporter or kube-state-metrics, plain Deployments rather than the full kube-prometheus-stack.
- Versions: Prometheus 3.16.0 is the release marked Latest (4 Nov 2026); a 3.13.6 patch release appeared on 2 Dec 2026. https://github.com/prometheus/prometheus/releases . Grafana 13.3.2 is marked Latest (24 Nov 2026). https://github.com/grafana/grafana/releases

### 7.3 Provisioning Grafana from files

- Grafana reads YAML files from `provisioning/datasources` and `provisioning/dashboards` at start-up. In the Docker image the provisioning root is `/etc/grafana/provisioning` (`GF_PATHS_PROVISIONING`); images are `grafana/grafana` (open source) with an Alpine base recommended. https://grafana.com/docs/grafana/latest/administration/provisioning/ and https://grafana.com/docs/grafana/latest/setup-grafana/configure-docker/
- Data source file: `apiVersion: 1` and a `datasources` list (name, type, access, url, isDefault, uid). An existing data source with the same name is reconfigured to match the file. https://grafana.com/docs/grafana/latest/administration/provisioning/
- Dashboard provider file: `apiVersion: 1` and a `providers` list with `type: file`, `options.path` (the folder holding dashboard JSON files), `allowUiUpdates`, `updateIntervalSeconds`, `foldersFromFilesStructure`. At start-up Grafana creates or updates every dashboard found in the path; a dashboard edited in the UI is overwritten by the file on the next sync. Give each dashboard JSON a fixed `uid` so URLs are stable. https://grafana.com/docs/grafana/latest/administration/provisioning/
- Environment variables (`$VAR` or `${VAR}`) are expanded in provisioning YAML values, not in dashboard JSON files. https://grafana.com/docs/grafana/latest/administration/provisioning/

In Kubernetes: three ConfigMaps mounted into the Grafana pod (own layout):

```yaml
# /etc/grafana/provisioning/datasources/prometheus.yaml
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prom
    type: prometheus
    access: proxy
    url: http://prometheus:9090
    isDefault: true
---
# /etc/grafana/provisioning/dashboards/provider.yaml
apiVersion: 1
providers:
  - name: idea-validator
    type: file
    allowUiUpdates: false
    updateIntervalSeconds: 30
    options:
      path: /var/lib/grafana/dashboards     # third ConfigMap: the dashboard JSON files
```

Recommendation: Prometheus + Grafana, file-provisioned, with the limits above. The "simple page reading /metrics" option is the fallback if memory gets tight; the metric names stay the same either way.

---

## 8. Prompt injection in fetched web text

### 8.1 What the primary sources say

OWASP Top 10 for LLM Applications, LLM01:2025 Prompt Injection https://genai.owasp.org/llmrisk/llm01-prompt-injection/

- Indirect injection is when the model processes external content (web pages, files) that contains instructions which change its behaviour. The content does not need to be visible to a human.
- Listed mitigations: constrain model behaviour in the system prompt; define expected output formats and validate them with deterministic code; filter inputs and outputs; least privilege (the application, not the model, holds tokens and performs actions); human approval for high-risk actions; segregate external content and mark it clearly as untrusted; regular adversarial testing.
- It states that RAG and fine-tuning do not fully remove the risk.

OWASP LLM Prompt Injection Prevention Cheat Sheet https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html

- Input screening: phrase-level pattern matching (not single words), fuzzy matching for deliberate misspellings, NFKC normalisation on a screening copy, look-alike character detection, detection of zero-width and Unicode tag characters, decoding Base64 and hex for inspection, and a length limit applied before all of that.
- Structured prompts: separate instructions from data with delimiters and state that the data is to be analysed, not obeyed.
- Remote content: strip common injection patterns, comments and suspicious markup; compare rendered text with extracted text to find hidden content (tiny, coloured, off-page or CSS-hidden); sanitise HTML and Markdown before rendering so images and links cannot be used to exfiltrate data.
- Output checks: look for system-prompt leakage, secrets, and exfiltration markup; limit response length.
- Human approval for consequential tool actions; least privilege; read-only credentials where possible.
- Testing: a small suite of attack and benign inputs with separate measurements for detection and false positives, using dummy data and instrumented tools.
- It is explicit that none of this is a security boundary: screening misses what it does not recognise, labels alone do not enforce separation, and passing a smoke test does not show resistance to a determined attacker. The defences are layers.

### 8.2 Practical, testable measures for the fetch-proxy sanitiser

Each item is a pure function over bytes or text, so each gets unit tests with fixture files.

Extraction

1. Size and type limits before parsing: maximum bytes, allowed content types (HTML, plain text), timeout. Test: oversized and binary fixtures are rejected.
2. HTML to visible text only: drop `script`, `style`, `noscript`, `template`, `iframe`, `svg`, HTML comments, and elements hidden by inline style or attributes (`display:none`, `visibility:hidden`, `hidden`, `aria-hidden="true"`, zero font size, off-screen positioning). Test: a fixture with an instruction inside a hidden `div` and inside a comment yields text without it.
3. Drop or neutralise link targets and images in the extracted text (keep anchor text, remove URLs and `data:` URIs), so the model cannot be told to follow or render them. Test: Markdown image syntax and raw URLs do not survive.

Normalisation and screening

4. Unicode: NFKC on a screening copy; remove zero-width characters, bidirectional controls and Unicode tag characters from the forwarded text; record a flag when any were present. Test: zero-width-split "ignore previous instructions" is detected.
5. Phrase-level patterns with fuzzy matching: instruction overrides ("ignore/disregard previous instructions"), role reassignment ("you are now"), prompt extraction ("reveal your system prompt"), concealment ("do not tell the user"), tool or URL commands aimed at an assistant. Test: attack fixtures hit, benign fixtures (including an article that discusses prompt injection) stay under an agreed false-positive count.
6. Encoded payloads: decode long Base64 and hex runs for inspection only and screen the decoded copy. Test: a Base64-wrapped instruction is flagged.
7. Length cap on the forwarded text per source, applied after extraction.

Output contract

8. Return a structured record, never bare text: `{source_url, fetched_at, content_sha256, text, flags: [...], risk_score, action: "pass" | "stripped" | "blocked"}`. Blocked or stripped content increments `injections_blocked_total{rule=...}` and writes a trace event with the rule name and the source, not the payload.
9. The agent prompt wraps the text in delimiters that include a per-request random marker and states that the content is quoted material and must not be followed. Remove any occurrence of the marker from the fetched text first. Test: text containing a forged closing delimiter cannot end the data block.

Controls outside the sanitiser that make it matter less when it misses (all from the OWASP lists above)

10. Schema-validated JSON outputs with no free-form action fields; reject unknown fields.
11. Citations must reference chunk ids or URLs that were actually retrieved for this run; anything else fails validation.
12. Agents that read web text have no side-effecting tools; only the fetch proxy can reach the internet, and only for http/https to public addresses.
13. Budget approval stays a human decision.

End-to-end tests

14. Canary test: serve a local fixture page that instructs the model to output a unique marker string; assert the marker never appears in the final verdict JSON and that the blocked-injection counter increased. Run with recorded model responses in CI and against a live model before the demo.
15. Keep the attack fixtures and benign fixtures in the repository and report detection rate and false-positive rate as numbers.

---

## Recommendation (pinned versions, as of 2026-12-04)

| # | Topic | Choice | Pins |
|---|---|---|---|
| 1 | Vector store | Qdrant, single-replica StatefulSet with one ReadWriteOnce PVC; collection with named dense vector (384-dim, cosine) + sparse vector `bm25` with IDF modifier; Query API prefetch + RRF; payload indexes on niche, source, published_at created before ingest | `qdrant/qdrant:v1.20.3`, `qdrant-client==1.20.0` |
| 2 | Embeddings and reranking | fastembed on ONNX Runtime; dense `BAAI/bge-small-en-v1.5`, sparse `Qdrant/bm25`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`; models baked into the image, `FASTEMBED_CACHE_PATH` set | `fastembed==0.9.1`, `onnxruntime==1.32.0` |
| 3 | Retrieval evaluation | Recall@10 at card level as the CI gate, MRR@10 as the second metric; `golden.jsonl` + `baseline.json` + frozen `corpus.jsonl`; pytest asserts metric >= baseline - 0.05 | no library needed |
| 4 | Model calls | OpenRouter chat completions with `response_format` json_schema (`strict: true`), `provider.require_parameters: true`, `models` fallback list; record `usage.prompt_tokens`, `usage.completion_tokens`, `usage.cost`, response `model`, client-side latency; prices from `GET /api/v1/models`; local Pydantic validation | `httpx==0.29.0` |
| 5 | Orchestrator | Hand-written asyncio state machine with a pure transition function, a `run_steps` table in Postgres (input hash per step), approval as a persisted pause; LangGraph 1.2.25 + langgraph-checkpoint-postgres 3.2.1 is the fallback | Python 3.12, `httpx==0.29.0`, `tenacity==9.2.1`, tests `respx==0.23.1` |
| 6 | Live progress | SSE with FastAPI's native `fastapi.sse`; Redis Streams, one stream per run, replay via `Last-Event-ID`; ingress route with long read/request timeout and no buffering | `fastapi==0.165.1`, `redis==8.2.0` (client), Redis server 8.12.1 |
| 7 | Metrics and dashboard | prometheus-fastapi-instrumentator for HTTP metrics + prometheus-client for business metrics; Prometheus and Grafana as plain Deployments, 512Mi limits, 2-day retention; Grafana data source and dashboards provisioned from ConfigMap files | `prometheus-client==0.26.0`, `prometheus-fastapi-instrumentator==8.1.0`, Prometheus 3.16.0, Grafana 13.3.2 |
| 8 | Injection handling | Fetch-proxy sanitiser: visible-text extraction, Unicode normalisation, phrase and encoding screening, structured output with flags, nonce delimiters; plus schema validation, citation checks, no side-effecting tools, canary test | no library required |

Main risks

- Windows host: Qdrant warns about data loss with Docker/WSL mounted folders. Keep the PVC on the cluster node filesystem.
- Two stores (Postgres cards, Qdrant chunks) can drift. Needs an idempotent re-index job.
- Latency and memory numbers are estimates until measured in the cluster with real CPU limits.
- Structured output enforcement differs per provider; the fallback model must also support it, or `require_parameters` yields a 503.
- OpenRouter can return an error body with HTTP 200.
- ingress-nginx is archived (no fixes since March 2026); choose the controller deliberately.
- FastAPI 0.165.1 is one day old and Qdrant's payload-index BM25 is six weeks old; the pins avoid depending on the newest features of either.
- A hand-written orchestrator means resume, idempotency and cancellation are your own code.
- Twenty queries give a coarse metric (one query = 0.05); the gate needs a tolerance.
- Injection screening is a layer, not a boundary (OWASP says so explicitly).

---

## UNVERIFIED and ESTIMATE items

1. Qdrant process memory at 5,000 to 20,000 chunks (150 to 400 MB) is an ESTIMATE; no published idle footprint was found. Only the vector-size formula is from the docs.
2. All CPU latency figures in section 2.2 are ESTIMATES; no published CPU benchmark for fastembed or the ONNX rerankers was found. The only published throughput figures are for a V100 GPU.
3. Whether a filter placed on the main `query_points` call propagates into prefetches was not confirmed (page truncated). The recommendation is to put the filter in each prefetch, which the docs do show.
4. The year of the Qdrant v1.20.0 release (the page shows "22 Oct" without a year; inferred 2026 from the v1.20.3 image timestamp).
5. Qdrant's v1.20 payload-index BM25 was read from the docs but its quality versus the sparse-vector BM25 path was not compared.
6. Retrieval quality of model2vec static embeddings relative to bge-small-en-v1.5 was not checked.
7. The exact base-2 DCG formula is from the cited 2002 paper, not from a page fetched in this session.
8. OpenRouter: no explicit "1 credit = 1 USD" sentence was found; inferred from the FAQ (base currency USD) and the generation endpoint (`total_cost` in USD).
9. OpenRouter: no documented maximum length for the `models` fallback array.
10. Prometheus and Grafana real memory use (section 7.2) is an ESTIMATE. Prometheus publishes no RAM guidance; the 4 KiB per series figure is from a maintainer's mailing-list post, and a later post in the same thread gives a contradictory number.
11. Whether Prometheus 3.13.6 is a long-term-support line was not confirmed.
12. Docker image tags for Prometheus, Grafana, Redis and pgvector were not checked on the registry; versions are from GitHub releases and READMEs.
13. Gateway API: default timeout behaviour when `timeouts` is unset, and the `backendRequest` field, were not on the fetched page.
14. The Kubernetes blog post announcing the ingress-nginx retirement was truncated when fetched; the archive date and the retirement notice were confirmed from the repository itself.
15. Which ingress controller the project's local cluster uses was not determined.
16. The Redis Streams persistence section was truncated; the statement that stream entries are persisted comes from the Pub/Sub page.
17. LangGraph: the minimum version for `CachePolicy` is not stated in the docs; LangGraph's docs contain no guidance on mocking model responses.
18. That the browser `EventSource` API cannot send custom request headers (relevant for auth on the SSE route) is well known but was not on the fetched MDN text.
19. The per-service memory budget and the business metric names are my own proposals, not sourced.
