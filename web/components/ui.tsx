import Link from "next/link";

/** Status tag: outlined small caps, tone-tinted. The label always carries the meaning. */
type Tone = "accent" | "positive" | "negative" | "warning" | "neutral";
const TONE: Record<string, Tone> = {
  act: "accent", investigate: "accent", monitor: "neutral", discard: "neutral",
  kill_risk: "negative", revise: "warning", strengthen: "positive", triggered: "negative",
  needs_review: "warning", active: "positive", failed: "negative", superseded: "neutral", draft: "neutral",
  resolved: "positive", partial: "warning", fallback: "warning", licensed: "accent",
  manual: "neutral", needs_credential: "warning", dead: "negative", ok: "positive", done: "positive",
  empty: "neutral", error: "negative", support: "positive", counter: "negative", open: "neutral",
  holding: "positive", approaching: "warning", retired: "neutral", long: "positive", short: "negative", neutral: "neutral",
  SUPPORTED: "positive", CONTRADICTED: "negative", MIXED: "warning", INSUFFICIENT: "neutral", ATTRIBUTED_ONLY: "neutral",
  primary: "positive", promoted: "positive", staged: "neutral", blocked: "negative",
};
const TONE_CLASS: Record<Tone, string> = {
  accent: "text-accent-ink border-accent-line",
  positive: "text-up border-[color-mix(in_srgb,var(--up)_45%,transparent)]",
  negative: "text-down border-[color-mix(in_srgb,var(--down)_45%,transparent)]",
  warning: "text-[var(--warn)] border-[color-mix(in_srgb,var(--warn)_45%,transparent)]",
  neutral: "text-fg-2 border-line-2",
};

export function Badge({ v, title, tone }: { v?: string | null; title?: string; tone?: Tone }) {
  if (!v) return <span className="text-muted">—</span>;
  const t = tone ?? TONE[v] ?? "neutral";
  return (
    <span title={title}
      className={`inline-flex h-[19px] items-center whitespace-nowrap rounded-sm border bg-transparent px-1.5 text-[9.5px] font-[700] uppercase tracking-[.1em] ${TONE_CLASS[t]}`}>
      {v.replace(/_/g, " ")}
    </span>
  );
}

/** Section: an ink rule on top, a small-caps kicker, the content on paper. */
export function Panel({ title, children, right, className = "", pad = true, tone }:
  { title?: React.ReactNode; children: React.ReactNode; right?: React.ReactNode; className?: string; pad?: boolean; tone?: "rose" }) {
  return (
    <section className={`border-x border-b border-line bg-panel ${tone === "rose" ? "border-t-2 border-t-down" : "border-t-2 border-t-fg"} ${className}`}>
      {title && (
        <header className="flex min-h-10 items-center justify-between gap-3 border-b border-line px-4 py-2">
          <h2 className={`kicker ${tone === "rose" ? "!text-down" : "!text-fg"}`}>{title}</h2>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, href, delta }:
  { label: string; value: React.ReactNode; sub?: React.ReactNode; href?: string; delta?: number | null }) {
  const body = (
    <div className="border-t-2 border-t-fg bg-transparent pb-1 pt-2.5">
      <div className="kicker quiet">{label}</div>
      <div className="headline num mt-1 text-3xl leading-none">{value}</div>
      {(sub || delta != null) && (
        <div className="mt-1.5 text-xs text-muted">
          {delta != null && <Delta v={delta} />} {sub}
        </div>
      )}
    </div>
  );
  return href ? <Link href={href} className="block hover:opacity-80">{body}</Link> : body;
}

/** Signed percentage with arrow: direction never by colour alone. */
export function Delta({ v, digits = 1 }: { v?: number | null; digits?: number }) {
  if (v == null) return <span className="text-muted">—</span>;
  const up = v >= 0;
  return <span className={`num font-[600] ${up ? "text-up" : "text-down"}`}>{up ? "▲" : "▼"} {Math.abs(v * 100).toFixed(digits)}%</span>;
}

export function PageHead({ eyebrow, title, subtitle, actions }:
  { eyebrow?: React.ReactNode; title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 border-b border-line-2 pb-4">
      <div className="min-w-0">
        {eyebrow && <div className="kicker mb-2">{eyebrow}</div>}
        <h1 className="headline text-[clamp(30px,3vw,44px)]">{title}</h1>
        {subtitle && <p className="dek mt-2 max-w-[760px]">{subtitle}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Button({ children, onClick, kind = "secondary", disabled, type = "button", title }:
  { children: React.ReactNode; onClick?: () => void; kind?: "primary" | "secondary" | "ghost"; disabled?: boolean; type?: "button" | "submit"; title?: string }) {
  const k = kind === "primary" ? "bg-accent text-white border-accent hover:bg-[var(--accent-hover)]"
    : kind === "ghost" ? "border-transparent text-fg-2 hover:bg-hover hover:text-fg" : "bg-transparent border-fg text-fg hover:bg-fg hover:text-bg";
  return (
    <button type={type} onClick={onClick} disabled={disabled} title={title}
      className={`inline-flex h-[32px] items-center gap-1.5 rounded-sm border px-3 text-sm font-[600] disabled:opacity-50 ${k}`}>
      {children}
    </button>
  );
}

export function Chip({ children, onClick, active }: { children: React.ReactNode; onClick?: () => void; active?: boolean }) {
  return (
    <button type="button" onClick={onClick}
      className={`inline-flex h-7 items-center gap-1 rounded-sm border px-2.5 text-xs ${active ? "border-fg bg-fg text-bg" : "border-line-2 bg-transparent text-fg-2 hover:border-line-3 hover:text-fg"}`}>
      {children}
    </button>
  );
}

/** Underline tabs: ink bar under the active one. */
export function Tabs({ tabs, active, onChange }: { tabs: [string, React.ReactNode][]; active: string; onChange: (k: string) => void }) {
  return (
    <nav className="flex gap-5 border-b border-line">
      {tabs.map(([k, l]) => (
        <button key={k} onClick={() => onChange(k)}
          className={`-mb-px border-b-[3px] pb-2 pt-1 text-sm ${active === k ? "border-accent font-[600] text-fg" : "border-transparent text-fg-2 hover:text-fg"}`}>{l}</button>
      ))}
    </nav>
  );
}

export function Kbd({ children }: { children: React.ReactNode }) {
  return <kbd className="rounded-sm border border-line-2 px-1 font-mono text-[10px] text-muted">{children}</kbd>;
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="headline px-4 py-10 text-center text-lg italic text-muted">{children}</div>;
}

export function Loader({ label = "Loading" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-muted">
      <span className="loader" />{label}…
    </span>
  );
}

/** Ticker / entity avatar: initials on a square paper tile. */
export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  const init = name.replace(/[^A-Za-z0-9 ]/g, "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
  return (
    <span className="inline-flex shrink-0 items-center justify-center rounded-sm border border-line-2 bg-panel-2 font-[650] text-fg-2"
      style={{ width: size, height: size, fontSize: size * 0.38 }}>{init}</span>
  );
}
