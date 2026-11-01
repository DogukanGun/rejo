"""Book X-ray: the user's long/short positions seen through the transmission graph.

  dependencies   every company (listed or private) and every supplier country the book depends on, within two hops,
                 summed as position weight x dependency, split long / short / net
  shared         longs and shorts that hang on the same driver: concentrations (same side) and accidental hedges or
                 doubled-up risk (opposite sides, by the sign the calibration measured for that link class)
  shock          a move at any company, propagated to every position with the calibrated same-day pass-through:
                 estimated P&L by position, each with its path
  gaps           open transmission gaps on names in the book
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from rejo.auth import uid
from rejo.db import BookPosition, Entity, session
from rejo.transmission import propagate
from rejo.transmission.calibrate import coarse
from rejo.transmission.gap import coefficients, same_day
from rejo.transmission.graph import Graph


async def positions(book: str = "main") -> list[dict]:
    async with session() as s:
        rows = (await s.execute(text("""SELECT p.id, p.entity_id, e.name, e.ticker, e.sector, e.industry, p.side, p.weight, p.entry_date, p.note, p.source
            FROM book_positions p JOIN entities e ON e.id = p.entity_id WHERE p.book = :b AND p.user_id = :u ORDER BY p.side, p.weight DESC"""),
            {"b": book, "u": uid()})).mappings().all()
    return [dict(r) for r in rows]


async def save(rows: list[dict], book: str = "main", replace: bool = True) -> dict:
    """rows: [{ticker|entity_id, side, weight, note?}]. Unknown tickers are reported, not invented."""
    async with session() as s:
        by_tk = {t.upper(): i for i, t in (await s.execute(text("SELECT id, ticker FROM entities WHERE ticker IS NOT NULL"))).all()}
        if replace:
            await s.execute(BookPosition.__table__.delete().where(BookPosition.book == book, BookPosition.source == "manual",
                                                                  BookPosition.user_id == uid()))
        ok, unknown = 0, []
        for r in rows:
            eid = r.get("entity_id") or by_tk.get(str(r.get("ticker", "")).upper().strip())
            if not eid:
                unknown.append(r.get("ticker"))
                continue
            w = float(r.get("weight") or 0)
            side = (r.get("side") or ("short" if w < 0 else "long")).lower()
            st = insert(BookPosition).values(user_id=uid(), book=book, entity_id=eid, side="short" if side.startswith("s") else "long",
                                             weight=abs(w), note=r.get("note"), source="manual")
            await s.execute(st.on_conflict_do_update(constraint="uq_book_position",
                                                     set_={"side": st.excluded.side, "weight": st.excluded.weight, "note": st.excluded.note}))
            ok += 1
        await s.commit()
    return {"saved": ok, "unknown": unknown}


def parse_csv(raw: str) -> list[dict]:
    """ticker, weight[, side][, note] with or without a header; a negative weight means short."""
    out = []
    for row in csv.reader(io.StringIO(raw.strip())):
        cells = [c.strip() for c in row if c.strip()]
        if not cells or cells[0].lower() in ("ticker", "symbol"):
            continue
        try:
            w = float(cells[1].replace("%", "")) if len(cells) > 1 else 1.0
        except ValueError:
            continue
        side = cells[2] if len(cells) > 2 and cells[2].lower()[:1] in ("l", "s") else None
        out.append({"ticker": cells[0], "weight": w, "side": side or ("short" if w < 0 else "long"),
                    "note": cells[3] if len(cells) > 3 else None})
    return out


async def import_decisions(book: str = "main") -> int:
    """Open positions from thesis decisions (open/add not followed by close) join the book as source 'thesis'."""
    async with session() as s:
        rows = (await s.execute(text("""
            SELECT DISTINCT ON (e.id) e.id, d.side, coalesce(d.size_pct, 1) FROM decisions d JOIN entities e ON upper(e.ticker) = upper(d.ticker)
            WHERE d.user_id = :u AND d.action IN ('open','add') AND NOT EXISTS (SELECT 1 FROM decisions c WHERE c.user_id = :u
              AND c.ticker = d.ticker AND c.action = 'close' AND c.created_at > d.created_at)
            ORDER BY e.id, d.created_at DESC"""), {"u": uid()})).all()
        for eid, side, size in rows:
            st = insert(BookPosition).values(user_id=uid(), book=book, entity_id=eid, side="short" if (side or "").lower().startswith("s") else "long",
                                             weight=abs(size), source="thesis")
            await s.execute(st.on_conflict_do_nothing())
        await s.commit()
    return len(rows)


COUNTRY_ALIAS = {"South Korea": "Korea", "Republic of Korea": "Korea", "USA": "United States", "US": "United States",
                 "UK": "United Kingdom", "Côte d'Ivoire": "Ivory Coast", "PRC": "China"}


METHOD = ("Dependencies: a position's direct suppliers and customers with link weight >= 0.2, plus its suppliers' "
          "suppliers at weight x weight x 0.6 (kept when >= 0.2). Peers are competitors, not dependencies. A driver is a "
          "company at least two positions depend on; its exposure is the sum of position weight x dependency, as a share "
          "of gross. Link weights come from how a link is known (filing, verified research, extracted text, model "
          "proposal) and its stated importance. A relationship graph maps stated dependencies; it does not measure the "
          "loss a shock would cause. The shock estimate uses same-day betas calibrated per link class.")


def quality_class(receipt: dict | None) -> str:
    """verified: stated by someone and confirmed on the page; cited: stated but not confirmed; inferred: nobody stated it."""
    r = receipt or {}
    disc = r.get("disclosure")
    if disc in (None, "inferred", "curated"):
        return "inferred" if disc != "curated" else "cited"
    if r.get("status") == "verified" or (r.get("status") is None and r.get("last_verified")):
        return "verified"
    return "cited"


def dependency_detail(g: Graph, eid: int) -> dict[int, tuple[float, str, list[dict]]]:
    """What a company actually depends on: its suppliers and customers (edge weight), and its suppliers' suppliers
    (decayed). Peers are competitors, not dependencies, and are left out. Each comes with the receipts of its hops."""
    out: dict[int, tuple[float, str, list[dict]]] = {}
    for other, role, e in g.neighbours(eid):
        if role in ("supplier", "customer") and e.weight >= 0.2 and e.weight > out.get(other, (0,))[0]:
            out[other] = (e.weight, role, [{**(e.receipt or {}), "from": eid, "to": other, "role": role}])
    for sup, (w1, role, rec) in list(out.items()):
        if role != "supplier":
            continue
        for other, r2, e2 in g.neighbours(sup):
            if r2 == "supplier" and other != eid and other not in out:
                x = w1 * e2.weight * 0.6
                if x >= 0.2:
                    out[other] = (x, "supplier.supplier", rec + [{**(e2.receipt or {}), "from": sup, "to": other, "role": r2}])
    return out


def dependencies(g: Graph, eid: int) -> dict[int, tuple[float, str]]:
    return {k: (x, cls) for k, (x, cls, _) in dependency_detail(g, eid).items()}


def _sign(side: str) -> int:
    return -1 if side == "short" else 1


async def xray(g: Graph, book: str = "main") -> dict:
    pos = await positions(book)
    if not pos:
        return {"positions": [], "drivers": [], "countries": [], "shared": []}
    cal = await coefficients()
    async with session() as s:
        country = dict((await s.execute(text("SELECT id, coalesce(country, 'unknown') FROM entities"))).all())
        listed = {r[0]: r[1] for r in (await s.execute(text("SELECT id, in_universe FROM entities"))).all()}
    drivers: dict[int, dict] = defaultdict(lambda: {"long": 0.0, "short": 0.0, "positions": [],
                                                     "quality": {"verified": 0.0, "cited": 0.0, "inferred": 0.0}})
    countries: dict[str, dict] = defaultdict(lambda: {"long": 0.0, "short": 0.0})
    gross = sum(p["weight"] for p in pos) or 1.0
    for p in pos:
        detail = dependency_detail(g, p["entity_id"])
        deps = {k: (x, cls) for k, (x, cls, _) in detail.items()}
        for node, (x, cls, rec) in detail.items():
            d = drivers[node]
            d[p["side"]] += p["weight"] * x
            # A chain is only as good as its weakest hop.
            q = min((quality_class(r) for r in rec), key=["inferred", "cited", "verified"].index)
            d["quality"][q] += p["weight"] * x
            d["positions"].append({"ticker": p["ticker"], "side": p["side"], "weight": p["weight"], "dependency": round(x, 2),
                                   "via": cls, "quality": q, "path": [{"from": g.names.get(r["from"]), "to": g.names.get(r["to"]),
                                                                       "role": r["role"], "disclosure": r.get("disclosure"),
                                                                       "link": r.get("link"), "quote": r.get("quote"),
                                                                       "url": r.get("url"), "note": r.get("note"),
                                                                       "last_verified": r.get("last_verified")} for r in rec]})
        # Supply-base geography: each position's direct suppliers, as shares of that position's supplier weight.
        sup = {n: x for n, (x, cls) in deps.items() if cls == "supplier" and country.get(n) not in (None, "", "unknown")}
        tot = sum(sup.values())
        for n, x in sup.items():
            c = COUNTRY_ALIAS.get(country[n], country[n])
            countries[c][p["side"]] += p["weight"] * x / tot
    out_drivers = []
    for node, d in drivers.items():
        if len(d["positions"]) < 2:
            continue
        out_drivers.append({"entity_id": node, "name": g.names.get(node), "ticker": g.listed.get(node), "private": not listed.get(node),
                            "long": round(d["long"] / gross, 4), "short": round(d["short"] / gross, 4),
                            "net": round((d["long"] - d["short"]) / gross, 4), "gross": round((d["long"] + d["short"]) / gross, 4),
                            "quality": {k: round(v / max(1e-9, d["long"] + d["short"]), 3) for k, v in d["quality"].items()},
                            "positions": sorted(d["positions"], key=lambda x: -x["weight"] * x["dependency"])})
    out_drivers.sort(key=lambda d: -d["gross"])
    # Shared drivers between a long and a short: is the short hedging the long's exposure, or doubling it?
    shared = []
    held = {p["entity_id"]: p for p in pos}
    for d in out_drivers[:80]:
        sides = {x["side"] for x in d["positions"]}
        if len(d["positions"]) >= 2:
            longs = [x for x in d["positions"] if x["side"] == "long"]
            shorts = [x for x in d["positions"] if x["side"] == "short"]
            kind = "concentration" if not shorts or not longs else "offset"
            shared.append({"driver": d["name"], "entity_id": d["entity_id"], "ticker": d["ticker"], "private": d["private"], "kind": kind,
                           "net": d["net"], "longs": longs, "shorts": shorts,
                           "note": (f"{len(longs)} longs lean on {d['name']}: one shock hits them together" if kind == "concentration"
                                    else f"long and short both hang on {d['name']}: net {d['net'] * 100:+.1f}% of book")})
    tot = {k: sum(d["quality"][k] for d in drivers.values()) for k in ("verified", "cited", "inferred")}
    allw = sum(tot.values()) or 1.0
    return {"positions": pos, "gross": gross, "drivers": out_drivers[:60], "method": METHOD,
            "quality": {k: round(v / allw, 3) for k, v in tot.items()},
            "countries": sorted([{"country": c, "long": round(v["long"] / gross, 4), "short": round(v["short"] / gross, 4),
                                  "net": round((v["long"] - v["short"]) / gross, 4)} for c, v in countries.items()], key=lambda x: -abs(x["net"]))[:20],
            "shared": shared[:30], "held": list(held)}


async def shock(g: Graph, entity_id: int, move: float, book: str = "main") -> dict:
    """P&L of the book if `entity_id` moves by `move` (e.g. -0.10), via the calibrated same-day pass-through."""
    pos = await positions(book)
    cal = await coefficients()
    ps = propagate.paths_from(g, entity_id)
    rows, total = [], 0.0
    for p in pos:
        if p["entity_id"] == entity_id:
            r_move, why, path = move, "the shocked company itself", None
        else:
            paths = ps.get(p["entity_id"])
            if not paths:
                continue
            cls = coarse(paths[0].link_class)
            c = same_day(cal, cls)
            if c is None:
                rows.append({**p, "move": None, "pnl": None, "why": f"linked ({cls}) but no measurable same-day pass-through for this link type",
                             "path": propagate.describe(g, paths[0])})
                continue
            r_move = c.beta * propagate.exposure(paths) * move
            why, path = f"{cls}: {c.beta:.2f} x exposure {propagate.exposure(paths):.2f}", propagate.describe(g, paths[0])
        pnl = _sign(p["side"]) * p["weight"] / 100 * r_move
        total += pnl
        rows.append({**p, "move": r_move, "pnl": pnl, "why": why, "path": path})
    rows.sort(key=lambda r: (r["pnl"] is None, r["pnl"] or 0))
    async with session() as s:
        e = await s.get(Entity, entity_id)
    return {"shocked": {"entity_id": entity_id, "name": e.name if e else None, "ticker": e.ticker if e else None, "move": move},
            "total_pnl": total, "rows": rows}
