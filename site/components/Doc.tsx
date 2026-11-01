export function Doc({ kicker, title, children }: { kicker: string; title: string; children: React.ReactNode }) {
  return (
    <article className="mx-auto max-w-[860px] px-5 py-14 md:px-8">
      <div className="kicker">{kicker}</div>
      <h1 className="headline mt-2 text-[48px] md:text-[56px]">{title}</h1>
      <div className="prose-rejo mt-8 border-t-2 border-t-fg pt-8">{children}</div>
    </article>
  );
}
