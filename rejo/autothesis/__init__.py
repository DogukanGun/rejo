"""Autonomous thesis engine: when a topic has enough independent, trustworthy evidence, rejo writes the thesis.

  readiness (code)   score topics (entity, entity+metric, ripple target) against hard evidence gates
  question (cheap)   one bulk call turns a ready topic into a falsifiable investment question, or declines
  run                daily-capped tick: revise stale theses, build new ones, publish thesis.auto
  backfill           blind-replay theses as of past dates, replayed forward for a provisional track record
"""
