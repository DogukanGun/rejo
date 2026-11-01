import { fmtDate } from "@/lib/api";

const LABEL: Record<string, string> = {
  direct: "Disclosed by the buyer", reverse: "Disclosed by the supplier", third_party: "Reported by a third party",
  inferred: "Inferred, not a stated relationship", curated: "Curated by rejo",
};
const TONE: Record<string, string> = {
  direct: "text-up border-[color-mix(in_srgb,var(--up)_45%,transparent)]",
  reverse: "text-up border-[color-mix(in_srgb,var(--up)_45%,transparent)]",
  third_party: "text-fg-2 border-line-2",
  inferred: "text-[var(--warn)] border-[color-mix(in_srgb,var(--warn)_45%,transparent)] border-dashed",
  curated: "text-fg-2 border-line-2",
};
const STALE_DAYS = 180;

/** Relationship quality: who stated a link, when, and when we last saw it stated. Inferred links are never contracts. */
export function LinkQuality({ disclosure, status, sourceKind, sourceDate, lastVerified, compact = false }: {
  disclosure?: string | null; status?: string | null; sourceKind?: string | null; sourceDate?: string | null;
  lastVerified?: string | null; compact?: boolean;
}) {
  const d = disclosure || "inferred";
  const stale = d !== "inferred" && (!lastVerified || Date.now() - new Date(lastVerified).getTime() > STALE_DAYS * 864e5);
  const unconfirmed = status && status !== "verified" && d !== "inferred";
  const bits = [sourceKind?.replace("_", " "), sourceDate && `stated ${fmtDate(sourceDate)}`, lastVerified && `checked ${fmtDate(lastVerified)}`].filter(Boolean);
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 text-2xs" title={bits.join(" · ")}>
      <span className={`rounded-sm border px-1.5 py-px font-[650] ${TONE[d] ?? TONE.third_party}`}>{LABEL[d] ?? d}</span>
      {unconfirmed && <span className="text-muted">receipt not confirmed on the page</span>}
      {stale && <span className="text-[var(--warn)]">stale</span>}
      {!compact && bits.length > 0 && <span className="text-muted">{bits.join(" · ")}</span>}
    </span>
  );
}
