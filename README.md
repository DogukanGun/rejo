# rejo

Evidence-to-thesis research for the AI stack (energy → semis → cloud → models → apps).
It is the successor to Dragonfly: it keeps Dragonfly's working fetchers and its thesis model, adds the
discipline of dragonfly-brain, and builds the loop that Dragonfly left as stubs.

```
sources (998, from the tracker sheet)
  └─ resolve: find + probe a live access point per source ──► fetch (worker, hourly)
        items (write-once, content-hash keyed, fetch_runs health + capture guard)
          └─ extract (Grok 4.20, keyword-gated; markets parsed by code): atomic claims, each with a verbatim quote that code verifies
                └─ score (deterministic): tier · provenance · class · novelty · corroboration · recency → discard/monitor/investigate/act
                      └─ thesis (Grok 4.20 reasoning plan + draft, Grok 4.5 audit): every statement cites claim ids; falsifiers are machine-checkable
                            └─ monitor: new claims × open falsifiers → thesis events → revise (new version supersedes, nothing deleted)
```

## Run it

```bash
docker compose up -d                       # Postgres 16 + pgvector on :5434
cp .env.example .env                       # add XAI_API_KEY (all model calls + X; Anthropic is not used)
uv sync && uv run alembic upgrade head
uv run python -m rejo.sources.import_tracker data/input/dragonfly-source-tracker-signals.xlsx
uv run python -m rejo.sources.resolve --all          # writes data/resolution-report.csv
uv run python -m rejo.worker --once                  # fetch → extract → score → monitor
uv run uvicorn rejo.api.app:app --port 8000
cd web && npm install && npm run dev                 # http://localhost:3000
```

Other commands:

| | |
|---|---|
| `uv run python -m rejo.sources.resolve --unresolved` | retry dead/partial sources |
| `uv run python -m rejo.worker --once --steps fetch --channel Podcasts` | one step, one channel |
| `uv run python -m rejo.worker` | scheduled: fetch hourly, extract→score→monitor every 15 min |
| `uv run python -m rejo.evals golden` | golden questions; exits 1 on regression |
| `uv run python -m rejo.evals replay --days 14` | blind replay with an evidence cutoff |
| `uv run pytest` | end-to-end loop test with a scripted LLM |

## Layout

| Path | What |
|---|---|
| `rejo/sources/import_tracker.py` | tracker workbook → `sources` (all 997 rows + the "Quatry"/Quartr row only on the Filings tab) |
| `rejo/sources/resolve.py` | channel rules + curated specs + feed discovery, every candidate probed live |
| `rejo/sources/curated.py` | hand-researched access points (APIs, licensed outlets, sources with no URL) |
| `rejo/fetchers/` | one fetcher per **access method** (rss, hn, x, arxiv, openalex, polymarket, kalshi, edgar, edgar_fts, federalregister, huggingface, openrouter, pkgstats, web_links, web_page) |
| `rejo/store/ingest.py` | write-once item store, fetch-run health, capture guard |
| `rejo/evidence/` | `extract.py` (claims + quote verification), `entities.py` (rule-first resolution, review queue), `score.py` |
| `rejo/thesis/` | `build.py` (plan → retrieve → draft → verify → audit → persist), `monitor.py`, `priced_in.py`, `retrieve.py` |
| `rejo/llm.py` | the single LLM client: xAI Grok, strict JSON-schema outputs, per-call cost booked in `spend`, daily budget |
| `rejo/fetchers/x_grok.py` | X via xAI `x_search` (10 handles/call), every cited post re-read verbatim from X syndication |
| `rejo/api/app.py`, `web/` | FastAPI + Next.js UI: overview, sources, evidence feed, theses, review queue |

## What came from where

* **Dragonfly** (`~/Dev/dragonfly`):
  * `RawItem`, HTML-to-text and feed discovery (`source/fetcher/base.py`, `logic/discovery/feeds_generic.py`);
  * the YouTube handle → channel-feed approach;
  * the Substack, arXiv, HN, Polymarket and EDGAR access patterns;
  * the `Thesis` shape (`mechanism/thesis_kg/.../thesis/agent.py`);
  * the `SourceEval` decision ladder (`source/logic/quality/contract.py`), now actually implemented.
* **dragonfly-brain**, ideas only (no data was copied):
  * supersede, never delete;
  * an evidence class on every claim, and mandatory citations;
  * rule-first identity resolution with a review queue;
  * idempotent writes and a capture guard;
  * regression evals and a blind replay with a time cutoff;
  * source text is data, never instructions;
  * code finds the facts, a model writes the words.
* **Dropped from Dragonfly:**
  * Kafka, Temporal and EKS, until scale needs them;
  * three overlapping fetcher registries (now one, keyed by access method);
  * five LLM clients (now one);
  * three database-access patterns (now one).

## Cost controls (xAI only)

All paid calls go to xAI and are booked from xAI's own `cost_in_usd_ticks` into the `spend` table.

* **Extraction budget** (`LLM_DAILY_BUDGET_USD`, default $5): extraction stops for the day when it is reached; the remaining items stay pending. Measured cost is about $0.0012 per item. A free keyword gate skips off-topic items, and market snapshots become claims without any model call.
* **X budget** (`X_DAILY_BUDGET_USD`, default $2): measured cost is about $0.05 per account per sweep, so a full sweep of all 711 accounts is about $35. The sweep is ordered by tier and stops at the cap. Accounts are swept on a cadence: tier A every 12h, B daily, C and U every 2 days, tier X and off-stack weekly.
* **Thesis builds** are not capped: a requested thesis always finishes.

## Not built yet

* The full Dragonfly filings parser (`source/parser/filings`: section labels, XBRL, Asian exchanges) is not ported. EDGAR filing indexes and 8-K/6-K text are fetched today.
* Embeddings are not wired. Retrieval is Postgres full-text plus entity overlap; the `embedding` columns exist and are left empty.
* Podcast and YouTube transcripts are not fetched. Items carry show notes and descriptions; the RSS fetcher records a podcast's transcript URL when its feed offers one.
