"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Logo } from "@/components/brand";
import { money } from "@/components/channel/ChannelCheck";
import { Badge, Empty } from "@/components/ui";
import { SupplyGraph } from "@/components/graph/SupplyGraph";

function SharedSuppliers({ slug }: { slug: string }) {
  const [rows, setRows] = useState<any[] | null>(null);
  useEffect(() => { capi(`/supply/shared/top?lens=ind:${slug}&limit=24`).then((d) => setRows(d.items)).catch(() => setRows([])); }, [slug]);
  if (!rows?.length) return null;
  return (
    <section>
      <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Suppliers this industry shares · single points of failure</h2>
      <div className="grid gap-x-8 md:grid-cols-2 xl:grid-cols-3">{rows.map((r) => (
        <Link key={r.entity_id} href={`/companies/${r.entity_id}?tab=supply`} className="flex items-baseline gap-2 border-b border-line py-1.5 text-sm hover:bg-hover">
          <span className="font-[600]">{r.name}</span><span className="text-2xs text-muted">{r.country ?? ""}</span>
          <span className="ml-auto text-xs text-fg-2">{r.buyers} buyers · {(r.tickers ?? []).slice(0, 4).join(", ")}</span></Link>))}</div>
    </section>
  );
}

const P = (v?: number | null) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

