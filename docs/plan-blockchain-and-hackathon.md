# Plan: a blockchain sector in rejo, and trading through Aurora Intents (Encode Solana Hackathon 2026)

Status: draft for approval (2026-10-30). Nothing built yet.

## 1. The deadline drives everything

| What | Detail (check on your Encode dashboard; the page needs a login) |
|---|---|
| Hackathon | Encode Club x Solana, online, 4 weeks |
| Dates | about 12 Oct – **8 Nov 2026**; winners about 16 Nov |
| Accelerator | winners join Encode's 8-week accelerator |
| Aurora prize | best integration of Aurora Intents shares a **$3K** pool, plus non-cash prizes |
| Usual submission | public repo, demo video (3–5 min), short write-up, working demo |

That leaves **about 9 days**. So the plan has two horizons:
- **Hackathon MVP**, by 7 Nov: one sharp, working flow.
- **Product**, after it: the full blockchain sector inside rejo.

## 2. What Aurora Intents gives us (from docs.intents.aurora.dev)

- **Swap API (1Click):**
  - `POST https://intents-api.aurora.dev/api/quote/{apiKey}` returns a quote. Send `dry:true` to preview; a live call returns a `depositAddress`.
  - The user sends funds to that address from their own wallet.
  - `/api/status/...` reports SUCCESS / REFUNDED and the destination transaction.
  - It works across chains (Solana, EVM, NEAR and others), with exact-input or exact-output swaps, slippage in basis points, a deadline and refunds.
- **Confidential Intents:** quotes can be `basic` or `advanced` confidential, so the trade isn't public before it fills. This is a real selling point for funds (no front-running), and a good angle for the prize.
- **Intents Connect:** a TypeScript SDK (`@aurora-is-near/intents-connect`, wallet package for Solana/EVM). It has ready Solana recipes: Jupiter swap, Kamino stake/withdraw, Aave deposit from Solana.
- **Keys and fees:**
  - The key comes from studio.aurora.dev. It is public by design.
  - Integrator fees are up to 500 bps, split 60% to us and 40% to Aurora. That is a revenue line.
- **No testnet is documented.** The demo uses real but tiny amounts (about $20–50 in USDC/SOL), with dry quotes everywhere else.

## 3. Hackathon MVP: "rejo for Solana: research to intent"

**One flow, end to end:**
1. **Map.** A sourced dependency map for about 25 Solana assets and protocols:
   - SOL, JUP, JTO, PYTH, RAY, KMNO, mSOL/jitoSOL, USDC, BONK, W, HNT, RENDER and others.
   - Edges: oracle (Pyth / Switchboard), bridge (Wormhole), stablecoin, liquid-staking token, venue (Jupiter / Raydium / Orca), lending (Kamino / MarginFi), team / foundation.
   - Each edge carries its source: docs, program ID, audit or governance post.
   - This is rejo's supply-chain idea, applied to crypto.
2. **Read-across.** An event such as an oracle outage, depeg, exploit, token unlock or large governance vote is followed to every asset it actually reaches, with the path and the source shown. This reuses rejo's read-across engine.
3. **Thesis + kill facts.** For example: "Long JTO while jitoSOL share of staked SOL keeps rising". Kill facts are checked automatically from public data:
   - DefiLlama TVL / fees;
   - the token unlock calendar;
   - Pyth prices;
   - Solana RPC (Helius free tier) for on-chain numbers.
4. **Rules → intents.** A strategy is a few rules on rejo signals, for example:
   - "if the thesis holds and the price is under the 20-day average, buy $X; if a kill fact fires, sell all";
   - DCA;
   - rebalance to target weights.

   When a rule triggers, rejo prepares an **Aurora intent**:
   - a dry quote is shown first;
   - you approve and sign the deposit from your own wallet (Phantom), and rejo never holds keys;
   - status is tracked until it fills.

   A confidential-mode toggle shows the fund angle.
5. **Proof.** A trade log with the quote, deposit transaction, destination transaction and explorer links, plus a dashboard of the strategy's P&L.

**Why it can win the Aurora prize:** intents are the execution layer of a research product, not a bolted-on swap widget. The demo is multi-step and uses confidential intents. It also shows a real fee model.

**What we leave out of the MVP:** full automatic execution without approval (custody and regulation, see section 6), many chains, and mobile.

### Where it lives
- **A new public repo** `rejo-solana` (hackathon rules want public code). Only public data and a public demo deployment.
  - The private rejo app and its results stay private, as decided.
  - The repo calls rejo's existing engines only through a thin API, or ports the small pieces it needs.
- **Stack:**
  - Python FastAPI service for the map, signals, rules and Aurora client (like rejo).
  - A Next.js page using the Intents Connect wallet package to sign.
  - xAI for any LLM step (extracting edges from docs and governance posts); no Anthropic, as decided.
  - X data only through xAI x_search, within the existing $10 cap.
- **Hosting:** on the existing Azure sponsored subscription (a small container), or a free static host for the frontend.

