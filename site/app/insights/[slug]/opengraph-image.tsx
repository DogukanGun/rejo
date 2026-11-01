import { OG_SIZE, ogCard } from "@/lib/og";
import { ARTICLES } from "@/lib/articles";

export const dynamic = "force-static";
export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "rejo research";
export function generateStaticParams() {
  return ARTICLES.map((a) => ({ slug: a.slug }));
}

export default async function Image({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const a = ARTICLES.find((x) => x.slug === slug)!;
  return ogCard(a.kicker, a.title);
}
