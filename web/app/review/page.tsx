import { api } from "@/lib/api-server";
import { fmtDate } from "@/lib/api";
import { Badge, Panel } from "@/components/ui";
import { PostButton } from "@/components/actions";
import { SubNav, TRUTH_NAV } from "@/components/SubNav";

export default async function Review() {
  const items = await api<any[]>("/review");
  return (
    <div className="mx-auto max-w-[1400px] space-y-4 px-7 py-6">
      <SubNav items={TRUTH_NAV} />
      <Panel title={`Review queue (${items.length})`} pad={false}>
        {items.length === 0 ? <p className="p-3 text-muted">Nothing to review.</p> : (
          <ul className="divide-y divide-line/50">
            {items.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-3 py-1.5">
                <Badge v={r.kind} /><span className="num text-2xs text-muted">{fmtDate(r.created_at)}</span>
                <span className="flex-1">
                  {r.kind === "entity_merge" ? <>Merge <b>{r.payload.new}</b> into <b>{r.payload.existing}</b>?</> :
                    r.kind === "source" ? <>Source <b>{r.ref}</b>: {r.payload.reason}</> : JSON.stringify(r.payload)}
                </span>
                <PostButton path={`/review/${r.id}/accept`} label="accept" />
                <PostButton path={`/review/${r.id}/reject`} label="reject" />
              </li>))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
