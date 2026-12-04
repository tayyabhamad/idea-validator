# 02 · Data sources

Checked on 2026-12-04. Every claim below was read from the provider's own docs, terms, robots.txt or repo, or
observed with a single small GET (User-Agent `research-client/0.1`, no credentials, no login). "Observed" means a
live response seen today; the request URL is given. Terms are paraphrased, not quoted. Anything not confirmed from a
primary source is listed under UNVERIFIED at the end.

## Summary table

| Source | Endpoint | Auth needed | Rate limit | Terms notes | Key fields | Verdict |
|---|---|---|---|---|---|---|
| Hacker News Search (Algolia) | `https://hn.algolia.com/api/v1/search_by_date` , `/search`, `/items/:id` | None | 10,000 requests per hour per IP | No ML clause found. YC Terms of Use reserve rights in site content. Linked from the HN footer | `title`, `url`, `story_text`, `points`, `num_comments`, `created_at`, `created_at_i`, `objectID`, `_tags`; comments: `comment_text`, `story_id`, `story_title`, `parent_id` | **Use** (primary HN path) |
| Hacker News official API (Firebase) | `https://hacker-news.firebaseio.com/v0/item/<id>.json`, `/showstories.json` etc. | None | None stated | Same as above. MIT-licensed docs repo | `id`, `type`, `time`, `title`, `url`, `text`, `score`, `descendants`, `kids` | **Use** (re-fetch by id, fallback) |
| GitHub REST: repository search | `GET https://api.github.com/search/repositories?q=...` | Optional. Token strongly advised | Search: 30/min with token, 10/min without. Core: 5,000/h with token, 60/h without. 1,000 results per query | API use allowed for data collection. Research use of public non-personal data allowed if publications are open access. ML clause only binds very large commercial AI operators | `full_name`, `html_url`, `description`, `homepage`, `topics`, `language`, `created_at`, `pushed_at`, `stargazers_count`, `license` | **Use** |
| GitHub REST: issue search | `GET https://api.github.com/search/issues?q=is:issue ...` | Same | Same search bucket | Same. Drop `user` | `title`, `body`, `html_url`, `created_at`, `comments`, `reactions`, `labels`, `state` | **Use** (pain evidence, per competitor repo) |
| YC directory via `yc-oss/api` mirror | `https://yc-oss.github.io/api/companies/all.json`, `/batches/<batch>.json`, `/meta.json` | None | None stated (static GitHub Pages) | Unofficial. No licence. Built from YC's site-search index. YC Terms forbid scraping and data mining of the site | `name`, `one_liner`, `long_description`, `batch`, `industry`, `subindustry`, `tags`, `status`, `stage`, `team_size`, `website`, `url`, `launched_at` | **Optional** (use only with disclosure and instructor sign-off) |
| YC directory direct (`ycombinator.com/companies?...`) | HTML / site-search backend | n/a | n/a | robots.txt disallows `/companies?*`. Terms forbid scraping | n/a | **Avoid** |
| Product Hunt API v2 | `POST https://api.producthunt.com/v2/api/graphql` | Yes. Bearer token from a free account | 6,250 complexity points per 15 min (GraphQL) | Non-commercial use only by default. Attribution requested | `name`, `tagline`, `description`, `topics`, `votesCount`, `commentsCount`, `createdAt`, `featuredAt`, `website`, `url` | **Optional** (clean fallback third card source) |
| Reddit Data API | `https://oauth.reddit.com/...` | Yes. OAuth, registered app with contact details | Numeric free-tier limit UNVERIFIED | Data API Terms forbid using user content to train ML or AI models without rightsholder permission. robots.txt disallows everything | n/a | **Avoid** |
| Stack Exchange API 2.3 | `https://api.stackexchange.com/2.3/search/advanced`, `/questions` | None (key optional) | 300 requests/day per IP without key, 10,000/day with key. Over 30 req/s is cut off | Content is CC BY-SA. Acceptable Use Policy forbids automated collection for ML training | `title`, `body`, `tags`, `score`, `view_count`, `answer_count`, `creation_date`, `link`, `content_license` | **Optional** (pain evidence only, keep out of the fine-tuning set) |
| Wikimedia Analytics API (pageviews) | `https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/...` | None | 200 req/min for a client with a compliant User-Agent | Data is CC0 | `article`, `timestamp`, `views` (monthly) | **Optional** (demand trend per niche) |
| Lobsters JSON | `https://lobste.rs/*.json` | None | Crawl-delay 1 | robots.txt disallows all paths for unlisted agents and signals no AI training | n/a | **Avoid** |
| DEV (Forem) API | `https://dev.to/api/articles` | None for public reads | Not stated | Site terms grant viewing-only, non-commercial use and forbid copying | `title`, `description`, `tag_list`, `published_at`, `comments_count`, `url` | **Avoid** for now (terms not permissive) |

## 1. Hacker News

### 1a. Official Firebase API

- Base URI `https://hacker-news.firebaseio.com/v0/`. Endpoints: `/item/<id>.json`, `/user/<id>.json`, `/maxitem.json`,
  `/topstories.json`, `/newstories.json`, `/beststories.json`, `/askstories.json`, `/showstories.json`,
  `/jobstories.json`, `/updates.json`. Source: https://github.com/HackerNews/API
- Item fields: `id`, `deleted`, `type` (job, story, comment, poll, pollopt), `by`, `time` (Unix), `text` (HTML),
  `dead`, `parent`, `poll`, `kids`, `url`, `score`, `title`, `parts`, `descendants`. Source: https://github.com/HackerNews/API
