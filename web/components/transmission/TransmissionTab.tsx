"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Empty, Loader } from "@/components/ui";
import { ImpactRow } from "@/components/transmission/GapCard";

/** Company page: events at linked companies that reach this one, and where this company's own events travel. */
export function TransmissionTab({ entityId, name }: { entityId: number; name: string }) {
  const [d, setD] = useState<any>(null);
  useEffect(() => { capi(`/transmission/company/${entityId}?lens=all`).then(setD).catch(() => setD({ incoming: [], outgoing: [] })); }, [entityId]);
  if (!d) return <Loader />;
  const up = d.incoming.filter((i: any) => i.kind === "upcoming"), live = d.incoming.filter((i: any) => i.kind !== "upcoming");
  return (
    <div className="grid gap-10 xl:grid-cols-2">
      <section>
        <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">What reaches {name}</h3>
        {!live.length ? <Empty>No recent event at a linked company reaches {name}.</Empty> : live.slice(0, 15).map((i: any) => (
          <div key={i.id}><div className="mt-3 text-xs text-fg-2">{fmtDate(i.day)} · <span className="font-[600] text-fg">{i.source_name}</span> · {i.title}</div><ImpactRow it={i} /></div>))}
        {up.length > 0 && <>
          <h3 className="kicker mb-1 mt-8 border-t-2 border-t-fg pt-2 !text-fg">Prints coming that move {name}</h3>
          {up.slice(0, 10).map((i: any) => (<div key={i.id}><div className="mt-3 text-xs text-fg-2">{i.title}</div><ImpactRow it={i} scenario /></div>))}</>}
      </section>
      <section>
        <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Where {name}'s own news travels</h3>
        {!d.outgoing.length ? <Empty>No recent event at {name}.</Empty> : d.outgoing.slice(0, 15).map((i: any) => (
          <div key={i.id}><div className="mt-3 text-xs text-fg-2">{fmtDate(i.day)} · {i.title}</div><ImpactRow it={i} scenario={i.kind === "upcoming"} /></div>))}
      </section>
    </div>
  );
}
