"use client";

import { useEffect, useMemo, useState } from "react";
import { capi, clientLens, setClientLens } from "@/lib/api";
import { Logo, SECTOR } from "@/components/brand";
import { Loader } from "@/components/ui";

export type Pick = { industries: string[]; subs: string[] };

/** Ready-made coverage sets, the way desks are actually organised. */
const PRESETS: [string, string, string[]][] = [
  ["AI & semis", "Chips, equipment, clouds, models", ["ai-infrastructure", "software-internet"]],
  ["Healthcare", "Drugs, devices, tools, payers", ["pharma-biotech", "medtech-tools"]],
  ["Energy transition", "Oil & gas, power, materials", ["oil-gas", "utilities-power", "materials-mining"]],
  ["Financials", "Banks, payments, exchanges, insurers", ["banks", "payments-markets", "insurance"]],
  ["Consumer", "Retail, brands, food, autos", ["retail-consumer", "staples", "autos-ev"]],
  ["Industrials", "Aerospace, defense, machinery, transport", ["industrials-aero", "transport"]],
];

export function parseLens(param: string | null): Pick {
  const p: Pick = { industries: [], subs: [] };
  for (const t of (param ?? "").split(",")) {
    const [k, ...v] = t.split(":");
    if (k === "ind") p.industries.push(v.join(":"));
    if (k === "sub") p.subs.push(v.join(":"));
  }
  return p;
}

export function toParam(p: Pick): string {
  const s = [...p.industries.map((x) => `ind:${x}`), ...p.subs.map((x) => `sub:${x}`)].join(",");
  return s || "all";
}

/** Save the lens: cookie for this browser (every request carries it), and the stored preference for background jobs. */
export async function saveLens(p: Pick) {
  setClientLens(toParam(p));
  window.dispatchEvent(new CustomEvent("rejo:lens", { detail: toParam(p) }));
  await capi("/prefs/lens", { method: "PUT", headers: { "content-type": "application/json" },
    body: JSON.stringify({ industries: p.industries, subs: p.subs, sectors: [] }) }).catch(() => {});
}

/** The coverage tree: sectors -> industries (with their top names and live counts) -> sub-industries. */
export function LensPicker({ value, onChange, compact = false }: { value: Pick; onChange: (p: Pick) => void; compact?: boolean }) {
  const [tree, setTree] = useState<any[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { capi("/industries?lens=all").then((d) => setTree(d.sectors)).catch(() => setTree([])); }, []);
  const ind = new Set(value.industries), subs = new Set(value.subs);
  const toggleInd = (slug: string) => onChange({ ...value, industries: ind.has(slug) ? value.industries.filter((x) => x !== slug) : [...value.industries, slug] });
  const toggleSub = (name: string) => onChange({ ...value, subs: subs.has(name) ? value.subs.filter((x) => x !== name) : [...value.subs, name] });
  if (!tree) return <Loader />;

  return (
    <div className="space-y-6">
      <div>
        <div className="kicker quiet mb-2">Start from a desk</div>
        <div className={`grid gap-2 ${compact ? "grid-cols-2" : "grid-cols-2 md:grid-cols-3"}`}>
          {PRESETS.map(([name, sub, slugs]) => {
            const on = slugs.every((x) => ind.has(x)) && value.industries.length === slugs.length && !value.subs.length;
            return (
              <button key={name} onClick={() => onChange({ industries: slugs, subs: [] })}
                aria-pressed={on}
                className={`relative px-3 py-2 text-left ${on ? "border-2 border-accent bg-accent-soft" : "border border-line-2 hover:border-fg"}`}>
                {on && <span className="absolute right-2 top-1.5 text-sm font-[700] text-accent-ink">✓</span>}
                <div className={`headline text-lg leading-tight ${on ? "!text-accent-ink" : ""}`}>{name}</div><div className="text-xs text-fg-2">{sub}</div>
              </button>);
          })}
        </div>
      </div>
      <div className={`grid gap-x-8 gap-y-6 ${compact ? "grid-cols-1" : "md:grid-cols-2 xl:grid-cols-3"}`}>
        {tree.map((sec) => (
          <section key={sec.sector} className="border-t-2 border-t-fg pt-2">
            <div className="mb-1.5 flex items-center gap-2"><span className="h-2.5 w-2.5" style={{ background: SECTOR[sec.sector]?.color }} />
              <span className="kicker !text-fg">{sec.sector}</span><span className="ml-auto text-2xs text-muted">{sec.companies} companies</span></div>
            <ul className="divide-y divide-line">{sec.industries.map((i: any) => (
              <li key={i.slug} className="py-2">
                <div className="flex items-start gap-2.5">
                  <input type="checkbox" checked={ind.has(i.slug)} onChange={() => toggleInd(i.slug)} className="mt-1.5 accent-[var(--accent)]" aria-label={i.name} />
                  <div className="min-w-0 flex-1">
                    <button onClick={() => toggleInd(i.slug)} className="headline text-left text-xl leading-tight hover:text-accent-ink">{i.name}</button>
                    <div className="text-2xs text-muted">{i.companies} companies · {i.evidence} claims{i.evidence_7d ? ` · ${i.evidence_7d} strong this week` : ""}{i.theses ? ` · ${i.theses} live theses` : ""}</div>
                    {!compact && <div className="mt-1 flex -space-x-1">{i.top.slice(0, 6).map((t: any) => <Logo key={t.id} id={t.id} size={22} radius={2} name={t.ticker ?? t.name} />)}</div>}
                    <div className="mt-1 text-2xs text-fg-2">{i.stages.join(" → ")}</div>
                    <button onClick={() => setOpen(open === i.slug ? null : i.slug)} className="mt-0.5 text-2xs text-accent-ink hover:underline">
                      {open === i.slug ? "Hide" : "Pick"} sub-industries</button>
                    {open === i.slug && <div className="mt-1 flex flex-wrap gap-1">{i.subs.map((x: any) => (
                      <button key={x.name} onClick={() => toggleSub(x.name)}
                        className={`border px-1.5 py-0.5 text-2xs ${subs.has(x.name) ? "border-accent bg-accent-soft font-[600] text-accent-ink" : "border-line-2 text-fg-2 hover:border-fg"}`}>
                        {x.name} <span className="opacity-60">{x.companies}</span></button>))}</div>}
                  </div>
                </div>
              </li>))}</ul>
          </section>))}
      </div>
    </div>
  );
}

export function useLensLabel(): [string, Pick] {
  const [p, setP] = useState<Pick>({ industries: [], subs: [] });
  const [names, setNames] = useState<Record<string, string>>({});
  useEffect(() => {
    setP(parseLens(clientLens()));
    const on = () => setP(parseLens(clientLens()));
    window.addEventListener("rejo:lens", on);
    capi("/industries?lens=all").then((d) => setNames(Object.fromEntries(d.sectors.flatMap((s: any) => s.industries.map((i: any) => [i.slug, i.name]))))).catch(() => {});
    return () => window.removeEventListener("rejo:lens", on);
  }, []);
  const label = useMemo(() => {
    const parts = [...p.industries.map((x) => names[x] ?? x), ...p.subs];
    return parts.length ? (parts.length > 2 ? `${parts.slice(0, 2).join(", ")} +${parts.length - 2}` : parts.join(", ")) : "All industries";
  }, [p, names]);
  return [label, p];
}
