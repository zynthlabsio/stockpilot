#!/usr/bin/env python3
"""
StockPilot — an autonomous research agent for Coinbase-issued tokenized
stocks on Base. Built by Zynth Labs for the Base "Stocks Maxxing Season"
quest (Agentic Stock Finance track).

What it does, every run:
  1. Fetches the live universe of tokenized stocks from the official,
     keyless Coinbase Tokenized Stocks API.
  2. Reads each stock's Chainlink NAV price directly from Base mainnet
     (public RPC, eth_call on the feed contracts published by the API).
  3. Scores adoption (onchain supply x NAV) and momentum (NAV change vs.
     our own snapshot history), builds model baskets, and marks a
     transparent $10,000 paper portfolio to market.
  4. Writes data/latest.json + web/data.js for the public dashboard, a
     human/agent readable digest.md, and appends a snapshot to
     data/history.jsonl. Every basket gets a SHA-256 digest that anyone
     can anchor onchain with contracts/BasketAnchor.sol.

Read-only research. No trading, no custody, no financial advice.
Uses `requests` (urllib is unreliable behind this network's egress proxy).
"""

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API_BASE = "https://api.coinbase.com/v1/tokenized-stocks"
BASE_RPC = "https://mainnet.base.org"
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"

LATEST_ROUND_DATA = "0xfeaf968c"  # Chainlink latestRoundData()
DECIMALS = "0x313ce567"           # Chainlink decimals()

PAPER_START_USD = 10_000.0
PAPER_BASKET = "Momentum Basket"


def http_get_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, timeout=30, headers={"Accept": "application/json"})
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001 - retry then surface
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def rpc_batch(calls):
    """calls: list of (to, data). Returns list of raw hex results (or None)."""
    payload = [
        {"jsonrpc": "2.0", "id": i, "method": "eth_call",
         "params": [{"to": to, "data": data}, "latest"]}
        for i, (to, data) in enumerate(calls)
    ]
    for attempt in range(3):
        try:
            r = requests.post(BASE_RPC, json=payload, timeout=40)
            r.raise_for_status()
            out = {item["id"]: item.get("result") for item in r.json()}
            return [out.get(i) for i in range(len(calls))]
        except Exception:  # noqa: BLE001
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def fetch_universe():
    listing = http_get_json(f"{API_BASE}?include_zero_supply=false")
    feeds = http_get_json(f"{API_BASE}/nav-feeds")
    feed_by_token = {f["contract_address"].lower(): f["nav_feed_address"]
                     for f in feeds.get("nav_feeds", [])}
    tokens = []
    for t in listing.get("tokens", []):
        tokens.append({
            "symbol": t["symbol"],
            "name": t["name"],
            "contract": t["contract_address"],
            "decimals": t.get("decimals"),
            "isin": t.get("isin"),
            "multiplier": t.get("multiplier") or 1,
            "supply": float(t.get("total_supply") or 0),
            "icon": t.get("icon_url"),
            "first_mint": t.get("first_mint_date"),
            "feed": feed_by_token.get(t["contract_address"].lower()),
            "nav": None,
        })
    return tokens


def read_navs(tokens):
    """Read Chainlink NAV (answer / 10**feedDecimals) for every token."""
    with_feed = [t for t in tokens if t["feed"]]
    if not with_feed:
        return
    dec_res = rpc_batch([(t["feed"], DECIMALS) for t in with_feed])
    feed_dec = {}
    for t, res in zip(with_feed, dec_res):
        try:
            feed_dec[t["symbol"]] = int(res, 16) if res else 8
        except ValueError:
            feed_dec[t["symbol"]] = 8
    results = []
    chunk = 40
    for i in range(0, len(with_feed), chunk):
        results.extend(rpc_batch([(t["feed"], LATEST_ROUND_DATA)
                                  for t in with_feed[i:i + chunk]]))
    for t, res in zip(with_feed, results):
        if not res or len(res) < 2 + 64 * 2:
            continue
        # latestRoundData returns (uint80, int256 answer, uint256, uint256, uint80)
        answer = int(res[2 + 64:2 + 128], 16)
        if answer >= 2 ** 255:  # signed
            answer -= 2 ** 256
        t["nav"] = answer / (10 ** feed_dec[t["symbol"]])