- Rate limit: the README says "There is currently no rate limit." Source: https://github.com/HackerNews/API
- List sizes: top and new return up to 500 ids. Ask, Show and Job return up to 200. Source: https://github.com/HackerNews/API .
  Observed: `showstories.json` returned 143 ids today. Source: https://hacker-news.firebaseio.com/v0/showstories.json
- No date filter and no search. History is only reachable by walking item ids one request each. Observed: the id at
  2024-12-01 was 42,285,261 and `maxitem` today is 50,763,092, so 24 months is about 8.5 million ids of all types.
  Sources: https://hacker-news.firebaseio.com/v0/maxitem.json , https://hn.algolia.com/api/v1/search_by_date
- No API-specific terms in the README. Docs repo is MIT licensed. Source: https://github.com/HackerNews/API
- Observed response headers on an item: `Cache-Control: no-cache`, no rate-limit headers.
  Source: https://hacker-news.firebaseio.com/v0/item/50762996.json

### 1b. HN Search API (Algolia)

- Endpoints: `GET /api/v1/items/:id` (item with nested `children`), `GET /api/v1/users/:username`,
  `GET /api/v1/search?query=` (relevance, then points, then comments), `GET /api/v1/search_by_date?query=` (newest first).
  Source: https://hn.algolia.com/api (page is JavaScript-rendered; text read from its source file
  https://github.com/algolia/hn-search/blob/master/app/javascript/views/Api.tsx )
- Parameters: `query`, `tags`, `numericFilters`, `page`, `hitsPerPage`. Tags: `story`, `comment`, `poll`, `pollopt`,
  `show_hn`, `ask_hn`, `front_page`, `author_<username>`, `story_<id>`. Tags are ANDed; put them in parentheses to OR
  them, for example `tags=(story,poll)`. Numeric fields: `created_at_i`, `points`, `num_comments` with `<`, `<=`, `=`,
  `>`, `>=`. Source: same file as above
- Date range form documented: `search_by_date?tags=story&numericFilters=created_at_i>X,created_at_i<Y` with X and Y
  in Unix seconds. Source: same file as above
- Rate limit: 10,000 requests per hour from one IP; offenders can be blacklisted. Source: same file as above
- Observed story fields: `author`, `children`, `created_at`, `created_at_i`, `num_comments`, `objectID`, `points`,
  `story_id`, `story_text`, `title`, `updated_at`, `url`, `_tags`. Observed comment fields: `author`, `children`,
  `comment_text`, `created_at`, `created_at_i`, `objectID`, `parent_id`, `story_id`, `story_title`, `story_url`,
  `updated_at`. Source: https://hn.algolia.com/api/v1/search_by_date?tags=show_hn&hitsPerPage=1
- Observed pagination cap: `hitsPerPage` is clamped to 1000 (asking for 2000 returned 1000), and a query cannot page
  past its first 1,000 hits (`hitsPerPage=100&page=10` returned zero hits; a query with 513,118 hits reported
  `nbPages: 1000` at `hitsPerPage=1`). Source: https://hn.algolia.com/api/v1/search_by_date?tags=show_hn
- There is no `launch_hn` tag. Launch HN posts are found by title:
  `search_by_date?query="Launch HN"&tags=story&restrictSearchableAttributes=title`. Observed: 208 hits between
  2024-12-01 and 2026-11-30, 1,195 all time. Titles carry the batch, for example "(YC F26)".
  Source: https://hn.algolia.com/api/v1/search_by_date
- Complaint comments, observed hit counts for 2024-12-01 to 2026-11-30 with `tags=comment`: `"I wish there was"`
  1,408; `"alternative to"` 7,811; `frustrating` 17,979. Ask HN stories in the window: 28,253.
  Comments under one story: `tags=comment,story_<id>`. Source: https://hn.algolia.com/api/v1/search_by_date
- The `algolia/hn-search` repo is archived (GitHub API reports `archived: true`). The service answered normally today.
  Sources: https://api.github.com/repos/algolia/hn-search , https://hn.algolia.com/api/v1/items/1

### 1c. Terms that cover HN data

- The HN footer links to the official API repo, to the YC legal page, and its search box posts to `hn.algolia.com`.
  Both APIs are therefore the channels HN itself points to. Source (observed): https://news.ycombinator.com/
- YC Terms of Use cover the YC site including all subdomains. They say that, except as expressly authorised, users
  may not copy, scrape, distribute or make derivative works of site content, and may not use data mining, robots,
  scraping or similar extraction methods. Source: https://www.ycombinator.com/legal/
- No clause on machine learning or AI training appears in those terms or in the API README.
  Sources: https://www.ycombinator.com/legal/ , https://github.com/HackerNews/API
- `news.ycombinator.com/robots.txt` sets `Crawl-delay: 30` and disallows vote, reply, login and similar paths. It does
  not matter for this project because no HN HTML is fetched. Source: https://news.ycombinator.com/robots.txt

### 1d. Which to use

- Show HN and Launch HN by month for 24 months: **HN Search (Algolia)**. It filters by tag and date in one request.
  Firebase cannot do this without walking millions of ids.
- Complaint comments: **HN Search (Algolia)** with `tags=comment` plus a phrase query and a date range, or
  `tags=comment,story_<id>` for the thread under a known product.
- Firebase role: canonical re-fetch of a single item by id (to refresh `score` and `descendants`, or to detect
  `deleted` and `dead`), and fallback if the Algolia service goes away.

