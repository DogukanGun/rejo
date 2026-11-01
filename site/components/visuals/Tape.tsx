import { S, pct } from "@/lib/site";

const CLASS: Record<string, string> = {
  customer: "customer", supplier: "supplier", peer: "competitor", shares_customer: "same cust.",
  shares_supplier: "same supp.", "supplier.supplier": "supp. of supp.", "customer.customer": "cust. of cust.",
};

/** The desk's feed as a terminal: every linked name the real event reached, scrolling past with what the link
 *  implied, what it did, and whether the gap is still open. Pure CSS loop. */
export function Tape() {
  const t = S.transmission;
  const ev = t.event;
  const rows = (t.impacts as any[]);
  const Row = ({ r }: { r: any }) => {
    const priced = Math.abs(r.gap) < Math.abs(r.expected) * 0.3;
    const own = !priced && Math.sign(r.realized) !== Math.sign(r.expected) && Math.abs(r.realized) > Math.abs(r.expected) * 3;
    return (
      <li className="grid grid-cols-[64px_1fr_74px_74px_78px] items-center gap-3 border-b border-white/10 px-4 py-2 text-[12.5px]">
        <span className="font-bold text-white">{r.ticker}</span>
        <span className="truncate text-white/55">{CLASS[r.link_class] ?? r.link_class} · {r.hops} hop{r.hops > 1 ? "s" : ""}</span>
        <span className="text-right text-[var(--accent-line)]">{pct(r.expected, 2)}</span>
        <span className={`text-right ${r.realized < 0 ? "text-[#ff8b80]" : "text-[#6fd39d]"}`}>{pct(r.realized, 2)}</span>
        <span className={`text-right text-[10.5px] font-bold uppercase tracking-wider ${priced ? "text-white/35" : own ? "text-white/50" : "text-[var(--accent-line)]"}`}>
          {priced ? "priced" : own ? "own news" : "gap open"}</span>
      </li>);
  };
  return (
    <figure className="mono overflow-hidden rounded-md border border-white/15 bg-[#0d0d0c] shadow-[0_40px_80px_-40px_rgba(0,0,0,.8)]" aria-label="Transmission feed">
      <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5 text-[11px] text-white/50">
        <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" /><span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" /><span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
        <span className="ml-3">rejo · transmission</span>
        <span className="ml-auto flex items-center gap-1.5"><span className="live-dot h-1.5 w-1.5 rounded-full bg-[#28c840]" />watching</span>
      </div>
      <div className="border-b border-white/10 px-4 py-3 text-[12.5px]">
        <span className="text-white/45">{ev.day} </span><span className="font-bold text-white">{ev.source_ticker}</span>
        <span className="text-white/70"> print · stock </span><span className="font-bold text-[#ff8b80]">{pct(ev.shock)}</span>
        <span className="text-white/45"> vs sector → propagating to {rows.length} names</span><span className="caret">▍</span>
      </div>
      <div className="grid grid-cols-[64px_1fr_74px_74px_78px] gap-3 px-4 pt-2 text-[10px] uppercase tracking-wider text-white/35">
        <span>name</span><span>link</span><span className="text-right">implied</span><span className="text-right">moved</span><span className="text-right">status</span></div>
      <div className="tape-mask relative h-[300px] overflow-hidden">
        <div className="tape">
          {[0, 1].map((k) => <ul key={k} aria-hidden={k === 1}>{rows.map((r, i) => <Row key={i} r={r} />)}</ul>)}
        </div>
      </div>
    </figure>
  );
}
