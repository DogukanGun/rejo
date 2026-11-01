import { S, pct } from "@/lib/site";

const ROLE: Record<string, string> = { customer: "sells to", supplier: "buys from", peer: "competes with", partner: "partners with" };
const CLASS: Record<string, string> = {
  customer: "customer", supplier: "supplier", peer: "competitor", shares_customer: "sells to the same customers",
  shares_supplier: "buys from the same suppliers", "supplier.supplier": "supplier's supplier", "customer.customer": "customer's customer",
};

/** Expected vs realised: how far a linked name has gone toward what the link implies. */
export function GapBar({ expected, realized, delay = 0 }: { expected: number; realized: number; delay?: number }) {
  const span = Math.max(0.004, Math.abs(expected), Math.abs(realized)) * 1.25;
  const x = (v: number) => 50 + (v / span) * 50;
  const lo = Math.min(x(0), x(expected));
  return (
    <div className="relative h-5 w-full" aria-hidden>
      <div className="absolute inset-x-0 top-2.5 h-px bg-line-2" />
      <div className="absolute top-1 h-3 w-px bg-line-3" style={{ left: "50%" }} />
      <div className="anim-grow absolute top-1.5 h-2 bg-accent-soft" style={{ left: `${lo}%`, width: `${Math.abs(x(expected) - x(0))}%`, animationDelay: `${delay}ms` }} />
      <div className="absolute top-0 h-5 w-[3px] bg-accent" style={{ left: `calc(${x(expected)}% - 1px)` }} />
      <div className="anim-up absolute top-0.5 h-4 w-[3px] bg-fg" style={{ left: `calc(${x(realized)}% - 1px)`, animationDelay: `${delay + 300}ms` }} />
    </div>
  );
}

/** The hero card: one real event and the listed names it reached, with expected vs realised moves and the path. */
export function TransmissionCard({ rows = 5 }: { rows?: number }) {
  const t = S.transmission;
  const ev = t.event;
  return (
    <figure className="border border-line-2 bg-panel shadow-[0_24px_60px_-30px_rgba(40,25,10,.35)]" aria-label={`Example: ${ev.title}`}>
      <div className="flex items-center gap-2 border-b-2 border-b-fg px-4 py-2.5">
        <span className="kicker">Transmission desk</span><span className="text-2xs text-muted">· print · {ev.day}</span>
        <span className={`num ml-auto text-sm font-bold ${ev.shock < 0 ? "text-down" : "text-up"}`}>{pct(ev.shock)}</span>
      </div>
      <div className="px-4 pt-3">
        <div className="headline text-[22px] leading-tight">{ev.title}</div>
        <svg viewBox="0 0 400 34" className="mt-2 h-7 w-full" aria-hidden>
          <circle cx="12" cy="17" r="7" fill="var(--accent)" />
          <path d="M22 17 H378" stroke="var(--accent)" strokeWidth="2" className="anim-travel" fill="none" />
          {[120, 230, 330].map((cx, i) => <circle key={cx} cx={cx} cy="17" r="5" fill="var(--panel)" stroke="var(--fg)" strokeWidth="1.5" className="anim-up" style={{ animationDelay: `${300 + i * 250}ms` }} />)}
          <circle cx="388" cy="17" r="5" fill="var(--fg)" />
        </svg>
      </div>
      <ul className="px-4 pb-3">
        {(t.impacts as any[]).slice(0, rows).map((i, k) => (
          <li key={i.ticker} className="border-t border-line py-2.5">
            <div className="flex items-baseline gap-2 text-sm">
              <span className="font-semibold">{i.name}</span><span className="mono text-2xs text-muted">{i.ticker}</span>
              <span className="text-2xs text-fg-2">{CLASS[i.link_class] ?? i.link_class}</span>
              <span className={`num ml-auto text-xs font-bold ${Math.abs(i.gap) < Math.abs(i.expected) * 0.3 ? "text-muted" : i.gap < 0 ? "text-down" : "text-up"}`}>
                {Math.abs(i.gap) < Math.abs(i.expected) * 0.3 ? "priced" : `gap ${pct(i.gap, 2)}`}</span>
            </div>
            <GapBar expected={i.expected} realized={i.realized} delay={200 + k * 120} />
            <div className="num flex justify-between text-2xs text-muted"><span>link implies {pct(i.expected, 2)}</span><span>moved {pct(i.realized, 2)}</span></div>
            {i.path?.length > 0 && <div className="mt-0.5 truncate text-2xs text-fg-2">
              {i.path[0].from} {i.path.map((h: any) => `${ROLE[h.role] ?? h.role} ${h.to}`).join(", which ")}
              {i.path[0].what ? <span className="text-muted"> · {i.path[0].what}</span> : null}</div>}
          </li>))}
      </ul>
    </figure>
  );
}

/** Calibration table: how much of a company's move reaches each kind of linked company, and when. */
export function CalibrationTable() {
  const cal = (S.transmission.calibration as any[]).filter((c) => c.window === "0-1")
    .sort((a, b) => Math.abs(b.beta / b.se) - Math.abs(a.beta / a.se));
  const drift = Object.fromEntries((S.transmission.calibration as any[]).filter((c) => c.window === "2-10").map((c) => [c.link_class, c]));
  const NAME: Record<string, string> = { peer: "Competitors", customer: "Customers", supplier: "Suppliers", shares_customer: "Sell to the same customers",
    shares_supplier: "Buy from the same suppliers", "supplier.supplier": "Supplier's supplier", "customer.customer": "Customer's customer", peer2: "Two steps via a competitor", far: "Three steps away" };
  return (
    <table className="w-full text-sm">
      <thead><tr className="border-b-2 border-b-fg text-left text-2xs uppercase tracking-[.08em] text-muted">
        <th className="py-2 font-semibold">Linked company</th><th className="text-right font-semibold">Same two days</th>
        <th className="text-right font-semibold">Held-out year</th><th className="text-right font-semibold">Days 2–10</th></tr></thead>
      <tbody>{cal.map((c) => {
        const t = c.beta / c.se, ok = Math.abs(t) >= 2 && (c.oos_beta == null || Math.sign(c.oos_beta) === Math.sign(c.beta));
        const d = drift[c.link_class];
        return (
          <tr key={c.link_class} className={`border-b border-line ${ok ? "" : "text-muted"}`}>
            <td className="py-1.5">{NAME[c.link_class] ?? c.link_class}</td>
            <td className="num text-right font-semibold">{(c.beta * 100).toFixed(1)}% <span className="font-normal text-muted">(t {t.toFixed(1)})</span></td>
            <td className="num text-right">{c.oos_beta != null ? `${(c.oos_beta * 100).toFixed(1)}%` : "—"}</td>
            <td className="num text-right">{d ? `${(d.beta * 100).toFixed(1)}% (t ${(d.beta / d.se).toFixed(1)})` : "—"}</td>
          </tr>);
      })}</tbody>
    </table>
  );
}