/** One industry's front page: value chain, KPI board, what the chain says, what reports next, what we believe. */
export function IndustryView({ d }: { d: any }) {
  const { open } = usePeek();
  const ind = d.industry;
  const total = d.stages.reduce((n: number, s: any) => n + s.companies.length, 0);
  return (
    <div className="mx-auto max-w-[1500px] space-y-8 px-8 py-7">
      <header className="border-b-2 border-b-fg pb-5">
        <div className="kicker">{ind.sector} · industry</div>
        <h1 className="headline mt-1 text-[54px] leading-none">{ind.name}</h1>
        <p className="dek mt-2 max-w-[820px]">{ind.blurb || `${total} companies along a ${ind.stages.length}-stage value chain.`} Measured in: {ind.kpis.join(", ")}.</p>
      </header>

      <section>
        <h2 className="kicker mb-3 !text-fg">The value chain</h2>
        <div className="grid gap-0 overflow-x-auto" style={{ gridTemplateColumns: `repeat(${d.stages.length}, minmax(180px, 1fr))` }}>
          {d.stages.map((st: any, i: number) => (
            <div key={st.stage} className={`border-t-[3px] ${st.companies.length ? "border-t-fg" : "border-t-line-2"} ${i ? "border-l border-l-line" : ""} px-3 pb-3 pt-2`}>
              <div className="flex items-baseline gap-2"><span className="headline num text-2xl text-muted">{i + 1}</span>
                <span className="font-[650]">{st.stage}</span><span className="ml-auto text-2xs text-muted">{st.companies.length}</span></div>
              <ul className="mt-2 space-y-1">{st.companies.slice(0, 9).map((c: any) => (
                <li key={c.id}><Link href={`/companies/${c.id}`} className="flex items-center gap-2 text-sm hover:text-accent-ink">
                  <Logo id={c.id} size={20} radius={2} name={c.ticker ?? c.name} />
                  <span className="min-w-0 flex-1 truncate">{c.name}</span>
                  {c.chg_30d != null && <span className={`num text-xs ${c.chg_30d >= 0 ? "text-up" : "text-down"}`}>{pct(c.chg_30d, 0)}</span>}
                </Link></li>))}
                {st.companies.length > 9 && <li className="text-2xs text-muted">+{st.companies.length - 9} more</li>}
                {!st.companies.length && <li className="text-2xs italic text-muted">No covered company at this stage</li>}</ul>
            </div>))}
        </div>
      </section>

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section>
          <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">KPI board · latest reported quarter</h2>
          <table className="w-full text-sm">
            <thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
              <th className="py-1.5 font-[600]">Company</th><th className="text-right font-[600]">Rev growth</th><th className="text-right font-[600]">Gross mgn</th>
              <th className="text-right font-[600]">Op mgn</th><th className="text-right font-[600]">FCF mgn</th><th className="text-right font-[600]">Capex/rev</th></tr></thead>
            <tbody>{d.board.slice(0, 25).map((r: any) => (
              <tr key={r.ticker} className="border-b border-line hover:bg-hover">
                <td className="py-1.5"><Link href={`/companies/${r.entity_id}?tab=financials`} className="flex items-center gap-2"><Logo id={r.entity_id} size={20} radius={2} name={r.ticker} /><span className="font-[600]">{r.ticker}</span></Link></td>
                <td className={`num text-right ${r.revenue_growth > 0 ? "text-up" : r.revenue_growth < 0 ? "text-down" : ""}`}>{pct(r.revenue_growth)}</td>
                <td className="num text-right">{P(r.gross_margin)}</td><td className="num text-right">{P(r.operating_margin)}</td>
                <td className="num text-right">{P(r.fcf_margin)}</td><td className="num text-right">{P(r.capex_intensity)}</td></tr>))}</tbody>
          </table>
          {!d.board.length && <Empty>No reported quarters yet.</Empty>}
        </section>
        <div className="space-y-8">
          <section>
            <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">What the chain says · biggest gaps vs consensus</h2>
            {!d.gaps.length ? <p className="text-sm text-muted">No channel check with a signal in this industry.</p> : (
              <ul className="divide-y divide-line">{d.gaps.map((g: any) => (
                <li key={g.entity_id}><Link href={`/companies/${g.entity_id}?tab=channel`} className="flex items-center gap-2 py-1.5 text-sm hover:bg-hover">
                  <Logo id={g.entity_id} size={20} radius={2} name={g.ticker} /><span className="font-[600]">{g.ticker}</span><span className="text-muted">{g.quarter}</span>
                  <span className="num ml-auto">{money(g.implied)} vs {money(g.consensus)}</span>
                  <span className={`num w-16 text-right font-[650] ${g.gap > 0 ? "text-up" : "text-down"}`}>{g.gap != null ? pct(g.gap) : "—"}</span></Link></li>))}</ul>)}
          </section>
          <section>
            <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Reporting next</h2>
            {!d.prints.length ? <p className="text-sm text-muted">No prints in the next six weeks.</p> : (
              <ul className="grid grid-cols-2 gap-x-4">{d.prints.slice(0, 14).map((p: any) => (
                <li key={p.entity_id}><Link href={`/companies/${p.entity_id}?tab=earnings`} className="flex items-center gap-2 py-1 text-sm hover:text-accent-ink">
                  <Logo id={p.entity_id} size={18} radius={2} name={p.ticker} /><span className="font-[600]">{p.ticker}</span><span className="num ml-auto text-fg-2">{fmtDate(p.report_date)}</span></Link></li>))}</ul>)}
          </section>
        </div>
      </div>

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section>
          <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Strongest evidence · 14 days</h2>
          {!d.claims.length ? <p className="text-sm text-muted">No act/investigate evidence yet. It arrives as the industry's sources are read.</p> : (
            <ul className="divide-y divide-line">{d.claims.map((c: any) => (
              <li key={c.id}><button onClick={() => open(`claim:${c.id}`)} className="w-full py-2 text-left hover:bg-hover">
                <span className="headline block text-lg leading-snug">{c.text}</span>
                <span className="mt-0.5 flex flex-wrap gap-2 text-2xs text-muted"><Badge v={c.decision} />{c.stage && <span>{c.stage}</span>}{c.kpi && <span>· {c.kpi}</span>}<span>· {c.src_name} · {fmtDate(c.as_of)}</span></span>
              </button></li>))}</ul>)}
        </section>
        <section>
          <h2 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Live theses</h2>
          {!d.theses.length ? <p className="text-sm text-muted">No live thesis yet. The idea engine writes one when evidence piles up.</p> : (
            <ul className="divide-y divide-line">{d.theses.map((t: any) => (
              <li key={t.id}><Link href={`/theses/${t.id}`} className="flex items-start gap-3 py-2 hover:bg-hover">
                <span className="headline num w-12 text-2xl">{t.p != null ? `${Math.round(t.p * 100)}%` : "—"}</span>
                <span className="headline text-lg leading-snug">{t.title}</span></Link></li>))}</ul>)}
        </section>
      </div>

      <SharedSuppliers slug={ind.slug} />

      <section>
        <h2 className="kicker mb-2 border-t-2 border-t-fg pt-2 !text-fg">Who supplies whom</h2>
        <SupplyGraph industry={ind.slug} height={560} />
      </section>
    </div>
  );
}
