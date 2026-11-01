"use client";

import { ChannelTrack } from "@/components/channel/ChannelTrack";
import { usd } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Empty, PageHead, Panel, Stat } from "@/components/ui";
import { SubNav, TRUTH_NAV } from "@/components/SubNav";

const ORDER = ["verified", "single_source", "contradicted", "unverified", "stale", "unchecked"];
const COLOR: Record<string, string> = { verified: "var(--good)", single_source: "var(--line-3)", contradicted: "var(--warn)",
  unverified: "var(--critical)", stale: "var(--muted)", unchecked: "var(--line)" };
const LABEL: Record<string, string> = { verified: "Verified", single_source: "Single source", contradicted: "Sources disagree",
  unverified: "Number not in quote", stale: "Stale (>18 mo)", unchecked: "Unchecked" };

const share = (x?: number | null) => (x == null ? "—" : `${Math.round(x * 100)}%`);

/** Product quality measured from the data: how complete the evidence paths are, how much rests on inferred or stale
 *  links, how many theses can be scored at all, and whether the inbox is useful. */
function Quality({ q }: { q: any }) {
  return (
    <Panel title="Product quality · measured, not claimed">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Read-across with a receipt at every hop" value={share(q.impacts_with_receipt_every_hop.share)} sub={`${q.impacts_with_receipt_every_hop.n.toLocaleString()} impacts, 30 days`} />
        <Stat label="Graph links that are inferred" value={share(q.graph_links.inferred_share)} sub={`${q.graph_links.n.toLocaleString()} links · ${q.graph_links.disputed} disputed`} />
        <Stat label="Verified supply links gone stale" value={share(q.supply_links.stale_share)} sub={`not re-checked in ${q.supply_links.stale_after_days} days`} />
        <Stat label="Theses with a defined outcome" value={share(q.theses.with_defined_outcome)} sub={`${q.theses.live} live · only these can be calibrated`} />
        <Stat label="Supply links by who disclosed them" value={`${q.supply_links.direct.toLocaleString()} / ${q.supply_links.reverse.toLocaleString()} / ${q.supply_links.third_party.toLocaleString()}`} sub="buyer / supplier / third party" />
        <Stat label="Inbox items you found useful" value={share(q.inbox.useful_share)} sub={Object.entries(q.inbox.actions).map(([k, v]) => `${k} ${v}`).join(" · ") || "no actions yet"} />
        <Stat label="Median hours to act on a belief move" value={q.inbox.median_hours_to_act_on_belief_moves ?? "—"} sub="from the move to your done / dismiss / correction" />
        <Stat label="Claims checked against original sources" value={Object.values(q.verification as Record<string, number>).reduce((a, b) => a + b, 0)}
          sub={Object.entries(q.verification).map(([k, v]) => `${k.toLowerCase().replace("_", " ")} ${v}`).join(" · ") || "none yet"} />
      </div>
    </Panel>
  );
}

