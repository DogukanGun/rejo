import { OG_SIZE, ogCard } from "@/lib/og";
import { PRODUCTS } from "@/lib/site";

export const dynamic = "force-static";
export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "rejo product";
export function generateStaticParams() {
  return PRODUCTS.map((p) => ({ slug: p.slug }));
}

export default async function Image({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const p = PRODUCTS.find((x) => x.slug === slug)!;
  return ogCard(p.name, p.short, p.desc.slice(0, 120) + (p.desc.length > 120 ? "…" : ""));
}
