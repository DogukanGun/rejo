import { notFound } from "next/navigation";
import { api } from "@/lib/api-server";
import { PrintButton } from "./print-button";

/** The IC memo as a print-ready document (the browser's "Save as PDF" makes the PDF): rejo letterhead on every page,
 *  page numbers, the memo with numbered receipts, and an audit appendix (who exported it, when, for which company,
 *  versions and approvals, how the evidence was checked, and a fingerprint of the JSON evidence record). */
export const dynamic = "force-dynamic";

const pct = (x?: number | null) => (x == null ? "—" : `${Math.round(x * 100)}%`);
const day = (s?: string | null) => (s ? String(s).slice(0, 10) : "—");
const stamp = (s?: string | null) => (s ? `${String(s).slice(0, 10)} ${String(s).slice(11, 16)} UTC` : "—");
const host = (u?: string | null) => { try { return u ? new URL(u).hostname.replace(/^www\./, "") : ""; } catch { return ""; } };
const CHECK: Record<string, string> = {
  primary: "Primary record", promoted: "Verified at source", blocked: "Contradicted at source", staged: "Not yet verified at source",
  verified: "Corroborated", single_source: "Single source", contradicted: "Sources disagree", unverified: "Number not in quote", stale: "Stale",
};
const esc = (s: string) => s.replace(/["\\]/g, "").slice(0, 80);

function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-label="rejo">
      <rect width="32" height="32" rx="2" fill="#d4401c" />
      <text x="16" y="24" textAnchor="middle" fontFamily="Georgia, 'Times New Roman', serif" fontSize="24" fill="#fff">r</text>
    </svg>
  );
}

function Refs({ refs }: { refs: number[] }) {
  if (!refs?.length) return null;
  return <sup className="ref">[{refs.join(", ")}]</sup>;
}

