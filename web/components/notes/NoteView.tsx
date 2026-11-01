"use client";

import { useEffect, useState } from "react";
import { ago, capi } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Loader } from "@/components/ui";

/** Inline Markdown: **bold**, _italic_, `code`, and [C123] receipts that open the source viewer. */
function Inline({ s }: { s: string }) {
  const { open } = usePeek();
  const parts = s.split(/(\[C\d+\]|\*\*[^*]+\*\*|_[^_]+_|`[^`]+`)/g).filter(Boolean);
  return <>{parts.map((p, i) => {
    const m = p.match(/^\[C(\d+)\]$/);
    if (m) return <button key={i} onClick={() => open(`claim:${m[1]}`)} className="receipt mx-0.5 align-baseline" title="Open the receipt">C{m[1]}</button>;
    if (p.startsWith("**")) return <b key={i}>{p.slice(2, -2)}</b>;
    if (p.startsWith("_") && p.endsWith("_") && p.length > 2) return <i key={i} className="text-fg-2">{p.slice(1, -1)}</i>;
    if (p.startsWith("`")) return <code key={i} className="rounded bg-panel-3 px-1 text-xs">{p.slice(1, -1)}</code>;
    return <span key={i}>{p}</span>;
  })}</>;
}

/** A tiny Markdown renderer for rejo notes (headings, quote, lists, tables, paragraphs). Front matter is hidden. */
export function Markdown({ md, highlight = [] }: { md: string; highlight?: string[] }) {
  const body = md.replace(/^---\n[\s\S]*?\n---\n/, "");
  const lines = body.split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;
  const hl = (t: string) => highlight.some((h) => h && t.includes(h.slice(0, 40)));
  while (i < lines.length) {
    const l = lines[i];
    if (l.startsWith("# ")) out.push(<h2 key={i} className="headline mb-1 text-3xl">{l.slice(2)}</h2>);
    else if (l.startsWith("## ")) out.push(<h3 key={i} className="kicker mb-1.5 mt-4">{l.slice(3)}</h3>);
    else if (l.startsWith("> ")) out.push(<p key={i} className="dek my-3 border-l-[3px] border-accent pl-4 !text-[21px] !text-fg"><Inline s={l.slice(2)} /></p>);
    else if (l.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].startsWith("- ")) items.push(lines[i++].slice(2));
      out.push(<ul key={`u${i}`} className="mb-1 space-y-1">{items.map((t, k) => (
        <li key={k} className={`flex gap-2 text-base leading-relaxed ${hl(t) ? "rounded-md bg-[color-mix(in_srgb,var(--warn)_12%,transparent)] px-1" : ""}`}>
          <span className="mt-[9px] h-1 w-1 shrink-0 rounded-full bg-fg-2" /><span><Inline s={t} /></span></li>))}</ul>);
      continue;
    } else if (l.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        const cells = lines[i].split("|").slice(1, -1).map((c) => c.trim());
        if (!cells.every((c) => /^-+$/.test(c))) rows.push(cells);
        i++;
      }
      const [head, ...rest] = rows;
      out.push(<table key={`t${i}`} className="mb-1 w-full text-sm"><thead><tr className="text-left text-muted">{head.map((h, k) => <th key={k} className="py-1 pr-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>{rest.map((r, k) => <tr key={k} className="border-t border-line">{r.map((c, j) => <td key={j} className={`py-1 pr-2 ${j === 1 ? "num font-[600]" : ""}`}><Inline s={c} /></td>)}</tr>)}</tbody></table>);
      continue;
    } else if (l.trim()) out.push(<p key={i} className="mb-1.5 text-base leading-relaxed text-fg-2"><Inline s={l} /></p>);
    i++;
  }
  return <div>{out}</div>;
}

/** A note with its version history: pick a version; lines new in that version are highlighted. */
export function NoteView({ url, compact = false }: { url: string; compact?: boolean }) {
  const [n, setN] = useState<any>(null);
  const [v, setV] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setN(null); setErr(null); capi(`${url}${v ? `${url.includes("?") ? "&" : "?"}version=${v}` : ""}`).then(setN).catch((e) => setErr(String(e).includes("404") ? "No note yet." : String(e))); }, [url, v]);
  if (err) return <p className="text-sm text-muted">{err}</p>;
  if (!n) return <Loader />;
  if (!n.markdown) return <p className="text-sm text-muted">This note has not been written yet{n.dirty ? " (queued)" : ""}.</p>;
  const changed = (n.versions.find((x: any) => x.version === n.version)?.changed?.lines ?? []) as string[];
  return (
    <div>
      <div className={`mb-2 flex flex-wrap items-center gap-2 text-xs text-muted ${compact ? "" : "border-b border-line pb-2"}`}>
        <Badge v={n.basis === "evidence" ? "evidence-backed" : "structural"} tone={n.basis === "evidence" ? "positive" : "neutral"} />
        <span>v{n.version} of {n.latest}</span><span>· rewritten {ago(n.last_built_at)} ago</span>
        {n.dirty && <Badge v="update queued" tone="warning" />}
        {n.versions.length > 1 && (
          <select value={n.version} onChange={(e) => setV(Number(e.target.value))} aria-label="Version"
            className="ml-auto h-7 rounded-md border border-line-2 bg-panel px-1.5 text-xs">
            {n.versions.map((x: any) => <option key={x.version} value={x.version}>v{x.version} · {String(x.created_at).slice(0, 16).replace("T", " ")}</option>)}
          </select>)}
      </div>
      <Markdown md={n.markdown} highlight={changed} />
    </div>
  );
}
