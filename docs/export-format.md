# Thesis evidence record · `rejo.thesis-record/1`

`GET /theses/{id}/export.json` returns everything needed to re-check a thesis outside rejo. The IC memo
(`/theses/{id}/memo`, printable) is the human summary; this record is the portable audit trail.

```jsonc
{
  "format": "rejo.thesis-record/1",
  "exported_at": "2026-10-24T12:00:00+00:00",
  "thesis_id": 51, "lineage_id": 51,
  "evidence_confidence": {"score": 0.62, "label": "moderate",
    "parts": {"n_support": 9, "n_counter": 3, "quality": 0.56, "origins": 6, "freshness": 1.0, "unaddressed_contradictions": 1}},
  "versions": [{                       // every version of the thesis, oldest first
    "id": 51, "version": 1, "status": "superseded", "created_at": "...",
    "title": "...", "claim": "...", "stance": "long|short|neutral",
    "outcome": "resolves YES if ...",  // null: the probability is a research assessment, not calibrated
    "resolution_metric": "revenue_growth", "horizon": "2027-10-24",
    "probability": 0.43, "probability_at_start": 0.5, "probability_kind": "outcome|assessment",
    "model_confidence": 0.6,
    "cause": {"event_ids": [..], "belief_update_ids": [..]},   // what made this version (revisions only)
    "parent_id": null, "audit": {...}, "gaps": ["..."],
    "pillars": [{"id": 1, "text": "...", "p_prior": 0.6, "p": 0.52, "metric": null}],
    "kill_facts": [{"id": 3, "description": "...", "metric": "...", "comparator": "<", "threshold": 0, "effect": "kill_risk", "status": "open"}],
    "evidence": [{"claim_id": 123, "role": "support|counter|context", "note": "..."}],
    "events": [{"id": 9, "kind": "kill_risk", "match": "metric", "detail": "...", "claim_id": 456, "reviewed": true, "created_at": "..."}]
  }],
  "belief_updates": [{                 // every probability move; reversals are new rows (dispute, review, reverify)
    "id": 77, "thesis_id": 51, "pillar_id": 1, "claim_id": 123, "log_lr": -0.21,
    "p_before": 0.6, "p_after": 0.55, "thesis_p_before": 0.5, "thesis_p_after": 0.47,
    "rationale": "...", "source": "evidence|kill_fact|reverify|dispute|review|replay", "created_at": "..."}],
  "reviews": [{"id": 4, "thesis_id": 52, "user_id": 3, "target": "version|event|belief_update|thesis",
               "target_id": 52, "action": "approve|reject|accept|dismiss|dispute|note", "note": "...", "created_at": "..."}],
  "claims": [{                         // every claim cited by any version or used by any belief move
    "id": 123, "text": "...", "quote": "verbatim span from the document", "as_of": "2026-09-30",
    "metric": "...", "value": 12.0, "unit": "%", "evidence_class": "factual|signal|opinion", "status": "...",
    "speaker": null, "start_s": null, "end_s": null,
    "source": {"id": "...", "name": "...", "channel": "...", "tier": "A"},
    "document": {"url": "https://...", "title": "...", "published_at": "...", "kind": "article|filing|transcript|..."},
    "verification": {                  // the latest original-source check, if any (rejo/harness)
      "verdict": "SUPPORTED|CONTRADICTED|MIXED|INSUFFICIENT|ATTRIBUTED_ONLY", "rationale": "...", "open_question": null,
      "policy_version": "verify-2026-10-24.1", "model": "...", "checked_at": "...",
      "passages": [{"relation": "supports|contradicts|context", "grade": "correct|ambiguous", "quote": "...",
                    "url": "...", "source_kind": "primary|official|secondary|...", "origin": "...",
                    "locator": {"offset": 1200, "page": 4}, "published_at": "..."}]}}]
}
```

Rules a consumer can rely on:
- every `quote` is a verbatim span of its `document` (claims) or of the fetched page (passages);
- nothing is deleted: a reversed move appears as a later belief update with the opposite `log_lr`;
- `probability_kind = "assessment"` means no outcome was defined, and the number should not be scored.
