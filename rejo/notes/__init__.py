"""Living knowledge notes: context-augmented generation for rejo.

Every covered company and every company<->company connection has a Markdown note under data/notes/. An agent
rewrites a note (at most hourly) when new evidence touches it; each version is kept. The notes are the curated
context injected into thesis drafting, the idea engine and read-across, while claims stay the citable receipts.

  store    keys, file paths, rows, versions
  schema   what the writer must return (structured, cited)
  render   structure -> Markdown (deterministic layout, parses back)
  write    gather inputs -> one cheap model call -> verify receipts -> render -> save
  dirty    mark notes stale when claims, ripples or links touch them (SQL only)
  run      seed every note; the debounced rebuild loop within the notes budget
  context  pick and trim notes for a prompt
"""
