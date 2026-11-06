# rejo × Aurora Intents × Solana: from research to an intent

**Encode Club Solana Hackathon 2026 · Aurora Intents track**

## Short description (one line)

rejo turns sourced crypto research into executable intents. It maps how chains, protocols and stablecoins depend on each other, writes theses whose kill facts are checked against live on-chain data, and executes the resulting trades through Aurora Intents. You can pay from any chain, publicly or confidentially, and the asset is delivered to your Solana wallet.

## Detailed explanation

### The problem
Funds and serious traders don't lack prices; they lack **structure and discipline**.
- **Hidden dependencies.** A Pyth outage, a JitoSOL depeg or a bridge exploit reaches far more assets than the one that broke, and nobody sees the chain of dependencies in time.
- **Theses aren't monitored.** "I'm long X because Y" lives in a notes app, and nobody notices when Y stops being true.
- **Execution is disconnected.** Funds sit on other chains, routes are public (front-running), and every hop needs a different tool.

### What we built
rejo is an AI research platform for fundamental investors, already running in production for listed equities. For this hackathon we extended it to blockchain and wired it to Aurora Intents for execution.

1. **A sourced dependency map of 159 blockchain assets** across 20 chains, the ~100 largest DeFi protocols and 15 stablecoins.
   - **Edges with evidence:** oracles (from DefiLlama), collateral with dollar exposure (from Kamino's own market data), protocol → chain TVL splits, issuers, and dependencies read from protocol documentation. A docs edge is kept only if the quoted sentence really appears on the page, so the model can't invent a link.
   - **Clickable connections:** any edge shows exposure, share and read-across strength. For example, Kamino holds about 9.6% of all JitoSOL in existence, and Drift reads its prices primarily from Pyth.
   - **Read-across:** "if X breaks…" walks the graph and returns every asset reached, with the path and the source of each hop.

2. **Theses with on-chain kill facts.**
   - **Evidence:** every asset is an entity in rejo's research engine. Twice a day, its on-chain readings (TVL, 7-day TVL change, fees, price, price vs 20-day average, stablecoin supply) are published as citable evidence, alongside the dependency facts and crypto news (The Block, CoinDesk, Blockworks, Decrypt, The Defiant, Ethereum Foundation blog).
   - **Writing:** the thesis engine plans the research, retrieves the evidence and drafts with a citation for every claim. An adversarial audit pass follows, and the thesis gets a calibrated probability, pillars and **kill facts in on-chain metrics** (e.g. "Kamino TVL falls more than 20% in a week").
   - **Monitoring:** kill facts are checked automatically against each new reading. When one fires, the thesis goes to review and its probability is updated.

3. **Strategies tied to theses.**
   - **Rules:** buy on a schedule, buy the dip, or exit when the thesis breaks.
   - **Thesis link:** a strategy linked to a thesis pauses buying, or proposes the exit, the moment one of the thesis's kill facts fires on fresh on-chain data.
   - **Never automatic:** strategies only propose intents; the user approves every one.

4. **Execution through Aurora Intents (1Click Swap API).**
   - **Pay from any chain, receive on Solana.** 15 payment routes: USDC/USDT/SOL on Solana; USDC or ETH on Base, Arbitrum and Ethereum; USDT on Ethereum; USDC on Optimism and Polygon; USDT on BSC; BTC; USDT on Tron.
     - Phantom signs Solana deposits; rejo builds the unsigned SPL/SOL transfer server-side.
     - MetaMask signs EVM deposits (native or ERC-20 transfer, with an automatic network switch).
     - Bitcoin and Tron get the deposit address with a QR code.
     - Refunds go back to the paying chain.
   - **Aurora Confidential Intents, side by side with public.** With one tick, an intent runs as a Confidential Intent (`confidentiality: "advanced"`): the origin wallet and routing path go through a private NEAR shard, and only the delivery on Solana is public. The app quotes both modes as a dry run, with the cost of privacy (0.1–0.4% in our tests). For a fund this is the point: no one can trade ahead of an order.
   - **Live vs dry run is always labelled.** Every intent after you press buy or approve runs on Aurora's live mainnet API with real funds. Previews and the comparison are marked "dry run": real Aurora prices, nothing moves.
   - **One step from thesis to signature.** "Act on it" on a thesis opens the trade pre-filled, and a single button gets a live quote and opens the wallet. Cross-chain details (deposit address, network switch, refund address) are handled for the user.
   - **Refunds handled and explained.** If Aurora can't fill a swap, the deposit goes back to the paying chain, and rejo shows a clear panel: the amount returned, the address, the reason and the transaction. A short deposit gets its own panel too: top up, or it is refunded after the deadline. A "Test a refund" button makes a real intent with 0.01% slippage, which the market can't meet, so the refund path can be shown live.
   - **A full lifecycle timeline** for each intent: proposed → previewed → live quote with deposit address and deadline → deposit sent → deposit seen → solvers filling → delivered (or refunded). Each step carries timestamps, intent hashes, NEAR settlement transactions and explorer links on both chains.
   - **Guardrails:** a per-trade cap, a daily cap, a kill switch, slippage limits and dry quotes before every live one.
   - **Non-custodial by design:** rejo never holds keys or funds. The user's wallet signs every deposit.

### How we built it
- **Backend:** Python, FastAPI, async SQLAlchemy and Postgres.
  - `rejo/chain/` holds the map, read-across, on-chain publishing, the Aurora client, trade lifecycle, rules and wallet transaction builder.
  - The existing thesis, monitoring and belief engine is reused unchanged by making blockchain assets ordinary entities and their readings ordinary claims.
- **LLM:** xAI (Grok) for planning, drafting, auditing and docs extraction, with daily budgets and a cache.
- **Data:** DefiLlama (protocols, chains, stablecoins, oracles, TVL, fees, prices), the Kamino market API, the Jupiter token list, protocol docs (llms.txt discovery), Solana RPC and crypto RSS feeds.
- **Aurora:** tokens, quote (dry and live, public and confidential), deposit submit and status endpoints, plus integrator fee settings on the key.
- **Frontend:** Next.js with a Cytoscape graph, Phantom and MetaMask via their injected providers (no extra SDKs), and QR codes rendered server-side.
- **Tests:** 125+ automated tests, including the full cross-chain intent lifecycle, kill facts firing from on-chain readings, and strategy-thesis linkage.
- **Hosting:** live on Azure.

### What's next
- **Solana Blinks** for kill-fact exits ("Exit JitoSOL: Jito TVL fell 31%; sign here").
- Solana-native readings: LST share of staked SOL, Pyth prices read on-chain, Jito tips.
- Read-across from crypto into listed equities (a stablecoin depeg reaching Coinbase or Circle).
- An approval workflow for funds (analyst proposes, PM approves) on top of confidential intents.
- **Business model:** a research subscription for funds, plus an integrator fee on executed intents (shared 60/40 with Aurora).

## Links
- **Code:** https://github.com/DogukanGun/rejo (blockchain module: `rejo/chain/`, page: `web/app/solana/`)
- **Demo video:** `<YouTube / Loom URL>`
- **Live demo:** https://app.investrejo.com/solana (invite-only; judges' access: `<invite link or demo login>`)
- **Presentation:** `<deck URL (Google Slides / PDF)>`