export function TruthView({ d, q }: { d: any; q?: any }) {
  const { open } = usePeek();
  const total = Object.values(d.status as Record<string, number>).reduce((a, b) => a + b, 0);
  const cal = Object.entries(d.calibration as Record<string, any>).filter(([k]) => !k.startsWith("_"));
  const excluded = d.calibration?._excluded_no_outcome?.n ?? 0;
  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-7 py-6">
      <SubNav items={TRUTH_NAV} />
      <PageHead eyebrow="Truth machine" title="Every number has a receipt"
        subtitle="Each claim's number must appear in its own verbatim quote at the right scale; same-quantity claims from different sources are cross-checked; sources earn a track record; every model call is logged and cached so the same evidence gives the same answer." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Claims checked" value={total.toLocaleString()} />
        <Stat label="Verified" value={(d.status.verified ?? 0).toLocaleString()} sub="primary record or ≥2 independent sources" />
        <Stat label="Caught: number not in quote" value={(d.status.unverified ?? 0).toLocaleString()} sub="never shown as fact" />
        <Stat label="Model calls logged" value={d.llm.calls} sub={`${d.llm.cached} served from cache · ${usd(d.llm.usd)}`} />
      </div>
      {q && <Quality q={q} />}
      <Panel title="Status ladder">
        <div className="flex h-4 w-full gap-[2px] overflow-hidden rounded-md" role="img" aria-label="Claim status distribution">
          {ORDER.filter((k) => d.status[k]).map((k) => <span key={k} title={`${LABEL[k]}: ${d.status[k]}`} style={{ width: `${(d.status[k] / total) * 100}%`, background: COLOR[k] }} />)}
        </div>
        <div className="mt-2 flex flex-wrap gap-4 text-sm text-fg-2">
          {ORDER.filter((k) => d.status[k]).map((k) => <span key={k}><span className="mr-1.5 inline-block h-2 w-2 rounded-sm" style={{ background: COLOR[k] }} />{LABEL[k]} <span className="num text-fg">{d.status[k].toLocaleString()}</span></span>)}
        </div>
      </Panel>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title={`Sources disagree (${d.contradictions.length})`} pad={false}>
          {d.contradictions.length === 0 ? <Empty>No open contradictions.</Empty> : (
            <ul className="divide-y divide-line">{d.contradictions.map((x: any) => (
              <li key={x.id} className="px-4 py-3">
                <div className="mb-1.5 text-sm font-medium">{x.detail}</div>
                <div className="grid gap-2 md:grid-cols-2">
                  {[["a", x.a_id, x.a_text, x.a_src, x.a_as_of], ["b", x.b_id, x.b_text, x.b_src, x.b_as_of]].map(([k, id, t, src, asof]: any) => (
                    <button key={k} onClick={() => open(`claim:${id}`)} className="rounded-lg border border-line-2 bg-panel-2 p-2 text-left text-sm hover:border-line-3">
                      <span className="block text-2xs text-muted">{src} · {String(asof).slice(0, 10)}</span>{t}</button>))}
                </div>
              </li>))}</ul>)}
        </Panel>
        <div className="space-y-4">
          <Panel title="Most reliable sources (learned)" pad={false}>
            <ul className="divide-y divide-line">{d.reliability_top.map((r: any) => (
              <li key={r.id} className="flex items-center gap-2 px-4 py-2 text-sm"><span className="min-w-0 flex-1 truncate">{r.name}</span>
                <span className="text-2xs text-muted">{r.channel}</span><span className="num w-12 text-right font-[650] text-up">{Math.round(r.reliability * 100)}</span></li>))}</ul>
          </Panel>
          <Panel title="Least reliable sources (learned)" pad={false}>
            <ul className="divide-y divide-line">{d.reliability_bottom.map((r: any) => (
              <li key={r.id} className="flex items-center gap-2 px-4 py-2 text-sm"><span className="min-w-0 flex-1 truncate">{r.name}</span>
                <span className="num text-2xs text-muted">{r.corroborated}✓ {r.contradicted}✗ {r.unverified}?</span>
                <span className="num w-12 text-right font-[650] text-down">{Math.round(r.reliability * 100)}</span></li>))}</ul>
          </Panel>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <ChannelTrack />
        <Panel title="Calibration — the AI's track record and yours">
          {d.provisional?.n > 0 && (
            <div className="mb-4 rounded-lg border border-line-2 bg-panel-2 p-3">
              <div className="mb-1 flex items-center gap-2"><Badge v="provisional · unresolved" tone="warning" />
                <span className="text-sm text-fg-2">{d.provisional.n} blind-replay theses, written from only the evidence that existed at their cutoff</span></div>
              <div className="flex flex-wrap gap-4 text-sm">
                <span>Later evidence agreed: <span className="num font-[650]">{d.provisional.evidence_hit_rate != null ? `${Math.round(d.provisional.evidence_hit_rate * 100)}%` : "—"}</span> <span className="text-muted">(n={d.provisional.n_evidence})</span></span>
                <span>Price agreed: <span className="num font-[650]">{d.provisional.price_hit_rate != null ? `${Math.round(d.provisional.price_hit_rate * 100)}%` : "—"}</span> <span className="text-muted">(n={d.provisional.n_price})</span></span>
                <span>Kill facts fired: <span className="num font-[650]">{d.provisional.kill_facts}</span></span>
              </div>
              <ul className="mt-2 space-y-1 text-sm">{d.provisional.items.map((r: any) => (
                <li key={r.thesis_id}><a href={`/theses/${r.thesis_id}?tab=belief`} className="hover:underline">{r.title}</a>
                  <span className="num text-muted"> · as of {r.cutoff}: {Math.round((r.p_then ?? 0) * 100)}% → {Math.round((r.p_now ?? 0) * 100)}%</span></li>))}</ul>
              <p className="mt-2 text-2xs text-muted">Not a Brier score: these horizons have not arrived. Real scores come only from resolving a thesis.</p>
            </div>)}
          {excluded > 0 && <p className="mb-2 text-2xs text-muted">{excluded} resolved thesis(es) had no defined outcome and are left out: a probability with nothing concrete to resolve against cannot be calibrated.</p>}
          {cal.length === 0 ? <p className="text-sm text-muted">No resolved theses yet. Resolve a thesis (right / wrong / partial) and its Brier score lands here — for rejo and for every author.</p> : (
            <div className="space-y-3">{cal.map(([author, c]: any) => (
              <div key={author}><div className="flex items-center gap-2"><Badge v={author} tone="accent" /><span className="num text-sm">Brier {c.brier} over {c.n}</span></div>
                <div className="mt-1.5 flex gap-1">{c.bins.map((b: any) => (
                  <span key={b.p_lo} className="num rounded-md border border-line-2 px-2 py-1 text-2xs">said {Math.round(b.avg_p * 100)}% → hit {Math.round(b.hit_rate * 100)}% (n={b.n})</span>))}</div></div>))}</div>)}
        </Panel>
        <Panel title="Model calls by purpose (audit trail)" pad={false}>
          <ul className="divide-y divide-line">{d.llm_by_purpose.map((r: any) => (
            <li key={r.purpose} className="flex items-center gap-2 px-4 py-2 text-sm"><span className="flex-1">{r.purpose}</span>
              <span className="num text-muted">{r.n} calls</span><span className="num w-16 text-right">{usd(r.usd)}</span></li>))}</ul>
        </Panel>
      </div>
    </div>
  );
}