## 2. GitHub REST API

### 2a. Repository search

- Endpoint `GET /search/repositories`. Parameters: `q` (required), `sort` (`stars`, `forks`, `help-wanted-issues`,
  `updated`; default best match), `order` (`desc` default, `asc`), `per_page` (max 100, default 30), `page`.
  Source: https://docs.github.com/en/rest/search/search
- Qualifiers: `in:name`, `in:description`, `in:topics`, `in:readme`, `topic:<t>`, `topics:>n`, `created:`, `pushed:`,
  `stars:`, `forks:`, `language:`, `license:`, `archived:true|false`, `fork:true|only`, `is:public`, `mirror:`,
  `template:`. Source: https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories
- Ranges: `stars:10..50`, `stars:>=500`, dates as `YYYY-MM-DD` with `>`, `>=`, `<`, `<=` or `A..B`; optional time
  `THH:MM:SS+00:00`. Exclude with `-qualifier:value`. `NOT` works only on string keywords.
  Source: https://docs.github.com/en/search-github/getting-started-with-searching-on-github/understanding-the-search-syntax
- Observed: `created:2024-12-01..2026-11-30 stars:>=100` works on `/search/repositories`.
  Source: https://api.github.com/search/repositories
- Query limits: at most 256 characters outside operators and qualifiers, and at most five `AND`/`OR`/`NOT`
  operators. A timed-out query sets `incomplete_results: true`. Source: https://docs.github.com/en/rest/search/search

### 2b. The 1,000-result cap and date slicing

- The REST API provides up to 1,000 results for each search. Source: https://docs.github.com/en/rest/search/search .
  Observed: the `Link` header's last page was 1000 at `per_page=1`. Source: https://api.github.com/search/repositories
- Workaround: slice by `created:` window so every slice has `total_count` at or below 1,000. Read `total_count` from
  a `per_page=1` probe; if it is above 1,000, halve the window (month, half-month, week, day, then hours using the time
  form) or raise the star floor, then page at `per_page=100` (10 pages maximum per slice).
- Observed `total_count` values (2026-12-04), source https://api.github.com/search/repositories :

| Query | total_count |
|---|---|
| `created:2024-12-01..2026-11-30 stars:>=100` | 68,431 |
| `created:2024-12-01..2026-11-30 stars:>=50` | 127,665 |
| `created:2025-01-01..2025-01-31 stars:>=50` | 3,717 |
| `created:2026-10-01..2026-10-31 stars:>=50` | 8,287 |
| `created:2026-10-01..2026-10-31 stars:>=20` | 16,675 |
| `topic:saas created:2024-12-01..2026-11-30 stars:>=10` | 428 |

- A month at `stars:>=50` needs 4 to 9 slices. For idea cards it is simpler to take the top 100 by stars per month
  (`sort=stars`, one request) or per topic per month.

### 2c. Rate limits

- Search: 30 requests per minute authenticated (code search 10), 10 per minute unauthenticated.
  Source: https://docs.github.com/en/rest/search/search . Observed unauthenticated: `X-RateLimit-Limit: 10`,
  `X-RateLimit-Resource: search`. Source: https://api.github.com/search/repositories
- Core: 5,000 requests per hour authenticated, 60 per hour unauthenticated.
  Source: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api . Observed unauthenticated
  core limit 60. Source: https://api.github.com/rate_limit
- Secondary limits: at most 100 concurrent requests; at most 900 points per minute on REST (GET, HEAD, OPTIONS cost
  1 point; POST, PATCH, PUT, DELETE cost 5); at most 90 s CPU per 60 s; at most 80 content-creating requests per
  minute and 500 per hour. Limits can change without notice.
  Source: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api
- Headers: `x-ratelimit-limit`, `x-ratelimit-remaining`, `x-ratelimit-used`, `x-ratelimit-reset` (UTC epoch seconds),
  `x-ratelimit-resource`, `retry-after`. Source: same page
- On a limit error (403 or 429): wait `retry-after` seconds if present; if `x-ratelimit-remaining` is 0 wait until
  `x-ratelimit-reset`; otherwise wait at least one minute, then back off exponentially. Continuing to send requests
  while limited can get the integration banned. Source: same page
- Best practice: send requests serially, not concurrently; use conditional requests with `etag` (a 304 does not count
  against the primary limit); do not ignore repeated 4xx and 5xx.
  Source: https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api
- A valid `User-Agent` header is required (GitHub suggests the username or app name); requests without one are
  rejected. Recommended `Accept: application/vnd.github+json` and an `X-GitHub-Api-Version` header.
  Source: https://docs.github.com/en/rest/using-the-rest-api/getting-started-with-the-rest-api

### 2d. Fields for an idea card

