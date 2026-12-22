# Submission form: paste-ready

## Provide a detailed explanation of your submission

**rejo: from research to an intent.** Sourced crypto research turned into cross-chain trades on Solana through Aurora Intents.

**Context**
rejo is an AI research platform for fundamental investors, already in production for listed equities. It builds sourced supply-chain maps of companies, follows how news at one company reaches others ("read-across"), and writes investment theses where every sentence cites evidence and every thesis ends with kill facts: measurable conditions that would prove it wrong, monitored automatically.

Crypto has the same problem, only faster:
- **Hidden dependencies:** a Pyth outage, a JitoSOL depeg or a bridge exploit reaches far more assets than the one that broke.
- **Unmonitored theses:** nobody notices when a thesis stops being true.
- **Scattered execution:** money sits on other chains, orders are public and can be front-run, and every hop needs another tool.

Aurora Intents removes the execution friction, so we built the research and the user experience on top of it.

**What we built**

1. **A dependency map of 159 blockchain assets:** 20 chains, about 100 of the largest DeFi protocols and 15 stablecoins.
   - **Sourced connections:** every connection carries its evidence. Oracles come from DefiLlama, collateral with dollar exposure from Kamino's market data, protocol-to-chain TVL splits and issuers from the same sources, and dependencies from protocol documentation, kept only if the quoted sentence appears word for word on the page.
   - **Click any connection** for the exposure, the share and the read-across strength. For example, Kamino holds about 9% of all JitoSOL, and Drift reads its prices primarily from Pyth.
   - **"If X breaks…"** lists every asset hit, with the source of each step.

2. **Theses with on-chain kill facts.**
   - **Evidence:** each asset is an entity in rejo's research engine. Its on-chain numbers (TVL, fees, price, 7-day changes, stablecoin supply) are published as citable evidence twice a day, next to 153 dependency facts and crypto news.
   - **Writing:** rejo writes theses with a citation for every claim, an adversarial audit, a calibrated probability, and kill facts in on-chain metrics (e.g. "Kamino TVL falls more than 20% in a week after a Pyth outage").
   - **Monitoring:** when a kill fact fires on fresh data, the thesis goes to review and its probability updates.

3. **Strategies linked to theses.** A strategy linked to a thesis pauses buying, or proposes the exit, when one of the thesis's kill facts fires. It only proposes; the user approves every trade.

4. **Execution through Aurora Intents (1Click Swap API), live on mainnet.**
   - **One step from thesis to signature.** "Act on it" on a thesis opens the trade pre-filled, and a single button ("Buy SOL · pay $5 in USDC on Base · sign") gets a live quote and opens the wallet. Deposit addresses, network switching and refund addresses are handled for the user.
   - **Pay from any chain, receive on Solana:** 15 payment routes across 9 chains (Solana, Base, Arbitrum, Ethereum, Optimism, Polygon, BSC, Bitcoin, Tron).
     - Phantom signs Solana deposits (rejo builds the unsigned SOL/SPL transfer).
     - MetaMask signs EVM deposits (native or ERC-20, automatic network switch).
     - Bitcoin and Tron get an address with a QR code.
   - **Aurora Confidential Intents.** One tick runs the intent with `confidentiality: "advanced"`: the origin wallet and routing path go through a private NEAR shard, and only the delivery on Solana is public. The app quotes public and confidential side by side, with the cost of privacy (0.1–0.4% in our tests), so a fund can act on research without being front-run.
   - **Settlement and refunds handled correctly.**
     - Every intent has a timeline: proposed → live quote with deposit address and deadline → deposit sent → deposit seen → solvers filling → delivered (or refunded). Each step is timed, with intent hashes, NEAR settlement and explorer links on both chains.
     - If Aurora can't fill a swap, the deposit returns to the paying chain, and rejo shows the amount returned, the address, the reason and the transaction. A short deposit gets its own guidance.
   - **Live vs dry run, always labelled.** Every intent after the user presses buy or approve runs on Aurora's live mainnet API with real funds. Previews and the confidential comparison are marked "dry run": real Aurora prices, nothing moves.
   - **Guardrails and custody:** a per-trade cap, a daily cap, a kill switch and slippage limits. rejo never holds keys or funds.

**The process**
- **Universe.** We began with a hand-made Solana universe. Documentation homepages rarely state dependencies, so we added structured sources (DefiLlama oracles, Kamino's collateral API) and documentation discovery through llms.txt, then widened to the top chains, protocols and stablecoins.
- **Aurora constraints.** Aurora's token list showed 22 tokens routable on Solana, so the map covers the whole ecosystem while trades use what Aurora supports. Live dry-run quotes on every payment route surfaced real limits: a Bitcoin minimum of about 8,300 sats, refund-address validation, and deadlines that can't be shortened below Aurora's own.
- **Reusing the research engine.** Instead of a separate system, blockchain assets became ordinary research entities and their numbers ordinary evidence, so rejo's existing thesis, monitoring and belief engine works on crypto unchanged.
- **Testing against live data.** An early Pyth thesis said "insufficient evidence" because the map's connections weren't citable. Publishing them as evidence turned it into a specific, sourced view.
- **Acting on the mid-submission feedback**, we:
  - labelled every live and dry-run step;
  - added explicit refund handling and a live refund test;
  - switched to Aurora Confidential Intents ("advanced");
  - shortened the path from thesis to signed deposit to one click plus the wallet signature.

**Tech**
- **Backend:** Python (FastAPI, Postgres).
- **AI:** xAI Grok for research, drafting, auditing and documentation extraction.
- **Data:** DefiLlama, Kamino API, Jupiter tokens, protocol docs, Solana RPC and crypto news feeds.
- **Execution:** Aurora 1Click Swap API (tokens, quote dry/live, public/confidential, deposit submit, status).
- **Frontend:** Next.js with a Cytoscape graph; Phantom and MetaMask via their injected providers.
- **Quality:** over 120 automated tests, including the full cross-chain lifecycle, refunds, limits and kill facts firing from on-chain data.
- **Hosting:** live on Azure.

**What's next**
- Solana Blinks for one-click exits when a kill fact fires.
- Solana-native readings: liquid-staking share of staked SOL, Pyth on-chain, Jito tips.
- Read-across from crypto into listed stocks.
- An approval workflow for funds.
- **Business model:** a research subscription plus an integrator fee on executed intents, shared 60/40 with Aurora.

## Link to Code
https://github.com/DogukanGun/rejo
*(Aurora and Solana code: `rejo/chain/` (start with `aurora.py`, `trade.py`, `wallet.py`) and the page in `web/app/solana/`.)*

## Link to Presentation
`<Google Slides link: upload docs/hackathon/rejo-aurora-solana.pptx to Google Drive, open with Google Slides, Share → "Anyone with the link can view">`

## Live Demo Link
https://app.investrejo.com/solana
*(Invite-only research app for funds. Judges' access: `<paste one or more invite links from Admin → Team → Invite>`, or email hello@investrejo.com for an account.)*

## Link to Demo Video
`<YouTube (unlisted) or Loom link of the final video>`
