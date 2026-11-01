"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi } from "@/lib/api";
import { Panel } from "@/components/ui";

/** How the chain-implied estimates did once the quarters were reported. */
export function ChannelTrack() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { capi("/channel?status=ok&limit=1").then(setD).catch(() => {}); }, []);
  const t = d?.track_record ?? {};
  return (
    <Panel title="Channel checks — chain vs consensus, once reported" right={<Link href="/channel" className="text-xs text-accent-ink hover:underline">All checks →</Link>}>
      {!t.n ? <p className="text-sm text-muted">No checked quarter has been reported yet. Each one is scored automatically when the filing lands: our error, and whether we were closer than consensus.</p> : (
        <div className="grid grid-cols-3 gap-4">
          <div><div className="kicker quiet">Scored</div><div className="headline num text-3xl">{t.n}</div></div>
          <div><div className="kicker quiet">Mean error</div><div className="headline num text-3xl">{(t.mae * 100).toFixed(1)}%</div></div>
          <div><div className="kicker quiet">Closer than consensus</div><div className="headline num text-3xl">{t.closer_than_consensus != null ? `${Math.round(t.closer_than_consensus * 100)}%` : "—"}</div></div>
        </div>)}
    </Panel>
  );
}