Observed on a repository search item (source https://api.github.com/search/repositories ; full list at
https://docs.github.com/en/rest/search/search ):

| Card field | GitHub field |
|---|---|
| name | `name` / `full_name` |
| one-line summary, cleaned text | `description` (README needs a second call: `GET /repos/{owner}/{repo}/readme`) |
| niche tags | `topics`, `language` |
| public URL | `html_url`; product site in `homepage` |
| published date | `created_at` |
| activity / stage hints | `pushed_at`, `archived`, `stargazers_count`, `forks_count`, `open_issues_count` |
| licence (useful for the training-set filter) | `license.spdx_id` |
| drop (personal data) | `owner` |

Design note, not a verified claim: star counts can be inflated, so treat them as a noisy signal.

### 2e. Terms

- Section H (API Terms) of the Terms of Service: abuse or excessively frequent requests can lead to suspension;
  tokens may not be shared to exceed rate limits; the API may not be used to download data for spamming or for selling
  users' personal information. The summary table of the terms describes Section H as covering API use for development
  or data collection. Effective date shown: April 27, 2026.
  Source: https://docs.github.com/en/site-policy/github-terms/github-terms-of-service
- Acceptable Use Policies, section 7: researchers may use public, non-personal information for research if resulting
  publications are open access; collecting through the API is not counted as scraping; information may not be used for
  spam or for selling personal information.
  Source: https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies
- ML training: section D.9 (Access Reciprocity) of the Terms of Service applies to automated collection of public
  content for training a commercially available AI system. It does not apply to access solely for academic research or
  to operators with fewer than 700 million monthly active users. It is a reciprocity waiver, not a ban.
  Source: https://docs.github.com/en/site-policy/github-terms/github-terms-of-service
- Repository content stays under each repository's own licence; making a repo public only grants other users the
  right to use and reproduce it through GitHub's functionality (section D.5). Source: same page

### 2f. Issue search as a source of "missing feature" complaints

- Endpoint `GET /search/issues`. Sort options include `comments`, `reactions`, `reactions-+1`, `interactions`,
  `created`, `updated`. Queries need `is:issue` or `is:pull-request` (a 422 is returned otherwise for app user tokens).
  Source: https://docs.github.com/en/rest/search/search
- Observed: `is:issue is:open label:"feature request" created:2026-11-01..2026-11-30` returned 2,762;
  `is:issue label:enhancement created:2026-11-01..2026-11-30 reactions:>=5` returned 282. Item fields include `title`,
  `body`, `html_url`, `created_at`, `comments`, `state`, `labels`, `reactions` (with `+1` count), `repository_url`,
  `user`. Source: https://api.github.com/search/issues
- Judgement: practical. Best used per competitor (`repo:<owner>/<name> is:issue label:enhancement`, sorted by
  `reactions-+1`), because the `+1` count is a ready-made demand number and `created_at` gives the month. Limits: label
  names differ between repos, the 1,000 cap and the 30/min search bucket apply, coverage is open-source products only,
  and `user` must be dropped.

## 3. YC directory

- Official API: none found. YC's legal page does not mention an API, and the mirror describes itself as unofficial.
  Sources: https://www.ycombinator.com/legal/ , https://github.com/yc-oss/api
- robots.txt for all agents: `Disallow: /companies?*` (also `/verify/*`, `/library?*`), then `Allow: /`. So `/companies`
  with a query string is disallowed; `/companies` and `/companies/<slug>` are not. Source: https://www.ycombinator.com/robots.txt
- YC Terms of Use forbid scraping, copying and data mining of the site unless expressly authorised (see 1c).
  Source: https://www.ycombinator.com/legal/
- How `yc-oss/api` gets its data: the README says it reads the YC website's Algolia search index and does not scrape
  the site. The code (`fetcher.ts`) first downloads `https://www.ycombinator.com/companies` to read the search key from
  `window.AlgoliaOpts` in the page, then POSTs queries to Algolia application `45BWZJ1SGC`, index
  `YCCompany_By_Launch_Date_production`, one facet query per batch at 1,000 hits per page.
  Sources: https://github.com/yc-oss/api , https://raw.githubusercontent.com/yc-oss/api/main/fetcher.ts
- Licence: none. The GitHub API reports `license: null` and the repo root has no licence file.
  Sources: https://api.github.com/repos/yc-oss/api , https://api.github.com/repos/yc-oss/api/contents/
- Update frequency: GitHub Actions workflow on cron `0 0 * * *` (daily) plus manual dispatch. `meta.json` showed
  `last_updated: 2026-12-04T12:07:26Z`. Sources:
  https://raw.githubusercontent.com/yc-oss/api/main/.github/workflows/update.yml , https://yc-oss.github.io/api/meta.json
- Size: 6,415 companies, 51 batches, 337 tags. `all.json` is 11,004,279 bytes with `ETag` and `Last-Modified`
  headers and `Cache-Control: max-age=600`. Sources: https://yc-oss.github.io/api/meta.json ,
  https://yc-oss.github.io/api/companies/all.json (HEAD)
- Fields per company: `id`, `name`, `slug`, `former_names`, `small_logo_thumb_url`, `website`, `all_locations`,
  `long_description`, `one_liner`, `team_size`, `industry`, `subindustry`, `launched_at` (Unix seconds), `tags`,
  `top_company`, `isHiring`, `nonprofit`, `batch`, `status`, `industries`, `regions`, `stage`, `url` (YC page), `api`,
  plus `highlight_*` flags and video flags. Observed extra field not in the README table: `partners`. No founder names.
  No funding amount. Sources: https://github.com/yc-oss/api , https://yc-oss.github.io/api/batches/fall-2026.json
- Observed on the Fall 2026 batch file (239 companies): 239 have `one_liner` and `website`, 231 have
  `long_description`, all `status: Active`, 238 `stage: Early`; `launched_at` ranges 2025-02-25 to 2026-12-03.
  Source: https://yc-oss.github.io/api/batches/fall-2026.json
- Other endpoints: `/batches/<batch>.json`, `/industries/<industry>.json`, `/tags/<tag>.json`, `/companies/top.json`,
  `/changes/latest.json`. Source: https://github.com/yc-oss/api

### Judgement against "official APIs or pages that allow it"

| Path | Judgement |
|---|---|
| Fetch `ycombinator.com/companies?...` HTML | Not allowed. Blocked by robots.txt and by the Terms. |
| Query YC's Algolia index directly with the key from the page | Not defensible. It is an undocumented internal backend, not an official API, and falls under the Terms' ban on data gathering and extraction methods. |
| Download the `yc-oss` JSON from GitHub Pages | Partly defensible. The project never contacts `ycombinator.com`, so its own requests break no robots.txt rule, and the data is company-level and public. But it is not an official API, it has no licence, and the mirror's own collection method sits in tension with YC's Terms. |

Recommendation: treat YC as an optional third source. Use it only if the instructor accepts the disclosure below,
and make sure the 1,500-card and three-source minimums also hold without it (Product Hunt API is the clean
substitute, section 4). A fully clean way to cover YC companies is the Launch HN posts from the HN API (208 in the
window, batch in the title).

### Text for the report's ethics note

> Y Combinator publishes no official API for its startup directory, and its robots.txt disallows `/companies?*`. We
> did not request any page on ycombinator.com. YC company records were taken once from the community-maintained
> `yc-oss/api` JSON mirror on GitHub Pages, which is unofficial, carries no licence, and is rebuilt daily from YC's
> public site-search index. We kept only company-level public fields (name, one-liner, description, batch, industry,
> tags, status, team size, website, YC page URL), dropped the `partners` field, stored no personal data, and link
> every card to its YC page. Because this source is not an official API, the card and source minimums are also met
> without it, and YC text is used for retrieval only, not for fine-tuning.

## 4. Product Hunt API v2

- Endpoint: GraphQL at `https://api.producthunt.com/v2/api/graphql`. The API is only reachable with an access token.
  Source: https://api.producthunt.com/v2/docs
- Token: create an application in the API dashboard (`https://api.producthunt.com/v2/oauth/applications`), which needs
  a Product Hunt account. Three options: a non-expiring `developer_token` shown in the dashboard (meant for simple
  scripts); a client-credentials token from `POST /v2/oauth/token` (public endpoints only, no user context); or the
  full user OAuth flow. Send `Authorization: Bearer <token>`.
  Sources: https://api.producthunt.com/v2/docs , https://github.com/producthunt/producthunt-api
- Rate limits, per application: GraphQL endpoint 6,250 complexity points per 15 minutes; other `/v2/*` endpoints 450
  requests per 15 minutes. Headers `X-Rate-Limit-Limit`, `X-Rate-Limit-Remaining`, `X-Rate-Limit-Reset` (seconds until
  reset). HTTP 429 when exhausted. Product Hunt also reserves the right to limit any app that does not follow fair use.
  Sources: https://api.producthunt.com/v2/docs/rate_limits/headers , https://api.producthunt.com/v2/docs
- Terms in the API docs: the API must not be used for commercial purposes by default; business use needs contact with
  Product Hunt; attribution with a link back is requested. Academic coursework is non-commercial, so it fits.
  Source: https://api.producthunt.com/v2/docs
- `Post` fields in the published schema: `id`, `name`, `tagline`, `description`, `slug`, `url`, `website`,
  `votesCount`, `commentsCount`, `reviewsRating`, `createdAt`, `featuredAt`, `topics` (connection; `Topic` has `name`,
  `slug`, `description`, `followersCount`, `postsCount`), `comments`, `media`, `thumbnail`, `makers`, `user`.
  `posts` query arguments: `featured`, `order` (`FEATURED_AT`, `NEWEST`, `RANKING`, `VOTES`), `postedAfter`,
  `postedBefore`, `topic`, `twitterUrl`, and cursors `first`/`after`/`last`/`before`.
  Source: https://raw.githubusercontent.com/producthunt/producthunt-api/master/schema.graphql (last commit to that file
  2019-06-03, so it may lag the live schema)
