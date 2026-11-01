import { api } from "@/lib/api-server";
import { IndustryView } from "./industry-view";

export default async function IndustryPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <IndustryView d={await api(`/industry/${slug}?lens=all`)} />;
}
