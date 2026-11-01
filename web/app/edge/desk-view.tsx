"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { Logo } from "@/components/brand";
import { Chip, Empty, PageHead } from "@/components/ui";
import { ImpactRow } from "@/components/transmission/GapCard";

const KIND: Record<string, string> = { earnings: "Print", move: "Big move", claim: "New evidence", upcoming: "Reports soon" };
const CLASS: Record<string, string> = {
  peer: "Competitors", customer: "Customers", supplier: "Suppliers", shares_customer: "Same customers", shares_supplier: "Same suppliers",
  "supplier.supplier": "Supplier's supplier", "customer.customer": "Customer's customer", peer2: "Two steps (peer)", far: "Three steps",
};

/** The Transmission Desk: something happened at one company; who else it reaches, by how much, and what has not moved yet. */
export function DeskView({ initial }: { initial: any }) {
  const { open } = usePeek();
  const [d, setD] = useState(initial);
  const [view, setView] = useState<"live" | "upcoming">("live");
  const [bookOnly, setBookOnly] = useState(false);
  const [showCal, setShowCal] = useState(false);
  useLiveRefresh(["transmission.updated"], () => capi("/transmission/desk?limit=300").then(setD).catch(() => {}), 2000);

  const evs = useMemo(() => (d.events as any[])
    .filter((e) => view === "upcoming" ? e.kind === "upcoming" : e.kind !== "upcoming")
    .map((e) => ({ ...e, impacts: e.impacts.filter((i: any) => !bookOnly || i.in_book) }))
    .filter((e) => e.impacts.length), [d, view, bookOnly]);
  const lead = view === "live" ? evs.flatMap((e) => e.impacts.filter((i: any) => i.status === "open").map((i: any) => ({ ...i, ev: e })))
    .sort((a, b) => Math.abs(b.gap ?? 0) - Math.abs(a.gap ?? 0)).slice(0, 3) : [];
  const tr = d.track_record ?? {};
  const cal = (d.calibration ?? []).filter((c: any) => c.window === "0-1");

  return (
    <div className="mx-auto max-w-[1400px] px-8 py-7">
      <PageHead eyebrow="Edge · transmission" title="What hasn't moved yet"
        subtitle="When something happens at one company, rejo follows it along every supplier, customer and competitor link, through private suppliers too, to every listed name it reaches. For each one: how much the link says it should move (measured on five years of prints), how much it has moved, what is left, and whether estimates have caught up." />

      {lead.length > 0 && (
        <section className="mt-6 grid gap-6 border-y-2 border-y-fg py-5 md:grid-cols-3">
          {lead.map((i: any) => (
            <div key={i.id}>
              <div className="flex items-center gap-2"><Logo id={i.target_id} size={24} radius={2} name={i.target_ticker} /><span className="kicker">{i.target_ticker} · gap {pct(i.gap, 2)}</span></div>
              <div className="headline mt-1.5 text-[23px] leading-tight">
                {i.ev.source_name}'s {i.ev.kind === "earnings" ? "print" : "move"} should move {i.target_name} <em>{pct(i.expected, 1)}</em>; so far {pct(i.realized, 1)}</div>
              <div className="mt-1 text-xs text-fg-2">{i.next_report ? `${i.target_ticker} reports ${fmtDate(i.next_report)}` : ""}{i.consensus_rev != null && Math.abs(i.consensus_rev) < 0.002 ? " · estimates haven't moved" : ""}</div>
            </div>))}
        </section>)}

      <div className="mt-6 grid gap-10 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Chip active={view === "live"} onClick={() => setView("live")}>Live events</Chip>
            <Chip active={view === "upcoming"} onClick={() => setView("upcoming")}>Reporting soon: who moves</Chip>
            <Chip active={bookOnly} onClick={() => setBookOnly((x) => !x)}>Only my book</Chip>
            <span className="ml-auto text-xs text-muted">{evs.length} events</span>
          </div>
          {!evs.length ? <Empty>{bookOnly ? "Nothing touches your book right now." : "No events in this view."}</Empty> : evs.slice(0, 40).map((e) => (
            <section key={e.event_id} className="mb-7">
              <div className="flex items-baseline gap-2 border-b-2 border-b-fg pb-1.5">
                <Logo id={e.source_id} size={22} radius={2} name={e.source_ticker} />
                <span className="kicker">{KIND[e.kind] ?? e.kind} · {fmtDate(e.day)}</span>
                {e.kind !== "upcoming" && <span className={`num text-sm font-[700] ${e.shock > 0 ? "text-up" : "text-down"}`}>{pct(e.shock, 1)}</span>}
                {e.meta?.hypothetical && <span className="text-2xs text-[var(--warn)]">prices have not reacted yet</span>}
              </div>
              <h3 className="headline mt-1.5 text-xl leading-snug">{e.title}
                {e.claim_id && <button onClick={() => open(`claim:${e.claim_id}`)} className="receipt ml-1">C{e.claim_id}</button>}</h3>
              <div className="mt-1">{e.impacts.slice(0, 8).map((i: any) => <ImpactRow key={i.id} it={i} scenario={e.kind === "upcoming"} />)}</div>
              {e.impacts.length > 8 && <p className="text-2xs text-muted">+{e.impacts.length - 8} more linked names</p>}
              {e.kind !== "upcoming" && <button onClick={() => open(`event:${e.event_id}`)}
                className="mt-1 text-xs font-[600] text-accent-ink hover:underline">Follow the path: event → companies → your assumptions → your book →</button>}
            </section>))}
        </div>

        <aside className="space-y-7">
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">How much travels along each link</h3>
            <p className="mb-2 text-xs text-fg-2">Share of the source's move that reaches a linked company on the same two days, measured on five years of prints ({cal.reduce((n: number, c: any) => n + c.n, 0).toLocaleString()} pairs); held-out last year in brackets.</p>
            <table className="w-full text-xs"><tbody>{cal.sort((a: any, b: any) => Math.abs(b.beta / b.se) - Math.abs(a.beta / a.se)).map((c: any) => {
              const t = c.beta / c.se, ok = Math.abs(t) >= 2 && (c.oos_beta == null || Math.sign(c.oos_beta) === Math.sign(c.beta));
              return (<tr key={c.link_class} className={`border-b border-line ${ok ? "" : "text-muted"}`}>
                <td className="py-1">{CLASS[c.link_class] ?? c.link_class}</td>
                <td className="num text-right font-[600]">{(c.beta * 100).toFixed(0)}%</td>
                <td className="num text-right">{c.oos_beta != null ? `(${(c.oos_beta * 100).toFixed(0)}%)` : ""}</td>
                <td className="text-right">{ok ? "used" : "not used"}</td></tr>);
            })}</tbody></table>
            <button onClick={() => setShowCal((x) => !x)} className="mt-1 text-2xs text-accent-ink hover:underline">{showCal ? "Hide" : "Method and drift test"}</button>
            {showCal && <div className="mt-2 space-y-1.5 text-2xs text-fg-2">
              <p>Expected move = pass-through for the link type × exposure along the strongest paths × the source's two-day move versus its sector. A name that moved far the other way is marked as having its own news, not as a gap.</p>
              <p>Delayed catch-up (days 2–40) is measured too. No link type has yet shown it robustly on held-out data, so rejo does not call drift; the track record below decides when it does.</p>
              <p>Links come from today's graph; using them on five years of history assumes the relationships existed then.</p>
            </div>}
          </section>
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Track record</h3>
            {!tr.n ? <p className="text-xs text-fg-2">Gaps are scored ten trading days after their window closes: did the name catch up? The first results arrive within two weeks.</p> : (
              <div className="grid grid-cols-2 gap-3">
                <div><div className="kicker quiet">Gaps scored</div><div className="headline num text-3xl">{tr.n}</div></div>
                <div><div className="kicker quiet">Caught up</div><div className="headline num text-3xl">{Math.round((tr.hit_rate ?? 0) * 100)}%</div></div>
              </div>)}
          </section>
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Your book</h3>
            <p className="text-xs text-fg-2">Hidden supplier and customer concentrations, longs and shorts that hang on the same company, and what any shock does to your P&amp;L.</p>
            <Link href="/book" className="mt-1 inline-block text-sm font-[600] text-accent-ink hover:underline">Open Book X-ray →</Link>
          </section>
        </aside>
      </div>
    </div>
  );
}
