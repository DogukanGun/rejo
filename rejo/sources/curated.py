"""Hand-curated access points for sources the sheet cannot resolve by itself.

Keys are source ids. A spec is one of:
  {"urls": [...]}                         run normal discovery on these instead of the sheet URL
  {"targets": [{"method", "endpoint", "params"}...]}   explicit fetch targets (still probed live)
  {"status": "licensed"|"manual"|"needs_credential", "auth": ENV, "note": "..."}
A spec may combine "targets" with "note" (e.g. headline feed of a licensed outlet).
Nothing here is trusted blindly: the resolver probes every target and records what answered.
"""

from __future__ import annotations

AI_TERMS = ["artificial intelligence", "semiconductor", "data center", "export administration", "electric transmission"]

TICKERS = {
    "filings-ir:ticker-watchlist-l1-power-grid": ["GEV", "DUK", "ETR", "EXC", "CAT", "BE", "VST", "CEG"],
    "filings-ir:ticker-watchlist-l2-semis": ["INTC", "AMD", "ARM", "NVDA", "TSM", "MU", "ASML", "AVGO", "MRVL", "SNPS"],
    "filings-ir:ticker-watchlist-l3-hyperscalers-infra": ["AMZN", "MSFT", "GOOGL", "META", "ORCL", "DLR", "VRT", "CRWV", "NBIS"],
}

GNEWS = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="


def gnews(q: str) -> dict:
    from urllib.parse import quote

    return {"method": "rss", "endpoint": GNEWS + quote(q), "params": {"kind": "headline"}}


