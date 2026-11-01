import type { MetadataRoute } from "next";
import { ARTICLES } from "@/lib/articles";
import { PRODUCTS, S, SITE } from "@/lib/site";

export const dynamic = "force-static";

export default function sitemap(): MetadataRoute.Sitemap {
  const d = new Date(S.coverage.as_of);
  const u = (path: string, priority: number, changeFrequency: "weekly" | "monthly" | "yearly" = "monthly") => ({ url: `${SITE}${path}`, lastModified: d, changeFrequency, priority });
  return [
    u("/", 1, "weekly"),
    u("/how-it-works/", 0.9),
    ...PRODUCTS.map((p) => u(`/product/${p.slug}/`, 0.9)),
    u("/industries/", 0.8, "weekly"),
    ...(S.industries as any[]).map((i) => u(`/industries/${i.slug}/`, 0.7)),
    u("/theses/", 0.8, "weekly"),
    ...(S.theses as any[]).map((t) => u(`/theses/${t.id}/`, 0.7, "weekly")),
    u("/insights/", 0.8, "weekly"),
    ...ARTICLES.map((a) => u(`/insights/${a.slug}/`, 0.8)),
    u("/security/", 0.5), u("/privacy/", 0.3, "yearly"), u("/impressum/", 0.3, "yearly"),
  ];
}