export default async function MemoPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const r = await api(`/theses/${id}/report`).catch(() => null);
  if (!r) notFound();
  const t = r.thesis, a = r.audit, c = r.confidence;
  const company = a.company ?? "rejo";
  const conf = `Confidential · prepared for ${company}`;
  const css = `
  @page { size: A4; margin: 22mm 16mm 18mm 16mm;
    @top-left { content: "rejo · Investment committee memo"; font: 600 8pt Inter, Arial, sans-serif; color: #6b645a; }
    @top-right { content: "${esc(conf)}"; font: 8pt Inter, Arial, sans-serif; color: #6b645a; }
    @bottom-left { content: "Thesis #${t.id} v${t.version} · fingerprint ${a.fingerprint.slice(0, 16)}"; font: 7.5pt ui-monospace, Menlo, monospace; color: #8a8378; }
    @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 8pt Inter, Arial, sans-serif; color: #6b645a; } }
  @media print {
    html, body { background: #fff !important; }
    body * { visibility: hidden !important; }
    .memo, .memo * { visibility: visible !important; }
    .memo { position: absolute; left: 0; top: 0; width: 100%; padding: 0 !important; margin: 0 !important; box-shadow: none !important; border: 0 !important; }
    .no-print { display: none !important; }
    .memo section, .memo tr, .memo .keep { break-inside: avoid; }
    .memo .appendix { break-before: page; }
    .memo a { color: #161412 !important; text-decoration: none; }
  }
  .memo { font-family: var(--font-inter), Inter, Arial, sans-serif; color: #161412; background: #fff; font-size: 10.5pt; line-height: 1.5; }
  .memo h1 { font-family: var(--font-serif-display), Georgia, 'Times New Roman', serif; font-weight: 400; font-size: 26pt; line-height: 1.1; margin: 0; }
  .memo h2 { font-size: 8pt; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; border-top: 2px solid #161412; padding-top: 5px; margin: 20px 0 8px; }
  .memo .muted { color: #6b645a; } .memo .small { font-size: 8.5pt; } .memo .tiny { font-size: 7.5pt; }
  .memo table { width: 100%; border-collapse: collapse; } .memo td, .memo th { border-bottom: 1px solid #e4ddd0; padding: 5px 6px 5px 0; vertical-align: top; text-align: left; }
  .memo th { font-size: 7.5pt; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #6b645a; }
  .memo .num { font-variant-numeric: tabular-nums; } .memo .ref { color: #b8361a; font-size: 7pt; font-weight: 600; }
  .memo .kpi { border-top: 2px solid #161412; padding-top: 4px; } .memo .kpi b { display: block; font-family: var(--font-serif-display), Georgia, serif; font-size: 18pt; font-weight: 400; }
  .memo .tag { display: inline-block; border: 1px solid #c9c0b2; padding: 0 5px; font-size: 7.5pt; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }
  .memo .watermark { position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; pointer-events: none;
    z-index: 50; overflow: hidden; }
  .memo .watermark span { transform: rotate(-32deg); white-space: nowrap; font: 600 22pt var(--font-inter), Arial, sans-serif;
    color: rgba(22, 20, 18, .075); letter-spacing: .04em; text-align: center; line-height: 1.5; }
  @media screen { .memo { position: relative; } .memo .watermark { position: absolute; } }
  .memo .warn { color: #a33a12; } .memo .mono { font-family: var(--font-jet), ui-monospace, Menlo, monospace; font-size: 8pt; word-break: break-all; }`;
  const support = r.receipts.filter((x: any) => x.role === "support").length;
  return (
    <div className="mx-auto max-w-[860px] px-6 py-8">
      <style>{css}</style>
      <div className="no-print mb-5 flex flex-wrap items-center gap-4 text-sm">
        <a href={`/theses/${id}`} className="text-fg-2 hover:underline">← Back to the thesis</a>
        <a href={`/api/theses/${id}/export.json`} className="text-accent-ink hover:underline">Evidence record (JSON) ↓</a>
        <span className="ml-auto flex items-center gap-2">
          <a href={`/theses/${id}/memo/pdf`} className="rounded-sm bg-accent px-3 py-1.5 text-white hover:opacity-90">Download PDF ↓</a>
          <PrintButton /></span>
      </div>
      <article className="memo border border-line-2 p-10 shadow-sm">
        {/* Every printed page carries who it was exported for: a leaked copy names its source. */}
        <div className="watermark" aria-hidden><span>{a.exported_by}{a.exported_by_email ? ` · ${a.exported_by_email}` : ""}<br />{company} · {stamp(a.exported_at)}</span></div>
        <header className="keep" style={{ display: "flex", alignItems: "center", gap: 10, borderBottom: "3px solid #161412", paddingBottom: 10 }}>
          <Mark />
          <div><div style={{ fontFamily: "Georgia, serif", fontSize: "16pt", lineHeight: 1 }}>rejo</div>
            <div className="tiny muted">Investment committee memo · {conf}</div></div>
          <div className="tiny muted" style={{ marginLeft: "auto", textAlign: "right" }}>Thesis #{t.id} · version {t.version} · {t.status.replace("_", " ")}<br />
            Exported {stamp(a.exported_at)} by {a.exported_by}</div>
        </header>

        <section className="keep" style={{ marginTop: 18 }}>
          <div className="small muted">{t.question}</div>
          <h1 style={{ marginTop: 6 }}>{t.title}</h1>
          <p style={{ fontSize: "12pt", marginTop: 10 }}><b>The bet.</b> {t.claim}</p>
          <p className="small" style={{ marginTop: 4 }}><b>Outcome.</b> {t.outcome ? `Resolves YES if ${t.outcome.replace(/^resolves yes if\s*/i, "")}` : <span className="warn">No outcome defined: the probability below is a research assessment, not a calibrated probability.</span>}</p>
        </section>

        <section className="keep" style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 12, marginTop: 14 }}>
          <div className="kpi"><span className="tiny muted">{t.probability_kind === "outcome" ? "PROBABILITY" : "ASSESSMENT"}</span><b>{pct(t.p)}</b><span className="tiny muted">from {pct(t.p_prior)}</span></div>
          <div className="kpi"><span className="tiny muted">STANCE</span><b style={{ textTransform: "capitalize" }}>{t.stance ?? "—"}</b></div>
          <div className="kpi"><span className="tiny muted">HORIZON</span><b style={{ fontSize: "14pt" }}>{day(t.horizon)}</b></div>
          <div className="kpi"><span className="tiny muted">EVIDENCE CONFIDENCE</span><b>{c.score?.toFixed(2)}</b><span className="tiny muted">{c.label}</span></div>
          <div className="kpi"><span className="tiny muted">EVIDENCE</span><b>{r.receipts.length}</b><span className="tiny muted">{support} support · {r.receipts.length - support} counter</span></div>
        </section>

        <section>
          <h2>Pillars: all must hold</h2>
          <table><thead><tr><th>Assumption</th><th style={{ width: 70 }}>Now</th><th style={{ width: 70 }}>Start</th></tr></thead>
            <tbody>{r.pillars.map((p: any, i: number) => <tr key={i}><td>{p.text}</td><td className="num"><b>{pct(p.p)}</b></td><td className="num muted">{pct(p.p_prior)}</td></tr>)}</tbody></table>
        </section>

        {r.mechanism.length > 0 && <section><h2>Why: the mechanism</h2>
          <ol style={{ paddingLeft: 18, listStyle: "decimal" }}>{r.mechanism.map((m: any, i: number) => <li key={i} style={{ marginBottom: 4 }}>{m.text} <Refs refs={m.refs} /></li>)}</ol></section>}

        {r.priced_in && <section className="keep"><h2>Variant view vs what is priced in</h2><p>{r.priced_in}</p></section>}

        <section><h2>Kill facts: what would prove it wrong</h2>
          <table><thead><tr><th>Condition</th><th style={{ width: 120 }}>Test</th><th style={{ width: 80 }}>Effect</th><th style={{ width: 70 }}>Status</th></tr></thead>
            <tbody>{r.kill_facts.map((k: any, i: number) => <tr key={i}><td>{k.description}</td><td className="mono">{k.test ?? "—"}</td>
              <td className="small">{k.effect.replace("_", " ")}</td><td className={`small ${k.status === "triggered" ? "warn" : ""}`}>{k.status}</td></tr>)}</tbody></table></section>

        {r.risks.length > 0 && <section><h2>Risks and counter-evidence</h2>
          <ul style={{ paddingLeft: 18, listStyle: "disc" }}>{r.risks.map((m: any, i: number) => <li key={i} style={{ marginBottom: 3 }}>{m.text} <Refs refs={m.refs} /></li>)}</ul></section>}
        {r.gaps.length > 0 && <section className="keep"><h2>Gaps: evidence still missing</h2>
          <ul style={{ paddingLeft: 18, listStyle: "disc" }}>{r.gaps.map((g: string, i: number) => <li key={i}>{g}</li>)}</ul></section>}
        {r.flags.length > 0 && <section className="keep"><h2>Process flags</h2>
          <ul style={{ paddingLeft: 18, listStyle: "disc" }}>{r.flags.map((f: any, i: number) => <li key={i}><b>{f.kind.replace(/_/g, " ")}:</b> {f.text}</li>)}</ul></section>}

        <section><h2>Receipts</h2>
          <p className="tiny muted" style={{ marginBottom: 6 }}>Every [n] in the memo is a claim quoted verbatim from its source. "Check" is how rejo verified it.</p>
          <table><thead><tr><th style={{ width: 22 }}>#</th><th>Quote</th><th style={{ width: 150 }}>Source</th><th style={{ width: 95 }}>Check</th></tr></thead>
            <tbody>{r.receipts.map((x: any) => (
              <tr key={x.n}><td className="num ref" style={{ fontSize: "8.5pt" }}>{x.n}</td>
                <td className="small">“{x.quote.length > 420 ? `${x.quote.slice(0, 420)}…` : x.quote}”{x.role === "counter" && <span className="tag" style={{ marginLeft: 4 }}>counter</span>}</td>
                <td className="small">{x.source}<br /><span className="tiny muted">tier {x.tier ?? "U"} · {day(x.as_of)}{x.url ? ` · ${host(x.url)}` : ""}</span>
                  {x.url && <><br /><a href={x.url} className="tiny muted" style={{ wordBreak: "break-all" }}>{x.url.length > 70 ? `${x.url.slice(0, 70)}…` : x.url}</a></>}</td>
                <td className="small">{CHECK[x.check] ?? x.check ?? "—"}{x.verdict && <><br /><span className="tiny muted">{x.verdict.toLowerCase().replace("_", " ")}</span></>}</td></tr>))}</tbody></table></section>

        <section className="appendix">
          <header style={{ display: "flex", alignItems: "center", gap: 8 }}><Mark size={20} /><h2 style={{ margin: 0, border: 0, padding: 0 }}>Audit appendix</h2></header>
          <table style={{ marginTop: 10 }}><tbody>
            <tr><th style={{ width: 170 }}>Exported</th><td>{stamp(a.exported_at)} by {a.exported_by}{a.exported_by_email ? ` (${a.exported_by_email})` : ""}</td></tr>
            <tr><th>Company</th><td>{company}{t.visibility === "house" ? " · house thesis written by rejo" : t.visibility === "private" ? " · private draft" : " · company thesis"}</td></tr>
            <tr><th>Thesis</th><td>#{t.id}, version {t.version} of lineage #{t.lineage_id} · status {t.status.replace("_", " ")} · created {stamp(t.created_at)} · author {t.author}</td></tr>
            <tr><th>Evidence checks</th><td>{a.evidence.cited} cited claims · {Object.entries(a.evidence.gates).map(([k, v]) => `${CHECK[k] ?? k}: ${v}`).join(" · ")}<br />
              <span className="tiny muted">Original-source verification: {Object.entries(a.evidence.verdicts).map(([k, v]) => `${k.toLowerCase().replace("_", " ")} ${v}`).join(" · ")} · policy {a.evidence.check_policy} · gate {a.evidence.gate_live ? "on" : "off (shadow)"}</span></td></tr>
            <tr><th>Probability record</th><td>{a.belief_updates} evidence updates since the thesis was written · {pct(t.p_prior)} → {pct(t.p)} · adversarial model audit: {a.model_audit?.replace("_", " ") ?? "none"}</td></tr>
            <tr><th>Models</th><td className="small">drafting {a.models.drafting} · audit {a.models.audit} · extraction {a.models.extraction}</td></tr>
            <tr><th>Record fingerprint</th><td><span className="mono">SHA-256 {a.fingerprint}</span><br />
              <span className="tiny muted">Of the evidence record ({a.record_format}, the JSON export) without its export time and export log. The same evidence gives the same fingerprint however often it is exported, so this memo can be matched to the exact record it summarises.</span></td></tr>
          </tbody></table>

          <h2>Version history</h2>
          <table><thead><tr><th style={{ width: 60 }}>Version</th><th style={{ width: 60 }}>Id</th><th>Status</th><th>Created</th><th>Published by</th></tr></thead>
            <tbody>{a.versions.map((v: any) => <tr key={v.id}><td className="num">v{v.version}</td><td className="num">#{v.id}</td><td>{v.status.replace("_", " ")}</td><td className="small">{stamp(v.created_at)}</td><td className="small">{v.published_by ?? "rejo"}</td></tr>)}</tbody></table>

          <h2>Review and approval log</h2>
          {!a.reviews.length ? <p className="small muted">No reviews recorded yet.</p> : (
            <table><thead><tr><th style={{ width: 140 }}>When</th><th style={{ width: 120 }}>Who</th><th style={{ width: 80 }}>Action</th><th>On · note</th></tr></thead>
              <tbody>{a.reviews.map((x: any) => <tr key={x.id}><td className="small">{stamp(x.created_at)}</td><td className="small">{x.who}</td>
                <td className="small"><b>{x.action}</b></td><td className="small">{x.target.replace("_", " ")}{x.target_id ? ` #${x.target_id}` : ""}{x.note ? ` · ${x.note}` : ""}</td></tr>)}</tbody></table>)}

          <p className="tiny muted" style={{ marginTop: 18, borderTop: "1px solid #e4ddd0", paddingTop: 8 }}>
            {conf}. Generated by rejo from cited evidence; every number traces to a verbatim quote in its source. Research material for professional investors, not investment advice. The probability is the team&apos;s calibrated view only where an outcome is defined.</p>
        </section>
      </article>
    </div>
  );
}