def load_history():
    path = DATA_DIR / "history.jsonl"
    snaps = []
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line:
                try:
                    snaps.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return snaps


def momentum_for(symbol, nav, snaps):
    """NAV % change vs the oldest snapshot at least 1h old, else the
    earliest snapshot we have. None if no prior data."""
    if nav is None or not snaps:
        return None
    now = time.time()
    ref = None
    for s in snaps:  # oldest first
        if symbol in s.get("prices", {}):
            ref = s
            if now - s["ts"] >= 3600:
                break
    if ref is None:
        return None
    old = ref["prices"].get(symbol)
    if not old:
        return None
    return (nav - old) / old * 100.0


def cap_weights(items, cap=0.40):
    """items: [(symbol, raw_weight)] -> capped, renormalized weights."""
    w = dict(items)
    for _ in range(10):
        over = {s: v for s, v in w.items() if v > cap}
        if not over:
            break
        excess = sum(v - cap for v in over.values())
        for s in over:
            w[s] = cap
        rest = [s for s in w if s not in over]
        if not rest:
            break
        rest_total = sum(w[s] for s in rest)
        for s in rest:
            w[s] += excess * (w[s] / rest_total if rest_total else 1 / len(rest))
    total = sum(w.values())
    return {s: v / total for s, v in w.items()}


