import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-[860px] px-5 py-24 md:px-8">
      <div className="kicker">404</div>
      <h1 className="headline mt-2 text-[56px]">This link doesn't lead anywhere.</h1>
      <p className="dek mt-3">Which is unusual for us. Try the <Link href="/" className="text-accent-ink underline">home page</Link> or the <Link href="/insights/" className="text-accent-ink underline">insights</Link>.</p>
    </div>
  );
}
