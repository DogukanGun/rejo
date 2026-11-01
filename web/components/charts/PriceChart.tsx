"use client";

import { useEffect, useRef, useState } from "react";
import { capi } from "@/lib/api";
import { Chip } from "@/components/ui";

function css(v: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(v).trim() || "#888";
}

type Marker = { date: string; id: number; label: string; tone?: string };
const RANGES: [string, number][] = [["1M", 31], ["3M", 92], ["6M", 183], ["1Y", 366]];

/** Interactive price chart (TradingView lightweight-charts): area + volume, crosshair, evidence markers, range switch.
 * Prices come from rejo's own daily store, so the browser makes no third-party calls. */
export function PriceChart({ ticker, markers = [], onMarker, height = 300 }: { ticker: string; markers?: Marker[]; onMarker?: (id: number) => void; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [range, setRange] = useState(183);
  const [hover, setHover] = useState<{ date: string; close: number; chg: number | null } | null>(null);
  const [last, setLast] = useState<{ close: number; chg: number | null } | null>(null);
  const [empty, setEmpty] = useState(false);

  useEffect(() => {
    let chart: any;
    let cancelled = false;
    (async () => {
      const [lw, pts] = await Promise.all([import("lightweight-charts"), capi<any[]>(`/prices-db/${ticker}?days=${range}`)]);
      if (cancelled || !ref.current) return;
      if (!pts.length) { setEmpty(true); return; }
      setEmpty(false);
      const up = pts[pts.length - 1].close >= pts[0].close;
      const line = up ? css("--up") : css("--down");
      chart = lw.createChart(ref.current, {
        height, autoSize: true,
        layout: { background: { color: "transparent" }, textColor: css("--muted"), fontFamily: "Inter, system-ui, sans-serif", fontSize: 11 },
        grid: { vertLines: { visible: false }, horzLines: { color: css("--grid") } },
        rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.08, bottom: 0.22 } },
        timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true },
        crosshair: { mode: lw.CrosshairMode.Magnet, vertLine: { labelBackgroundColor: css("--fg-2") }, horzLine: { labelBackgroundColor: css("--fg-2") } },
        handleScroll: false, handleScale: false,
      });
      const area = chart.addAreaSeries({ lineColor: line, lineWidth: 2, topColor: `${line}38`, bottomColor: `${line}00`, priceLineVisible: false });
      area.setData(pts.map((p) => ({ time: p.date, value: p.close })));
      const vol = chart.addHistogramSeries({ priceScaleId: "vol", color: css("--line-2"), priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      vol.setData(pts.filter((p) => p.volume != null).map((p) => ({ time: p.date, value: p.volume })));
      const days = new Set(pts.map((p) => p.date));
      const ms = markers.filter((m) => days.has(m.date)).sort((a, b) => a.date.localeCompare(b.date)).slice(-40);
      area.setMarkers(ms.map((m) => ({ time: m.date, position: "aboveBar", shape: "circle", size: 0.8,
        color: m.tone === "act" ? css("--accent") : css("--d-inv"), id: String(m.id) })));
      chart.timeScale().fitContent();
      const first = pts[0].close;
      setLast({ close: pts[pts.length - 1].close, chg: pts[pts.length - 1].close / first - 1 });
      chart.subscribeCrosshairMove((p: any) => {
        if (!p.time || !p.seriesData?.get(area)) { setHover(null); return; }
        const c = p.seriesData.get(area).value;
        setHover({ date: String(p.time), close: c, chg: c / first - 1 });
      });
      chart.subscribeClick((p: any) => {
        if (!p.time || !onMarker) return;
        const m = ms.find((x) => x.date === p.time);
        if (m) onMarker(m.id);
      });
    })().catch(() => setEmpty(true));
    return () => { cancelled = true; chart?.remove(); };
  }, [ticker, range, markers, height]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = hover ?? (last ? { date: "", ...last } : null);
  return (
    <div>
      <div className="mb-1 flex items-end gap-3">
        {shown && <>
          <span className="headline num text-3xl leading-none">{shown.close.toFixed(2)}</span>
          <span className={`num text-sm font-[600] ${shown.chg != null && shown.chg >= 0 ? "text-up" : "text-down"}`}>
            {shown.chg != null ? `${shown.chg >= 0 ? "+" : ""}${(shown.chg * 100).toFixed(2)}%` : ""}</span>
          <span className="text-2xs text-muted">{hover ? hover.date : `over ${RANGES.find(([, d]) => d === range)?.[0]}`}</span></>}
        <span className="ml-auto flex gap-1">{RANGES.map(([l, d]) => <Chip key={l} active={range === d} onClick={() => setRange(d)}>{l}</Chip>)}</span>
      </div>
      {empty ? <p className="py-10 text-center text-sm text-muted">No price history for {ticker}.</p> : <div ref={ref} style={{ height }} />}
      {markers.length > 0 && !empty && <p className="mt-1 text-2xs text-muted">Dots mark act/investigate evidence; click one to open its source.</p>}
    </div>
  );
}
