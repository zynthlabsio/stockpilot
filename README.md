# StockPilot — Tokenized Stocks on Base, Researched by an Agent

An autonomous research agent for **Coinbase-issued tokenized stocks on Base**,
built by **Zynth Labs** for the Base **Stocks Maxxing Season** quest
(**Agentic Stock Finance** track).

Every run, StockPilot:
1. Pulls the full live universe (100+) of tokenized stocks from the official,
   keyless **Coinbase Tokenized Stocks API**.
2. Reads each stock's **Chainlink NAV price directly from Base mainnet**
   (the feed addresses published by the API, via public RPC). Feeds are
   being rolled out across the universe — at build time 7 of 100 tokens had
   live feeds (incl. TSLAc, GOOGLc, SNDKc, MSTRc); baskets use the priced
   set, adoption scoring covers all 100.
3. Scores **adoption** (onchain supply × NAV) and **momentum** (NAV change vs.
   its own snapshot history), and builds three model baskets:
   *Blue-Chip* (top-5 by onchain market value, 40% cap), *Momentum*
   (equal-weight top-5 movers), *Equal-Weight All* (the whole market).
4. Marks a transparent **$10,000 paper portfolio** to market.
5. Publishes everything to a public dashboard, a digest, and gives every
   basket a **SHA-256 digest** that anyone can anchor onchain with the
   included `BasketAnchor` contract — a real, countable onchain footprint.

Read-only research: no trading, no custody, no financial advice. Tokenized
stocks are certificates giving economic exposure to shares; they are not
shares and confer no voting rights.

## Run it

```bash
pip install -r requirements.txt
python3 agent.py            # one research cycle
python3 tests/smoke_test.py # end-to-end check
```

Outputs: `data/latest.json`, `data/history.jsonl`, `data/portfolio.json`,
`digest.md`, and `web/data.js`. Serve the dashboard with any static host:

```bash
cd web && python3 -m http.server 8080   # then open http://localhost:8080
```

Share a basket: the dashboard's "Copy share link" button encodes the basket
in the URL hash; anyone opening it sees the basket on top of the live data.

## Anchor a basket onchain (traction, the honest way)

Deploy `contracts/BasketAnchor.sol` to Base (Sepolia testnet is fine —
Stocks Maxxing judges testnet entries equally) with Foundry or Remix, then
call `publishBasket(digest, name, uri)` with the digest shown on the
dashboard. First publisher of a digest owns its timestamp forever.

## Layout

```
agent.py                  the research agent
contracts/BasketAnchor.sol  onchain basket-digest registry
web/                      static dashboard (index.html, app.js, style.css, data.js)
data/                     snapshots, latest state, paper portfolio
tests/smoke_test.py       end-to-end smoke test
digest.md                 latest human/agent-readable digest (generated)
```

Data sources: Coinbase Tokenized Stocks API
(https://api.coinbase.com/v1/tokenized-stocks) and Chainlink NAV feeds on
Base mainnet. Heritage: basket construction discipline from Zynth Labs'
make.fun "Basket Ride" xStocks entry.

## On-chain footprint (Base Sepolia testnet)

BasketAnchor is deployed and live on Base Sepolia (testnet only — no mainnet funds):

- Contract: [0x126AF9585953004cbB9c5a0B37FC5616DD5F3B43](https://sepolia.basescan.org/address/0x126AF9585953004cbB9c5a0B37FC5616DD5F3B43)
- Deploy tx: [0xaf2af7f8742f416e352160346fe0c29c8740e93427d437b89ea4ad6539e49cd3](https://sepolia.basescan.org/tx/0xaf2af7f8742f416e352160346fe0c29c8740e93427d437b89ea4ad6539e49cd3)
- First basket published: Momentum Basket, digest `b33b4efe9439e979277f8c02d614ffb558b066ceba9c020cb41114e47e9fede9` (100 tokens scanned, 7 priced, combined onchain market value $31,607,885 at publish time), via publishBasket tx [0xc25ba4d88f89937c4cf0407c1daffec024462197fd10ffae92499d001c9ae3fb](https://sepolia.basescan.org/tx/0xc25ba4d88f89937c4cf0407c1daffec024462197fd10ffae92499d001c9ae3fb). Read-back verified onchain: `publisherOf` returns our publisher address and `totalPublished = 1`.