- robots.txt allows most paths and disallows `/search*`, `/auth/*`, `/@*/*` and similar. Not relevant when using the
  API. Source: https://www.producthunt.com/robots.txt
- Fit: `postedAfter`/`postedBefore` give clean monthly slices, and `topics` map to niche tags. Drop `makers` and `user`.

## 5. Reddit Data API

- Data API Terms (effective June 19, 2023, last revised July 20, 2026). Source for every point in this list:
  https://redditinc.com/policies/data-api-terms
  - Access requires providing identification and contact details (1.3) and using the access credentials Reddit
    issues, such as the OAuth token, without masking the user agent or OAuth identity (2.8).
  - Reddit may set and enforce request limits at its sole discretion (2.9).
  - The licence to user content covers copying and displaying it only as needed to run the app. No other rights are
    granted, and training a machine learning or AI model is named as not covered without the rightsholders'
    permission (2.4). The same prohibition is repeated in the restrictions (3.2).
  - Commercial use, research beyond the rate limits, or any use not expressly permitted needs a separate agreement
    with Reddit (3.1).
  - Data may not be kept beyond the approved use case (3.2). On termination, stored user content must be deleted,
    including data or models derived from it (6).
- robots.txt is `User-agent: *` / `Disallow: /`, with a pointer to Reddit's Public Content Policy and to a researcher
  programme. Source: https://www.reddit.com/robots.txt
- An archived Reddit wiki page (last edited 2015, repo archived 2017) says clients must use OAuth2, gives 60 requests
  per minute, lists `X-Ratelimit-Used`, `X-Ratelimit-Remaining`, `X-Ratelimit-Reset`, and requires a User-Agent of the
  form `<platform>:<app ID>:<version string> (by /u/<reddit username>)`. It is out of date.
  Source: https://github.com/reddit-archive/reddit/wiki/API
