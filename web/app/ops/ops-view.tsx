"use client";

import { SectorIngestion } from "@/components/ops/SectorIngestion";
import { Fragment } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ago, usd } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { VTable, type Col } from "@/components/table/VTable";
import { StackedDaily } from "@/components/charts/StackedDaily";
import { Badge, Chip, Panel, Stat } from "@/components/ui";

const CAT_COLOR = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)", "var(--s7)", "var(--s8)"];
const STATUSES = ["resolved", "partial", "fallback", "licensed", "manual", "needs_credential", "dead"];

export function OpsView({ tab, sources, spend, streams, params }: { tab: string; sources: any; spend: any; streams: any; params: any }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { open: peek } = usePeek();
  const set = (k: string, v?: string) => { const p = new URLSearchParams(sp.toString()); if (v) p.set(k, v); else p.delete(k); router.push(`${pathname}?${p.toString()}`); };

  const channels = Array.from(new Set(sources.items.map((s: any) => s.channel))).sort() as string[];
  const cols: Col<any>[] = [
    { key: "n", header: "Source", width: "minmax(180px,1.4fr)", cell: (s) => s.name },
    { key: "c", header: "Channel", width: 130, cell: (s) => <span className="text-muted">{s.channel}</span> },
    { key: "t", header: "T", width: 28, cell: (s) => <span className="num text-muted">{s.tier}</span> },
    { key: "r", header: "Access", width: 130, cell: (s) => <Badge v={s.resolve_status} /> },
    { key: "m", header: "Method", width: 90, cell: (s) => <span className="num text-2xs text-fg-2">{s.access_method ?? "—"}</span> },
    { key: "f", header: "Fetched", width: 70, align: "right", cell: (s) => <span className={`num ${s.stale ? "text-[var(--warn)]" : "text-muted"}`}>{ago(s.last_fetched_at)}</span> },
    { key: "l", header: "Last run", width: 80, cell: (s) => s.last_status ? <Badge v={s.last_status} /> : <span className="text-muted">—</span> },
    { key: "e", header: "Err 7d", width: 56, align: "right", cell: (s) => s.error_rate == null ? <span className="text-muted">—</span> : <span className="num">{Math.round(s.error_rate * 100)}%</span> },
    { key: "i", header: "Items", width: 64, align: "right", cell: (s) => <span className="num">{s.items ?? 0}</span> },
    { key: "cl", header: "Claims", width: 64, align: "right", cell: (s) => <span className="num">{s.claims ?? 0}</span> },
    { key: "note", header: "Note / last error", width: "minmax(200px,2fr)", cell: (s) => <span className="text-2xs text-muted" title={s.last_error ?? s.resolve_note}>
      {s.auth ? `needs ${s.auth}. ` : ""}{s.last_error ?? s.resolve_note}</span> },
  ];

  const days = spend.days.map((d: any) => String(d.day).slice(5));
  const stacks = spend.categories.map((c: string, i: number) => ({ key: c, label: c.replace(/_/g, " "), color: CAT_COLOR[i % 8],
    values: spend.days.map((d: any) => d.by_category[c] ?? 0) }));
  const today = spend.days[spend.days.length - 1];
  const x = streams.x;

  return (
    <div className="flex h-full flex-col">
      <nav className="flex shrink-0 gap-4 border-b border-line px-4 pt-2">
        {[["sectors", "By sector"], ["sources", `Sources (${sources.total})`], ["spend", "Spend"], ["streams", "Streams"]].map(([k, l]) => (
          <button key={k} onClick={() => set("tab", k)}
            className={`border-b-2 pb-1.5 text-xs ${tab === k ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg"}`}>{l}</button>))}
      </nav>
      {tab === "sectors" && <SectorIngestion />}
      {tab === "sources" && (
        <>
          <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-line px-3 py-1.5">
            <input data-filter defaultValue={params.q} placeholder="Filter by name ( / )"
              onKeyDown={(e) => { if (e.key === "Enter") set("q", (e.target as HTMLInputElement).value); }}
              className="mr-2 h-6 w-48 rounded border border-line bg-panel px-2 placeholder:text-muted" />
            <Chip active={!!params.stale} onClick={() => set("stale", params.stale ? "" : "true")}>stale only</Chip>
            <span className="ml-2 text-2xs text-muted">access</span>
            {STATUSES.map((s) => <Chip key={s} active={params.status === s} onClick={() => set("status", params.status === s ? "" : s)}>{s.replace("_", " ")}</Chip>)}
            <select value={params.channel ?? ""} onChange={(e) => set("channel", e.target.value)} className="ml-2 h-6 rounded border border-line bg-panel px-1 text-xs" aria-label="Channel">
              <option value="">all channels</option>{channels.map((c) => <option key={c}>{c}</option>)}
            </select>
          </div>
          <div className="min-h-0 flex-1">
            <VTable rows={sources.items} cols={cols} rowKey={(s) => s.id} onPeek={(s) => peek(`source:${s.id}`)} onOpen={(s) => peek(`source:${s.id}`)} />
          </div>
        </>
      )}
      {tab === "spend" && (
        <div className="space-y-3 overflow-auto p-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Today" value={usd(today?.total)} sub={`budgets: LLM ${usd(spend.budget.llm)} · X ${usd(spend.budget.x)}`} />
            <Stat label="Month to date" value={usd(spend.month_to_date)} />
            <Stat label="Cost per claim" value={spend.usd_per_claim ? `$${spend.usd_per_claim.toFixed(4)}` : "—"} />
            <Stat label="Claims today" value={today?.claims ?? 0} />
          </div>
          <Panel title="Daily spend by category, 30d (xAI and twitterapi.io, as reported per call)">
            <StackedDaily days={days} stacks={stacks} height={200} label="Daily spend by category"
              budget={{ value: spend.budget.llm + spend.budget.x, label: `combined daily cap ${usd(spend.budget.llm + spend.budget.x)}` }} />
          </Panel>
          <Panel title="Table view" pad={false}>
            <table className="w-full text-xs">
              <thead className="text-left text-2xs uppercase text-muted"><tr><th className="px-3 py-1">Day</th>
                {spend.categories.map((c: string) => <th key={c} className="px-3 py-1 text-right">{c}</th>)}<th className="px-3 py-1 text-right">total</th><th className="px-3 py-1 text-right">claims</th></tr></thead>
              <tbody>{spend.days.filter((d: any) => d.total || d.claims).reverse().map((d: any) => (
                <tr key={d.day} className="border-t border-line/50"><td className="num px-3 py-1">{d.day}</td>
                  {spend.categories.map((c: string) => <td key={c} className="num px-3 py-1 text-right">{d.by_category[c] ? usd(d.by_category[c]) : "—"}</td>)}
                  <td className="num px-3 py-1 text-right">{usd(d.total)}</td><td className="num px-3 py-1 text-right">{d.claims}</td></tr>))}</tbody>
            </table>
          </Panel>
        </div>
      )}
      {tab === "streams" && (
        <div className="grid gap-3 p-4 md:grid-cols-2">
          {streams.feeds && <FreeFeeds f={streams.feeds} />}
          <Panel title="X stream">
            <dl className="grid grid-cols-[140px_1fr] gap-y-1.5 text-xs">
              <dt className="text-muted">Provider</dt><dd>{x.provider ?? "none"} <span className="text-muted">(mode {x.mode})</span></dd>
              <dt className="text-muted">Accounts</dt><dd className="num">{x.accounts}</dd>
              <dt className="text-muted">Filter rules</dt><dd className="num">{x.rules} <span className="text-muted">(≤255 chars each)</span></dd>
              <dt className="text-muted">Checks / day</dt><dd className="num">{x.estimate.checks_per_day.toLocaleString()}</dd>
              <dt className="text-muted">Est. cost</dt><dd className="num">{usd(x.estimate.usd_per_day_checks + x.estimate.usd_per_day_tweets)}/day · ${x.estimate.usd_per_month}/month</dd>
              <dt className="text-muted">Last pushed post</dt><dd>{x.last_pushed_item ? ago(x.last_pushed_item) + " ago" : <span className="text-[var(--warn)]">never: stream not started</span>}</dd>
            </dl>
            <p className="mt-3 text-2xs text-muted">Start: <code>python -m rejo.stream.x_stream sync</code> then <code>listen</code>. Needs twitterapi.io credit.</p>
          </Panel>
        </div>
      )}
    </div>
  );
}

