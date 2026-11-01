import { api } from "@/lib/api-server";
import { ThesisView } from "./thesis-view";

export default async function ThesisPage({ params, searchParams }:
  { params: Promise<{ id: string }>; searchParams: Promise<{ tab?: string }> }) {
  const [{ id }, sp] = await Promise.all([params, searchParams]);
  const t = await api(`/theses/${id}`);
  const prevId = t.versions.filter((v: any) => v.version < t.version).at(-1)?.id;
  const prev = prevId ? await api(`/theses/${prevId}`) : null;
  return <ThesisView t={t} prev={prev} tab={sp.tab ?? (t.ours && t.status !== "failed" ? "document" : "case")} />;
}
