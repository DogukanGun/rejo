"use client";

import Link from "next/link";
import { useState } from "react";
import { API } from "@/lib/api";

export const SECTOR: Record<string, { short: string; color: string }> = {
  "Information Technology": { short: "Tech", color: "var(--sec-it)" },
  "Communication Services": { short: "Comm", color: "var(--sec-comm)" },
  "Consumer Discretionary": { short: "Discretionary", color: "var(--sec-disc)" },
  "Consumer Staples": { short: "Staples", color: "var(--sec-staples)" },
  "Health Care": { short: "Health", color: "var(--sec-health)" },
  Financials: { short: "Financials", color: "var(--sec-fin)" },
  Industrials: { short: "Industrials", color: "var(--sec-ind)" },
  Energy: { short: "Energy", color: "var(--sec-energy)" },
  Materials: { short: "Materials", color: "var(--sec-mat)" },
  Utilities: { short: "Utilities", color: "var(--sec-util)" },
  "Real Estate": { short: "Real Estate", color: "var(--sec-re)" },
};

/** Company or source logo from rejo's own logo cache (never a third-party URL in the browser). */
export function Logo({ id, kind = "entity", size = 28, name, radius, v }: { id: number | string; kind?: "entity" | "source"; size?: number; name?: string; radius?: number; v?: string }) {
  const [broken, setBroken] = useState(false);
  const r = radius ?? Math.round(size * 0.24);
  if (broken) {
    const init = (name ?? "?").replace(/[^A-Za-z0-9 ]/g, "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
    return <span className="inline-flex shrink-0 items-center justify-center bg-accent-soft font-[650] text-accent-ink" style={{ width: size, height: size, borderRadius: r, fontSize: size * 0.38 }}>{init}</span>;
  }
  return (
    <span className="logo-tile" style={{ width: size, height: size, borderRadius: r }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`${API}/logo/${kind}/${encodeURIComponent(String(id))}${v ? `?v=${v}` : ""}`} alt={name ? `${name} logo` : ""} loading="lazy" onError={() => setBroken(true)} />
    </span>
  );
}

export function SectorChip({ sector, href = true }: { sector?: string | null; href?: boolean }) {
  if (!sector) return null;
  const s = SECTOR[sector] ?? { short: sector, color: "var(--muted)" };
  const body = (
    <span className="inline-flex items-center gap-1.5 text-2xs font-[600] uppercase tracking-[.08em] text-fg-2 hover:text-fg">
      <span className="h-2 w-2 rounded-[1px]" style={{ background: s.color }} />{s.short}
    </span>
  );
  return href ? <Link href={`/market/${encodeURIComponent(sector)}`}>{body}</Link> : body;
}

/** Signed percent, coloured. */
export function Chg({ v, digits = 1, className = "" }: { v?: number | null; digits?: number; className?: string }) {
  if (v == null || Number.isNaN(v)) return <span className={`num text-muted ${className}`}>—</span>;
  return <span className={`num font-[600] ${v > 0 ? "text-up" : v < 0 ? "text-down" : "text-fg-2"} ${className}`}>{v > 0 ? "+" : ""}{(v * 100).toFixed(digits)}%</span>;
}

/** Tiny line; green/red by first vs last. */
export function Spark({ values, width = 84, height = 26, className = "" }: { values?: number[] | null; width?: number; height?: number; className?: string }) {
  if (!values || values.length < 2) return <span style={{ width, height }} className={`inline-block ${className}`} />;
  const lo = Math.min(...values), hi = Math.max(...values);
  const x = (i: number) => (i / (values.length - 1)) * width;
  const y = (v: number) => height - 2 - ((v - lo) / (hi - lo || 1)) * (height - 4);
  const up = values[values.length - 1] >= values[0];
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg width={width} height={height} className={className} aria-hidden>
      <path d={`${d} L${width},${height} L0,${height} Z`} fill={up ? "var(--up)" : "var(--down)"} opacity={0.08} />
      <path d={d} fill="none" stroke={up ? "var(--up)" : "var(--down)"} strokeWidth={1.5} />
    </svg>
  );
}

/** Company identity row: logo + name + ticker, linking to the company page. */
export function CompanyTag({ id, name, ticker, size = 22, link = true }: { id: number; name: string; ticker?: string | null; size?: number; link?: boolean }) {
  const body = (
    <span className="inline-flex min-w-0 items-center gap-2">
      <Logo id={id} size={size} name={name} />
      <span className="min-w-0 truncate"><span className="font-[600]">{ticker ?? name}</span>{ticker && <span className="ml-1.5 text-muted">{name}</span>}</span>
    </span>
  );
  return link ? <Link href={`/companies/${id}`} className="min-w-0 hover:underline">{body}</Link> : body;
}