- Current free-tier numbers and the current approval process could not be read (see UNVERIFIED).
- Is it worth including: **no**. It needs an account, a registered app and OAuth; the terms rule out the
  fine-tuning use; derived models would have to be deleted on termination; and the same complaint evidence is available
  from HN comments, GitHub issues and Stack Exchange under easier terms.

## 6. Two additional sources

### 6a. Stack Exchange API 2.3 (complaint and "is there a tool for X" evidence)

- Endpoints: `GET https://api.stackexchange.com/2.3/search/advanced` (parameters `q`, `title`, `body`, `tagged`,
  `nottagged`, `answers`, `accepted`, `views`, plus `fromdate`, `todate`, `sort`, `min`, `max`) and
  `GET /2.3/questions`. `site=` selects the site, for example `softwarerecs`, `webapps`, `stackoverflow`.
  Source: https://api.stackexchange.com/docs/advanced-search
- Paging: `page` from 1, `pagesize` 0 to 100 (default 30), `has_more` in the wrapper. Source: https://api.stackexchange.com/docs/paging
- Auth: none needed for reads. A key from a registered Stack Apps application raises the quota.
  Source: https://api.stackexchange.com/docs
- Throttles: more than 30 requests per second from one IP is cut off; daily quota defaults to 10,000 with a key; a
  response may carry a `backoff` field giving the seconds to wait before calling that method again; identical requests
  should not be repeated more than once a minute. Source: https://api.stackexchange.com/docs/throttle
- Observed without a key: `quota_max: 300`, and question fields `title`, `body` (with `filter=withbody`), `tags`,
  `score`, `view_count`, `answer_count`, `is_answered`, `creation_date`, `last_activity_date`, `link`,
  `content_license` ("CC BY-SA 4.0"), `owner`.
  Source: https://api.stackexchange.com/2.3/questions?site=softwarerecs&pagesize=1&order=desc&sort=creation&filter=withbody
- Licence: user contributions are CC BY-SA (4.0 for content from 2018-05-02). Source: https://stackoverflow.com/help/licensing
- API Terms of Use: apps must show that Stack Exchange is the source of the content; a plain-text URL is enough where
  hyperlinks are not possible. Source: https://stackoverflow.com/legal/api-terms-of-use
- ML restriction: the network's Acceptable Use Policy forbids using automated tools to collect content from any
  network site or service for building, training, testing or improving machine-learning or generative-AI models
  without prior written consent. Source: https://stackoverflow.com/legal/acceptable-use-policy . The Terms of Service
  (last updated November 13, 2025) incorporate that policy. Source: https://stackoverflow.com/legal/terms-of-service/public
- Use: demand-and-pain evidence with a link and licence label on each item. Keep it out of the fine-tuning set. Drop
  `owner`. 300 requests a day at 100 items each is enough without a key.

### 6b. Wikimedia Analytics API, pageviews (demand trend per niche)

- Endpoint, observed working with monthly granularity:
  `https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/<Article_title>/monthly/<YYYYMMDDHH>/<YYYYMMDDHH>`.
  It returned 24 monthly items for 2024-12 to 2026-11 with fields `project`, `article`, `granularity`, `timestamp`,
  `access`, `agent`, `views`. Response header `cache-control: s-maxage=14400, max-age=14400`.
  Source: https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Software_as_a_service/monthly/2024120100/2026113000
- Data starts on July 1, 2015. Source: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html
- Auth: none. A `User-Agent` header is required, preferred form
  `<client name>/<version> (<contact information>) <library name>/<version>`. Wait for each request to finish before
  sending the next. Data is under CC0 1.0.
  Source: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html
- Rate limits for Wikimedia APIs: 10 requests per minute for unidentified clients, 200 per minute for an
  unauthenticated bot with a compliant User-Agent; HTTP 429 with `Retry-After`, else wait at least five seconds or back
  off exponentially. Source: https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits
- Use: one monthly series per niche keyword mapped to an article title. No text, no personal data, no ML restriction.

### 6c. Checked and rejected

- Lobsters: robots.txt lists a few named search crawlers, then sets `User-agent: *` to `Crawl-delay: 1` and
  `Disallow: /`, with a content signal of `ai-train=no`. The about page documents RSS feeds only. Avoid.
  Sources: https://lobste.rs/robots.txt , https://lobste.rs/about
- DEV (Forem) API: `GET https://dev.to/api/articles` (parameters `page`, `per_page` up to 1000, `tag`, `tags`,
  `tags_exclude`, `username`, `state`, `top`), `GET /api/articles/latest`, `GET /api/comments?a_id=`. Observed public
  read without a key; fields include `title`, `description`, `tag_list`, `published_at`, `comments_count`,
  `public_reactions_count`, `url`. robots.txt does not block `/api`. But the site terms grant only temporary,
  personal, non-commercial viewing and forbid copying or mirroring the materials, and the API docs state no rate limit.
  Not permissive enough to recommend.
  Sources: https://developers.forem.com/api/v1 , https://dev.to/api/articles?per_page=1&tag=startup , https://dev.to/robots.txt , https://dev.to/terms

## 7. Volume check for Hacker News + GitHub + YC

### Supply

