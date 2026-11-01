"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

export type Step = { kicker: string; title: React.ReactNode; text: string; href: string; cta: string; visual: React.ReactNode };

/** Scroll story: short steps on the left, one sticky visual on the right that swaps (and replays its animation) as each
 *  step reaches the middle of the screen. On small screens each visual sits under its step. */
export function Story({ steps }: { steps: Step[] }) {
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => {
    const io = new IntersectionObserver((entries) => {
      for (const en of entries) if (en.isIntersecting) setActive(Number((en.target as HTMLElement).dataset.i));
    }, { rootMargin: "-45% 0px -45% 0px" });
    refs.current.forEach((r) => r && io.observe(r));
    return () => io.disconnect();
  }, []);
  return (
    <div className="mx-auto grid max-w-[1240px] gap-10 px-5 md:px-8 lg:grid-cols-[1fr_1.15fr] lg:gap-16">
      <div>
        {steps.map((s, i) => (
          <section key={i} data-i={i} ref={(el) => { refs.current[i] = el; }}
            className={`flex flex-col justify-center py-14 transition-opacity duration-500 lg:min-h-[78vh] lg:py-0 ${active === i ? "lg:opacity-100" : "lg:opacity-30"}`}>
            <div className="flex items-center gap-3">
              <span className="headline num text-2xl text-accent-ink">{String(i + 1).padStart(2, "0")}</span>
              <span className="kicker">{s.kicker}</span>
            </div>
            <h3 className="headline mt-3 text-[40px] leading-[1.02] md:text-[54px]">{s.title}</h3>
            <p className="mt-4 max-w-[480px] text-[18px] leading-relaxed text-fg-2">{s.text}</p>
            <Link href={s.href} className="group mt-6 inline-flex w-fit items-center gap-2 font-semibold text-accent-ink">
              {s.cta}<span className="transition-transform group-hover:translate-x-1">→</span></Link>
            <div className="reveal mt-8 lg:hidden">{s.visual}</div>
          </section>
        ))}
      </div>
      <div className="hidden lg:block">
        <div className="sticky top-[calc(50vh-300px)] flex min-h-[600px] flex-col justify-center gap-5">
          <div key={active} className="story-in w-full">{steps[active].visual}</div>
          <div className="flex gap-2" aria-hidden>
            {steps.map((_, i) => <span key={i} className={`h-1 flex-1 rounded-full transition-colors duration-500 ${i <= active ? "bg-accent" : "bg-line-2"}`} />)}
          </div>
        </div>
      </div>
    </div>
  );
}