CURATED: dict[str, dict] = {
    # ---------------------------------------------------------------- news (single-source channels)
    "hacker-news:hacker-news": {"targets": [{"method": "hn", "params": {"min_points": 150}}]},
    "techcrunch:techcrunch": {"targets": [{"method": "rss", "endpoint": "https://techcrunch.com/feed/"}]},
    "reuters:reuters": {"status": "licensed", "auth": "REUTERS_USERNAME/REUTERS_PASSWORD",
                        "note": "Reuters Connect licence; no public feed. Headlines via Google News site query.",
                        "targets": [gnews("site:reuters.com (AI OR semiconductor OR chips OR datacenter OR power grid)")]},
    "financial-times:financial-times": {"note": "Licensed; headline RSS only.",
                                        "targets": [{"method": "rss", "endpoint": "https://www.ft.com/technology?format=rss",
                                                     "params": {"kind": "headline"}}]},
    "bloomberg:bloomberg": {"note": "Terminal/B-PIPE licence for full text; public headline RSS only.",
                            "targets": [{"method": "rss", "endpoint": "https://feeds.bloomberg.com/technology/news.rss",
                                         "params": {"kind": "headline"}},
                                        {"method": "rss", "endpoint": "https://feeds.bloomberg.com/markets/news.rss",
                                         "params": {"kind": "headline"}}]},
    # ---------------------------------------------------------------- trade press with no URL in the sheet
    "trade-press:agentmarketcap": {"urls": ["https://agentmarketcap.ai"], "note": "Sheet: never cite."},
    "trade-press:astera-labs-blog": {"urls": ["https://www.asteralabs.com/news/", "https://www.asteralabs.com/blog/"]},
    "trade-press:calcalist": {"urls": ["https://www.calcalistech.com/ctechnews"]},
    "trade-press:featherless-ai": {"urls": ["https://featherless.ai/blog"]},
    "trade-press:industrialsage": {"urls": ["https://industrialsage.com"]},
    "trade-press:introl": {"urls": ["https://introl.com/blog"]},
    "trade-press:lng-industry": {"urls": ["https://www.lngindustry.com/news/"]},
    "trade-press:marktechpost": {"urls": ["https://www.marktechpost.com"]},
    "trade-press:oil-gas-journal": {"urls": ["https://www.ogj.com"]},
    "trade-press:softwareseni": {"urls": ["https://www.softwareseni.com/blog"]},
    "trade-press:stocktitan": {"urls": ["https://www.stocktitan.net/news/"]},
    "trade-press:vet-times": {"urls": ["https://www.vettimes.co.uk/news/"]},
    "trade-press:world-pipelines": {"urls": ["https://www.worldpipelines.com/news/"]},
    "trade-press:the-information": {"note": "Paywalled; feed carries headlines and teasers.",
                                    "urls": ["https://www.theinformation.com"]},
    "trade-press:nikkei-asia": {"targets": [{"method": "rss", "endpoint": "https://asia.nikkei.com/rss/feed/nar"}]},
    "trade-press:the-register-systems": {"targets": [{"method": "rss", "endpoint": "https://www.theregister.com/on_prem/headlines.atom"},
                                                     {"method": "rss", "endpoint": "https://www.theregister.com/ai_ml/headlines.atom"}]},
    "trade-press:benzinga": {"status": "needs_credential", "auth": "BENZINGA_API_KEY",
                             "note": "Ticker news API is keyed; headlines via Google News meanwhile.",
                             "targets": [gnews("site:benzinga.com (Nvidia OR TSMC OR AMD OR Broadcom OR Micron)")]},
    "trade-press:marketaux": {"status": "needs_credential", "auth": "MARKETAUX_API_KEY", "note": "Ticker news API (free tier keyed)."},
    "trade-press:newsapi": {"status": "needs_credential", "auth": "NEWSAPI_KEY", "note": "Ticker news API (keyed)."},
    "trade-press:gdelt-ticker-queries": {"note": "Discovery only (GDELT DOC 2.0 RSS).", "targets": [
        {"method": "rss", "endpoint": "https://api.gdeltproject.org/api/v2/doc/doc?format=rss&timespan=3d&maxrecords=75&sort=datedesc"
                                      "&query=%22AI%20data%20center%22%20sourcelang:english",
         "params": {"kind": "headline"}}]},
    "trade-press:google-news-rss": {"note": "Discovery only: ticker/topic queries.", "targets": [
        gnews("Nvidia OR TSMC OR \"SK hynix\" OR Micron HBM"),
        gnews("\"data center\" power gigawatt"),
        gnews("hyperscaler capex AI"),
        gnews("\"AI chip\" export controls"),
    ]},
    # ---------------------------------------------------------------- research houses
    "research-houses:east-daley-analytics": {"urls": ["https://www.eastdaley.com/blog"]},
    "research-houses:enverus": {"urls": ["https://www.enverus.com/newsroom/"]},
    "research-houses:fortune-business-insights": {"urls": ["https://www.fortunebusinessinsights.com/press-release"],
                                                  "note": "Market-sizing press releases; low tier."},
    "research-houses:marketsandmarkets": {"urls": ["https://www.marketsandmarkets.com/PressReleases/"], "note": "Low tier."},
    "research-houses:mordor-intelligence": {"urls": ["https://www.mordorintelligence.com/press-release"], "note": "Low tier."},
    "research-houses:oilpriceapi-research": {"urls": ["https://www.oilpriceapi.com/blog"]},
    "research-houses:public-citizen": {"urls": ["https://www.citizen.org/news/"]},
    "research-houses:wood-mackenzie": {"urls": ["https://www.woodmac.com/press-releases/"]},
    "research-houses:alphasense-expert-calls": {"status": "licensed", "auth": "ALPHASENSE contract",
                                                "note": "Expert-call transcripts need an AlphaSense contract."},
    "research-houses:idc-server-tracker": {"status": "licensed", "note": "IDC trackers are subscription data; press releases via Google News.",
                                           "targets": [gnews("IDC server tracker OR \"IDC Worldwide Quarterly Server\"")]},
    "research-houses:mercury-research-via-press": {"note": "Share data only appears via press coverage.",
                                                   "targets": [gnews("\"Mercury Research\" CPU share")]},
    "research-houses:s-p-global-special-reports": {"urls": ["https://press.spglobal.com/", "https://www.spglobal.com/commodity-insights/en/news-research/latest-news"]},
    "research-houses:epoch-ai": {"urls": ["https://epoch.ai/blog", "https://epoch.ai/gradient-updates", "https://epoch.ai/data-insights"]},
    "research-houses:trendforce-press-centre": {"urls": ["https://www.trendforce.com/presscenter/news"]},
    "research-houses:gartner-newsroom": {"urls": ["https://www.gartner.com/en/newsroom"]},
    "research-houses:iea": {"urls": ["https://www.iea.org/news"]},
    # ---------------------------------------------------------------- government & market data
    "government-market-data:federal-register": {"targets": [{"method": "federalregister", "params": {"terms": AI_TERMS}}]},
    "government-market-data:bis-export-control-rules": {"targets": [
        {"method": "federalregister", "params": {"agencies": ["industry-and-security-bureau"]}}]},
    "government-market-data:bls": {"targets": [{"method": "rss", "endpoint": "https://www.bls.gov/feed/bls_latest.rss"}]},
    "government-market-data:eia-electric-power-monthly-today-in-energ": {"targets": [
        {"method": "rss", "endpoint": "https://www.eia.gov/rss/todayinenergy.xml"},
        {"method": "rss", "endpoint": "https://www.eia.gov/rss/press_rss.xml"}]},
    "government-market-data:eia-short-term-energy-outlook": {"targets": [
        {"method": "web_page", "endpoint": "https://www.eia.gov/outlooks/steo/report/elec_coal_renew.php"}]},
    "government-market-data:baker-hughes-rig-count": {"targets": [{"method": "web_page", "endpoint": "https://rigcount.bakerhughes.com/"}]},
    "government-market-data:cme-group-henry-hub-futures": {"status": "licensed", "note": "CME market data is licensed; settles via EIA/press.",
                                                           "targets": [gnews("Henry Hub futures settle")]},
    "government-market-data:fda-openfda": {"targets": [
        {"method": "rss", "endpoint": "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml"}]},
    "government-market-data:ferc-dockets": {"urls": ["https://www.ferc.gov/news-events/news"]},
    "government-market-data:pjm-inside-lines-bra-results": {"urls": ["https://insidelines.pjm.com"]},
    "government-market-data:doe-lpo-announcements": {"urls": ["https://www.energy.gov/lpo/listings/lpo-articles"]},
    "government-market-data:ercot-miso-caiso-interconnection-queues": {"targets": [
        {"method": "web_page", "endpoint": "https://www.ercot.com/gridinfo/resource"},
        {"method": "rss", "endpoint": "https://www.ercot.com/rss/news"}]},
    "government-market-data:fca-regulatory-sandbox": {"targets": [{"method": "rss", "endpoint": "https://www.fca.org.uk/news/rss.xml"}]},
    "government-market-data:cms": {"urls": ["https://www.cms.gov/newsroom"]},
    "government-market-data:taiwan-moea": {"urls": ["https://www.moea.gov.tw/MNS/english/news/News.aspx?kind=6&menu_id=176"]},
    # ---------------------------------------------------------------- papers
    "papers:arxiv": {"targets": [{"method": "arxiv", "params": {"categories": ["cs.AI", "cs.LG", "cs.CL", "cs.SE", "cs.AR", "cs.DC"],
                                                                "max_results": 300}}]},
    "papers:openalex": {"targets": [{"method": "openalex", "params": {
        "search": "(\"AI accelerator\" OR \"high bandwidth memory\" OR \"data center power\" OR \"LLM inference\")"}}]},
    "papers:semantic-scholar-citation-alerts": {"status": "needs_credential", "auth": "S2_API_KEY",
                                                "note": "Citation alerts need an S2 key; OpenAlex covers discovery meanwhile."},
    "papers:anthropic-research-transformer-circuits": {"urls": ["https://transformer-circuits.pub", "https://www.anthropic.com/research"]},
    "papers:apple-machine-learning-research": {"targets": [{"method": "rss", "endpoint": "https://machinelearning.apple.com/rss.xml"}]},
    "papers:metr": {"urls": ["https://metr.org/blog"]},
    "papers:hot-chips-proceedings": {"targets": [{"method": "openalex", "params": {"venue_search": "Hot Chips"}}],
                                     "urls": ["https://hotchips.org"]},
    # Journals / proceedings: resolved to an OpenAlex source id at resolve time.
    "papers:am-j-clin-pathol": {"targets": [{"method": "openalex", "params": {"venue_search": "American Journal of Clinical Pathology"}}]},
    "papers:ann-lab-med": {"targets": [{"method": "openalex", "params": {"venue_search": "Annals of Laboratory Medicine"}}]},
    "papers:bmc-med-inform-decis-mak": {"targets": [{"method": "openalex", "params": {"venue_search": "BMC Medical Informatics and Decision Making"}}]},
    "papers:vet-pathology": {"targets": [{"method": "openalex", "params": {"venue_search": "Veterinary Pathology"}}]},
    "papers:applied-economics-taylor-francis": {"targets": [{"method": "openalex", "params": {"venue_search": "Applied Economics"}}]},
    "papers:iclr-proceedings": {"targets": [{"method": "openalex", "params": {"venue_search": "International Conference on Learning Representations"}}]},
    "papers:icml-proceedings": {"targets": [{"method": "openalex", "params": {"venue_search": "International Conference on Machine Learning"}}]},
    "papers:neurips-proceedings": {"targets": [{"method": "openalex", "params": {"venue_search": "Neural Information Processing Systems"}}]},
    "papers:isca": {"targets": [{"method": "openalex", "params": {"venue_search": "International Symposium on Computer Architecture"}}]},
    "papers:osdi": {"targets": [{"method": "openalex", "params": {"venue_search": "Operating Systems Design and Implementation"}}]},
    "papers:mlsys": {"targets": [{"method": "openalex", "params": {"venue_search": "Proceedings of Machine Learning and Systems"}}]},
    # ---------------------------------------------------------------- prediction markets
    "prediction-markets:kalshi-kxusdccapacity": {"targets": [{"method": "kalshi", "params": {"series": ["KXUSDCCAPACITY"]}}]},
    "prediction-markets:kalshi-kxngasmax": {"targets": [{"method": "kalshi", "params": {"series": ["KXNGASMAX"]}}]},
    "prediction-markets:kalshi-fed-energy-policy": {"targets": [{"method": "kalshi", "params": {"series": ["KXFED", "KXFEDDECISION", "KXGASMAX", "KXAAAGASM"]}}]},
    "prediction-markets:kalshi-polymarket-model-releases-benchmarks": {"targets": [
        {"method": "polymarket", "params": {"tag": "ai"}},
        {"method": "kalshi", "params": {"series": ["KXTOPMODEL", "KXLLM1", "KXAIRANK"]}}]},
    "prediction-markets:polymarket-2028-presidential": {"targets": [{"method": "polymarket", "params": {"slugs": ["presidential-election-winner-2028"]}}]},
    "prediction-markets:polymarket-ng-price-aug-2026-weekly-ranges": {"targets": [{"method": "polymarket", "params": {"tag": "natural-gas"}}],
                                                                      "note": "Original Aug-2026 market has resolved; tracks the live NG markets."},
    # ---------------------------------------------------------------- filings & IR
    "filings-ir:sec-edgar-full-text-search": {"targets": [{"method": "edgar_fts", "params": {"queries": [
        "high bandwidth memory", "AI data center", "power purchase agreement", "GPU", "CoWoS", "interconnection queue"]}}]},
    "filings-ir:form-13f-funds-we-sell-to": {"targets": [{"method": "edgar", "params": {"funds": ["Coatue Management", "Findlay Park", "Carrhae Capital"],
                                                                                         "forms": ["13F-HR"]}}]},
    "filings-ir:businesswire": {"targets": [{"method": "rss", "endpoint": "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeGVtRWA=="}],
                                "urls": ["https://www.businesswire.com/newsroom"]},
    "filings-ir:globenewswire": {"targets": [{"method": "rss", "endpoint": "https://www.globenewswire.com/RssFeed/industry/9576-Semiconductors/feedTitle/GlobeNewswire%20-%20Industry%20News%20on%20Semiconductors"},
                                             {"method": "rss", "endpoint": "https://www.globenewswire.com/RssFeed/subjectcode/14-Earnings%20Releases%20And%20Operating%20Results/feedTitle/GlobeNewswire%20-%20Earnings%20Releases%20And%20Operating%20Results"}]},
    "filings-ir:prnewswire": {"targets": [{"method": "rss", "endpoint": "https://www.prnewswire.com/rss/computer-electronics-latest-news/computer-electronics-latest-news-list.rss"},
                                          {"method": "rss", "endpoint": "https://www.prnewswire.com/rss/energy-latest-news/energy-latest-news-list.rss"}]},
    "filings-ir:motley-fool-transcripts": {"targets": [{"method": "web_links", "endpoint": "https://www.fool.com/earnings-call-transcripts/",
                                                        "params": {"path_prefix": "/earnings/call-transcripts/"}}]},
    "filings-ir:investing-com-transcripts": {"urls": ["https://www.investing.com/news/transcripts"]},
    "filings-ir:tsmc-quarterly-transcript-pdf": {"status": "manual", "note": "investor.tsmc.com is behind Cloudflare; import PDFs by hand (dragonfly import-ir)."},
    "filings-ir:company-ir-sites": {"status": "manual", "note": "Per-company IR pages; covered by the ticker watchlists (EDGAR) and press wires."},
    "filings-ir:earnings-call-transcripts-ir-webcasts": {"status": "manual", "note": "IR webcasts; Quartr API or manual download."},
    "filings-ir:quatry": {"status": "needs_credential", "auth": "QUARTR_API_KEY", "note": "Quartr API (sheet row 'Quatry'): transcripts + IR events."},
    # ---------------------------------------------------------------- GitHub & telemetry
    "github-telemetry:hugging-face-api": {"targets": [{"method": "huggingface", "params": {
        "authors": ["deepseek-ai", "Qwen", "moonshotai", "meta-llama", "google", "mistralai", "nvidia", "openai", "zai-org"]}}]},
    "github-telemetry:openrouter-rankings": {"targets": [{"method": "openrouter"}, {"method": "web_page", "endpoint": "https://openrouter.ai/rankings"}]},
    "github-telemetry:pypi-npm-download-stats": {"targets": [{"method": "pkgstats", "params": {
        "pypi": ["vllm", "sglang", "anthropic", "openai", "transformers", "torch", "litellm", "e2b", "modal"],
        "npm": ["@anthropic-ai/sdk", "openai", "ai", "@anthropic-ai/claude-code", "@openai/codex"]}}]},
    "github-telemetry:sandbox-pricing-pages-snapshot": {"targets": [
        {"method": "web_page", "endpoint": "https://e2b.dev/pricing"}, {"method": "web_page", "endpoint": "https://modal.com/pricing"},
        {"method": "web_page", "endpoint": "https://vercel.com/docs/vercel-sandbox/pricing"}]},
    "github-telemetry:swe-bench-hal-leaderboards": {"targets": [
        {"method": "web_page", "endpoint": "https://www.swebench.com/"}, {"method": "web_page", "endpoint": "https://hal.cs.princeton.edu/"}]},
    "github-telemetry:github-octoverse-commit-share": {"targets": [{"method": "rss", "endpoint": "https://github.blog/feed/"}]},
    # ---------------------------------------------------------------- vendor blogs (known feeds / no-feed pages)
    "vendor-blogs:nvidia-newsroom-developer-blog": {"targets": [
        {"method": "rss", "endpoint": "https://nvidianews.nvidia.com/releases.xml"},
        {"method": "rss", "endpoint": "https://developer.nvidia.com/blog/feed"}]},
    "vendor-blogs:openai-index": {"targets": [{"method": "rss", "endpoint": "https://openai.com/news/rss.xml"}]},
    "vendor-blogs:anthropic-news-claude-com-blog": {"urls": ["https://www.anthropic.com/news", "https://claude.com/blog"]},
    "vendor-blogs:google-cloud-blog-blog-google": {"targets": [
        {"method": "rss", "endpoint": "https://cloudblog.withgoogle.com/rss/"}, {"method": "rss", "endpoint": "https://blog.google/rss/"}]},
    "vendor-blogs:aws-about-amazon": {"targets": [
        {"method": "rss", "endpoint": "https://aws.amazon.com/about-aws/whats-new/recent/feed/"},
        {"method": "rss", "endpoint": "https://www.aboutamazon.com/news/rss"}]},
    "vendor-blogs:microsoft-blogs": {"targets": [
        {"method": "rss", "endpoint": "https://blogs.microsoft.com/feed/"},
        {"method": "rss", "endpoint": "https://www.microsoft.com/en-us/microsoft-365/blog/feed/"}]},
    "vendor-blogs:qwen-blog": {"targets": [{"method": "rss", "endpoint": "https://qwenlm.github.io/blog/index.xml"}]},
    "vendor-blogs:samsung-newsroom": {"targets": [{"method": "rss", "endpoint": "https://news.samsung.com/global/feed"}]},
    "vendor-blogs:amd-ir-newsroom": {"urls": ["https://ir.amd.com/news-events/press-releases", "https://www.amd.com/en/newsroom.html"]},
    "vendor-blogs:intel-newsroom-intc-com": {"urls": ["https://newsroom.intel.com", "https://www.intc.com/news-events/press-releases"]},
    "vendor-blogs:micron-newsroom": {"urls": ["https://investors.micron.com/news-releases", "https://www.micron.com/about/blog"]},
    "vendor-blogs:apple-newsroom": {"targets": [{"method": "rss", "endpoint": "https://www.apple.com/newsroom/rss-feed.rss"}]},
    "vendor-blogs:xai-news": {"targets": [{"method": "web_links", "endpoint": "https://x.ai/news", "params": {"path_prefix": "/news/"}}]},
    "vendor-blogs:e2b": {"urls": ["https://e2b.dev/blog"], "targets": [{"method": "web_page", "endpoint": "https://e2b.dev/pricing"}]},
    "vendor-blogs:modal": {"urls": ["https://modal.com/blog"], "targets": [{"method": "web_page", "endpoint": "https://modal.com/pricing"}]},
    "vendor-blogs:tsmc-press": {"urls": ["https://pr.tsmc.com/english/latest-news"]},
    "vendor-blogs:sk-hynix-newsroom": {"urls": ["https://news.skhynix.com"]},
    "vendor-blogs:infineon-newsroom": {"urls": ["https://www.infineon.com/cms/en/about-infineon/press/press-releases/"]},
    "vendor-blogs:mediatek-newsroom": {"urls": ["https://www.mediatek.com/press-room/newsroom"]},
    "vendor-blogs:supermicro-newsroom": {"urls": ["https://www.supermicro.com/en/pressreleases"]},
    "vendor-blogs:tokyo-electron-tel": {"urls": ["https://www.tel.com/news/"]},
    "vendor-blogs:globalwafers": {"urls": ["https://www.sas-globalwafers.com/en/news/"]},
    "vendor-blogs:caterpillar": {"urls": ["https://www.caterpillar.com/en/news.html"]},
    "vendor-blogs:ge-vernova": {"urls": ["https://www.gevernova.com/news"]},
    "vendor-blogs:bloom-energy": {"urls": ["https://www.bloomenergy.com/newsroom/"]},
    "vendor-blogs:daytona": {"urls": ["https://www.daytona.io/dotfiles"]},
    "vendor-blogs:cursor-blog": {"urls": ["https://cursor.com/blog", "https://cursor.com/changelog"]},
    "vendor-blogs:github-blog-octoverse": {"targets": [{"method": "rss", "endpoint": "https://github.blog/feed/"}]},
    # ---------------------------------------------------------------- investor letters
    "investor-letters:gavin-baker-atreides-management": {"note": "Writes no letters; podcast/press appearances.",
                                                         "targets": [gnews("\"Gavin Baker\" Atreides")]},
    "investor-letters:matthew-smith-chronometer-partners-got-gas-lett": {"targets": [gnews("\"Chronometer\" \"Got Gas\" OR \"Matthew Smith\" Chronometer")]},
    "investor-letters:christopher-begg-east-coast-asset-management": {"targets": [
        {"method": "rss", "endpoint": "https://www.marketfolly.com/feeds/posts/default"}, gnews("\"Christopher Begg\" \"East Coast Asset Management\"")]},
    # ---------------------------------------------------------------- misc
    "medium:supply-chain-magnet": {"status": "manual", "note": "Medium author surfaced by tag RSS; username unknown, covered by the tag feeds"},
    "medium:the-gambit-atlas": {"status": "manual", "note": "Medium author surfaced by tag RSS; username unknown, covered by the tag feeds"},
    "linkedin:tathagato-rai-dastidar-alphacyte-founder": {"status": "manual", "note": "LinkedIn person; no API access (ToS). Track via Google News.",
                                                          "targets": [gnews("\"Tathagato Rai Dastidar\" OR SigTuple OR AlphaCYTE")]},
    "youtube:odd-lots": {"urls": ["https://www.youtube.com/@BloombergPodcasts"], "params": {"episode_filter": "Odd Lots"}},
    "podcasts:odd-lots": {"itunes": "Odd Lots Bloomberg"},
    "podcasts:richer-wiser-happier-william-green": {"itunes": "Richer, Wiser, Happier"},
}