def build_baskets(tokens):
    priced = [t for t in tokens if t["nav"]]
    by_value = sorted(priced, key=lambda t: t["mkt_value"], reverse=True)

    blue = by_value[:5]
    raw = [(t["symbol"], t["mkt_value"]) for t in blue]
    tot = sum(v for _, v in raw) or 1
    blue_weights = cap_weights([(s, v / tot) for s, v in raw])

    mom = [t for t in priced if t["momentum"] is not None]
    mom.sort(key=lambda t: t["momentum"], reverse=True)
    fallback = len(mom) < 5
    mom_pick = (mom[:5] if not fallback else by_value[:5])
    mom_weights = {t["symbol"]: 1.0 / len(mom_pick) for t in mom_pick} if mom_pick else {}

    baskets = {
        "Blue-Chip Basket": {
            "idea": "The five most-adopted tokenized stocks on Base, weighted by onchain market value (supply x NAV), single-name cap 40%.",
            "weights": blue_weights,
            "fallback": False,
        },
        "Momentum Basket": {
            "idea": "Equal-weight top five by NAV momentum vs. our snapshot history — the paper portfolio's basket.",
            "weights": mom_weights,
            "fallback": fallback,
        },
        "Equal-Weight All": {
            "idea": "Every priced tokenized stock on Base, equal weight — the broad onchain market.",
            "weights": {t["symbol"]: 1.0 / len(priced) for t in priced} if priced else {},
            "fallback": False,
        },
    }
    for name, b in baskets.items():
        payload = json.dumps(
            {"basket": name, "weights": {k: round(v, 6) for k, v in sorted(b["weights"].items())}},
            separators=(",", ":"), sort_keys=True)
        b["digest_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
        b["payload"] = payload
    return baskets


def run_paper_portfolio(tokens, baskets):
    path = DATA_DIR / "portfolio.json"
    nav = {t["symbol"]: t["nav"] for t in tokens if t["nav"]}
    pf = None
    if path.exists():
        pf = json.loads(path.read_text())
    if pf is None:
        weights = baskets[PAPER_BASKET]["weights"]
        holdings = {s: (PAPER_START_USD * w) / nav[s]
                    for s, w in weights.items() if s in nav and nav[s]}
        pf = {"started_at": datetime.now(timezone.utc).isoformat(),
              "start_value": PAPER_START_USD, "basket": PAPER_BASKET,
              "holdings": holdings, "marks": []}
    value = sum(sh * nav.get(s, 0.0) for s, sh in pf["holdings"].items())
    pf["marks"].append({"ts": datetime.now(timezone.utc).isoformat(), "value": round(value, 2)})
    pf["marks"] = pf["marks"][-500:]
    path.write_text(json.dumps(pf, indent=2))
    return {"basket": pf["basket"], "started_at": pf["started_at"],
            "start_value": pf["start_value"], "value": round(value, 2),
            "pnl_pct": round((value / pf["start_value"] - 1) * 100, 3),
            "holdings": pf["holdings"], "marks": pf["marks"]}


def main():
    DATA_DIR.mkdir(exist_ok=True)
    WEB_DIR.mkdir(exist_ok=True)
    tokens = fetch_universe()
    read_navs(tokens)
    snaps = load_history()
    for t in tokens:
        t["mkt_value"] = (t["supply"] * t["nav"] * t["multiplier"]) if t["nav"] else 0.0
        t["momentum"] = momentum_for(t["symbol"], t["nav"], snaps)
    tokens.sort(key=lambda t: t["mkt_value"], reverse=True)

    baskets = build_baskets(tokens)
    portfolio = run_paper_portfolio(tokens, baskets)

    now = datetime.now(timezone.utc)
    latest = {
        "generated_at": now.isoformat(),
        "source": "Coinbase Tokenized Stocks API + Chainlink NAV feeds on Base mainnet",
        "token_count": len(tokens),
        "priced_count": sum(1 for t in tokens if t["nav"]),
        "total_mkt_value": round(sum(t["mkt_value"] for t in tokens), 2),
        "tokens": [{k: t[k] for k in ("symbol", "name", "contract", "supply",
                                      "nav", "mkt_value", "momentum", "feed")}
                    for t in tokens],
        "baskets": baskets,
        "portfolio": portfolio,
    }
    (DATA_DIR / "latest.json").write_text(json.dumps(latest, indent=2))
    (WEB_DIR / "data.js").write_text(
        "window.STOCKPILOT_DATA = " + json.dumps(latest) + ";\n")

    snap = {"ts": time.time(),
            "prices": {t["symbol"]: t["nav"] for t in tokens if t["nav"]},
            "supplies": {t["symbol"]: t["supply"] for t in tokens}}
    with open(DATA_DIR / "history.jsonl", "a") as f:
        f.write(json.dumps(snap) + "\n")

    top = [t for t in tokens if t["momentum"] is not None]
    top.sort(key=lambda t: t["momentum"], reverse=True)
    movers = ", ".join(f"{t['symbol']} {t['momentum']:+.1f}%" for t in top[:3]) or "n/a (first snapshot)"
    mom_w = baskets[PAPER_BASKET]["weights"]
    mom_line = ", ".join(f"{s} {w*100:.0f}%" for s, w in
                         sorted(mom_w.items(), key=lambda kv: -kv[1]))
    digest = f"""# StockPilot digest — {now.strftime('%Y-%m-%d %H:%M UTC')}

Universe: {latest['token_count']} tokenized stocks on Base, {latest['priced_count']} priced via Chainlink NAV. Combined onchain market value: ${latest['total_mkt_value']:,.0f}.

Top momentum: {movers}
Momentum Basket: {mom_line}
Paper portfolio ({PAPER_BASKET}, started ${portfolio['start_value']:,.0f}): now ${portfolio['value']:,.2f} ({portfolio['pnl_pct']:+.2f}%).

Basket digest (SHA-256, anchorable onchain via BasketAnchor): {baskets[PAPER_BASKET]['digest_sha256']}

Research only — not financial advice. Data: Coinbase Tokenized Stocks API + Chainlink feeds on Base.
"""
    (ROOT / "digest.md").write_text(digest)

    x_text = (f"StockPilot scanned {latest['token_count']} tokenized stocks on @base: "
              f"${latest['total_mkt_value']:,.0f} onchain market value. "
              f"Momentum basket: {mom_line}. Paper portfolio {portfolio['pnl_pct']:+.2f}%. "
              f"Built by @zynthlabs for Stocks Maxxing @buildonbase")
    print(f"OK tokens={latest['token_count']} priced={latest['priced_count']} "
          f"mkt=${latest['total_mkt_value']:,.0f} paper={portfolio['pnl_pct']:+.2f}%")
    print(f"X_TEXT ({len(x_text)} chars): {x_text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
