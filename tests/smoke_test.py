#!/usr/bin/env python3
"""StockPilot smoke test: run one agent cycle, then verify every output."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    r = subprocess.run([sys.executable, str(ROOT / "agent.py")],
                       capture_output=True, text=True, cwd=ROOT)
    print(r.stdout.strip())
    assert r.returncode == 0, f"agent failed: {r.stderr[-800:]}"

    latest = json.loads((ROOT / "data" / "latest.json").read_text())
    assert latest["token_count"] >= 50, latest["token_count"]
    # Only tokens with a configured Chainlink feed are priced; at scout time
    # that was 7 of 100 (feeds are being rolled out). Require a sane floor.
    assert latest["priced_count"] >= 5, latest["priced_count"]
    assert latest["total_mkt_value"] > 0

    for name, b in latest["baskets"].items():
        assert b["weights"], f"{name} has no weights"
        total = sum(b["weights"].values())
        assert abs(total - 1.0) < 1e-6, f"{name} weights sum {total}"
        payload = json.dumps(
            {"basket": name,
             "weights": {k: round(v, 6) for k, v in sorted(b["weights"].items())}},
            separators=(",", ":"), sort_keys=True)
        assert hashlib.sha256(payload.encode()).hexdigest() == b["digest_sha256"], name

    blue = latest["baskets"]["Blue-Chip Basket"]["weights"]
    assert max(blue.values()) <= 0.40 + 1e-9, "40% cap violated"

    pf = latest["portfolio"]
    assert pf["value"] > 0 and pf["holdings"], "paper portfolio empty"

    assert (ROOT / "web" / "data.js").exists()
    assert (ROOT / "digest.md").exists()
    hist = (ROOT / "data" / "history.jsonl").read_text().strip().splitlines()
    assert hist, "no history snapshot"

    sol = (ROOT / "contracts" / "BasketAnchor.sol").read_text()
    assert "publishBasket" in sol and "BasketPublished" in sol

    print(f"SMOKE OK: {latest['token_count']} tokens, {latest['priced_count']} priced, "
          f"mkt ${latest['total_mkt_value']:,.0f}, paper {pf['pnl_pct']:+.2f}%, "
          f"{len(hist)} snapshot(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