const STREAM_NAMES: Record<string, string> = { "stream:poller": "Feed poller", "stream:bluesky": "Bluesky Jetstream", "stream:x": "X stream" };

/** The free live channels: per-source polling with conditional GET, WebSub pushes, and the streams' heartbeats. */
function FreeFeeds({ f }: { f: any }) {
  const runs = Object.values(f.runs_24h ?? {}).reduce((a: number, b: any) => a + Number(b), 0) as number;
  return (
    <Panel title="Free live feeds">
      <dl className="grid grid-cols-[140px_1fr] gap-y-1.5 text-xs">
        {Object.entries(f.streams ?? {}).map(([k, st]: any) => {
          const fresh = st.beat && Date.now() - new Date(st.beat).getTime() < 5 * 60_000 && st.status === "connected";
          return (<Fragment key={k}><dt className="text-muted">{STREAM_NAMES[k] ?? k}</dt>
            <dd><span className={fresh ? "text-[var(--up)]" : "text-[var(--warn)]"}>{fresh ? "live" : st.status ?? "silent"}</span>
              <span className="text-muted"> · beat {st.beat ? ago(st.beat) + " ago" : "never"}{st.following != null && ` · ${st.following} accounts`}</span></dd></Fragment>);
        })}
        <dt className="text-muted">Polls, last 24 h</dt><dd className="num">{runs.toLocaleString()} <span className="text-muted">
          ({Math.round((f.not_modified_share ?? 0) * 100)}% answered “not modified”)</span></dd>
        <dt className="text-muted">Poll intervals</dt><dd className="num">{Object.entries(f.intervals ?? {}).map(([k, n]: any) => `${k}: ${n}`).join(" · ") || "—"}</dd>
        <dt className="text-muted">WebSub</dt><dd className="num">{f.websub?.subscribed ?? 0} subscribed <span className="text-muted">of {f.websub?.feeds_with_hub ?? 0} feeds that name a hub</span></dd>
      </dl>
      <p className="mt-3 text-2xs text-muted">All free: each source is polled on its own pace (faster after news, slower when quiet), SEC latest filings every minute, pushes from WebSub hubs, and Bluesky posts as they are written.</p>
    </Panel>
  );
}
