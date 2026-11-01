"""The evidence harness: the control layer that checks a claim against its original sources before it may move a thesis.

"Speaker X said this" and "what X said is true" are different claims. A transcript supports the first; the second needs
the document, the data or a direct statement. The harness gives the model tools, keeps each job's state in Postgres,
tracks what is still missing, caps queries / pages / dollars, and audits the output in code before anything is written.

  jobs        persistent queue (idempotent keys, retries, dead letters, checkpoints, stale-lock reaper)
  budget      per-job and daily limits; running out returns INSUFFICIENT with the open question, never a guess
  documents   fetch + cache pages/PDFs; robots.txt and bot walls are recorded as refusals, never worked around
  origin      shared-origin keys: ten syndicated copies of one wire story are one piece of evidence
  tools       corpus search, web search (URLs only), passage finding (code, no model)
  loop        the research loop: the model picks the next action, the harness runs it (ReAct + lessons memory)
  verify      verify_claim(): decompose -> reuse -> research -> grade -> verdict -> publish check
  gate        which claims may move theses (primary, or SUPPORTED) and what gets queued
  transcripts podcast:transcript files -> timed, speaker-attributed segments
  worker      the loop the realtime service runs

Provider-independent by design: verify_claim() only needs `llm.structured` and the xAI web_search tool.
"""
