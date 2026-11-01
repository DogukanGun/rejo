# Investment-research pain points: deep research, 2026-10-14

This is a private, internal document. It merges three parallel research passes covering about 170 sources:
- practitioner voices;
- academic and industry evidence;
- product reviews and unmet needs.

It is the evidence base for rejo's four keynote capabilities: the Belief ledger, the Truth machine, the Ripple radar and the Mind-change brief.

**Method limits:**
- **Unreachable:** Reddit, X, podcast transcripts.
- **Partial access:** Wall Street Oasis (WSO), G2, TrustRadius and Capterra were often 403-blocked. Their quotes are close paraphrases taken from search excerpts or from mirrors (the AWS Marketplace copy of G2, the HN Algolia API).
- **Vendor bias:** vendor-authored sources are marked [vendor]. Several anomaly results are pre-publication, and their returns have likely shrunk since.

---

## 1. The six root causes

### 1. Attention is the scarce resource
**Practitioners:**
- Overload: "Half the research on your desk is a complete waste of time" ([CFA Institute](https://rpc.cfainstitute.org/blogs/enterprising-investor/2019/how-to-read-financial-news-redux-the-complete-series)).
- The earnings-season crunch: 80–110-hour weeks, and "a single company update can take three to four hours" ([WSO](https://www.wallstreetoasis.com/forum/equity-research/hours-during-earnings)).
- Tracking 30–100 names: "right now it is a mess to keep track of everything" ([COBF](https://thecobf.com/forum/topic/16605-best-way-to-keep-track-of-our-favorite-cos/)).
- Noisy alerts (AlphaSense, FactSet).
- Analysts don't read across from economically similar peers ([Klement](https://klementoninvesting.substack.com/p/analyst-do-not-read-across-enough)).

**Academic evidence: limited attention creates a predictable, tradable lag.**
- Coverage load lowers forecast quality ([Clement 1999](https://ideas.repec.org/a/eee/jaecon/v27y1999i3p285-303.html); [Driskill, Kirk & Tucker 2020](https://academicnewsletter.sufe.edu.cn/info/415183)).
- Customer→supplier drift of more than 150bp/month ([Cohen & Frazzini 2008](https://ideas.repec.org/a/bla/jfinan/v63y2008i4p1977-2011.html); [Menzly & Ozbas 2010](https://ideas.repec.org/a/bla/jfinan/v65y2010i4p1555-1580.html)).
- Shared-analyst-coverage momentum of 1.68%/month (Ali & Hirshleifer, *JFE* 2020).
- Conglomerates lag single-segment peers by about 118bp/month ([Cohen & Lou 2012](https://researchportal.hkust.edu.hk/en/publications/complicated-firms/)).
- Lazy Prices: changes in 10-K/10-Q language go unpriced, up to 188bp/month ([Cohen, Malloy & Nguyen 2020](https://www.nber.org/papers/w25084.pdf)).
- Distraction on busy announcement days ([Hirshleifer, Lim & Teoh 2009](https://ideas.repec.org/a/bla/jfinan/v64y2009i5p2289-2325.html)) and on Fridays ([DellaVigna & Pollet 2009](https://www.nber.org/papers/w11683)).
- Low-coverage names are slowest to absorb bad news ([Hong, Lim & Stein 2000](https://www.nber.org/papers/w6553)).
- Edge from LLM news reading decays as adoption grows ([Lopez-Lira & Tang](https://arxiv.org/abs/2304.07619v6)).

**Volume:**
- J.P. Morgan published 131k research items in 2017, with 2–5% open rates ([Institutional Investor](https://www.institutionalinvestor.com/article/b17jgmg3dls3mz/after-years-of-talk,-mifid-ii-is-live-here's-how-it's-already-changing-the-research-business)).
- 10-K filings are getting longer and more boilerplate ([Dyer, Lang & Stice-Lawrence 2017](https://marklangresearch.web.unc.edu/dyer-lang-stice-lawrence/)).
- 68% of professionals feel overloaded ([Advent/TowerGroup](https://www.hedgeweek.com/due-diligence-critical-achieving-investor-confidence-survey-shows/)).

### 2. Trust deficit
**AI:**
- "We just could not be confident enough that the numbers in the report produced are correct… double work" ([HN](https://news.ycombinator.com/item?id=40099344)).
- Benchmarks:
  - GPT-4-Turbo with retrieval got 81% of FinanceBench questions wrong or refused them ([Patronus](https://arxiv.org/abs/2311.11944v1)).
  - The best DocFinQA score was 42.6% ([Kensho](https://arxiv.org/html/2401.06915v1)).
  - Top finance agents score about 47–65% ([Vals](https://www.alphaxiv.org/abs/2508.00828.md)).
  - Generative AI widened analysts' coverage but lowered their relative accuracy under high information load ([Xue et al.](https://arxiv.org/abs/2512.19705)).
- Failure modes:
  - Perplexity misread "in thousands" and reported revenue 1,000x too high ([Helm](https://helmterminal.dev/blog/perplexity-stock-research)).
  - Ratings flip when the prompt is reworded ([The Data Score](https://thedatascore.substack.com/p/can-ai-match-sell-side-analysts-testing)).
- Trust demands:
  - 58% say AI must be completely accurate before they will use it ([Hebbia, vendor](https://www.hebbia.com/resources/ai-finance-trust-survey)).
  - FactSet: clients want "auditable financials… where the data was coming from" ([Sacra](https://sacra.com/research/svp-technology-product-strategy-factset-auditability-over-accuracy)).

**Sell-side:**
- At the peak, 74% of recommendations were buys ([Barber et al.](https://news.umich.edu/stock-buy-recommendations-from-brokers-who-seldom-give-such-advice-fare-better)).
- Herding driven by career concerns ([Hong, Kubik & Solomon](https://papers.ssrn.com/abstract=142895)).
- Analysts walk forecasts down so firms can beat them ([Richardson, Teoh & Wysocki](https://ideas.repec.org/a/wly/coacre/v21y2004i4p885-924.html)).
- Only 38% of 12-month targets are met, with a mean absolute error of 45% ([Bradshaw, Brown & Huang 2013](https://ideas.repec.org/a/spr/reaccs/v18y2013i4d10.1007_s11142-012-9216-5.html)).

### 3. Memory deficit
- **Thesis drift:** "you just move from thesis to thesis in an effort to justify your original position" ([MD&A](https://www.md-a.co/p/thesis-drift)).
- **Mistakes:** "I kept buying more"; "found my thesis dying later" ([COBF](https://thecobf.com/forum/topic/9350-what-is-your-biggest-investment-mistakes/)).
- **Forecasting:** expert forecasts are barely better than chance ([Tetlock](https://longnow.org/seminars/02007/jan/26/why-foxes-are-better-forecasters-than-hedgehogs)). Training, teaming and tracking improve calibration ([Mellers et al. 2014](https://www.psychologicalscience.org/journals/psychological-science/0956797614524255/)). Judgment noise runs about 55% against an expected 10% (Kahneman, *Noise*).
- **Overconfidence:** 74% of fund managers rate themselves above average (Montier).
- **Knowledge loss:** star analysts who move firms underperform for 5+ years ([Groysberg, Lee & Nanda 2008](https://ideas.repec.org/a/inm/ormnsc/v54y2008i7p1213-1230.html)). 74% of firms have no formal research management system ([Bipsync, vendor](https://bipsync.com/blog/the-buy-side-investment-research-process-is-professionalizing/)).
- **Post-mortems:** "It keeps me honest… before hindsight creeps in" ([Petty Cash](https://pettycash.substack.com/p/calibrating-your-process-should-you)). Pre-mortems raise the number of failure reasons people generate by about 30% (Klein, HBR 2007).

### 4. Expectations gap
- **PMs' #1 frustration:** analysts "aren't differentiated enough from consensus" ([AnalystSolutions](https://analystsolutions.com/portfolio-managers-1-frustration-with-equity-research-analysts/)).
- **What's priced in:** the edge is knowing "what's baked in to the stock versus the true reality" ([Fundamental Edge](https://threadreaderapp.com/thread/1562795465589985286.html)).
- **Expectations investing** ([Mauboussin & Rappaport](https://www.michaelmauboussin.com/s/EIexcerpt.pdf)) and base rates (Credit Suisse, *Base Rate Book* 2016).
- **Crowding:** crowded stocks have worse stress drawdowns (Brown, Howard & Lundblad 2019). Comomentum predicts momentum crashes (Lou & Polk).

### 5. Decision discipline
- **Selling:** institutional sells underperform random selling across 783 portfolios and 4.4 million trades ([Akepanidtaworn, Di Mascio, Imas & Schmidt, *JF* 2023](https://nber.org/papers/w29076)). The disposition effect drives drift ([Frazzini 2006](https://ideas.repec.org/a/bla/jfinan/v61y2006i4p2017-2046.html)).
- **Sizing:** "made a 50% position instead of a 5% position" ([COBF](https://thecobf.com/forum/topic/9350-what-is-your-biggest-investment-mistakes/)).
- **PM pitch and credit:** "materially less than 4% of my PNL" ([WSO](https://www.wallstreetoasis.com/forum/asset-management/burnout-from-pms-not-listening-to-reccomendations)); "a technologically complex name will lose a generalist PM" ([WSO](https://www.wallstreetoasis.com/forum/asset-management/need-advice-lo-pms-disregard-investment-pitch)).

### 6. Fragmentation and cost
- **Spend:** a record $44.3bn on market data and news in 2024 ([Burton-Taylor](https://www.tpicap.com/burtontaylor/reports/financial-market-dataanalysis)). A Bloomberg seat costs about $32k/yr ([NeuGroup](https://connect.neugroup.com/public/blogs/bloomberg-terminals-how-much-more-youll-pay-next-year)); AlphaSense $10–40k per seat.
- **Tool sprawl:** 95% of teams use 4+ tools ([FactSet, vendor](https://insight.factset.com/325-buy-side-firms-reveal-their-tech-pain-points)).
- **Licensing:** 69% say it is the top barrier to using AI on broker research ([Substantive/Aiera 2026](https://aiera.com/newsroom/buy-side-ai-adoption-hindered/)).
- **Pricing gaps:** no infrequent-user tier ("I wish they offered a cheaper option…", [HN](https://news.ycombinator.com/item?id=49912180)). Rogo: "Waited 4 months for a demo" ([Trustpilot](https://www.trustpilot.com/review/rogo.ai)).
- **Coverage loss:** MiFID II reduced small and mid-cap coverage ([CFA 2019](https://blogs.cfainstitute.org/marketintegrity/2019/03/20/mifid-ii-research-unbundling-a-survey-yielding-mixed-results/); [Fu et al. 2024](https://researchportal.bath.ac.uk/en/publications/research-unbundling-and-market-liquidity-evidence-from-mifid-ii/)). 334 firms lost all coverage ([IR Impact](https://www.ir-impact.com/sell-side/more-300-firms-lose-sell-side-research-completely-result-mifid-ii)).

---

## 2. Whitespace no tool fills
1. **Continuous thesis monitoring with kill conditions.** AlphaSense, Hebbia, Rogo and Fintool are search-first ([Marvin Labs](https://www.marvin-labs.com/blog/ai-tools-for-equity-research-complete-platform-comparison/)). Thesis tools exist but are retail-grade ([Helm review](https://helmterminal.dev/blog/thesis-tracking-apps)).
2. **Alerts ranked by impact on *your* position.** Every review complains about noise.
3. **Proof of correctness, not just citations.** That means sentence-level provenance, unit/scale checks and an audit trail. SEC Rule 204-2 recordkeeping may apply to AI use ([Skadden](https://www.skadden.com/insights/publications/2024/09/how-and-when-sec-recordkeeping-rules-may-apply)).
4. **A published track record of the AI's own calls.** Users of Seeking Alpha Quant and FactSet both ask for one.
5. **Technical-domain depth.** AI, semis and energy diligence that reasons over papers, patents, filings and markets together.
6. **Firm memory and collaboration** that survives turnover.
7. **Pricing** between $20–80/month retail tools and $10–40k enterprise seats.

## 3. Mechanisms rejo exploits
| Mechanism | rejo capability |
|---|---|
| Slow diffusion across customer/supplier and shared-coverage links | Ripple radar: link graph, propagation, lead-lag |
| Lazy Prices: filing-language changes | Ripple radar: 10-K/10-Q filing diff |
| Limited attention and distraction | Mind-change brief: attention budget, impact ranking |
| Hallucination and verification cost | Truth machine: numeric receipts, scale check, contradictions, determinism, audit log |
| Calibration, journaling, post-mortems, base rates | Belief ledger: probabilities, time machine, Brier score, post-mortem |
| Disposition-driven selling | Belief ledger: decision log with sell counterfactual |
| Price-implied expectations, crowding | Belief ledger: variant view vs priced-in |

## 4. Surprising findings
1. Deep research is stale by the time it's finished ([YAVB](https://www.yetanothervalueblog.com/p/confused-part-deux)).
2. A $1k expert-call fee deters people from making calls at all.
3. Expert transcript libraries can be gamed ("seeding").
4. AI ratings flip when the prompt is reworded.
5. Aggregator earnings dates are wrong.
6. Some reading is "reading to impress" rather than to learn.
7. AI removes the apprenticeship work juniors learned from ([LLMQuant](https://llmquant.substack.com/p/the-first-hedge-fund-job-ai-will)).
8. Analysts keep idea logs to defend their compensation.
9. Risk limits force selling at bad times.
10. Gell-Mann amnesia with AI: it looks great outside your field and wrong inside it.

## 5. Tool review summary
(Cross-tool complaint themes from about 55 review sources.)
- **Opaque pricing and lock-in.** Quote-only pricing, auto-renewing contracts, 3–9% annual increases.
- **AI answers re-checked by hand.**
  - Bloomberg ASKB: "borderline moronic".
  - AlphaSense: "errors or misinterpretations".
  - Hebbia: "not reliable enough".
  - Rogo: "often incorrect".
- **Specialist AI tools lose to general models.** "Claude can do everything Hebbia can do, but is cheaper"; vanilla Claude beats Rogo (WSO).
- **Bloat and learning curve.** Bloomberg, FactSet, CapIQ Pro, AlphaSense.
- **Noise.** AlphaSense alerts, too many Quartr events.
- **Licensing and security friction.** 57% of firms need four or more months to approve an AI vendor.
- **Slow Excel plumbing.**
- **Coverage gaps.** Non-US, small caps, private companies.
- **No thesis memory.** Perplexity is "not ideal for… tracking investment theses over time".
- **Poor point-in-time and audit.** The Sentieo screener can't run "as of" a past date.
- **Stated wishes:**
  - consensus tracking;
  - visuals;
  - transparent economics;
  - an infrequent-user tier;
  - "has the evidence changed the reason I own this stock?";
  - an AI track record before anyone trusts its forecasts.
