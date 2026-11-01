const ORDER = ["prior", "provenance", "class", "novelty", "corroboration", "recency"] as const;
const COLOR = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s7)"];
const LABEL: Record<string, string> = {
  prior: "source tier", provenance: "provenance", class: "evidence class", novelty: "novelty",
  corroboration: "corroboration", recency: "recency",
};

/** The score as its weighted parts: each segment = weight x component, so segment widths sum to the score. */
export function ScoreBar({ parts, weights, total }: { parts: Record<string, any>; weights: Record<string, number>; total?: number }) {
  const segs = ORDER.map((k, i) => ({ k, v: Number(parts[k] ?? 0), w: weights[k] ?? 0, c: COLOR[i] }));
  return (
    <div>
      <div className="flex h-3 w-full gap-[2px] overflow-hidden rounded-sm bg-panel-2" role="img"
        aria-label={`Score ${total}: ` + segs.map((s) => `${LABEL[s.k]} ${(s.v * s.w * 100).toFixed(1)}`).join(", ")}>
        {segs.map((s) => (
          <div key={s.k} title={`${LABEL[s.k]}: ${s.v.toFixed(2)} × weight ${s.w} = ${(s.v * s.w * 100).toFixed(1)} pts`}
            style={{ width: `${s.v * s.w * 100}%`, background: s.c }} />
        ))}
      </div>
      <table className="mt-2 w-full text-2xs">
        <tbody>
          {segs.map((s) => (
            <tr key={s.k}>
              <td className="py-px"><span className="mr-1.5 inline-block h-2 w-2 rounded-sm" style={{ background: s.c }} />{LABEL[s.k]}</td>
              <td className="num text-right text-fg-2">{s.v.toFixed(2)}</td>
              <td className="num w-14 text-right text-muted">×{s.w}</td>
              <td className="num w-12 text-right">{(s.v * s.w * 100).toFixed(1)}</td>
            </tr>
          ))}
          {total != null && (
            <tr className="border-t border-line"><td className="pt-1">total (incl. +5 if quantitative)</td><td /><td />
              <td className="num pt-1 text-right font-semibold">{total}</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
