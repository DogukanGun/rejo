"use client";

import { Command } from "cmdk";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { capi } from "@/lib/api";
import { Badge } from "@/components/ui";

type Results = { entities: any[]; claims: any[]; sources: any[]; theses: any[] };
const EMPTY: Results = { entities: [], claims: [], sources: [], theses: [] };

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<Results>(EMPTY);
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  useEffect(() => {
    if (q.trim().length < 2) { setRes(EMPTY); return; }
    const t = setTimeout(() => capi<Results>(`/search?q=${encodeURIComponent(q)}`).then(setRes).catch(() => setRes(EMPTY)), 150);
    return () => clearTimeout(t);
  }, [q]);

  const go = (href: string) => { onOpenChange(false); setQ(""); router.push(href); };
  const peek = (ref: string) => {
    onOpenChange(false);
    const p = new URLSearchParams(params.toString());
    p.set("peek", ref);
    router.replace(`${pathname}?${p.toString()}`, { scroll: false });
  };

  const item = "flex h-8 cursor-pointer items-center gap-2 rounded px-2 text-sm data-[selected=true]:bg-sel";
  const group = "[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wide [&_[cmdk-group-heading]]:text-muted";

  return (
    <Command.Dialog open={open} onOpenChange={onOpenChange} shouldFilter={false} label="Command palette"
      overlayClassName="fixed inset-0 z-40 bg-[color-mix(in_srgb,var(--fg)_25%,transparent)]"
      contentClassName="fixed left-1/2 top-20 z-50 w-[680px] -translate-x-1/2 overflow-hidden rounded-xl border border-line-2 bg-panel">
      <Command.Input value={q} onValueChange={setQ} placeholder="Search entities, claims, sources, theses — or type a question to research…"
        className="h-11 w-full border-b border-line bg-transparent px-3 text-sm outline-none placeholder:text-muted" />
      <Command.List className="max-h-[60vh] overflow-auto p-1.5">
        <Command.Empty className="px-2 py-6 text-center text-muted">No matches.</Command.Empty>
        {res.entities.length > 0 && (
          <Command.Group heading="Entities" className={group}>
            {res.entities.map((e) => (
              <Command.Item key={`e${e.id}`} value={`e${e.id}`} onSelect={() => go(`/companies/${e.id}`)} className={item}>
                <span className="flex-1">{e.name}</span>
                {e.ticker && <span className="num text-muted">{e.ticker}</span>}
                <span className="text-muted">{e.kind}</span><span className="num w-12 text-right text-muted">{e.n}</span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
        {res.theses.length > 0 && (
          <Command.Group heading="Theses" className={group}>
            {res.theses.map((t) => (
              <Command.Item key={`t${t.id}`} value={`t${t.id}`} onSelect={() => go(`/theses/${t.id}`)} className={item}>
                <span className="flex-1 truncate">{t.title}</span><Badge v={t.status} />
              </Command.Item>
            ))}
          </Command.Group>
        )}
        {res.claims.length > 0 && (
          <Command.Group heading="Claims" className={group}>
            {res.claims.map((c) => (
              <Command.Item key={`c${c.id}`} value={`c${c.id}`} onSelect={() => peek(`claim:${c.id}`)} className={item}>
                <Badge v={c.decision} /><span className="flex-1 truncate">{c.text}</span>
                <span className="truncate text-2xs text-muted">{c.name}</span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
        {res.sources.length > 0 && (
          <Command.Group heading="Sources" className={group}>
            {res.sources.map((s) => (
              <Command.Item key={`s${s.id}`} value={`s${s.id}`} onSelect={() => peek(`source:${s.id}`)} className={item}>
                <span className="flex-1 truncate">{s.name}</span><span className="text-muted">{s.channel}</span><Badge v={s.resolve_status} />
              </Command.Item>
            ))}
          </Command.Group>
        )}
        <Command.Group heading="Actions" className={group}>
          {q.trim().length > 8 && (
            <Command.Item value="research" onSelect={() => go(`/theses?new=${encodeURIComponent(q.trim())}`)} className={item}>
              Build a thesis: “{q.trim()}”
            </Command.Item>
          )}
          {[["/", "Go to Desk"], ["/theses", "Go to Theses"], ["/companies", "Go to Companies"], ["/grid", "Go to Grid"],
            ["/watchlists", "Go to Watchlists"], ["/watchlists?tab=alerts", "Open alerts"], ["/evidence", "Go to Evidence"],
            ["/live", "Go to Live"], ["/ops", "Go to Sources & Ops"], ["/review", "Go to Review"]].map(([h, l]) => (
            <Command.Item key={h} value={l} onSelect={() => go(h)} className={item}>{l}</Command.Item>
          ))}
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}
