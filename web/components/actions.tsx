"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { capi } from "@/lib/api";

export async function waitForJob(job: string, question?: string): Promise<any> {
  const started = Date.now();
  for (;;) {
    await new Promise((r) => setTimeout(r, 2500));
    try {
      const j = await capi(`/jobs/${job}`);
      if (j.status !== "running") return j;
    } catch {
      // The API restarted and forgot the job: the build may still have finished. Look for the thesis itself.
      if (question) {
        const ts = await capi<any[]>("/theses").catch(() => []);
        const t = ts.find((x) => x.question === question && new Date(x.created_at).getTime() >= started - 5000);
        if (t) return { status: "done", thesis_id: t.id };
      }
      if (Date.now() - started > 6 * 60_000) return { status: "error", error: "Lost track of the build (API restarted). Check Theses." };
    }
  }
}

/** Start a thesis build and resolve with its id. Shared by the form and the company page. */
export async function buildThesis(question: string, as_of?: string | null): Promise<number> {
  const { job } = await capi(`/theses`, { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ question, as_of: as_of || null, audit: true }) });
  const res = await waitForJob(job, question);
  if (res.status !== "done") throw new Error(res.error ?? "build failed");
  return res.thesis_id;
}

export function NewThesisForm({ initial = "" }: { initial?: string }) {
  const router = useRouter();
  const [q, setQ] = useState(initial);
  const [asOf, setAsOf] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [secs, setSecs] = useState(0);
  useEffect(() => { setQ(initial); }, [initial]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setSecs((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [busy]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim()) { setErr("Type a research question first."); return; }
    setBusy(true); setErr(null); setSecs(0);
    try {
      router.push(`/theses/${await buildThesis(q.trim(), asOf)}`);
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="space-y-2">
      <textarea name="question" rows={2} value={q} onChange={(e) => setQ(e.target.value)} autoFocus={!!initial}
        placeholder="Research question, e.g. Will HBM supply constrain NVIDIA's 2027 shipments?"
        className="w-full rounded-lg border border-line-2 bg-panel p-2.5 text-base placeholder:text-muted" />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-2xs text-muted">Evidence cutoff (blind replay)
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="h-8 rounded-md border border-line-2 bg-panel px-1.5" /></label>
        <button type="submit" disabled={busy} className="h-8 cursor-pointer rounded-md bg-accent px-4 text-sm font-medium text-white hover:bg-[var(--accent-hover)] disabled:cursor-wait disabled:opacity-60">
          {busy ? `Researching… ${secs}s (usually 1–3 min)` : "Build thesis"}</button>
        <span className="text-2xs text-muted">plan → retrieve → draft (Grok reasoning) → audit (Grok 4.5) · ~$0.07</span>
      </div>
      {err && <p className="text-sm text-[var(--critical)]">{err}</p>}
    </form>
  );
}

export function ReviseButton({ id }: { id: number }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <button disabled={busy} className="h-7 rounded border border-line px-3 hover:bg-panel-2 disabled:opacity-50"
      onClick={async () => {
        setBusy(true);
        const { job } = await capi(`/theses/${id}/revise`, { method: "POST" });
        const res = await waitForJob(job);
        setBusy(false);
        if (res.status === "done") router.push(`/theses/${res.thesis_id}`); else alert(res.error);
      }}>
      {busy ? "Revising…" : "Revise with new evidence"}
    </button>
  );
}

export function PostButton({ path, label }: { path: string; label: string }) {
  const router = useRouter();
  return (
    <button className="h-6 rounded border border-line px-2 text-2xs hover:bg-panel-2"
      onClick={async () => { await capi(path, { method: "POST" }); router.refresh(); }}>{label}</button>
  );
}
