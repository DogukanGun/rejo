"use client";

import { useRouter } from "next/navigation";
import { startTransition, useEffect, useRef, useState } from "react";
import { clientLens } from "@/lib/api";
import { LensPicker, parseLens, saveLens, useLensLabel, type Pick } from "@/components/lens/LensPicker";
import { Button } from "@/components/ui";

/** Masthead control: shows the current coverage, opens the picker in a drawer, applies on save. */
export function LensSwitcher() {
  const router = useRouter();
  const [label] = useLensLabel();
  const [open, setOpen] = useState(false);
  const [p, setP] = useState<Pick>({ industries: [], subs: [] });
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { if (open) setP(parseLens(clientLens())); }, [open]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  const apply = async (pick: Pick) => {
    setBusy(true);
    await saveLens(pick);
    setOpen(false); setBusy(false);
    // Stay on this page: the server re-renders it for the new coverage (the layout keys the page by the lens cookie).
    startTransition(() => router.refresh());
  };
  return (
    <>
      <button onClick={() => setOpen(true)} className="flex max-w-[260px] items-center gap-1.5 border-l border-line-2 pl-4 text-left" title="Change coverage">
        <span className="kicker shrink-0">Coverage</span>
        <span className="truncate text-sm font-[600] text-fg">{label}</span><span className="text-xs text-muted">▾</span>
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/20" onClick={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
          <div ref={ref} className="flex h-full w-[min(760px,96vw)] flex-col border-l border-line-2 bg-bg shadow-[var(--shadow-2)]">
            <div className="flex items-center gap-3 border-b-2 border-b-fg px-6 py-4">
              <div><div className="kicker">Coverage</div><div className="headline text-3xl">Which industries?</div></div>
              <button onClick={() => setOpen(false)} className="ml-auto text-muted hover:text-fg" aria-label="Close">✕</button>
            </div>
            <div className="min-h-0 flex-1 overflow-auto px-6 py-5"><LensPicker value={p} onChange={setP} compact /></div>
            <div className="flex items-center gap-3 border-t border-line-2 px-6 py-3">
              <button onClick={() => apply({ industries: [], subs: [] })} className="text-sm text-fg-2 hover:underline" disabled={busy}>All industries</button>
              <span className="ml-auto text-sm text-muted">{p.industries.length + p.subs.length} selected</span>
              <Button kind="primary" onClick={() => apply(p)} disabled={busy}>{busy ? "Applying…" : "Apply"}</Button>
            </div>
          </div>
        </div>)}
    </>
  );
}
