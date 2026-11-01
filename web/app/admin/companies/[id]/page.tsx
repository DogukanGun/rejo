"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { call, capi, fmtDate } from "@/lib/api";
import { Badge, Button, Empty, PageHead } from "@/components/ui";

const INPUT = "h-8 rounded-sm border border-line-2 bg-panel px-2 text-sm";
const ROLES = ["admin", "editor", "viewer"];

/** One company (tenant) for the platform admin: its people and roles, pending invites, name and settings, and copies of
 * house theses to start from. */
export default function CompanyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [d, setD] = useState<any>(null);
  const [orgs, setOrgs] = useState<any[]>([]);
  const [house, setHouse] = useState<any[]>([]);
  const [sel, setSel] = useState<number[]>([]);
  const [name, setName] = useState("");
  const [inv, setInv] = useState({ email: "", name: "", role: "editor" });
  const [link, setLink] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  const load = () => capi(`/admin/orgs/${id}`).then((x) => { setD(x); setName(x.org.name); }).catch(() => setMissing(true));
  useEffect(() => {
    load();
    capi("/admin/orgs").then(setOrgs).catch(() => {});
    capi<any[]>("/theses").then((ts) => setHouse(ts.filter((t) => t.visibility === "house"))).catch(() => {});
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (f: () => Promise<any>, ok?: string) => {
    setMsg(null);
    try { const r = await f(); if (r?.link) setLink(r.link); if (ok) setMsg(ok); load(); } catch (e: any) { setMsg(e.message); }
  };
  if (missing) return <div className="p-8"><Empty>No such company, or admins only.</Empty></div>;
  if (!d) return null;
  const o = d.org;
  const pending = d.invites.filter((i: any) => i.status === "pending");
  return (
    <div className="mx-auto max-w-[1100px] space-y-8 px-8 py-7">
      <div className="text-sm"><Link href="/admin?tab=companies" className="text-fg-2 hover:text-fg">← Companies</Link></div>
      <PageHead eyebrow={`Company · /${o.slug}`} title={o.name}
        subtitle={`${d.members.length} people · ${d.theses} shared theses · since ${fmtDate(o.created_at)}${o.status !== "active" ? " · disabled" : ""}`} />
      {link && <div className="border-l-[3px] border-accent bg-accent-soft p-3 text-sm"><b>Invite link</b> (single use, 7 days; also emailed): <span className="mono break-all">{link}</span></div>}
      {msg && <div className="border-l-[3px] border-line-3 p-3 text-sm text-fg-2">{msg}</div>}

      <section>
        <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">People</h2>
        <div className="mb-3 flex flex-wrap gap-2">
          <input placeholder="email" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} className={INPUT} />
          <input placeholder="name" value={inv.name} onChange={(e) => setInv({ ...inv, name: e.target.value })} className={INPUT} />
          <select value={inv.role} onChange={(e) => setInv({ ...inv, role: e.target.value })} className={INPUT}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
          <Button kind="primary" disabled={!inv.email} onClick={() => run(async () => {
            const r = await call("/admin/users", "POST", { email: inv.email, name: inv.name || undefined, org_id: o.id, role: inv.role });
            setInv({ email: "", name: "", role: "editor" });
            return r;
          })}>Invite to {o.name}</Button>
        </div>
        {!d.members.length ? <Empty>Nobody yet.</Empty> : (
          <table className="w-full text-sm"><thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
            <th className="py-1.5">Person</th><th>Role</th><th>Last sign-in</th><th /></tr></thead>
            <tbody>{d.members.map((m: any) => (
              <tr key={m.id} className="border-b border-line">
                <td className="py-1.5"><span className="font-[600]">{m.name || m.email}</span> <span className="text-muted">{m.email}</span>{" "}
                  {m.is_admin && <Badge v="platform admin" tone="accent" />}{m.status !== "active" && <Badge v={m.status} tone="warning" />}</td>
                <td><select value={m.role} onChange={(e) => run(() => call(`/admin/orgs/${o.id}/members/${m.id}/role`, "POST", { role: e.target.value }))}
                  className={`${INPUT} text-xs`}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></td>
                <td className="text-xs text-muted">{m.last_login_at ? fmtDate(m.last_login_at) : "never"}</td>
                <td className="space-x-3 text-right text-xs">
                  <MoveTo orgs={orgs.filter((x) => x.id !== o.id && x.status === "active")} onMove={(org, role) =>
                    run(() => call(`/admin/users/${m.id}/move`, "POST", { org_id: org, role }), `Moved ${m.email}.`)} />
                  <button onClick={() => { if (confirm(`Remove ${m.email} from ${o.name}? They are signed out at once.`))
                    run(() => call(`/admin/orgs/${o.id}/members/${m.id}`, "DELETE")); }} className="text-down hover:underline">remove</button></td>
              </tr>))}</tbody></table>)}
      </section>

      {d.invites.length > 0 && (
        <section>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Invites {pending.length > 0 && <span className="text-muted">· {pending.length} pending</span>}</h2>
          <table className="w-full text-sm"><tbody>{d.invites.map((i: any) => (
            <tr key={i.id} className="border-b border-line">
              <td className="py-1.5"><span className="font-[600]">{i.name || i.email}</span> <span className="text-muted">{i.email}</span></td>
              <td className="text-xs text-fg-2">{i.role}</td>
              <td><Badge v={i.status} tone={i.status === "accepted" ? "positive" : i.status === "revoked" ? "warning" : "neutral"} /></td>
              <td className="text-xs text-muted">sent {i.sent_count}× · last {fmtDate(i.last_sent_at)}{i.accepted_at ? ` · joined ${fmtDate(i.accepted_at)}` : ""}</td>
              <td className="space-x-3 text-right text-xs">{i.status === "pending" && <>
                <button onClick={() => run(() => call(`/admin/invites/${i.id}/resend`))} className="text-accent-ink hover:underline">resend</button>
                <button onClick={() => run(() => call(`/admin/invites/${i.id}/revoke`))} className="text-fg-2 hover:underline">revoke</button></>}</td>
            </tr>))}</tbody></table>
        </section>)}

      <section className="grid gap-8 md:grid-cols-2">
        <div>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Settings</h2>
          <div className="flex gap-2"><input value={name} onChange={(e) => setName(e.target.value)} className={`${INPUT} flex-1`} />
            <Button disabled={!name.trim() || name === o.name} onClick={() => run(() => call(`/admin/orgs/${o.id}`, "PATCH", { name }), "Renamed.")}>Rename</Button></div>
          <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={!!o.settings?.four_eyes}
            onChange={(e) => run(() => call(`/admin/orgs/${o.id}`, "PATCH", { four_eyes: e.target.checked }))} />
            Four eyes: a published thesis version needs approval by someone other than its publisher</label>
          <div className="mt-4"><Button kind="ghost" onClick={() => run(() => call(`/admin/orgs/${o.id}/${o.status === "active" ? "disable" : "enable"}`))}>
            {o.status === "active" ? "Disable company (everyone loses access)" : "Enable company"}</Button></div>
        </div>
        <div>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Copy house theses in</h2>
          {!house.length ? <p className="text-sm text-muted">No house theses.</p> : <>
            <div className="max-h-56 space-y-0.5 overflow-auto">{house.map((t) => (
              <label key={t.id} className="flex items-center gap-2 text-xs"><input type="checkbox" checked={sel.includes(t.id)}
                onChange={(e) => setSel(e.target.checked ? [...sel, t.id] : sel.filter((x) => x !== t.id))} />{t.title}</label>))}</div>
            <div className="mt-2"><Button kind="primary" disabled={!sel.length} onClick={() => run(async () => {
              const r = await call(`/admin/orgs/${o.id}/share`, "POST", { thesis_ids: sel }); setSel([]); return r; }, `Copied ${sel.length} into ${o.name}.`)}>
              Copy {sel.length || ""} into {o.name}</Button></div></>}
        </div>
      </section>
    </div>
  );
}

function MoveTo({ orgs, onMove }: { orgs: any[]; onMove: (org: number, role: string) => void }) {
  const [open, setOpen] = useState(false);
  const [org, setOrg] = useState("");
  const [role, setRole] = useState("editor");
  if (!open) return <button onClick={() => setOpen(true)} className="text-fg-2 hover:underline">move…</button>;
  return (
    <span className="inline-flex gap-1">
      <select value={org} onChange={(e) => setOrg(e.target.value)} className={`${INPUT} text-xs`}><option value="">to…</option>
        {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
      <select value={role} onChange={(e) => setRole(e.target.value)} className={`${INPUT} text-xs`}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
      <Button disabled={!org} onClick={() => { onMove(Number(org), role); setOpen(false); }}>Move</Button>
    </span>
  );
}
