"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { call, capi, fmtDate } from "@/lib/api";
import { Badge, Button, Chip, Empty, PageHead, Tabs } from "@/components/ui";

const INPUT = "h-8 rounded-sm border border-line-2 bg-panel px-2 text-sm";
const ROLES = ["admin", "editor", "viewer"];
const TABS: [string, string][] = [["requests", "Requests"], ["companies", "Companies"], ["users", "Users"], ["sales", "Sales"]];

/** Admin: access requests, companies (tenants) and their people, platform admins, and the sales reach list. */
export default function AdminPage() {
  const [tab, setTab] = useState("requests");
  const [link, setLink] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const [orgs, setOrgs] = useState<any[]>([]);
  const loadOrgs = () => capi("/admin/orgs").then(setOrgs).catch(() => setDenied(true));
  useEffect(() => {
    const t = new URLSearchParams(location.search).get("tab");
    if (t && TABS.some(([k]) => k === t)) setTab(t);
    loadOrgs();
  }, []);
  const go = (t: string) => { setTab(t); setMsg(null); history.replaceState(null, "", `?tab=${t}`); };
  const run = async (f: () => Promise<any>) => {
    setMsg(null);
    try { const r = await f(); if (r?.link) setLink(r.link); return r; } catch (e: any) { setMsg(e.message); }
  };
  if (denied) return <div className="p-8"><Empty>Admins only.</Empty></div>;
  return (
    <div className="mx-auto max-w-[1200px] space-y-5 px-8 py-7">
      <PageHead eyebrow="Admin" title="Companies, people and sales" subtitle="Approve requests, set up companies and who is in them, and work the reach list. Invites are emailed; the link is also shown here so you can pass it on yourself." />
      <Tabs tabs={TABS} active={tab} onChange={go} />
      {link && <div className="border-l-[3px] border-accent bg-accent-soft p-3 text-sm"><b>Invite link</b> (single use, 7 days; also emailed): <span className="mono break-all">{link}</span>
        <button onClick={() => setLink(null)} className="ml-2 text-xs text-muted hover:text-fg">dismiss</button></div>}
      {msg && <div className="border-l-[3px] border-[var(--down)] p-3 text-sm text-down">{msg}</div>}
      {tab === "requests" && <Requests orgs={orgs} run={run} />}
      {tab === "companies" && <Companies orgs={orgs} reload={loadOrgs} run={run} />}
      {tab === "users" && <Users orgs={orgs} run={run} reloadOrgs={loadOrgs} />}
      {tab === "sales" && <Sales />}
    </div>
  );
}

type Run = (f: () => Promise<any>) => Promise<any>;

