"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { clientLens } from "@/lib/api";
import { LensPicker, parseLens, saveLens, type Pick } from "@/components/lens/LensPicker";
import { Button } from "@/components/ui";

/** First run: choose the industries this workspace covers. Everything else is scoped to the choice. */
export default function Welcome() {
  const router = useRouter();
  const [p, setP] = useState<Pick>({ industries: [], subs: [] });
  const [busy, setBusy] = useState(false);
  useEffect(() => { setP(parseLens(clientLens())); }, []);
  const go = async (all = false) => {
    setBusy(true);
    const pick = all ? { industries: [], subs: [] } : p;
    await saveLens(pick);
    router.push("/");  // straight to the desk, scoped to the new coverage
    router.refresh();
  };
  const n = p.industries.length + p.subs.length;
  return (
    <div className="mx-auto max-w-[1300px] px-8 pb-28 pt-10">
      <div className="kicker">Your coverage</div>
      <h1 className="headline mt-2 text-[56px] leading-[1.02]">Which industries do you want to <em>follow</em>?</h1>
      <p className="dek mt-3 max-w-[760px]">rejo reads filings, company news in each company's own language, trade press and regulators across 607 large
        caps. Pick the industries you invest in; the desk, the brief, the idea engine, channel checks, earnings and the supply-chain
        graph will speak their language — their value chain and their KPIs. You can change this at any time from the masthead.</p>
      <div className="mt-8"><LensPicker value={p} onChange={setP} /></div>
      <div className="fixed inset-x-0 bottom-0 z-30 border-t-2 border-t-fg bg-bg/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1300px] items-center gap-3 px-8 py-3">
          <span className="text-sm text-fg-2">{n ? `${n} selected` : "Nothing selected yet"}</span>
          <button onClick={() => go(true)} className="ml-auto text-sm text-fg-2 underline-offset-2 hover:underline" disabled={busy}>Follow all industries</button>
          <Button kind="primary" onClick={() => go()} disabled={busy || !n}>{busy ? "Setting up…" : "Open my desk →"}</Button>
        </div>
      </div>
    </div>
  );
}
