import { OG_SIZE, ogCard } from "@/lib/og";
import { S } from "@/lib/site";

export const dynamic = "force-static";
export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "rejo industry";
export function generateStaticParams() {
  return (S.industries as any[]).map((i) => ({ slug: i.slug }));
}

export default async function Image({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const i = (S.industries as any[]).find((x) => x.slug === slug);
  return ogCard(i.sector, i.name, i.stages.join(" → "));
}
