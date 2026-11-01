"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { squarify } from "@/lib/treemap";
import { Chg, Logo, SECTOR } from "@/components/brand";
import { Chip, PageHead } from "@/components/ui";
import { MARKET_NAV, SubNav } from "@/components/SubNav";

const METRICS: { key: string; label: string; span: number; fmt: (v: number) => string }[] = [
  { key: "d1", label: "1 day", span: 0.03, fmt: (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%` },
  { key: "m1", label: "1 month", span: 0.12, fmt: (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%` },
  { key: "ytd", label: "YTD", span: 0.3, fmt: (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(0)}%` },
  { key: "revenue_growth", label: "Revenue growth", span: 0.4, fmt: (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(0)}%` },
  { key: "eps_rev_30d", label: "EPS revisions 30d", span: 0.04, fmt: (v) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%` },
  { key: "evidence", label: "Evidence 7d", span: 20, fmt: (v) => `${v}` },
];

function color(v: number | null | undefined, span: number, sequential = false): string {
  if (v == null || Number.isNaN(v)) return "var(--panel-3)";
  if (sequential) {
    const t = Math.min(1, v / span);
    return `color-mix(in srgb, var(--accent) ${Math.round(12 + t * 70)}%, var(--panel))`;
  }
  const t = Math.max(-1, Math.min(1, v / span));
  const c = t >= 0 ? "var(--up)" : "var(--down)";
  return `color-mix(in srgb, ${c} ${Math.round(18 + Math.abs(t) * 72)}%, var(--map-bg))`;
}

export function MarketMap({ rows, sectors, only }: { rows: any[]; sectors: any[]; only?: string }) {
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 1200, h: 680 });
  const [metric, setMetric] = useState("d1");
  const [hover, setHover] = useState<any>(null);
  const [pos, setPos] = useState({ x: 0, y: 0 });
  const m = METRICS.find((x) => x.key === metric)!;

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: Math.max(520, Math.min(820, el.clientWidth * 0.56)) }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const tiles = useMemo(() => {
    const withCap = rows.filter((r) => r.market_cap > 0);
    const groups: Record<string, any[]> = {};
    for (const r of withCap) (groups[r.sector ?? "Other"] ??= []).push(r);
    const secs = Object.entries(groups).map(([k, v]) => ({ k, v, cap: v.reduce((a, r) => a + r.market_cap, 0) }));
    const outer = squarify(secs, (s) => s.cap, { x: 0, y: 0, w: size.w, h: size.h });
    return outer.map((o) => {
      const head = o.w > 90 && o.h > 60 ? 18 : 0;
      return { sector: o.item.k, rect: o, head,
               inner: squarify(o.item.v, (r: any) => r.market_cap, { x: o.x + 1, y: o.y + head + 1, w: o.w - 2, h: o.h - head - 2 }) };
    });
  }, [rows, size]);

  return (
    <div className="mx-auto max-w-[1800px] space-y-4 px-7 py-6">
      {!only && <SubNav items={MARKET_NAV} />}
      <PageHead eyebrow={only ? "Sector" : "Market map"} title={only ?? `${rows.length} companies across ${sectors.length} sectors`}
        subtitle="Size = market cap. Colour = the measure you pick. Hover a tile for the numbers; click to open the company." />
      {!only && (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-6">
          {sectors.map((s) => (
            <Link key={s.sector} href={`/market/${encodeURIComponent(s.sector)}`} className="card card-hover flex items-center gap-2.5 px-3 py-2.5">
              <span className="h-8 w-1.5 rounded-full" style={{ background: SECTOR[s.sector]?.color ?? s.color }} />
              <span className="min-w-0 flex-1"><span className="block truncate text-sm font-[600]">{SECTOR[s.sector]?.short ?? s.sector}</span>
                <span className="text-2xs text-muted">{s.n} cos · {s.evidence} signals</span></span>
              <span className="text-right text-sm"><Chg v={s.d1} /><span className="block text-2xs text-muted">1d</span></span>
            </Link>))}
        </div>)}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-sm text-muted">Colour by</span>
        {METRICS.map((x) => <Chip key={x.key} active={metric === x.key} onClick={() => setMetric(x.key)}>{x.label}</Chip>)}
      </div>
      <div ref={box} className="relative w-full overflow-hidden rounded-xl border border-line bg-[var(--map-bg)]" style={{ height: size.h }}
        onMouseMove={(e) => { const r = box.current!.getBoundingClientRect(); setPos({ x: e.clientX - r.left, y: e.clientY - r.top }); }}
        onMouseLeave={() => setHover(null)}>
        {tiles.map((s) => (
          <div key={s.sector}>
            {s.head > 0 && (
              <Link href={`/market/${encodeURIComponent(s.sector)}`} className="absolute truncate px-1.5 text-2xs font-[650] uppercase tracking-[.06em] text-white/85 hover:text-white"
                style={{ left: s.rect.x, top: s.rect.y + 2, width: s.rect.w }}>{s.sector}</Link>)}
            {s.inner.map((t) => {
              const r = t.item;
              const v = r[metric];
              const big = t.w > 64 && t.h > 46, mid = t.w > 34 && t.h > 24;
              return (
                <button key={r.id} onClick={() => router.push(`/companies/${r.id}`)} onMouseEnter={() => setHover(r)}
                  className="absolute flex flex-col items-center justify-center overflow-hidden border border-[var(--map-bg)] text-white transition-[filter] hover:brightness-125"
                  style={{ left: t.x, top: t.y, width: t.w, height: t.h, background: color(v, m.span, metric === "evidence") }}>
                  {big && <span className="mb-0.5"><Logo id={r.id} size={Math.min(30, t.h * 0.3)} name={r.name} /></span>}
                  {mid && <span className="max-w-full truncate px-1 font-[700] leading-tight" style={{ fontSize: Math.max(9, Math.min(17, t.w / 6)) }}>{r.ticker}</span>}
                  {big && v != null && <span className="num text-2xs opacity-90">{m.fmt(v)}</span>}
                </button>);
            })}
          </div>))}
        {hover && (
          <div className="pointer-events-none absolute z-10 w-[260px] rounded-xl border border-line-2 bg-panel p-3 text-sm text-fg shadow-[var(--shadow-2)]"
            style={{ left: Math.min(pos.x + 14, size.w - 270), top: Math.min(pos.y + 14, size.h - 170) }}>
            <div className="flex items-center gap-2.5"><Logo id={hover.id} size={32} name={hover.name} />
              <div className="min-w-0"><div className="truncate text-base font-[650]">{hover.name}</div>
                <div className="text-2xs text-muted">{hover.ticker} · {hover.sub_industry}</div></div></div>
            <dl className="mt-2 grid grid-cols-3 gap-1 text-center">
              {[["1D", hover.d1], ["1M", hover.m1], ["YTD", hover.ytd]].map(([l, v]: any) => (
                <div key={l} className="rounded-md bg-panel-2 py-1"><dt className="text-[10px] text-muted">{l}</dt><dd><Chg v={v} /></dd></div>))}
            </dl>
            <div className="mt-2 flex justify-between text-2xs text-fg-2">
              <span>Mkt cap {hover.market_cap >= 1e12 ? `${(hover.market_cap / 1e12).toFixed(2)}T` : `${(hover.market_cap / 1e9).toFixed(0)}B`}</span>
              <span>Rev growth {hover.revenue_growth != null ? `${(hover.revenue_growth * 100).toFixed(0)}%` : "—"}</span>
              <span>{hover.evidence} signals</span></div>
          </div>)}
      </div>
    </div>
  );
}