Show HN posts per month, observed with
`search_by_date?tags=show_hn&hitsPerPage=0&numericFilters=created_at_i>=A,created_at_i<B[,points>=N]`
(source https://hn.algolia.com/api/v1/search_by_date ; hit counts are Algolia estimates):

| Month | All | points >= 5 | points >= 20 | Month | All | points >= 5 | points >= 20 |
|---|---|---|---|---|---|---|---|
| 2024-12 | 1,617 | 426 | 153 | 2025-12 | 3,520 | 525 | 187 |
| 2025-01 | 1,724 | 405 | 152 | 2026-01 | 4,756 | 760 | 266 |
| 2025-02 | 1,724 | 406 | 168 | 2026-02 | 6,217 | 743 | 234 |
| 2025-03 | 2,152 | 483 | 172 | 2026-03 | 5,435 | 814 | 214 |
| 2025-04 | 2,235 | 545 | 200 | 2026-04 | 3,431 | 779 | 199 |
| 2025-05 | 2,325 | 572 | 237 | 2026-05 | 2,641 | 620 | 164 |
| 2025-06 | 2,287 | 533 | 178 | 2026-06 | 3,473 | 733 | 189 |
| 2025-07 | 2,566 | 519 | 176 | 2026-07 | 4,194 | 838 | 243 |
| 2025-08 | 2,518 | 439 | 157 | 2026-08 | 3,713 | 745 | 193 |
| 2025-09 | 2,208 | 424 | 138 | 2026-09 | 3,737 | 671 | 174 |
| 2025-10 | 2,395 | 479 | 161 | 2026-10 | 4,261 | 608 | 183 |
| 2025-11 | 2,614 | 459 | 143 | 2026-11 | 4,460 | 645 | 188 |
| **Total, 24 months** | **76,203** | **14,171** | **4,469** | | | | |

- Every month at `points>=5` is under 1,000 hits, so one request per month at `hitsPerPage=1000` returns the whole
  slice (24 requests for 14,171 posts).
- Launch HN: 208 in the window. Source: https://hn.algolia.com/api/v1/search_by_date
- GitHub: 68,431 repos created in the window with 100 or more stars; 3,717 to 8,287 per month at 50 or more stars.
  Source: https://api.github.com/search/repositories
- YC batches inside the window, from `meta.json`: Winter 2025 164, Spring 2025 143, Summer 2025 167, Fall 2025 146,
  Winter 2026 197, Spring 2026 191, Summer 2026 226, Fall 2026 239. Total 1,473. Winter 2027 (27) and Summer 2027 (1)
  are also listed. Source: https://yc-oss.github.io/api/meta.json

### Plan and expected card counts

| Source | Selection | Requests | Cards |
|---|---|---|---|
| Hacker News | All 208 Launch HN, plus about 35 Show HN per month with `points>=5` and non-empty text or URL | about 30 search requests | about 1,000 |
| GitHub | Top 25 to 30 repos per month by stars with a description and topics | 24 to 48 search requests | about 600 to 700 |
| YC (optional) | Every company in the eight batches Winter 2025 to Fall 2026 | 1 file, or 8 batch files | about 1,470 |
| **Total** | | | **about 3,100 raw; about 1,650 without YC** |

- 1,500 or more cards with dates in every one of the 24 months is realistic, and still holds if YC is dropped.
- Dates: HN `created_at` and GitHub `created_at` are exact. YC has `launched_at` and `batch`; use `launched_at` and fall
  back to the batch season. In the Fall 2026 file `launched_at` ran from 2025-02-25 to 2026-12-03, so it is not simply
  the batch date.
- Funding: none of the three sources gives a funding amount. YC gives `batch`, `stage`, `status`, `team_size`.

### Deduplication

- The same product will appear as a YC company, a Launch HN or Show HN post, and a GitHub repo. Launch HN titles carry
  "(YC <batch>)"; Show HN `url` is often a `github.com/<owner>/<repo>` link; GitHub has `homepage`; YC has `website`.
- Key: normalised website host (lower case, no scheme, no `www.`, no trailing slash) or `github.com/<owner>/<repo>`;
  second pass on normalised name plus YC batch.
- Merge, do not delete: one card per product with a list of source records (platform, URL, published date). Count the
  launch once at the earliest date in the monthly series, and count later posts as mentions.
- Three records for one product posted by its own makers are not three independent sources for the evidence gate.
  Mark self-posted records so the gate can ignore them.
- Count the 1,500 after merging, and check that each of the three platforms still supplies a share on its own.

## 8. Good-citizen settings

User-Agent, one string for every source (fill in real values in config, never in code):
`<app-name>/<version> (+<public repo or course page URL>; <contact email>)`. This matches the Wikimedia preferred
form (https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html ) and
GitHub's requirement of a valid User-Agent naming the app
(https://docs.github.com/en/rest/using-the-rest-api/getting-started-with-the-rest-api ).

| Domain | Stated limit (source) | Recommended spacing | Caching | Back-off |
|---|---|---|---|---|
| `hn.algolia.com` | 10,000/h per IP (https://github.com/algolia/hn-search/blob/master/app/javascript/views/Api.tsx ) | 1 request per second, serial | Cache every response by full URL. Closed months never change enough to re-fetch; refresh only the current month | On 429, 403 or 5xx: wait 60 s, then double, 5 tries, then skip and log |
| `hacker-news.firebaseio.com` | None stated (https://github.com/HackerNews/API ) | 2 requests per second at most, serial | Cache items by id; re-fetch only items younger than 30 days | Same as above |
| `api.github.com` search | 30/min with token (https://docs.github.com/en/rest/search/search ) | 1 request every 2.5 s, serial | Cache by query and page; store `etag` and send `If-None-Match` | Obey `retry-after`; if `x-ratelimit-remaining` is 0 sleep until `x-ratelimit-reset`; else 60 s then exponential. Stop after 5 tries (https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api ) |
| `api.github.com` core | 5,000/h with token, 900 points/min (same source) | 1 request per second, serial | Same, with `etag` | Same |
| `yc-oss.github.io` | None stated | One GET of `all.json` per run, at most once a day (the mirror rebuilds daily) | Store `ETag` and `Last-Modified`; send `If-None-Match` | On error retry once after 60 s, then use the cached copy |
| `api.producthunt.com` | 6,250 complexity points per 15 min (https://api.producthunt.com/v2/docs/rate_limits/headers ) | 1 request every 2 s; pages of 20 posts | Cache by query and cursor | Read `X-Rate-Limit-Remaining`; on 429 sleep `X-Rate-Limit-Reset` seconds |
| `api.stackexchange.com` | 300/day without key; over 30/s is cut off; no identical request within a minute (https://api.stackexchange.com/docs/throttle ) | 1 request per second, `pagesize=100` | Cache by URL for 24 h | If the response has `backoff`, sleep that many seconds before the same method; stop when `quota_remaining` is 0 |
| `wikimedia.org` | 200/min with a compliant User-Agent (https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits ) | 1 request per second, serial | Cache for 24 h (server already caches 4 h) | Obey `Retry-After`; else 5 s then exponential |

General rules:

- One worker per domain, no parallel requests to the same host.
- Save every raw response with its URL and `fetched_at`; build cards from the saved copy so re-runs make no requests.
- Add random jitter (0 to 30 percent) to every back-off wait.
- No HTML pages are fetched for any source, so no robots.txt rule is touched. Re-read each robots.txt at the start of
  a run anyway and log it.
- Keep tokens (GitHub, Product Hunt) in environment variables. Getting them needs a free account; no login is ever
  automated and nothing behind a login is read.
- Private data: do not store `author`/`by` (HN), `owner`/`user` (GitHub), `makers`/`user` (Product Hunt), `owner`
  (Stack Exchange) or `partners` (YC mirror). Keep the item URL as the attribution.

### ML-training position per source

| Source | Restriction on using its text to fine-tune a model | Action |
|---|---|---|
| Hacker News | No ML clause found. YC Terms reserve rights in site content (https://www.ycombinator.com/legal/ ) | Allowed for coursework; do not publish raw text or the dataset |
| GitHub | D.9 exempts academic research and operators under 700 million monthly users; research use needs open-access publication (https://docs.github.com/en/site-policy/github-terms/github-terms-of-service , https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies ) | Allowed. Optionally keep only repos with a permissive `license.spdx_id` |
| YC via mirror | No ML clause; Terms forbid copying and derivative works of site content; mirror has no licence | Retrieval only; keep out of the fine-tuning set |
| Product Hunt | API docs: non-commercial only. Site terms not read | Allowed for non-commercial coursework, pending the site terms |
| Reddit | Forbidden without rightsholder permission (https://redditinc.com/policies/data-api-terms ) | Do not use |
| Stack Exchange | Forbidden for automated collection without written consent (https://stackoverflow.com/legal/acceptable-use-policy ) | Evidence only |
| Wikimedia pageviews | CC0 numbers | No restriction |

Lowest-risk way to build the 300 to 600 examples: write each training input from the project's own cleaned card
summary, sourced from HN and GitHub cards, and keep the source URL in the example's metadata.

## UNVERIFIED

1. Reddit free-tier numbers (commonly reported as 100 queries per minute per OAuth client and 10 per minute without
   OAuth). The Reddit Data API Wiki returned HTTP 403 behind a browser challenge:
   https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki
2. Whether new Reddit API apps now need prior approval under the Responsible Builder Policy. Page returned HTTP 403:
   https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy
3. Product Hunt site Terms of Service, including any clause on scraping or ML training. `https://www.producthunt.com/legal/terms`
   returned 403 and 404.
4. The live Product Hunt schema. The field list comes from a schema file last committed in 2019, and the hosted
   GraphQL reference did not load. Whether `makers` and `user` are redacted in live responses is not confirmed.
5. Whether the 10,000 per hour HN Search limit is still enforced. The number comes from the documentation source in
   a repo that is now archived; no rate-limit headers were returned. No separate terms-of-use page for HN Search was found.
6. That YC has no official directory API. This is an absence: none was found on YC's site, and the mirror calls
   itself unofficial.
7. The exact meaning of `launched_at` in the YC mirror. The README only gives its type (Unix timestamp).
8. Whether YC's anti-scraping clause is meant to reach use of the official HN API or of a third-party mirror. The
   reading in sections 1c and 3 is an interpretation, not a statement by YC.
9. Whether the Stack Exchange Acceptable Use Policy clause on ML training is meant to cover content obtained through
   the API under CC BY-SA. Read here as covering it, because the policy names any network "Service".
10. Stack Exchange attribution details beyond naming the source and linking (for example showing author names). The
    full attribution rules in the Terms of Service were not read.
11. Whether the Wikimedia rate-limit table applies to the Analytics API specifically. The page names the Action API
    and REST APIs in general.
12. DEV API rate limits. The API reference states none.
13. Algolia hit counts in section 7 are engine estimates (`exhaustiveNbHits` was false on the unfiltered query), so
    monthly totals may be off by a small amount.
14. Any stated request limit for the `yc-oss` GitHub Pages site. None was found.
