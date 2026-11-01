"""Thesis documents: one living, co-edited document per thesis lineage (Tiptap + Yjs, served by the collab server in
`collab/`), seeded from the current version, published back as a proposed new version, and commented on in place.

  seed      thesis version -> ProseMirror JSON (title, claim, outcome, mechanism with citations, pillars, kill facts)
  tokens    short-lived HMAC tokens the collab server checks: who, which company, which document, read-only or not
  publish   document JSON -> a proposed thesis version (pillars, kill facts, outcome, cited evidence)
  comments  threads anchored with Yjs relative positions; mentions reach the colleague's inbox

Node types shared with the editor and the collab server (packages/thesis-doc): citation (inline, claimId),
pillar (block, p), killFact (block, effect/metric/comparator/threshold), outcome (block, by)."""
