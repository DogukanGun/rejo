"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { call, capi, fmtDate } from "@/lib/api";
import { Badge, Button, Empty, PageHead } from "@/components/ui";

const INPUT = "rounded-sm border border-line-2 bg-panel px-2 text-sm";
const EVENT: Record<string, string> = { sent: "Email sent", delivered: "Delivered", bounced: "Bounced", complained: "Marked as spam",
  page_view: "Opened their page", play: "Played the video", progress_25: "Watched 25%", progress_50: "Watched 50%", progress_75: "Watched 75%",
  progress_100: "Watched to the end", cta_click: "Clicked a call to action", message: "Sent a message from their page",
  pdf_download: "Opened the one-pager (PDF)", link_scan: "Links checked by their mail filter (not a person)", map_click: "Explored their supply map", unsubscribed: "Unsubscribed", delivery_delayed: "Delivery delayed" };

/** One firm on the reach list: the drafted email (edit, preview, test, send or schedule), or the LinkedIn message for
 * consent countries, and everything that happened since. */
export default function ProspectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [d, setD] = useState<any>(null);
  const [edit, setEdit] = useState<Record<number, { subject: string; body_md: string }>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [notes, setNotes] = useState("");
  const [preview, setPreview] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const load = () => capi(`/admin/sales/${id}`).then((x) => {
    setD(x); setNotes(x.prospect.notes ?? "");
    setEdit(Object.fromEntries(x.messages.map((m: any) => [m.id, { subject: m.subject, body_md: m.body_md }])));
  }).catch(() => setD(false));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (f: () => Promise<any>, ok: string) => {
    setMsg(null);
    try { await f(); setMsg({ ok: true, text: ok }); load(); } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  if (d === false) return <div className="p-8"><Empty>Not found, or admins only.</Empty></div>;
  if (!d) return null;
  const p = d.prospect;
  const save = (m: any) => call(`/admin/sales/messages/${m.id}`, "PUT", edit[m.id]);
  const dirty = (m: any) => edit[m.id] && (edit[m.id].subject !== m.subject || edit[m.id].body_md !== m.body_md);
  const linkedin = p.channel !== "email";
  const searchUrl = `https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${p.contact_name ?? ""} ${p.firm}`)}`;

  return (
    <div className="mx-auto max-w-[1100px] space-y-6 px-8 py-7">
      <div className="text-sm"><Link href="/admin?tab=sales" className="text-fg-2 hover:text-fg">← Reach list</Link></div>
      <PageHead eyebrow={`Priority ${p.priority} · ${p.country}${p.city ? ` · ${p.city}` : ""}`} title={p.firm}
        subtitle={`${p.contact_name ?? "No named contact"}${p.contact_title ? `, ${p.contact_title}` : ""} · ${linkedin ? "LinkedIn / intro only" : `email to ${p.email}`}`} />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge v={p.status} tone={p.status === "replied" ? "positive" : ["opted_out", "bounced"].includes(p.status) ? "warning" : "neutral"} />
        {d.suppressed && <Badge v="suppressed" tone="warning" />}
        <a href={`${p.page_url}?preview=1`} target="_blank" rel="noopener noreferrer" className="text-accent-ink hover:underline">Their page ↗</a>
        <span className="text-xs text-muted">(opening it with ?preview=1 doesn&apos;t count as a view)</span>
        <span className="ml-auto flex gap-1">
          {["replied", "opted_out"].map((s) => p.status !== s && (
            <Button key={s} kind="ghost" onClick={() => run(() => call(`/admin/sales/${p.id}`, "PATCH", { status: s }), `Marked ${s.replace("_", " ")}.`)}>
              Mark {s.replace("_", " ")}</Button>))}
        </span>
      </div>
      {p.rule && <p className="text-xs text-muted">Country rule: {p.rule}</p>}
      {msg && <div className={`border-l-[3px] p-3 text-sm ${msg.ok ? "border-[var(--up)] text-fg-2" : "border-[var(--down)] text-down"}`}>{msg.text}</div>}

      {linkedin && d.messages[0] && (
        <section className="border border-line-2 p-4">
          <h2 className="kicker mb-2">LinkedIn message (no email: consent rule or no published inbox)</h2>
          <textarea readOnly value={d.linkedin_text} rows={9} className={`${INPUT} w-full py-2 font-mono text-xs`} />
          <div className="mt-2 flex flex-wrap gap-2">
            <Button kind="primary" onClick={async () => { await navigator.clipboard.writeText(d.linkedin_text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
              {copied ? "Copied" : "Copy message"}</Button>
            <a href={searchUrl} target="_blank" rel="noopener noreferrer" className="inline-flex h-[32px] items-center rounded-sm border border-fg px-3 text-sm font-[600] hover:bg-fg hover:text-bg">Find on LinkedIn ↗</a>
            {p.status !== "linkedin_sent" && <Button onClick={() => run(() => call(`/admin/sales/${p.id}`, "PATCH", { status: "linkedin_sent" }), "Marked as sent on LinkedIn.")}>Mark sent</Button>}
          </div>
        </section>)}

      {d.messages.map((m: any) => {
        const locked = m.status === "sent";
        return (
          <section key={m.id} className="space-y-2">
            <div className="flex items-center gap-2 border-b-2 border-b-fg pb-1.5">
              <h2 className="kicker !text-fg">{m.kind === "first" ? "First email" : "Follow-up"}</h2>
              <Badge v={m.status} tone={m.status === "sent" ? "positive" : m.status === "failed" ? "warning" : "neutral"} />
              {m.sent_at && <span className="text-xs text-muted">sent {fmtDate(m.sent_at)}</span>}
              {m.scheduled_at && m.status === "scheduled" && <span className="text-xs text-muted">goes out {new Date(m.scheduled_at).toLocaleString()}</span>}
              {m.error && m.status !== "sent" && <span className="text-xs text-down">{m.error}</span>}
            </div>
            <input value={edit[m.id]?.subject ?? ""} disabled={locked} onChange={(e) => setEdit({ ...edit, [m.id]: { ...edit[m.id], subject: e.target.value } })}
              className={`${INPUT} h-9 w-full font-[600]`} />
            <textarea value={edit[m.id]?.body_md ?? ""} disabled={locked} rows={11} onChange={(e) => setEdit({ ...edit, [m.id]: { ...edit[m.id], body_md: e.target.value } })}
              className={`${INPUT} w-full py-2 leading-relaxed`} />
            <p className="text-xs text-muted">The email adds the video thumbnail (linking to their page), the sender line and a one-click opt-out below this text.</p>
            {!locked && (
              <div className="flex flex-wrap gap-2">
                {dirty(m) && <Button onClick={() => run(() => save(m), "Saved.")}>Save</Button>}
                <Button onClick={() => setPreview(preview === m.id ? null : m.id)}>{preview === m.id ? "Hide preview" : "Preview"}</Button>
                <Button onClick={() => run(async () => { if (dirty(m)) await save(m); await call(`/admin/sales/messages/${m.id}/test`); }, "Test sent to your own inbox.")}>Send test to me</Button>
                {!linkedin && m.status !== "scheduled" && <>
                  <Button onClick={() => run(async () => { if (dirty(m)) await save(m); await call(`/admin/sales/messages/${m.id}/schedule`); }, "Scheduled for their next working hours.")}>Schedule</Button>
                  <Button kind="primary" onClick={() => { if (confirm(`Send this email to ${p.email} now?`))
                    run(async () => { if (dirty(m)) await save(m); await call(`/admin/sales/messages/${m.id}/send`); }, `Sent to ${p.email}.`); }}>Send now</Button></>}
                {m.status === "scheduled" && <Button onClick={() => run(() => call(`/admin/sales/messages/${m.id}/unschedule`), "Unscheduled.")}>Unschedule</Button>}
              </div>)}
            {preview === m.id && <iframe title="preview" src={`/api/admin/sales/messages/${m.id}/preview`} className="h-[560px] w-full rounded-sm border border-line-2 bg-white" />}
          </section>);
      })}
      {!linkedin && ["sent", "viewed"].includes(p.status) && d.messages.filter((m: any) => m.kind === "follow_up").length < 2
        && !d.messages.some((m: any) => m.kind === "follow_up" && m.status !== "sent") && (
        <Button onClick={() => run(() => call(`/admin/sales/${p.id}/follow-up`), "Follow-up drafted below.")}>Draft a follow-up</Button>)}

      <section className="grid gap-8 md:grid-cols-2">
        <div>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">What happened</h2>
          {!d.events.length ? <p className="text-sm text-muted">Nothing yet.</p> : (
            <ul className="space-y-1 text-sm">{d.events.map((e: any, i: number) => (
              <li key={i} className="flex gap-3"><span className="w-36 shrink-0 text-xs text-muted">{new Date(e.at).toLocaleString()}</span>
                <span>{EVENT[e.kind] ?? e.kind.replace(/_/g, " ")}{e.kind === "message" && e.meta?.text && (
                  <span className="mt-0.5 block whitespace-pre-wrap border-l-2 border-accent pl-2 text-fg-2">“{e.meta.text}”{e.meta.email ? ` · reply to ${e.meta.email}` : ""}</span>)}</span></li>))}</ul>)}
        </div>
        <div>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Hook and notes</h2>
          {p.hook_facts?.length > 0 && <ul className="mb-3 space-y-1 text-sm">{p.hook_facts.map((f: any, i: number) => (
            <li key={i}>{f.text} {f.url && <a href={f.url} target="_blank" rel="noopener noreferrer" className="text-xs text-accent-ink hover:underline">source ↗</a>}</li>))}</ul>}
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={5} placeholder="Notes (call, reply, next step…)" className={`${INPUT} w-full py-2`} />
          {notes !== (p.notes ?? "") && <Button onClick={() => run(() => call(`/admin/sales/${p.id}`, "PATCH", { notes }), "Notes saved.")}>Save notes</Button>}
        </div>
      </section>
    </div>
  );
}
