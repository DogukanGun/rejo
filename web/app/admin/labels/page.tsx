"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Badge, Button, Chip, Empty, PageHead } from "@/components/ui";

const VERDICTS: [string, string][] = [
  ["SUPPORTED", "an original source states it, in this scope"],
  ["CONTRADICTED", "a reliable source in the same scope says otherwise"],
  ["MIXED", "both exist"],
  ["INSUFFICIENT", "not enough to decide"],
  ["ATTRIBUTED_ONLY", "it was said; the content is not confirmed"],
];

/** The eval yardstick: label real claims by hand, from the original sources. The harness's own verdict is never shown
 *  here, so the labels stay independent of it. */
export default function LabelsPage() {
  const [data, setData] = useState<any>(null);
  const [state, setState] = useState<"todo" | "done">("todo");
  const [i, setI] = useState(0);
  const [form, setForm] = useState({ verdict: "", passage_url: "", passage: "", scope_note: "" });
  const [err, setErr] = useState<string | null>(null);
  const load = () => capi(`/admin/labels?state=${state}`).then((d) => { setData(d); setI(0); }).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, [state]); // eslint-disable-line react-hooks/exhaustive-deps
  const cur = data?.labels?.[i];
  useEffect(() => {
    if (cur) setForm({ verdict: cur.verdict ?? "", passage_url: cur.passage_url ?? "", passage: cur.passage ?? "", scope_note: cur.scope_note ?? "" });
  }, [cur?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    await capi(`/admin/labels/${cur.id}`, { method: "PUT", headers: { "content-type": "application/json" },
      body: JSON.stringify({ ...form, verdict: form.verdict || null }) });
    if (state === "todo") { const d = await capi(`/admin/labels?state=todo`); setData(d); setI(Math.min(i, Math.max(0, d.labels.length - 1))); }
    else setI(Math.min(i + 1, data.labels.length - 1));
  };
  const draw = async () => { await capi("/admin/labels/sample", { method: "POST" }); load(); };
  const drawLinks = async () => { await capi("/admin/labels/sample-links", { method: "POST" }); load(); };
  if (err) return <div className="p-8"><Empty>Admins only.</Empty></div>;
  if (!data) return null;
  const inp = "w-full rounded-sm border border-line-2 bg-panel px-2 py-1.5 text-sm";
  return (
    <div className="mx-auto max-w-[980px] space-y-6 px-8 py-7">
      <PageHead eyebrow="Admin · evidence harness" title="Label claims"
        subtitle="Open the claim's source and look for the original document behind it (the filing, release, call transcript or report). Record what that document settles. This set measures whether the verifier beats the old flow." />
      <div className="flex items-center gap-3">
        <span className="num text-sm">{data.done} / {data.total} labelled</span>
        <span className="flex gap-1">{(["todo", "done"] as const).map((s) => <Chip key={s} active={state === s} onClick={() => setState(s)}>{s}</Chip>)}</span>
        {data.total < 100 && <Button kind="ghost" onClick={draw}>Draw claims (100)</Button>}
        <Button kind="ghost" onClick={drawLinks}>Draw supply links (50)</Button>
      </div>
      {!cur ? <Empty>{state === "todo" ? "Nothing left to label." : "No labels yet."}</Empty> : (
        <article className="space-y-4 border-t-2 border-t-fg bg-panel p-5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted"><Badge v={cur.category} />
            <span>{cur.source} · {cur.channel} · {fmtDate(cur.as_of)}</span>
            <span className="ml-auto">{i + 1} of {data.labels.length}</span></div>
          {cur.target === "link" && <p className="text-xs text-fg-2">Supply link: does the cited source really state this relationship (SUPPORTED), state something else (CONTRADICTED), or not settle it (INSUFFICIENT)?</p>}
          <p className="text-lg font-medium leading-snug">{cur.text}</p>
          <blockquote className="border-l-[3px] border-line-2 pl-3 text-sm text-fg-2">“{cur.quote}”</blockquote>
          <p className="text-sm"><a href={cur.url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">{cur.title || cur.url}</a></p>
          <div className="grid gap-2 sm:grid-cols-2">{VERDICTS.map(([v, hint]) => (
            <button key={v} onClick={() => setForm({ ...form, verdict: v })}
              className={`rounded-sm border px-3 py-2 text-left text-sm ${form.verdict === v ? "border-accent bg-accent-soft" : "border-line-2 hover:border-fg"}`}>
              <b className="block text-xs tracking-wide">{v.replace("_", " ")}</b><span className="text-xs text-fg-2">{hint}</span></button>))}</div>
          <label className="block text-xs text-muted">Original source URL<input className={inp} value={form.passage_url} onChange={(e) => setForm({ ...form, passage_url: e.target.value })} /></label>
          <label className="block text-xs text-muted">Passage that settles it (copied exactly)<textarea rows={3} className={inp} value={form.passage} onChange={(e) => setForm({ ...form, passage: e.target.value })} /></label>
          <label className="block text-xs text-muted">Accepted scope / note (company, period, metric, why)<input className={inp} value={form.scope_note} onChange={(e) => setForm({ ...form, scope_note: e.target.value })} /></label>
          <div className="flex gap-2">
            <Button kind="primary" onClick={save} disabled={!form.verdict}>Save{state === "todo" ? " & next" : ""}</Button>
            <Button kind="ghost" onClick={() => setI(Math.max(0, i - 1))} disabled={i === 0}>Previous</Button>
            <Button kind="ghost" onClick={() => setI(Math.min(data.labels.length - 1, i + 1))} disabled={i >= data.labels.length - 1}>Skip</Button>
          </div>
        </article>)}
    </div>
  );
}
