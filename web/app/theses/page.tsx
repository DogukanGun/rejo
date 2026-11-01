import Link from "next/link";
import { api } from "@/lib/api-server";
import { fmtDate } from "@/lib/api";
import { Badge, PageHead, Panel } from "@/components/ui";
import { ConvictionRing } from "@/components/charts/mini";
import { NewThesisForm } from "@/components/actions";
import { ImportThesisForm } from "@/components/beliefs/ThesisWorkflow";
import { Logo } from "@/components/brand";
import { SubNav, THESES_NAV } from "@/components/SubNav";

const ORDER = ["proposed", "needs_review", "active", "draft", "failed"];

export default async function Theses({ searchParams }: { searchParams: Promise<{ new?: string }> }) {
  const sp = await searchParams;
  const theses = await api<any[]>("/theses");
  const groups = ORDER.map((st) => [st, theses.filter((t) => t.status === st)] as const).filter(([, l]) => l.length);
  return (
    <div className="mx-auto max-w-[1200px] space-y-5 px-7 py-6">
      <SubNav items={THESES_NAV} />
      <PageHead eyebrow="Thesis library" title="Theses"
        subtitle="Every thesis is built only from cited claims, audited adversarially, and carries the kill facts that would prove it wrong." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="New research question"><NewThesisForm initial={sp.new ?? ""} /></Panel>
        <Panel title="Import your own thesis"><ImportThesisForm /></Panel>
      </div>
      {groups.map(([st, list]) => (
        <Panel key={st} title={<span className="flex items-center gap-2"><Badge v={st} />{list.length}</span>} pad={false}>
          {list.map((t) => (
            <Link key={t.id} href={`/theses/${t.id}?tab=belief`} className="grid grid-cols-[58px_1fr_auto_90px] items-center gap-4 border-b border-line px-4 py-3 last:border-0 hover:bg-hover">
              <span className="text-center"><span className="headline num block text-2xl leading-none">{t.p != null ? `${Math.round(t.p * 100)}%` : "—"}</span>
                <span className="text-[10px] text-muted">{t.outcome ? "probability" : "assessment"}</span></span>
              <span className="min-w-0"><span className="block truncate text-md font-[600]">{t.title}</span>
                <span className="mt-0.5 flex items-center gap-2 text-2xs text-muted">
                  {t.visibility === "house" ? <Badge v="house" tone="accent" /> : <Badge v="yours" />}{t.stance && <Badge v={t.stance} />}
                  <span className="truncate">{t.claim}</span></span></span>
              <span className="flex -space-x-1.5">{(t.entity_ids ?? []).slice(0, 4).map((e: number) => <Logo key={e} id={e} size={26} radius={13} />)}</span>
              <span className="num text-right text-2xs">{t.open_events > 0 ? <span className="text-[var(--critical)]">{t.open_events} events</span> : fmtDate(t.created_at)}</span>
            </Link>
          ))}
        </Panel>
      ))}
      {theses.length === 0 && <p className="text-muted">No theses yet.</p>}
    </div>
  );
}
