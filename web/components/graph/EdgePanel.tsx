"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Logo } from "@/components/brand";
import { Loader } from "@/components/ui";

const VERB: Record<string, string> = { supplier_of: "supplies", competitor_of: "competes with", partner_of: "partners with", peer: "trades like" };

/** Lead-lag in words: who moves first, and whether it means anything. */
export function leadLag(lag?: number | null, corr?: number | null, corr0?: number | null, a?: string, b?: string): string | null {
  if (lag == null && corr0 == null) return null;
  const same = corr0 != null ? `same-day corr ${corr0.toFixed(2)}` : "";
  if (lag == null || corr == null || Math.abs(corr) < 0.15) return `No meaningful lead${same ? ` · ${same}` : ""}`;
  return `${a ?? "A"} leads ${b ?? "B"} by ${lag}d (corr ${corr.toFixed(2)})${same ? ` · ${same}` : ""}`;
}

/** Everything behind one connection: the note's reading of it, the numbers, prices, read-across and the receipts. */
export function EdgePanel({ a, b, kind, onNote, onClose }: { a: number; b: number; kind: string; onNote: () => void; onClose: () => void }) {
  const { open } = usePeek();
  const [d, setD] = useState<any>(null);
  const [n, setN] = useState<any>(null);
  useEffect(() => {
    setD(null); setN(null);
    capi(`/supply-chain/edge?a=${a}&b=${b}&kind=${kind}`).then(setD).catch(() => setD({ error: true }));
    capi(`/notes/edge?a=${a}&b=${b}&kind=${kind}`).then(setN).catch(() => setN({ missing: true }));
  }, [a, b, kind]);

  const l = d?.link;
  const sec = (title: string): string | undefined => n?.markdown?.match(new RegExp(`## ${title}\\n([\\s\\S]*?)(\\n## |$)`))?.[1]?.trim();
  const bullets = (txt?: string) => (txt ?? "").split("\n").filter((x) => x.startsWith("- ")).map((x) => x.slice(2));
  const strip = (t: string) => t.replace(/\s*\[C\d+\]/g, "").trim();
  const receipts = (t: string) => [...t.matchAll(/\[C(\d+)\]/g)].map((m) => Number(m[1]));
  const numbers: string[][] = (sec("Key numbers") ?? "").split("\n").filter((r: string) => r.startsWith("|") && !r.includes("---") && !r.includes("Measure"))
    .map((r: string) => r.split("|").map((x) => x.trim()).filter(Boolean));

  return (
    <aside className="absolute right-3 top-3 bottom-3 flex w-[380px] flex-col overflow-hidden rounded border border-line-2 bg-panel text-sm shadow-[var(--shadow-2)]">
      <header className="border-b border-line px-4 pb-3 pt-3.5">
        <button onClick={onClose} className="float-right text-muted hover:text-fg" aria-label="Close">✕</button>
        <div className="kicker">Connection</div>
        {l ? (
          <div className="mt-1.5 flex items-center gap-2 pr-6">
            <Logo id={l.src} size={26} name={l.src_ticker ?? l.src_name} />
            <span className="font-[650]">{l.src_ticker ?? l.src_name}</span>
            <span className="text-muted">{VERB[l.kind] ?? l.kind}</span>
            <Logo id={l.dst} size={26} name={l.dst_ticker ?? l.dst_name} />
            <span className="font-[650]">{l.dst_ticker ?? l.dst_name}</span>
          </div>) : <div className="mt-2 h-6" />}
        {n?.headline && <p className="headline mt-2.5 text-lg leading-snug">{n.headline}</p>}
      </header>
      <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 py-3">
        {!d && <Loader />}
        {l && (
          <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-1.5">
            <dt className="text-muted">Link</dt><dd>{l.note || l.kind.replace("_of", "")} · strength {l.weight?.toFixed(1) ?? "—"} · {l.origin === "proposed" ? "model-proposed, not yet stated by a source" : l.origin === "sector" ? "same sub-industry" : l.origin}</dd>
            <dt className="text-muted">Prices</dt><dd>{leadLag(l.best_lag, l.corr, l.corr_lag0, l.src_ticker, l.dst_ticker) ?? "No price history"}</dd>
            <dt className="text-muted">Evidence</dt><dd>{d.claims.length} claim{d.claims.length === 1 ? "" : "s"} name both</dd>
            {n?.version && <><dt className="text-muted">Note</dt><dd>v{n.version} · {n.basis === "evidence" ? "evidence-backed" : "structural (no shared evidence yet)"}</dd></>}
          </dl>)}
        {sec("How they depend on each other") && (
          <section><h4 className="kicker mb-1">Who depends on whom</h4><p className="leading-relaxed text-fg-2">{strip(sec("How they depend on each other")!)}</p></section>)}
        {bullets(sec("Current state")).length > 0 && (
          <section><h4 className="kicker mb-1">Current state</h4>
            <ul className="space-y-1.5">{bullets(sec("Current state")).map((t, i) => (
              <li key={i} className="leading-snug">{strip(t)} {receipts(t).map((c) => (
                <button key={c} onClick={() => open(`claim:${c}`)} className="receipt">C{c}</button>))}</li>))}</ul></section>)}
        {numbers.length > 0 && (
          <section><h4 className="kicker mb-1">Key numbers</h4>
            <table className="w-full"><tbody>{numbers.map((r, i) => (
              <tr key={i} className="border-t border-line"><td className="py-1 pr-2 text-fg-2">{r[0]}</td><td className="num py-1 text-right font-[600]">{r[1]}</td>
                <td className="py-1 pl-1 text-right">{receipts(r[2] ?? "").map((c) => <button key={c} onClick={() => open(`claim:${c}`)} className="receipt">C{c}</button>)}</td></tr>))}</tbody></table></section>)}
        {bullets(sec("What would break or strengthen it")).length > 0 && (
          <section><h4 className="kicker mb-1">What would break or strengthen it</h4>
            <ul className="list-disc space-y-1 pl-4 text-fg-2">{bullets(sec("What would break or strengthen it")).map((t, i) => <li key={i}>{strip(t)}</li>)}</ul></section>)}
        {d?.ripples?.length > 0 && (
          <section><h4 className="kicker mb-1">Read-across</h4>
            <ul className="space-y-1.5">{d.ripples.map((r: any) => (
              <li key={r.id} className="flex gap-2"><span className={`num w-8 shrink-0 font-[650] ${r.sign > 0 ? "text-up" : "text-down"}`}>{r.sign > 0 ? "▲" : "▼"}{r.strength.toFixed(1)}</span>
                <span className="leading-snug">{r.text}<span className="ml-1 text-muted">{fmtDate(r.created_at)}</span></span></li>))}</ul></section>)}
        {d?.claims?.length > 0 && (
          <section><h4 className="kicker mb-1">Receipts naming both</h4>
            <ul className="divide-y divide-line">{d.claims.map((c: any) => (
              <li key={c.id}><button onClick={() => open(`claim:${c.id}`)} className="w-full py-1.5 text-left hover:bg-hover">
                <span className="leading-snug">{c.text}</span>
                <span className="mt-0.5 block text-2xs text-muted">{c.src_name} · {fmtDate(c.as_of)} · {c.decision ?? "—"}</span></button></li>))}</ul></section>)}
        {n?.missing && <p className="text-muted">No connection note yet.</p>}
      </div>
      <footer className="flex gap-4 border-t border-line px-4 py-2.5">
        <button onClick={onNote} className="font-[600] text-accent-ink hover:underline">Open full note →</button>
      </footer>
    </aside>
  );
}