### Day plan (9 days)
| Day | Work |
|---|---|
| 31 Oct | Register / confirm deadline and rules; Aurora Studio key; wallet with ~$50; repo skeleton; Aurora client with dry quote, tokens and status, plus tests |
| 1–2 Nov | Map of ~25 assets with sources (docs, program IDs); data pulls from DefiLlama, Pyth, Jupiter price and RPC; read-across over the map |
| 3 Nov | Thesis + kill-fact checks; rules engine (3 rule types) |
| 4 Nov | Rules → intent: dry quote, approve, sign deposit in Phantom, status tracking, trade log; confidential toggle |
| 5 Nov | First real small trades on mainnet; fix edge cases (refunds, deadline, slippage) |
| 6 Nov | UI polish, P&L view, README with architecture and how Aurora is used |
| 7 Nov | Demo video, write-up, submit (one day of slack before 8 Nov) |

## 4. After the hackathon: blockchain as a rejo sector

1. **Universe.**
   - Add an asset type `token / protocol` next to listed companies, with chain, contract / mint, category, and links to listed companies.
   - Those links are read-across into equities: Coinbase, MicroStrategy and miners hold or depend on crypto, and Nvidia and TSMC supply mining hardware and AI compute.
2. **Map building.** The same extraction pipeline, new source types:
   - docs, audits, governance forums, program IDs / contract calls (dependencies read from chain), token unlock schedules.
   - Every edge is sourced, as now.
3. **Signals.** On-chain flows (TVL, fees, active addresses, unlocks, large holders), exploit / depeg feeds and governance votes. These feed read-across and kill facts.
4. **Execution (optional, per customer).** An intents panel for funds allowed to hold crypto: confidential quotes, approval workflow (analyst proposes, PM approves), audit trail, integrator fee.
   - Funds keep custody (their wallet or custodian).
   - rejo only prepares and tracks intents.
5. **Selling.**
   - Crypto funds and digital-asset desks in Europe (Zug / Crypto Valley, London, Paris, Berlin).
   - Equity funds with crypto-linked holdings.
   - This is a new reach list later, using the same outreach tool.

## 5. Costs (rough)
- Aurora: free key; fees come out of the swap, and we earn the integrator share.
- Data: DefiLlama, Pyth and Jupiter price are free; Helius free tier.
- xAI: inside the current $150 LLM budget.
- Demo trades: about $50, mostly recoverable since we swap back.
- Hosting: the existing Azure credit.

## 6. Risks and rules
- **Regulation (EU):**
  - Executing trades for others, or holding keys, can need a MiCA CASP licence.
  - The product stays non-custodial and self-directed. The user signs every deposit, there is no investment advice, and signals are research.
  - Fully automatic trading only on the user's own funds and in their own account, and later only with legal advice.
- **Real money without a testnet:** small amounts, dry quotes by default, a hard per-trade and per-day limit, a kill switch, and refunds handled.
- **Keys:** we never store a seed or private key. The Aurora key is public by design, but kept in config, not code.
- **Privacy:** the hackathon repo has no rejo customer data, research results or prospects.
- **Time:** if day 4 slips, cut the rules engine to one rule type, but never cut the real intent flow (that is the prize).

## 7. Decisions needed from you
1. Confirm you are registered on Encode and check the exact deadline and submission rules on your dashboard. Team members, if any?
2. Is a public `rejo-solana` repo OK (public data only)?
3. Create the Aurora Studio API key (studio.aurora.dev) and a fresh Phantom wallet with about $50.
4. Asset focus: Solana DeFi (recommended for the hackathon), or also crypto-linked listed stocks from day one?

## 8. Built (2026-10-30), inside rejo on the current deployment
- Backend `rejo/chain/`:
  - `universe` (seed nodes), `mapper` (DefiLlama oracle edges, Kamino collateral edges with $ exposure, docs edges kept only when the quote is verbatim on the page);
  - `readacross`, `market` (DefiLlama prices / TVL / fees), `aurora` (tokens, quote, deposit submit, status);
  - `trade` (propose → approve → deposit → status, with kill switch, per-trade and daily caps), `rules` (dca, dip_buy, thesis_guard + kill facts), `wallet` (unsigned SOL/SPL deposit transaction for Phantom), `routes` (`/chain/*`).
- Worker: every 2 minutes, strategies are evaluated (they only propose) and intents in flight are refreshed.
- Migration 0028 (chain_nodes, chain_edges, chain_strategies, chain_intents). Tests: `tests/test_chain.py`.
- Web: `/solana` (map, "if X breaks…", strategies with kill facts, intents with approve and sign in Phantom, confidential toggle).
- Settings: `AURORA_API_KEY`, `CHAIN_MAX_TRADE_USD` (25), `CHAIN_MAX_DAY_USD` (100), `CHAIN_SLIPPAGE_BPS` (100), `CHAIN_TRADING_ENABLED` (kill switch), `SOLANA_RPC_URL`.
- Aurora on Solana routes 22 tokens (SOL, USDC, USDT, WIF, xBTC and others), so the map covers the ecosystem but trades use those.
