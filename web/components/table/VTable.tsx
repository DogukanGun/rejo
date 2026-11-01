"use client";

import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useRef, useState } from "react";

export type Col<T> = {
  key: string;
  header: React.ReactNode;
  width: number | string;          // px or e.g. "1fr"
  align?: "left" | "right";
  cell: (row: T) => React.ReactNode;
  sortKey?: string;                // server-side sort param, when sortable
};

/** Virtualised, keyboard-driven table: j/k move, enter opens, space peeks. Rows are 28px. */
export function VTable<T>({ rows, cols, rowKey, onOpen, onPeek, onEndReached, sort, onSort, height = "100%",
  flash, empty }: {
  rows: T[]; cols: Col<T>[]; rowKey: (r: T) => string | number; onOpen?: (r: T) => void; onPeek?: (r: T) => void;
  onEndReached?: () => void; sort?: string; onSort?: (k: string) => void; height?: string;
  flash?: (r: T) => boolean; empty?: React.ReactNode;
}) {
  const parent = useRef<HTMLDivElement>(null);
  const [sel, setSel] = useState(0);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 28, overscan: 20 });
  const template = cols.map((c) => (typeof c.width === "number" ? `${c.width}px` : c.width)).join(" ");

  useEffect(() => { if (sel >= rows.length) setSel(Math.max(0, rows.length - 1)); }, [rows.length, sel]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select, [cmdk-root]") || e.metaKey || e.ctrlKey) return;
      if (!rows.length) return;
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); setSel((s) => { const n = Math.min(rows.length - 1, s + 1); v.scrollToIndex(n); return n; }); }
      else if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); setSel((s) => { const n = Math.max(0, s - 1); v.scrollToIndex(n); return n; }); }
      else if (e.key === "Enter" && onOpen) { e.preventDefault(); onOpen(rows[sel]); }
      else if (e.key === " " && onPeek) { e.preventDefault(); onPeek(rows[sel]); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rows, sel, onOpen, onPeek, v]);

  const items = v.getVirtualItems();
  useEffect(() => {
    const last = items[items.length - 1];
    if (last && onEndReached && last.index >= rows.length - 10) onEndReached();
  }, [items, rows.length, onEndReached]);

  return (
    <div className="flex h-full min-h-0 flex-col" style={{ height }}>
      <div className="grid h-7 shrink-0 items-center border-b border-line bg-panel px-2 text-2xs uppercase tracking-wide text-muted"
        style={{ gridTemplateColumns: template }}>
        {cols.map((c) => (
          <div key={c.key} className={`truncate px-1 ${c.align === "right" ? "text-right" : ""}`}>
            {c.sortKey && onSort ? (
              <button onClick={() => onSort(c.sortKey!)} className={sort === c.sortKey ? "text-fg" : "hover:text-fg"}>
                {c.header}{sort === c.sortKey ? " ↓" : ""}</button>
            ) : c.header}
          </div>
        ))}
      </div>
      <div ref={parent} className="min-h-0 flex-1 overflow-auto">
        {rows.length === 0 ? empty : (
          <div style={{ height: v.getTotalSize(), position: "relative" }}>
            {items.map((it) => {
              const r = rows[it.index];
              return (
                <div key={rowKey(r)} data-index={it.index}
                  onClick={() => { setSel(it.index); onPeek?.(r); }} onDoubleClick={() => onOpen?.(r)}
                  className={`absolute left-0 grid w-full cursor-default items-center border-b border-line/50 px-2
                    ${it.index === sel ? "bg-sel" : "hover:bg-panel-2"} ${flash?.(r) ? "row-flash" : ""}`}
                  style={{ top: it.start, height: 28, gridTemplateColumns: template }}>
                  {cols.map((c) => (
                    <div key={c.key} className={`min-w-0 truncate px-1 ${c.align === "right" ? "text-right" : ""}`}>{c.cell(r)}</div>
                  ))}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
