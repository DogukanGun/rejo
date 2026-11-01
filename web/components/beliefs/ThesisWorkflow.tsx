"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { waitForJob } from "@/components/actions";
import { Badge, Button, Loader } from "@/components/ui";

const pct = (x?: number | null) => (x == null ? "—" : `${Math.round(x * 100)}%`);
const post = (path: string, body?: any) =>
  capi(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });

/** Probability (a bet on a defined outcome) and evidence confidence (how good the evidence is), side by side, never mixed. */
export function ThesisMeta({ t }: { t: any }) {
  const router = useRouter();
  const [c, setC] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { capi(`/theses/${t.id}/confidence`).then(setC).catch(() => {}); }, [t.id]);
  const fork = async () => {
    setBusy(true);
    try { const r = await post(`/theses/${t.id}/fork?to=org`).catch(() => post(`/theses/${t.id}/fork?to=private`)); router.push(`/theses/${r.thesis_id}?tab=document`); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-3 grid gap-3 text-sm sm:grid-cols-[1fr_1fr_auto]">
      <div className="border-l-2 border-fg pl-3">
        <div className="kicker">{t.outcome ? "Probability of the outcome" : "Research assessment"}</div>
        <div className="num text-xl font-[650]">{pct(t.p)}</div>
        <p className="text-xs text-fg-2">{t.outcome ? <>Resolves YES if: {t.outcome}{t.horizon ? ` · by ${fmtDate(t.horizon)}` : ""}</>
          : "No outcome is defined, so this number is not a calibrated probability and does not count in the track record."}</p>
      </div>
      <div className="border-l-2 border-line-3 pl-3">
        <div className="kicker">Evidence confidence</div>
        {c ? (<><div className="flex items-center gap-2"><span className="num text-xl font-[650]">{c.score.toFixed(2)}</span><Badge v={c.label} tone={c.label === "strong" ? "positive" : c.label === "thin" ? "warning" : "neutral"} /></div>
          <p className="text-xs text-fg-2">{c.parts.n_support} supporting claims · {c.parts.origins ?? 0} independent origins · {Math.round((c.parts.quality ?? 0) * 100)}% primary or verified at source
            {c.parts.unaddressed_contradictions ? ` · ${c.parts.unaddressed_contradictions} contradictions not addressed` : ""}</p></>) : <Loader />}
      </div>
      <div className="flex flex-col items-end gap-1.5 text-xs">
        <Badge v={t.visibility === "house" ? "house thesis" : t.visibility === "org" ? "company" : "private draft"} tone={t.visibility === "house" ? "accent" : "neutral"} />
        {t.visibility === "house" && <Button onClick={fork} disabled={busy}>Copy into my company</Button>}
        <a href={`/theses/${t.id}/memo`} className="text-accent-ink hover:underline">IC memo (print / PDF) ↗</a>
        <a href={`/api/theses/${t.id}/export.json`} className="text-accent-ink hover:underline">Evidence record (JSON) ↓</a>
      </div>
    </div>
  );
}

