"""Read-across: an actionable claim about one entity ripples to the entities economically linked to it.

Expected sign for the linked entity (deterministic, explainable; 0 = ambiguous, still worth knowing):
  claim about a CUSTOMER (demand, capex, orders, capacity up/down)   -> its SUPPLIER: same sign
  claim about a SUPPLIER's price going up/down                        -> its CUSTOMER: opposite sign (cost)
  claim about a SUPPLIER's capacity/output up/down                    -> its CUSTOMER: same sign (availability)
  claim about a COMPETITOR's revenue/share/demand up/down             -> the other: opposite sign
  partner                                                             -> same sign
  peer (co-mention)                                                   -> 0
Strength = link weight x claim score/100 (x0.6 when ambiguous). Lag comes from lead_lag when both are listed.
"""

from __future__ import annotations

import re

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo.db import Claim, Entity, EntityLink, LeadLag, Ripple, session

PRICE = re.compile(r"\b(prices?|priced|pricing|asps?|contract prices?|costs?)\b", re.I)
DEMAND = re.compile(r"\b(demand|capex|capital expenditures?|orders?|backlog|revenues?|sales|shipments?|spend(ing)?|deployments?|"
                    r"bookings?|arr|run[- ]rate|guidance|purchases?|procure\w*|installed capacity)\b", re.I)
SUPPLY = re.compile(r"\b(production capacity|manufacturing capacity|capacity (expansion|increase|cut|constraint)s?|wafer starts|"
                    r"(expand\w*|add\w*|increas\w*|rais\w*|cut\w*|reduc\w*|doubl\w*)\s+(\w+\s+){0,3}capacity|"
                    r"output|yields?|supply (of|constraints?|shortages?|tight\w*|deficit)|shortages?|allocation|lead times?|sold out)\b", re.I)
# Market reactions are not fundamentals: they never propagate (and would double-count price action).
MARKET = re.compile(r"\b(stock|shares?|share price|target price|price target|market cap\w*|valuations?|p/?e|forward earnings|"
                    r"multiple|re-?rating|rall(y|ied)|sell-?off|traded?|trading)\b", re.I)


def valence(c: Claim) -> int:
    if c.direction == "up":
        return 1
    if c.direction == "down":
        return -1
    return 0


def expected_sign(c: Claim, kind: str, claim_is_about_src: bool) -> tuple[int, str]:
    v = valence(c)
    topic = f"{c.metric_key or ''} {c.text}"
    if kind == "supplier_of":
        if claim_is_about_src:      # claim about the supplier -> effect on its customer
            if PRICE.search(topic):
                return -v, "supplier price move is a cost to the customer"
            if SUPPLY.search(topic):
                return v, "supplier capacity/output changes the customer's availability"
            return 0, "supplier news, indirect for the customer"
        if DEMAND.search(topic):    # claim about the customer -> effect on its supplier
            return v, "customer demand/capex flows to the supplier"
        return 0, "customer news, indirect for the supplier"
    if kind == "competitor_of":
        if DEMAND.search(topic) or "share" in topic.lower():
            return -v, "competitor gaining/losing share or demand"
        return 0, "competitor news"
    if kind == "partner_of":
        if DEMAND.search(topic):
            return v, "partner's demand/revenue moves together"
        return 0, "partner news"
    return 0, "frequently discussed together"


async def _edge_headline(s, a: int, b: int, cache: dict) -> str | None:
    """The living note's one-line explanation of this connection (CAG context for read-across)."""
    from sqlalchemy import text as _t

    k = (min(a, b), max(a, b))
    if k not in cache:
        cache[k] = await s.scalar(_t("""SELECT headline FROM notes WHERE kind = 'edge' AND version > 0
            AND ((src_id = :a AND dst_id = :b) OR (src_id = :b AND dst_id = :a)) ORDER BY priority DESC LIMIT 1"""), {"a": a, "b": b})
    return cache[k]


async def run(claim_ids: list[int]) -> list[dict]:
    out: list[dict] = []
    heads: dict = {}
    if not claim_ids:
        return out
    async with session() as s:
        claims = (await s.scalars(select(Claim).where(Claim.id.in_(claim_ids), Claim.decision.in_(["act", "investigate"]),
                                                       Claim.status.is_distinct_from("unverified")))).all()
        tick = dict((await s.execute(select(Entity.id, Entity.ticker))).all())
        names = dict((await s.execute(select(Entity.id, Entity.name))).all())
        ll = {(a, b): (lag, corr) for a, b, lag, corr in (await s.execute(select(LeadLag.leader, LeadLag.follower, LeadLag.best_lag, LeadLag.corr))).all()}
        for c in claims:
            topic = f"{c.metric_key or ''} {c.text}"
            if (not c.entity_ids or MARKET.search(c.text) or c.metric_key == "market_prob"
                    or not (DEMAND.search(topic) or SUPPLY.search(topic) or PRICE.search(topic))):
                continue  # only demand / supply / price evidence moves linked companies' fundamentals
            links = (await s.scalars(select(EntityLink).where(EntityLink.origin != "proposed",
                (EntityLink.src.in_(c.entity_ids)) | ((EntityLink.dst.in_(c.entity_ids)) & (EntityLink.kind == "supplier_of"))))).all()
            for lk in links:
                about_src = lk.src in c.entity_ids
                target = lk.dst if about_src else lk.src
                if target in c.entity_ids:
                    continue
                sign, why = expected_sign(c, lk.kind, about_src)
                strength = round(lk.weight * (c.score or 50) / 100 * (1 if sign else 0.6), 3)
                # Keep what an analyst would want to hear about: a clear expected sign, or an act-grade claim,
                # over a link that is more than weak co-mention.
                if strength < 0.35 or (sign == 0 and c.decision != "act") or lk.kind == "peer" and strength < 0.45:
                    continue
                frm = lk.src if about_src else lk.dst
                lag = ll.get((tick.get(frm), tick.get(target))) if tick.get(frm) and tick.get(target) else None
                res = await s.execute(insert(Ripple).values(
                    claim_id=c.id, from_entity=frm, to_entity=target, link_id=lk.id, sign=sign, strength=strength,
                    lag_days=lag[0] if lag else None, lag_corr=lag[1] if lag else None,
                    explanation=f"{names.get(frm)} → {names.get(target)} ({lk.kind.replace('_', ' ')}): {why}"
                                + (f" Link note: {h}" if (h := await _edge_headline(s, frm, target, heads)) else ""),
                ).on_conflict_do_nothing(constraint="uq_ripple").returning(Ripple.id))
                rid = res.scalar()
                if rid:
                    out.append({"ripple_id": rid, "claim_id": c.id, "from": names.get(frm), "to": names.get(target),
                                "from_entity": frm, "to_entity": target, "sign": sign, "strength": strength})
        await s.commit()
    return out
