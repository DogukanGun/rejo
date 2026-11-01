"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Badge, Button, Empty, PageHead } from "@/components/ui";

const ROLE_HELP: Record<string, string> = {
  admin: "invites and removes colleagues, sets roles; edits and approves",
  editor: "edits theses and their documents, publishes and approves versions",
  viewer: "reads everything in the company and comments",
};

/** Your company: who is in it, what each person may do, and how versions get approved. */
export default function TeamPage() {
  const [d, setD] = useState<any>(null);
  const [inv, setInv] = useState({ email: "", name: "", role: "editor" });
  const [link, setLink] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => capi("/team").then(setD).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, []);
  const call = async (path: string, init: RequestInit) => {
    setErr(null);
    try { const r = await capi(path, { headers: { "content-type": "application/json" }, ...init }); if (r?.link) setLink(r.link); load(); }
    catch (e) { setErr(String(e).includes("409") ? "That person already belongs to another company." : String(e).includes("400") ? "A company needs at least one admin." : String(e)); }
  };
  if (!d) return <div className="p-8">{err ? <Empty>{err}</Empty> : null}</div>;
  const admin = d.role === "admin";
  const sel = "h-7 rounded-sm border border-line-2 bg-panel px-1.5 text-sm";
  return (
    <div className="mx-auto max-w-[980px] space-y-7 px-8 py-7">
      <PageHead eyebrow="Company" title={d.org?.name ?? "Team"}
        subtitle={`${d.members.length} people · ${d.theses} shared theses. Theses and their documents are shared inside the company; each person's book, inbox and watchlists stay their own. You are ${d.role}: ${ROLE_HELP[d.role] ?? ""}.`} />
      {err && <p className="text-sm text-down">{err}</p>}
      {link && <div className="border-l-[3px] border-accent bg-accent-soft p-3 text-sm"><b>Invite link</b> (single use, 7 days; also emailed): <span className="mono break-all">{link}</span></div>}
      <section>
        <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">People</h2>
        <table className="w-full text-sm"><tbody>{d.members.map((m: any) => (
          <tr key={m.id} className="border-b border-line">
            <td className="py-2"><span className="font-[600]">{m.name || m.email}</span> <span className="text-muted">{m.email}</span></td>
            <td className="text-xs text-muted">{m.last_login_at ? `seen ${fmtDate(m.last_login_at)}` : "not signed in yet"}</td>
            <td>{admin ? (
              <select value={m.role} onChange={(e) => call(`/team/${m.id}/role`, { method: "POST", body: JSON.stringify({ role: e.target.value }) })} className={sel}>
                <option value="admin">admin</option><option value="editor">editor</option><option value="viewer">viewer</option></select>) : <Badge v={m.role} />}</td>
            <td className="text-right">{admin && <button onClick={() => window.confirm(`Remove ${m.email} from ${d.org.name}? They are signed out at once.`) && call(`/team/${m.id}`, { method: "DELETE" })}
              className="text-xs text-down hover:underline">remove</button>}</td>
          </tr>))}</tbody></table>
      </section>
      {admin && (<>
        <section>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Invite a colleague</h2>
          <div className="flex flex-wrap items-center gap-2">
            <input placeholder="email" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} className="h-8 rounded-sm border border-line-2 bg-panel px-2 text-sm" />
            <input placeholder="name" value={inv.name} onChange={(e) => setInv({ ...inv, name: e.target.value })} className="h-8 rounded-sm border border-line-2 bg-panel px-2 text-sm" />
            <select value={inv.role} onChange={(e) => setInv({ ...inv, role: e.target.value })} className="h-8 rounded-sm border border-line-2 bg-panel px-1.5 text-sm">
              <option value="editor">editor</option><option value="viewer">viewer</option><option value="admin">admin</option></select>
            <Button kind="primary" disabled={!inv.email} onClick={async () => { await call("/team/invite", { method: "POST", body: JSON.stringify(inv) }); setInv({ email: "", name: "", role: "editor" }); }}>Send invite</Button>
          </div>
          <p className="mt-1 text-2xs text-muted">{ROLE_HELP[inv.role]}. Nobody joins by email domain alone: every colleague is invited here.</p>
        </section>
        <section>
          <h2 className="kicker mb-2 border-b-2 border-b-fg pb-1.5 !text-fg">Approvals</h2>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={!!d.org?.settings?.four_eyes} onChange={(e) => call("/team/settings", { method: "PUT", body: JSON.stringify({ four_eyes: e.target.checked }) })} />
            Four-eyes rule: a published version must be approved by someone other than the person who published it</label>
        </section>
      </>)}
    </div>
  );
}