/** What changed between versions, what caused it, the new counter-evidence, the reviews; approve or reject a proposal. */
export function ThesisChanges({ t, onOpen }: { t: any; onOpen: (r: string) => void }) {
  const router = useRouter();
  const [d, setD] = useState<any>(null);
  const [against, setAgainst] = useState<number | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => { capi(`/theses/${t.id}/diff${against ? `?against=${against}` : ""}`).then(setD).catch(() => setD({})); }, [t.id, against]);
  if (!d) return <Loader />;
  const decide = async (a: "approve" | "reject") => {
    const r = await post(`/theses/${t.id}/${a}`, { note });
    router.push(`/theses/${a === "approve" ? t.id : r.thesis_id ?? t.id}?tab=changes`); router.refresh();
  };
  const others = (t.versions || []).filter((v: any) => v.id !== t.id);
  return (
    <div className="max-w-[1000px] space-y-6">
      {t.status === "proposed" && t.mine && (
        <div className="border-l-[3px] border-accent bg-accent-soft p-3 text-sm">
          <b>This version is a proposal.</b> The previous version stays live until you approve it.
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note for the record (optional)"
              className="h-8 min-w-[260px] flex-1 rounded-sm border border-line-2 bg-panel px-2 text-sm" />
            <Button kind="primary" onClick={() => decide("approve")}>Approve</Button>
            <Button kind="ghost" onClick={() => decide("reject")}>Reject</Button>
          </div>
        </div>)}
      {others.length > 0 && (
        <label className="flex items-center gap-2 text-sm text-fg-2">Compare with
          <select value={against ?? ""} onChange={(e) => setAgainst(e.target.value ? Number(e.target.value) : null)}
            className="h-7 rounded-md border border-line-2 bg-panel px-1.5 text-sm">
            <option value="">previous version</option>
            {others.map((v: any) => <option key={v.id} value={v.id}>v{v.version} · {v.status}</option>)}
          </select></label>)}
      {d.first_version ? <p className="text-muted">This is the first version: nothing to compare yet.</p> : d.against && (<>
        <section>
          <h3 className="kicker mb-2">Before → after (v{d.version_before} → v{d.version_after})</h3>
          {!Object.keys(d.fields).length ? <p className="text-sm text-muted">Title, claim, stance and probability unchanged.</p> : (
            <table className="w-full text-sm"><tbody>{Object.entries(d.fields).map(([k, v]: any) => (
              <tr key={k} className="border-b border-line align-top"><td className="w-28 py-2 text-2xs uppercase tracking-wider text-muted">{k}</td>
                <td className="py-2 pr-3 text-fg-2 line-through decoration-down/60">{typeof v.before === "number" ? pct(v.before) : String(v.before ?? "—")}</td>
                <td className="py-2 font-[550]">{typeof v.after === "number" ? pct(v.after) : String(v.after ?? "—")}</td></tr>))}</tbody></table>)}
        </section>
        <section className="grid gap-5 md:grid-cols-2">
          <div><h3 className="kicker mb-2">Assumptions (pillars)</h3>
            <ul className="space-y-1.5 text-sm">
              {d.pillars.added.map((p: any, i: number) => <li key={`a${i}`} className="text-up">+ {p.text} ({pct(p.p)})</li>)}
              {d.pillars.removed.map((p: any, i: number) => <li key={`r${i}`} className="text-down line-through">− {p.text}</li>)}
              {d.pillars.changed.map((p: any, i: number) => <li key={`c${i}`}>~ {p.after} <span className="text-muted">({pct(p.p_before)} → {pct(p.p_after)})</span></li>)}
              {!d.pillars.added.length && !d.pillars.removed.length && !d.pillars.changed.length && <li className="text-muted">Unchanged.</li>}
            </ul></div>
          <div><h3 className="kicker mb-2 !text-down">Kill facts</h3>
            <ul className="space-y-1.5 text-sm">
              {d.falsifiers.added.map((f: any, i: number) => <li key={`a${i}`} className="text-up">+ {f.description}</li>)}
              {d.falsifiers.removed.map((f: any, i: number) => <li key={`r${i}`} className="text-down line-through">− {f.description}</li>)}
              {!d.falsifiers.added.length && !d.falsifiers.removed.length && <li className="text-muted">Unchanged.</li>}
            </ul></div>
        </section>
        <section>
          <h3 className="kicker mb-2">What caused this version</h3>
          {!d.causes.length ? <p className="text-sm text-muted">A periodic refresh: no specific event.</p> : (
            <ul className="space-y-2">{d.causes.map((c: any) => (
              <li key={`${c.kind}${c.id}`} className="border-l-2 border-line-3 pl-3 text-sm">
                {c.kind === "event" ? <><Badge v={c.effect} /> {c.detail}</> : <><span className={c.delta > 0 ? "text-up" : "text-down"}>{c.delta > 0 ? "+" : ""}{Math.round(c.delta * 100)} pts</span> {c.rationale}</>}
                {c.claim_id && <button onClick={() => onOpen(`claim:${c.claim_id}`)} className="ml-1 text-left text-fg-2 hover:underline">· {c.claim}</button>}
              </li>))}</ul>)}
        </section>
        <section className="grid gap-5 md:grid-cols-2">
          {(["support", "counter"] as const).map((role) => (
            <div key={role}><h3 className={`kicker mb-2 ${role === "counter" ? "!text-down" : ""}`}>{role === "counter" ? "New counter-evidence" : "Supporting evidence"}</h3>
              <ul className="space-y-1 text-sm">
                {d.claims[role].added.map((c: any) => <li key={`a${c.id}`}><button onClick={() => onOpen(`claim:${c.id}`)} className="text-left hover:underline">+ {c.text} <span className="text-2xs text-muted">{c.source}</span></button></li>)}
                {d.claims[role].removed.map((c: any) => <li key={`r${c.id}`} className="text-muted line-through">− {c.text}</li>)}
                {!d.claims[role].added.length && !d.claims[role].removed.length && <li className="text-muted">Unchanged.</li>}
              </ul></div>))}
        </section>
      </>)}
      <section>
        <h3 className="kicker mb-2">Analyst reviews</h3>
        {!d.reviews?.length ? <p className="text-sm text-muted">No reviews recorded yet.</p> : (
          <ul className="space-y-1 text-sm">{d.reviews.map((r: any) => (
            <li key={r.id}><Badge v={r.action} /> <span className="text-fg-2">{r.target.replace("_", " ")}{r.target_id ? ` #${r.target_id}` : ""}</span>
              {r.note && <span> · “{r.note}”</span>} <span className="num text-2xs text-muted">· {fmtDate(r.created_at)}</span></li>))}</ul>)}
      </section>
    </div>
  );
}

