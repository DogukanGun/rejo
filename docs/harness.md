# Evidence harness

Built from the research note *Rejo: evidence ve agent harness araştırması* (23 Oct 2026). Code: `rejo/harness/`.

**Why.** A podcast, video, post or news story can say something; that does not make it true. Before a claim may move a
thesis probability, the harness looks for the original source behind it and records a bounded verdict. The work is done
once per claim, in the shared worker, and the result is linked to every thesis that uses it. Users' books and notes
stay separate from this shared evidence.

## Flow

```
new claim ─ gate.stage ─┬─ primary record (filing, regulator, XBRL, company IR domain) ─────────► counts
                        └─ staged ─► jobs (verify_claim) ─► verify_claim():
                               1 decompose   atomic claims, type, scope; transcript risk flags
                               2 reuse       fresh verification with the same scope (numbers must match)
                               3 corpus      rejo's own evidence first
                               4 research    ReAct loop: search (URLs only) → open document → grade passages
                                             (right company / period / metric / whole claim?) → counter-search
                               5 verdict     reason model; MIXED/CONTRADICTED re-asked of the audit model
                               6 publish     code: quote verbatim in the document, number matches, company named,
                                             period fits, independent origins; failures are dropped
                          ─► verifications + evidence rows ─► gate: SUPPORTED → promoted, CONTRADICTED → blocked,
                             INSUFFICIENT / ATTRIBUTED_ONLY → stay staged (visible, never move a probability)
```

Verdicts: `SUPPORTED`, `CONTRADICTED`, `MIXED`, `INSUFFICIENT`, `ATTRIBUTED_ONLY` (it was said; the content is not
confirmed). Forecasts are at most `ATTRIBUTED_ONLY`, with `resolves_at`. One secondary story is not confirmation:
`SUPPORTED` needs a primary/official passage or two independent origins (reprints of one wire story count once).

## Limits (experimental starting values)
| setting | default | meaning |
|---|---|---|
| `VERIFY_DAILY_BUDGET_USD` | 8 | model calls + web search, ledger `verify` |
| `VERIFY_MAX_QUERIES` / `VERIFY_MAX_PAGES` | 5 / 8 | per claim |
| `VERIFY_JOB_USD` / `VERIFY_JOB_SECONDS` | 0.30 / 240 | per claim (web search is most of it: ~$0.02–0.05 a call) |
| `VERIFY_CONCURRENCY` | 2 | jobs at once (RAM) |
| `VERIFY_GATE` | false | shadow mode until the eval says otherwise |

When a limit is hit the job returns the unresolved question (`INSUFFICIENT` + `open_question`), never a guess.

## Sources and refusals
Pages are fetched once into `documents`. robots.txt is honoured (RFC 9309). A bot wall, login or paywall is recorded
as `access=blocked|paywall` and the harness picks another source; nothing retries around it. Podcast transcripts come
from the publisher's `<podcast:transcript>` file; YouTube captions are not downloaded (the Data API requires edit
rights) and pages are not scraped. Speech recognition is deferred.

## Durable state
`jobs` holds every job with an idempotent key, attempts, backoff, dead letters and a checkpoint after each research
step. A killed worker loses nothing: the reaper re-queues stale locks after 15 minutes and the job resumes from its
checkpoint. Every model and search call is in `llm_calls` with `job_id`, `prompt_version` and tokens.
`harness_memory` keeps lessons (bad company matches, dead queries, refused domains) that later runs read.

## Turning the gate on
1. `/admin/labels` → *Draw sample (100)* → label from the original sources (no model hints are shown).
2. `uv run python -m rejo.evals verify --arm A`, then `--arm B`, then `--arm C` (B and C cost ~$5–15 each on the
   verify ledger; raise `VERIFY_DAILY_BUDGET_USD` for that run if needed). The report lands in `docs/evals/`.
3. If C's false-support rate is clearly below A's (look at the intervals, not the points) set `VERIFY_GATE=true` in
   `deploy/.env.prod` and restart `api` and `realtime`.

Thesis probability updating stays a separate modelling problem: more supporting sources is not by itself a reason to
raise a probability.
