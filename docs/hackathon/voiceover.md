# Final video: structure, voice-over and the live clips

The judges asked for:
1. Make it obvious what is live and what is simulated.
2. Prove a real cross-chain execution into Solana end to end.
3. Show what the user sees when a swap fails and is refunded.

So the final video is the automated part, then two live clips you film with your own wallets, then a closing line.

**Final cut, about 3:30:**
- 0:00–2:10: `rejo-blockchain-demo.mp4` (automated, silent; voice-over below).
- 2:10–3:00: **Live clip A**, a real Base → Solana buy.
- 3:00–3:25: **Live clip B**, a real refund.
- 3:25–3:35: closing line.

## Part 1: automated recording (timings from `rejo-blockchain-demo-scenes.txt`)

| Time | On screen | Say |
|---|---|---|
| 0:00 – 0:07 | The Blockchain & intents page, Solana map | "Funds don't lack prices. They lack structure. rejo is our research platform for funds, and this is how we brought it to Solana with Aurora Intents." |
| 0:07 – 0:18 | All chains, then back to Solana | "A sourced dependency map of 159 chains, protocols and stablecoins. Every line is evidence: oracles, collateral, chains, issuers." |
| 0:18 – 0:31 | The Kamino → JitoSOL line, connection panel | "Click a line and you see the money. Kamino holds 92 million dollars of JitoSOL as collateral, about 9% of all JitoSOL. 80% of a JitoSOL shock reaches Kamino." |
| 0:31 – 0:45 | Pyth: "If Pyth breaks…" | "If the Pyth oracle breaks, rejo shows who is hit (Drift, Jupiter Perpetuals, Kamino), each with its source." |
| 0:45 – 0:58 | Theses tab | "From the map and live on-chain data, rejo writes theses whose kill facts are on-chain numbers, checked automatically." |
| 0:58 – 1:25 | The Pyth thesis, then its kill facts | "Pyth is primary for Drift, one of several for Kamino and a fallback for Jupiter Perps. Every sentence cites evidence. This is what would prove it wrong, for example Kamino's TVL falling 20% in a week after a Pyth outage." |
| 1:25 – 1:34 | A strategy linked to the thesis | "A strategy linked to the thesis exits when a kill fact fires. It proposes; I approve." |
| 1:34 – 1:43 | Theses → **Act on it** | "From a thesis to a trade is one click: Act on it opens the trade, already filled in." |
| 1:43 – 2:05 | Pay with USDC on Base, **Confidential Intents**, **Compare (dry run)** | "My money is on Base; the asset I want is on Solana. Aurora hides that. This comparison is a dry run: real Aurora prices, nothing moves. With Aurora Confidential Intents my wallet and the route go through a private NEAR shard, so nobody can trade ahead of me, for a fraction of a percent." |
| 2:05 – 2:10 | Cursor on **Buy SOL · pay $5 in USDC on Base · sign** | "Everything above was a preview. This button is live, with real money." |

## Part 2: live clip A, a real cross-chain buy (you film it)

Record your screen (Cmd+Shift+5) on https://app.investrejo.com/solana, logged in.

**Prepare:**
- **Phantom** connected; it receives the SOL.
- **MetaMask** on Base with about $6 of USDC and about $0.10 of ETH for gas.

**Steps:**
1. Intents tab: Buy SOL, $5, pay with **USDC on Base**, **Connect MetaMask**, and tick **Confidential Intents** if you want the bonus shown.
2. Press **Buy SOL · pay $5 in USDC on Base · sign**. MetaMask switches to Base; confirm the transfer.
3. Keep recording while the timeline fills: *Approved: live quote on mainnet → Deposit sent from Base → Deposit seen → Solvers filling → Delivered to the Solana wallet*. It usually takes 30–60 seconds; cut the waiting.
4. Click the **deposit** link (BaseScan), then the **Solana** link (Solscan). Open Phantom to show the SOL arrived.

**Say:** "This is live. One signature in MetaMask on Base. Aurora's solvers fill it, and the SOL lands in my Phantom wallet, every step timed with explorer links on both chains." (With Confidential Intents ticked: "The settlement on Solana is public; my Base wallet and the route are not.")

## Part 3: live clip B, a real refund (you film it)

1. Same form, $5, USDC on Base. Press **Test a refund (live)** and confirm in MetaMask.
2. The intent is real but allows only 0.01% slippage. The price moves more than that before solvers can fill, so Aurora refunds the deposit.
3. Keep recording until the red panel shows **"Refunded: your funds are back"**, with the amount, your Base address and the reason. Click the refund transaction.

**Say:** "And when a swap can't be filled, here at a deliberately tight 0.01% slippage, Aurora returns the deposit to the chain I paid from. rejo shows exactly what came back, where and why. Nothing was lost except gas."

> The refund depends on the market moving during the fill. If this test fills instead of refunding, you'll have received about $5 of SOL; just run it again. Each try costs only gas.

## Closing (10 s)

"rejo: research you can verify, theses that watch themselves, and execution across chains through Aurora, without ever holding your keys."

## What's live and what isn't, for the record
- **Live on mainnet:** every intent after you press a buy or approve button, deposits, Aurora fills, refunds, and all on-chain data (DefiLlama, Kamino) and Aurora prices.
- **Dry run (real Aurora prices, nothing moves):** preview quotes and the public vs Confidential Intents comparison. They're labelled "dry run" in the app.
- **Part 1 only:** the automated recording uses a read-only wallet stand-in that reveals public addresses for quotes; it cannot sign. Parts 2 and 3 use real wallets.