/** Accept a kill fact (it stands) or dismiss it (it does not apply; its probability move is undone). Logged with a note. */
export function EventReview({ id, onDone }: { id: number; onDone: () => void }) {
  const go = async (action: "accept" | "dismiss") => {
    const note = window.prompt(action === "accept" ? "Note (optional)" : "Why does this kill fact not apply?") ?? "";
    await post(`/events/${id}/review`, { action, note });
    onDone();
  };
  return (
    <span className="flex gap-2">
      <button onClick={() => go("accept")} className="rounded-sm border border-line-2 px-2 py-0.5 text-2xs hover:border-fg">It stands</button>
      <button onClick={() => go("dismiss")} className="rounded-sm border border-line-2 px-2 py-0.5 text-2xs text-down hover:border-down">Does not apply</button>
    </span>
  );
}

/** Bring your own thesis: paste it or upload a PDF / DOCX / Markdown / text file. rejo keeps your claim and assumptions
 *  and finds the evidence for and against. */
export function ImportThesisForm() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      let body: any = { text };
      if (file) {
        const buf = new Uint8Array(await file.arrayBuffer());
        let bin = "";
        for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
        body = { filename: file.name, content_base64: btoa(bin) };
      }
      const { job } = await post("/theses/import", body);
      const r = await waitForJob(job);
      if (r.status !== "done") throw new Error(r.error ?? "import failed");
      router.push(`/theses/${r.thesis_id}`);
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2">
      <textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} disabled={!!file}
        placeholder="Paste your thesis (the claim, why, what would prove it wrong)…"
        className="w-full rounded-lg border border-line-2 bg-panel p-2.5 text-sm placeholder:text-muted" />
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <input type="file" accept=".pdf,.docx,.md,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs" />
        <Button kind="primary" onClick={submit} disabled={busy || (!file && text.trim().length < 80)}>{busy ? "Reading and finding evidence…" : "Import thesis"}</Button>
        {err && <span className="text-xs text-down">{err}</span>}
      </div>
      <p className="text-2xs text-muted">Your claim and assumptions are kept as written; it lands as a private draft in your workspace. <Link href="/theses" className="hover:underline">Theses</Link></p>
    </div>
  );
}
