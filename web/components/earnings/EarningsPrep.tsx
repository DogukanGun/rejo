"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { GapBar, money } from "@/components/channel/ChannelCheck";
import { Badge, Button, Empty, Loader } from "@/components/ui";

const Ref = ({ id, inputs }: { id: string; inputs: any[] }) => {
  const t = inputs.find((x) => x.id === id)?.text;
  return <span title={t} className="receipt">{id}</span>;
};

/** Prep sheet before a print (the bar, what to listen for, thesis scenarios) and the post-mortem after it. */
export function EarningsPrep({ entityId }: { entityId: number }) {
  const { open } = usePeek();
  const [d, setD] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = () => capi(`/earnings/${entityId}`).then(setD).catch(() => setD({ items: [] }));
  useEffect(() => { load(); }, [entityId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(async () => {
      const x = await capi(`/earnings/${entityId}`).catch(() => null);
      if (x && x.items?.[0] && (!d?.items?.[0] || x.items[0].updated_at !== d.items[0].updated_at)) { setD(x); setBusy(false); }
    }, 4000);
    const stop = setTimeout(() => setBusy(false), 180000);
    return () => { clearInterval(t); clearTimeout(stop); };
  }, [busy]); // eslint-disable-line react-hooks/exhaustive-deps

  const build = async () => { setBusy(true); await capi(`/earnings/${entityId}/prep`, { method: "POST" }); };
  if (!d) return <Loader />;
  const post = d.items.find((x: any) => x.stage === "post");
  const prep = d.items.find((x: any) => x.stage !== "post");
  if (!prep && !post) return (
    <div className="space-y-3"><Empty>No prep sheet yet. rejo writes one three days before each print of a covered company.</Empty>
      <div className="text-center"><Button kind="primary" onClick={build} disabled={busy}>{busy ? "Preparing… (about a minute)" : "Prepare for the next print now"}</Button></div></div>);
  const x = prep ?? post;
  const data = x.data ?? {};
  const memo = x.memo;
  const inputs = data.inputs ?? [];
  const cons = data.consensus ?? {};
  const ch = data.channel;
  const p = post?.data?.post;

  return (
    <div className="space-y-7">
      {p && (
        <section className="border-y-2 border-y-accent py-4">
          <div className="kicker">Post-mortem · {p.quarter} · reported {fmtDate(post.report_date)}</div>
          <div className="headline mt-1 text-[34px] leading-tight">
            Revenue {money(p.actual_revenue)}: <em>{p.verdict_consensus ?? "reported"}</em>{p.vs_consensus != null && ` (${pct(p.vs_consensus)} vs consensus)`}</div>
          <p className="mt-1 text-md text-fg-2">
            {p.our_bar ? `Our chain bar was ${money(p.our_bar)} (${pct(p.vs_bar)} off), ${p.bar_closer ? "closer than consensus" : "further than consensus"}.` : "No chain bar for this quarter."}
            {p.eps_actual != null && p.eps_consensus != null && ` EPS ${p.eps_actual.toFixed(2)} vs ${p.eps_consensus.toFixed(2)} expected.`}</p>
          {p.theses?.length > 0 && <ul className="mt-2 space-y-1">{p.theses.map((t: any) => (
            <li key={t.id} className="text-sm"><Link href={`/theses/${t.id}?tab=belief`} className="font-[600] hover:underline">#{t.id} {t.title}</Link>
              <span className="num ml-2 text-fg-2">p {t.p_before?.toFixed(2)} → {t.p_after?.toFixed(2)} ({t.updates} updates)</span></li>))}</ul>}
        </section>)}

      <section className="border-t-2 border-t-fg pt-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="kicker">{x.stage === "post" ? "Prep sheet (as written before the print)" : `Prep sheet · reports ${fmtDate(x.report_date)}`} · updated {fmtDate(x.updated_at)}</div>
          {!post && <Button kind="ghost" onClick={build} disabled={busy}>{busy ? "Rebuilding…" : "Rebuild"}</Button>}
        </div>
        {memo ? (<>
          <p className="dek mt-2 !text-[22px] !text-fg">{memo.bar} {memo.bar_refs?.map((r: string) => <Ref key={r} id={r} inputs={inputs} />)}</p>
          <div className="mt-4 grid gap-5 md:grid-cols-2">
            <div className="border-l-[3px] border-up pl-3"><div className="kicker !text-up">A clear beat</div><p className="mt-1 text-sm">{memo.beat_means}</p></div>
            <div className="border-l-[3px] border-down pl-3"><div className="kicker !text-down">A clear miss</div><p className="mt-1 text-sm">{memo.miss_means}</p></div>
          </div></>) : <p className="mt-2 text-sm text-muted">The numbers are below; the written memo was not generated.</p>}
      </section>

      {memo?.listen_for?.length > 0 && (
        <section>
          <h3 className="kicker mb-2 border-t-2 border-t-fg pt-2 !text-fg">What to listen for</h3>
          <ol className="space-y-3">{memo.listen_for.map((l: any, i: number) => (
            <li key={i} className="flex gap-3"><span className="headline num w-6 text-2xl text-accent-ink">{i + 1}</span>
              <div><div className="font-[600]">{l.item} {l.refs.map((r: string) => <Ref key={r} id={r} inputs={inputs} />)}</div>
                <div className="text-sm text-fg-2">{l.why}</div></div></li>))}</ol>
        </section>)}

      <section className="grid gap-6 md:grid-cols-2">
        <div>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">The numbers</h3>
          <dl className="grid grid-cols-[1fr_auto] gap-y-1.5 text-sm">
            <dt className="text-fg-2">Consensus revenue</dt><dd className="num font-[600]">{money(cons.revenue)} <span className="font-normal text-muted">({money(cons.revenue_low)}–{money(cons.revenue_high)})</span></dd>
            <dt className="text-fg-2">Implied growth</dt><dd className="num">{pct(cons.revenue_growth)}</dd>
            <dt className="text-fg-2">Consensus EPS</dt><dd className="num">{cons.eps?.toFixed(2) ?? "—"}</dd>
            <dt className="text-fg-2">EPS revisions 30d / 90d</dt><dd className="num">{pct(cons.eps_rev_30d)} / {pct(cons.eps_rev_90d)}</dd>
            <dt className="text-fg-2">Analysts</dt><dd className="num">{cons.n ?? "—"}</dd>
            {data.surprises?.length > 0 && <><dt className="text-fg-2">Last EPS surprises</dt>
              <dd className="num">{data.surprises.map((s: any) => s.surprise != null ? pct(s.surprise, 0) : "—").join(" · ")}</dd></>}
          </dl>
        </div>
        <div>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Our bar</h3>
          {ch?.status === "ok" ? (<>
            <div className="num text-sm">Chain-implied {money(ch.implied)} for {ch.quarter} · gap {pct(ch.gap)} · z {ch.z?.toFixed(1) ?? "—"}</div>
            <GapBar lo={ch.lo} hi={ch.hi} implied={ch.implied} consensus={ch.consensus} base={ch.base} />
          </>) : <p className="text-sm text-muted">No chain signal for this company: no driver beat the naive forecast.</p>}
        </div>
      </section>

      {data.theses?.length > 0 && (
        <section>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">What the print does to the theses</h3>
          <table className="w-full text-sm"><thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
            <th className="py-1.5 font-[600]">Thesis</th><th className="text-right font-[600]">Now</th><th className="text-right font-[600]">If beat</th><th className="text-right font-[600]">If miss</th></tr></thead>
            <tbody>{data.theses.map((t: any) => (
              <tr key={t.id} className="border-b border-line align-top">
                <td className="py-2"><Link href={`/theses/${t.id}?tab=belief`} className="font-[600] hover:underline">#{t.id} {t.title}</Link> <Badge v={t.stance} />
                  {t.kill_facts?.length > 0 && <ul className="mt-1 space-y-0.5 text-xs text-fg-2">{t.kill_facts.map((k: any) => (
                    <li key={k.id}>Kill fact: {k.text}{k.metric ? ` [${k.metric} ${k.comparator} ${k.threshold}]` : ""}</li>))}</ul>}</td>
                <td className="num text-right">{t.p?.toFixed(2)}</td>
                <td className="num text-right text-up">{t.p_if_beat?.toFixed(2) ?? "—"}</td>
                <td className="num text-right text-down">{t.p_if_miss?.toFixed(2) ?? "—"}</td></tr>))}</tbody></table>
          <p className="mt-1 text-2xs text-muted">Scenario probabilities use the belief engine's own arithmetic: one strong primary-record step on every pillar that names this company.</p>
        </section>)}

      {(data.season?.length > 0 || data.read_across?.length > 0) && (
        <section>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Read-across this season</h3>
          <ul className="divide-y divide-line text-sm">
            {data.season.map((s: any) => <li key={s.id} className="py-1.5"><Link href={`/companies/${s.id}`} className="font-[600] hover:underline">{s.name}</Link>
              <span className="text-fg-2"> ({s.kind === "supplier_of" ? s.rel : "peer"}) revenue {pct(s.value)} YoY, quarter to {fmtDate(s.period_end)}</span></li>)}
            {data.read_across.map((r: any) => <li key={r.claim_id} className="py-1.5"><span className={r.sign > 0 ? "text-up" : "text-down"}>{r.sign > 0 ? "▲" : "▼"}</span> {r.explanation || r.text}
              <button onClick={() => open(`claim:${r.claim_id}`)} className="receipt ml-1">C{r.claim_id}</button></li>)}
          </ul>
        </section>)}

      <details className="text-sm"><summary className="kicker quiet cursor-pointer">All {inputs.length} inputs the memo was allowed to use</summary>
        <ol className="mt-2 space-y-1">{inputs.map((i: any) => <li key={i.id} className="text-fg-2"><span className="mono mr-2 text-accent-ink">{i.id}</span>{i.text}</li>)}</ol></details>
    </div>
  );
}
