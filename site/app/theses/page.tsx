import type { Metadata } from "next";
import Link from "next/link";
import { S } from "@/lib/site";
import { ThesisGrid } from "@/components/visuals/ThesisGrid";

export const metadata: Metadata = {
  title: "Example theses: priors that update themselves",
  description: "Live long, short and neutral theses from the rejo desk: probability paths, pillars, kill facts and every evidence update, each with its source.",
  alternates: { canonical: "/theses/" },
};

export default function Theses() {
  return (
    <section className="mx-auto max-w-[1240px] px-5 pb-10 pt-14 md:px-8">
      <div className="kicker">Example theses</div>
      <h1 className="headline mt-3 max-w-[900px] text-[52px] leading-[1.02] md:text-[68px]">Priors that <em>update themselves.</em></h1>
      <p className="dek mt-4 max-w-[760px]">Real theses from the desk as of {S.coverage.as_of}. Open one to see its probability path, pillars, kill facts and every evidence update with its source.</p>
      <div className="mt-10"><ThesisGrid /></div>
      <p className="mt-8 text-sm text-muted">How they are built and updated: <Link href="/product/theses/" className="font-semibold text-accent-ink hover:underline">Living theses →</Link> · Not investment advice.</p>
    </section>
  );
}