/** Where someone goes: a new company (they administer it) or an existing one with a role. */
function Placement({ orgs, value, onChange, newLabel = "New company (as admin)" }:
  { orgs: any[]; value: { org: string; role: string }; onChange: (v: { org: string; role: string }) => void; newLabel?: string }) {
  return (
    <span className="inline-flex gap-1">
      <select value={value.org} onChange={(e) => onChange({ ...value, org: e.target.value })} className={`${INPUT} max-w-[220px] text-xs`} title="Company">
        <option value="new">{newLabel}</option>
        {orgs.filter((o) => o.status === "active").map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
      {value.org !== "new" && <select value={value.role} onChange={(e) => onChange({ ...value, role: e.target.value })} className={`${INPUT} text-xs`} title="Role">
        {ROLES.map((r) => <option key={r}>{r}</option>)}</select>}
    </span>
  );
}

function Requests({ orgs, run }: { orgs: any[]; run: Run }) {
  const [reqs, setReqs] = useState<any[]>([]);
  const [status, setStatus] = useState("pending");
  const [place, setPlace] = useState<Record<number, { org: string; role: string }>>({});
  const [harness, setHarness] = useState<any>(null);
  const load = () => capi(`/admin/requests?status=${status}`).then(setReqs).catch(() => {});
  useEffect(() => { load(); capi("/admin/harness").then(setHarness).catch(() => {}); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  const decide = (id: number, d: "approve" | "reject") => run(async () => {
    const p = place[id] ?? { org: "new", role: "editor" };
    const r = await call(`/admin/requests/${id}/${d}`, "POST", d === "approve" ? (p.org === "new" ? {} : { org_id: Number(p.org), role: p.role }) : undefined);
    load();
    return r;
  });
  return (
    <div className="space-y-8">
      <section>
        <div className="flex items-center gap-2 border-b-2 border-b-fg pb-1.5"><h2 className="kicker !text-fg">Requests</h2>
          <span className="ml-auto flex gap-1">{["pending", "approved", "rejected", "all"].map((s) => <Chip key={s} active={status === s} onClick={() => setStatus(s)}>{s}</Chip>)}</span></div>
        {!reqs.length ? <Empty>No {status} requests.</Empty> : (
          <table className="w-full text-sm"><tbody>{reqs.map((r) => (
            <tr key={r.id} className="border-b border-line align-top">
              <td className="py-2"><div className="font-[600]">{r.name || "—"} <span className="font-normal text-muted">{r.email}</span></div>
                <div className="text-xs text-fg-2">{[r.firm, r.role, r.aum].filter(Boolean).join(" · ")}</div>{r.note && <div className="mt-1 text-xs text-fg-2">“{r.note}”</div>}</td>
              <td className="text-xs text-muted">{fmtDate(r.created_at)}</td>
              <td><Badge v={r.status} /></td>
              <td className="space-x-2 whitespace-nowrap text-right">{r.status === "pending" && <>
                <Placement orgs={orgs} value={place[r.id] ?? { org: "new", role: "editor" }} onChange={(v) => setPlace({ ...place, [r.id]: v })}
                  newLabel={`New company${r.firm ? `: ${r.firm}` : ""} (as admin)`} />
                <Button kind="primary" onClick={() => decide(r.id, "approve")}>Approve</Button>
                <Button kind="ghost" onClick={() => decide(r.id, "reject")}>Reject</Button></>}</td></tr>))}</tbody></table>)}
      </section>
      {harness && (
        <section>
          <div className="flex items-center gap-2 border-b-2 border-b-fg pb-1.5"><h2 className="kicker !text-fg">Evidence harness</h2>
            <Badge v={harness.gate_live ? "gate live" : "shadow"} tone={harness.gate_live ? "positive" : "neutral"} />
            <a href="/admin/labels" className="ml-auto text-sm text-accent-ink hover:underline">Label claims →</a></div>
          <div className="mt-2 grid gap-x-8 gap-y-1 text-sm sm:grid-cols-3">
            <div><span className="text-muted">Spent today</span> <span className="num">${harness.spent_today.toFixed(2)} / ${harness.budget_usd.toFixed(0)}</span></div>
            <div><span className="text-muted">Verdicts</span> {Object.entries(harness.verdicts).map(([k, v]) => `${k.toLowerCase().replace("_", " ")} ${v}`).join(" · ") || "—"}</div>
            <div><span className="text-muted">Jobs</span> {Object.entries(harness.jobs).map(([k, v]: any) => `${k.split(":")[1]} ${v.n}`).join(" · ") || "—"}</div>
          </div>
          {harness.dead.length > 0 && <p className="mt-1 text-xs text-down">{harness.dead.length} dead job(s): {harness.dead[0].error}</p>}
        </section>)}
    </div>
  );
}

function Companies({ orgs, reload, run }: { orgs: any[]; reload: () => void; run: Run }) {
  const [name, setName] = useState("");
  return (
    <section>
      <div className="mb-3 flex flex-wrap gap-2">
        <input placeholder="company name" value={name} onChange={(e) => setName(e.target.value)} className={INPUT} />
        <Button disabled={!name.trim()} onClick={() => run(async () => { await call("/admin/orgs", "POST", { name }); setName(""); reload(); })}>Create company</Button>
      </div>
      <table className="w-full text-sm"><thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
        <th className="py-1.5">Company</th><th>People</th><th>Theses</th><th>Since</th><th /></tr></thead>
        <tbody>{orgs.map((o) => (
          <tr key={o.id} className="border-b border-line">
            <td className="py-1.5"><Link href={`/admin/companies/${o.id}`} className="font-[600] hover:text-accent-ink">{o.name}</Link>
              <span className="ml-1 text-muted">/{o.slug}</span> {o.status !== "active" && <Badge v={o.status} tone="warning" />}</td>
            <td className="num">{o.members}</td><td className="num">{o.theses}</td><td className="text-xs text-muted">{fmtDate(o.created_at)}</td>
            <td className="space-x-3 text-right text-xs">
              <Link href={`/admin/companies/${o.id}`} className="text-accent-ink hover:underline">manage →</Link>
              <button onClick={() => run(async () => { await call(`/admin/orgs/${o.id}/${o.status === "active" ? "disable" : "enable"}`); reload(); })}
                className="text-fg-2 hover:underline">{o.status === "active" ? "disable" : "enable"}</button></td>
          </tr>))}</tbody></table>
    </section>
  );
}

function Users({ orgs, run, reloadOrgs }: { orgs: any[]; run: Run; reloadOrgs: () => void }) {
  const [users, setUsers] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [add, setAdd] = useState({ email: "", name: "", firm: "", is_admin: false });
  const [where, setWhere] = useState({ org: "new", role: "editor" });
  const [moving, setMoving] = useState<number | null>(null);
  const [moveTo, setMoveTo] = useState({ org: "", role: "editor" });
  const load = () => capi("/admin/users").then(setUsers).catch(() => {});
  useEffect(() => { load(); }, []);
  const invite = () => run(async () => {
    const body: any = { email: add.email, name: add.name || undefined, firm: add.firm || undefined, ...(add.is_admin ? { is_admin: true } : {}) };
    if (where.org === "new") body.org_name = add.firm || undefined; else { body.org_id = Number(where.org); body.role = where.role; }
    const r = await call("/admin/users", "POST", body);
    setAdd({ email: "", name: "", firm: "", is_admin: false }); load(); reloadOrgs();
    return r;
  });
  const shown = users.filter((u) => !q || `${u.email} ${u.name ?? ""} ${u.org_name ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <section>
      <div className="mb-4 flex flex-wrap items-center gap-2 border border-line-2 p-3">
        <span className="kicker mr-1">Invite</span>
        <input placeholder="email" value={add.email} onChange={(e) => setAdd({ ...add, email: e.target.value })} className={INPUT} />
        <input placeholder="name" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} className={INPUT} />
        <input placeholder="firm" value={add.firm} onChange={(e) => setAdd({ ...add, firm: e.target.value })} className={INPUT} />
        <Placement orgs={orgs} value={where} onChange={setWhere} newLabel={`New company${add.firm ? `: ${add.firm}` : ""} (as admin)`} />
        <label className="flex items-center gap-1 text-xs text-fg-2"><input type="checkbox" checked={add.is_admin} onChange={(e) => setAdd({ ...add, is_admin: e.target.checked })} />platform admin</label>
        <Button kind="primary" onClick={invite} disabled={!add.email}>Send invite</Button>
      </div>
      <input placeholder="Filter people…" value={q} onChange={(e) => setQ(e.target.value)} className={`${INPUT} mb-2 w-64`} />
      <table className="w-full text-sm"><thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
        <th className="py-1.5">User</th><th>Company · role</th><th>Last sign-in</th><th className="text-right">LLM $ 30d</th><th /></tr></thead>
        <tbody>{shown.map((u) => (
          <tr key={u.id} className="border-b border-line align-top">
            <td className="py-1.5"><span className="font-[600]">{u.name || u.email}</span> <span className="text-muted">{u.email}</span>{" "}
              {u.is_admin && <Badge v="platform admin" tone="accent" />}{u.status !== "active" && <Badge v={u.status} tone="warning" />}</td>
            <td className="text-fg-2">{u.org_name ? <Link href={`/admin/companies/${u.org_id}`} className="hover:text-accent-ink">{u.org_name} · {u.org_role}</Link>
              : <span className="text-[var(--warn)]">no company</span>}
              {moving === u.id && (
                <div className="mt-1 flex gap-1">
                  <select value={moveTo.org} onChange={(e) => setMoveTo({ ...moveTo, org: e.target.value })} className={`${INPUT} text-xs`}>
                    <option value="">company…</option>{orgs.filter((o) => o.id !== u.org_id && o.status === "active").map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
                  <select value={moveTo.role} onChange={(e) => setMoveTo({ ...moveTo, role: e.target.value })} className={`${INPUT} text-xs`}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
                  <Button disabled={!moveTo.org} onClick={() => run(async () => { await call(`/admin/users/${u.id}/move`, "POST", { org_id: Number(moveTo.org), role: moveTo.role }); setMoving(null); load(); reloadOrgs(); })}>Move</Button>
                </div>)}</td>
            <td className="text-xs text-muted">{u.last_login_at ? fmtDate(u.last_login_at) : "never"}</td>
            <td className="num text-right">{Number(u.usd_30d).toFixed(2)}</td>
            <td className="space-x-2 whitespace-nowrap text-right text-xs">
              <button onClick={() => { setMoving(moving === u.id ? null : u.id); setMoveTo({ org: "", role: "editor" }); }} className="text-fg-2 hover:underline">move</button>
              <button onClick={() => run(async () => { await call(`/admin/users/${u.id}/admin`, "POST", { is_admin: !u.is_admin }); load(); })}
                className="text-fg-2 hover:underline">{u.is_admin ? "remove admin" : "make admin"}</button>
              <button onClick={() => run(() => call(`/admin/users/${u.id}/link`))} className="text-accent-ink hover:underline">sign-in link</button>
              <button onClick={() => run(async () => { await call(`/admin/users/${u.id}/${u.status === "active" ? "disable" : "enable"}`); load(); })}
                className="text-fg-2 hover:underline">{u.status === "active" ? "disable" : "enable"}</button></td>
          </tr>))}</tbody></table>
    </section>
  );
}

const STATUS_TONE: Record<string, "positive" | "warning" | "neutral" | "accent"> = {
  sent: "neutral", viewed: "accent", replied: "positive", opted_out: "warning", bounced: "warning", linkedin_sent: "neutral", scheduled: "neutral",
  linkedin_messaged: "neutral", no_linkedin: "warning" };
const LAST: Record<string, string> = { page_view: "opened page", play: "played video", progress_25: "watched 25%", progress_50: "watched 50%",
  progress_75: "watched 75%", progress_100: "watched it all", cta_click: "clicked Book", message: "sent a message", pdf_download: "opened PDF", link_scan: "mail filter scan", delivered: "delivered", sent: "sent", bounced: "bounced",
  unsubscribed: "unsubscribed", complained: "marked spam" };

function Sales() {
  const [d, setD] = useState<any>(null);
  const [f, setF] = useState({ priority: "", channel: "", status: "", q: "" });
  const [bulk, setBulk] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = () => capi("/admin/sales").then(setD).catch(() => {});
  useEffect(() => { load(); }, []);
  const sendAll = async () => {
    const scope = f.priority ? `priority ${f.priority} firms` : "firms";
    if (!confirm(`Queue the first email to every ${scope} that can be emailed?\n\nThey go out one at a time, 2–4 minutes apart, in each `
      + `recipient's working hours, at most ${d.funnel.daily_cap} a day. LinkedIn-only firms are skipped. You can stop the rest at any time.`)) return;
    setBusy(true);
    try { setBulk({ kind: "queued", ...(await call("/admin/sales/schedule-all", "POST", { priority: f.priority || null })) }); load(); }
    catch (e: any) { setBulk({ kind: "error", message: e.message }); } finally { setBusy(false); }
  };
  const stopAll = async () => {
    if (!confirm("Stop: put every queued email back to draft?")) return;
    setBulk({ kind: "stopped", ...(await call("/admin/sales/unschedule-all")) }); load();
  };
  if (!d) return null;
  if (!d.items.length) return <Empty>No reach list yet. Import it with <span className="mono">python -m rejo.outreach import</span>.</Empty>;
  const items = d.items.filter((r: any) => (!f.priority || r.priority === f.priority) && (!f.channel || r.channel === f.channel)
    && (!f.status || r.status === f.status) && (!f.q || `${r.firm} ${r.contact_name ?? ""} ${r.country}`.toLowerCase().includes(f.q.toLowerCase())));
  const fn = d.funnel;
  const statuses = [...new Set<string>(d.items.map((r: any) => r.status))];
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {[["Firms", fn.total], ["Contacted", fn.contacted], ["Opened page", fn.viewed], ["Watched ≥50%", fn.watched_half], ["Replied", fn.replied]].map(([l, v]) => (
          <span key={l as string}><span className="text-muted">{l}</span> <span className="num font-[600]">{v}</span></span>))}
        <span className="ml-auto text-muted">emails today <span className="num text-fg">{fn.sent_today} / {fn.daily_cap}</span></span>
      </div>
      <div className="flex flex-wrap items-center gap-3 border border-line-2 p-3 text-sm">
        <Button kind="primary" disabled={busy || !fn.ready} onClick={sendAll}>
          {busy ? "Queuing…" : `Send to everyone${f.priority ? ` in priority ${f.priority}` : ""} (${fn.ready} ready)`}</Button>
        {fn.queued > 0 && <Button onClick={stopAll}>Stop all ({fn.queued} queued)</Button>}
        <Link href="/admin/sales/linkedin" className="inline-flex h-[32px] items-center rounded-sm bg-[#0a66c2] px-3 text-sm font-[600] text-white hover:opacity-90">
          LinkedIn queue ({d.items.filter((r: any) => r.channel === "linkedin" && r.status === "draft").length})</Link>
        <span className="text-xs text-muted">Queued emails go out one at a time, 2–4 min apart, Mon–Fri 08–17 recipient time, max {fn.daily_cap}/day.
          LinkedIn-only firms (consent countries, no published inbox) are never emailed.</span>
      </div>
      {bulk && (
        <div className="border-l-[3px] border-accent bg-accent-soft p-3 text-sm">
          {bulk.kind === "error" ? bulk.message : bulk.kind === "stopped" ? `${bulk.unscheduled} queued email(s) put back to draft.` : (<>
            <b>{bulk.scheduled} email(s) queued.</b> {bulk.scheduled > bulk.daily_cap && `At ${bulk.daily_cap} a day this takes ${Math.ceil(bulk.scheduled / bulk.daily_cap)} working days. `}
            {bulk.skipped.length > 0 && <span>Skipped: {bulk.skipped.map((x: any) => `${x.firm} (${x.reason})`).join("; ")}.</span>}</>)}
          <button onClick={() => setBulk(null)} className="ml-2 text-xs text-muted hover:text-fg">dismiss</button>
        </div>)}
      <div className="flex flex-wrap items-center gap-1">
        {["", "A", "B", "C"].map((p) => <Chip key={`p${p}`} active={f.priority === p} onClick={() => setF({ ...f, priority: p })}>{p ? `Priority ${p}` : "All priorities"}</Chip>)}
        <span className="mx-1 h-4 w-px bg-line-2" />
        {[["", "Any channel"], ["email", "Email"], ["linkedin", "LinkedIn"]].map(([k, l]) => <Chip key={`c${k}`} active={f.channel === k} onClick={() => setF({ ...f, channel: k })}>{l}</Chip>)}
        <span className="mx-1 h-4 w-px bg-line-2" />
        <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} className={`${INPUT} text-xs`}>
          <option value="">any status</option>{statuses.map((s) => <option key={s}>{s}</option>)}</select>
        <input placeholder="firm, person, country…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} className={`${INPUT} ml-auto w-56`} />
      </div>
      <table className="w-full text-sm"><thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
        <th className="py-1.5">Firm</th><th>Contact</th><th>Channel</th><th>Hook</th><th>Status</th><th>Last</th></tr></thead>
        <tbody>{items.map((r: any) => (
          <tr key={r.id} className="border-b border-line">
            <td className="py-1.5"><span className="mono mr-1.5 text-xs text-muted">{r.priority}</span>
              <Link href={`/admin/sales/${r.id}`} className="font-[600] hover:text-accent-ink">{r.firm}</Link> <span className="text-xs text-muted">{r.country}</span></td>
            <td className="text-fg-2">{r.contact_name}{r.contact_title && <span className="text-xs text-muted"> · {r.contact_title}</span>}</td>
            <td>{r.channel === "email" ? <Badge v="email" tone="neutral" /> : <Badge v="LinkedIn" tone="neutral" />}</td>
            <td className="text-xs text-fg-2">{(r.hook ?? "").replace("_", " ")}</td>
            <td><Badge v={r.status.replace("_", " ")} tone={STATUS_TONE[r.status] ?? "neutral"} /></td>
            <td className="text-xs text-fg-2">{r.watched >= 25 ? `watched ${r.watched}%` : LAST[r.last_event] ?? r.last_event ?? ""}
              {r.last_event_at && <span className="text-muted"> · {fmtDate(r.last_event_at)}</span>}</td>
          </tr>))}</tbody></table>
    </section>
  );
}
