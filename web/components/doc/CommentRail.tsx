"use client";

import { useCallback, useEffect, useState, type MutableRefObject } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Button } from "@/components/ui";

const post = (path: string, body: any) => capi(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

/** @Name mentions: pick colleagues from the company; their ids travel with the comment. */
function mentionsIn(text: string, people: any[]): number[] {
  return people.filter((p) => text.includes(`@${p.name}`)).map((p) => p.id);
}

function Composer({ people, onSend, placeholder, autoFocus }: { people: any[]; onSend: (body: string, mentions: number[]) => Promise<void>; placeholder: string; autoFocus?: boolean }) {
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  const at = v.match(/@(\w*)$/);
  const opts = at ? people.filter((p) => p.name.toLowerCase().startsWith(at[1].toLowerCase())).slice(0, 5) : [];
  const send = async () => { if (!v.trim()) return; setBusy(true); try { await onSend(v.trim(), mentionsIn(v, people)); setV(""); } finally { setBusy(false); } };
  return (
    <div className="relative">
      <textarea rows={2} value={v} onChange={(e) => setV(e.target.value)} placeholder={placeholder} autoFocus={autoFocus}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(); }}
        className="w-full rounded-sm border border-line-2 bg-panel p-2 text-sm" />
      {opts.length > 0 && (
        <div className="absolute left-0 top-full z-20 w-48 border border-line-2 bg-panel p-1 shadow">
          {opts.map((p) => <button key={p.id} onMouseDown={(e) => { e.preventDefault(); setV(v.replace(/@\w*$/, `@${p.name} `)); }}
            className="block w-full px-2 py-1 text-left text-xs hover:bg-hover">{p.name} <span className="text-muted">{p.role}</span></button>)}
        </div>)}
      <div className="mt-1 flex justify-end"><Button kind="primary" onClick={send} disabled={busy || !v.trim()}>Comment</Button></div>
    </div>
  );
}

/** Comment threads on the document: start one on a selected passage, reply, mention, resolve. */
export function CommentRail({ thesisId, selection, anchorFor, threadsRef, activeRef, onChange, onFocusThread }: {
  thesisId: number; selection: { from: number; to: number; text: string } | null;
  anchorFor: (from: number, to: number) => any; threadsRef: MutableRefObject<any[]>; activeRef: MutableRefObject<string | null>;
  onChange: () => void; onFocusThread: (id: string) => void;
}) {
  const [threads, setThreads] = useState<any[]>([]);
  const [people, setPeople] = useState<any[]>([]);
  const [showResolved, setShowResolved] = useState(false);
  const [pending, setPending] = useState<{ from: number; to: number; text: string } | null>(null);
  const load = useCallback(async () => {
    const r = await capi(`/theses/${thesisId}/comments`);
    threadsRef.current = r.threads; setThreads(r.threads); onChange();
  }, [thesisId, threadsRef, onChange]);
  useEffect(() => { load(); capi("/team/people").then(setPeople).catch(() => {}); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  const open = threads.filter((t) => !t.resolved_at), done = threads.filter((t) => t.resolved_at);
  const start = async (body: string, mentions: number[]) => {
    await post(`/theses/${thesisId}/comments`, { body, mentions, anchor: pending ? anchorFor(pending.from, pending.to) : null, quote: pending?.text });
    setPending(null); await load();
  };
  return (
    <aside className="space-y-3">
      <div className="flex items-center gap-2 border-b-2 border-b-fg pb-1"><h3 className="kicker !text-fg">Comments</h3>
        <span className="num text-2xs text-muted">{open.length} open</span>
        {done.length > 0 && <button onClick={() => setShowResolved((x) => !x)} className="ml-auto text-2xs text-accent-ink hover:underline">{showResolved ? "Hide" : "Show"} resolved ({done.length})</button>}</div>
      {pending ? (
        <div className="border-l-[3px] border-accent pl-2">
          <p className="mb-1 text-2xs italic text-fg-2">“{pending.text}”</p>
          <Composer people={people} onSend={start} placeholder="Comment on this passage… (@ to mention, ⌘↵ to send)" autoFocus />
          <button onClick={() => setPending(null)} className="text-2xs text-muted hover:underline">Cancel</button>
        </div>
      ) : selection ? (
        <button onClick={() => setPending(selection)} className="w-full rounded-sm border border-dashed border-accent-line px-2 py-1.5 text-left text-xs text-accent-ink hover:bg-accent-soft">
          + Comment on “{selection.text.slice(0, 60)}{selection.text.length > 60 ? "…" : ""}”</button>
      ) : <p className="text-2xs text-muted">Select text in the document to comment on it.</p>}
      {[...open, ...(showResolved ? done : [])].map((t) => (
        <div key={t.thread_id} onClick={() => onFocusThread(t.thread_id)}
          className={`cursor-pointer border p-2 text-sm ${activeRef.current === t.thread_id ? "border-accent" : "border-line-2"} ${t.resolved_at ? "opacity-60" : ""} bg-panel`}>
          {t.quote && <p className="mb-1 border-l-2 border-line-3 pl-2 text-2xs italic text-fg-2">“{t.quote}”</p>}
          {t.comments.map((c: any) => (
            <div key={c.id} className="mb-1.5"><span className="text-2xs font-[650]">{c.author}</span> <span className="text-2xs text-muted">{fmtDate(c.created_at)}</span>
              <p className="whitespace-pre-wrap text-sm">{c.body}</p></div>))}
          {!t.resolved_at ? (<>
            <Composer people={people} placeholder="Reply…" onSend={async (body, mentions) => { await post(`/theses/${thesisId}/comments/${t.thread_id}/reply`, { body, mentions }); await load(); }} />
            <button onClick={async (e) => { e.stopPropagation(); await post(`/theses/${thesisId}/comments/${t.thread_id}/resolve`, {}); await load(); }}
              className="text-2xs text-fg-2 hover:underline">Resolve</button></>)
            : <button onClick={async (e) => { e.stopPropagation(); await post(`/theses/${thesisId}/comments/${t.thread_id}/reopen`, {}); await load(); }}
              className="text-2xs text-fg-2 hover:underline">Resolved by {t.resolved_by} · reopen</button>}
        </div>))}
    </aside>
  );
}
