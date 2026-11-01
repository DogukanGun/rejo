import { S } from "@/lib/site";

/** "Click any number, get the sentence": a cursor moves to a claim's receipt, the source card opens, the extracted text is
 *  highlighted and the link is marked verified. Real link from the snapshot; pure CSS loop (8 s). */
export function Receipt() {
  const hop = (S.transmission.impacts as any[]).find((i) => i.path?.[0]?.url)?.path[0];
  if (!hop) return null;
  const u = new URL(hop.url);
  const slug = u.pathname.split("/").filter(Boolean).pop() ?? "";
  const title = slug.replace(/[-_]/g, " ").replace(/\.\w+$/, "").replace(/^\w/, (m: string) => m.toUpperCase());
  return (
    <figure className="relative mx-auto max-w-[540px] pb-[150px] pt-2" aria-label={`${hop.from} supplies ${hop.to}: source ${u.hostname}`}>
      <div className="border border-line-2 bg-panel p-5 shadow-[0_24px_60px_-34px_rgba(40,25,10,.4)]">
        <div className="kicker quiet">Supply link · {hop.from} → {hop.to}</div>
        <p className="dek mt-2 !text-[21px] !text-fg">
          {hop.to} buys {hop.what} from {hop.from}
          <span className="rc-chip receipt relative ml-1 align-middle">source
            <svg className="rc-cursor pointer-events-none absolute left-[55%] top-[45%] h-6 w-6 drop-shadow" viewBox="0 0 24 24" aria-hidden>
        <path d="M4 2 L4 19 L8.5 15 L11.5 22 L14.5 20.8 L11.6 14 L18 14 Z" fill="var(--fg)" stroke="var(--bg)" strokeWidth="1.4" strokeLinejoin="round" />
      </svg></span></p>
      </div>
      <div className="rc-pop absolute inset-x-6 top-[58%] border border-fg bg-bg p-4 shadow-[0_30px_60px_-30px_rgba(0,0,0,.5)]">
        <div className="flex items-center gap-2 text-2xs text-muted">
          <span className="mono rounded-sm bg-panel-3 px-1.5 py-0.5 text-fg">{u.hostname.replace(/^www\./, "")}</span>
          <span className="truncate">{title}</span>
          <span className="rc-ok ml-auto flex shrink-0 items-center gap-1 font-bold text-up">✓ source kept</span>
        </div>
        <p className="mt-2.5 text-[14px] leading-relaxed text-fg-2">
          <span className="text-muted">Cited for </span><b className="text-fg">{hop.from}</b> → <b className="text-fg">{hop.to}</b>:{" "}
          <mark className="rc-mark bg-transparent text-fg">{hop.what}</mark></p>
      </div>
    </figure>
  );
}
