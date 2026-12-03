// StockPilot dashboard — renders window.STOCKPILOT_DATA (written by agent.py).
(function () {
  const D = window.STOCKPILOT_DATA;
  const $ = (s) => document.querySelector(s);
  const fmt$ = (n) => n == null ? "—" : "$" + n.toLocaleString("en-US", { maximumFractionDigits: 2 });
  const fmtPct = (n) => n == null ? "—" :
    `<span class="${n >= 0 ? "pos" : "neg"}">${n >= 0 ? "+" : ""}${n.toFixed(2)}%</span>`;

  if (!D) { $("#stamp").textContent = "No data yet — run agent.py first."; return; }

  $("#stamp").textContent = "Last agent run: " + new Date(D.generated_at).toUTCString() +
    " · Source: " + D.source;
  $("#stats").innerHTML = [
    [D.token_count, "tokenized stocks tracked"],
    [D.priced_count, "priced via Chainlink NAV"],
    [fmt$(D.total_mkt_value), "combined onchain market value"],
    [fmtPct(D.portfolio.pnl_pct).replace(/<[^>]+>/g, ""), "paper portfolio P&L"],
  ].map(([v, l]) => `<div class="stat"><b>${v}</b><i>${l}</i></div>`).join("");

  const navOf = {};
  D.tokens.forEach(t => { navOf[t.symbol] = t; });

  function basketCard(name, b) {
    const rows = Object.entries(b.weights).sort((a, b2) => b2[1] - a[1])
      .map(([s, w]) => `<div class="wrow"><span>${s} <small style="color:var(--dim)">${navOf[s] ? navOf[s].name : ""}</small></span><b>${(w * 100).toFixed(1)}%</b></div>
        <div class="bar"><i style="width:${(w * 100).toFixed(1)}%"></i></div>`).join("");
    const share = location.origin + location.pathname + "#basket=" +
      encodeURIComponent(name) + ":" + Object.entries(b.weights)
        .map(([s, w]) => s + "@" + (w * 100).toFixed(1)).join(",");
    return `<div class="card"><h3>${name}</h3><p>${b.idea}${b.fallback ? " (Momentum history is still warming up — showing the most-adopted five for now.)" : ""}</p>
      ${rows}<p class="mono">SHA-256 ${b.digest_sha256.slice(0, 16)}…</p>
      <button data-share="${share}">Copy share link</button></div>`;
  }

  $("#baskets").innerHTML = Object.entries(D.baskets)
    .map(([n, b]) => basketCard(n, b)).join("");
  document.querySelectorAll("[data-share]").forEach(btn =>
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(btn.dataset.share);
      btn.textContent = "Copied ✓";
      setTimeout(() => btn.textContent = "Copy share link", 1500);
    }));

  // Shared-basket view (from URL hash)
  if (location.hash.startsWith("#basket=")) {
    try {
      const raw = decodeURIComponent(location.hash.slice(8));
      const [name, rest] = [raw.slice(0, raw.indexOf(":")), raw.slice(raw.indexOf(":") + 1)];
      const parts = rest.split(",").map(p => {
        const [s, w] = p.split("@"); return `<div class="wrow"><span>${s}</span><b>${w}%</b></div>`;
      }).join("");
      $("#shared").innerHTML = `<div class="panel shared-note"><h3>📬 Shared basket: ${name}</h3>
        ${parts}<p style="color:var(--dim)">Shared from StockPilot — live data below. Research only, not financial advice.</p></div>`;
    } catch (e) { /* ignore malformed hash */ }
  }

  // Paper portfolio + sparkline
  const pf = D.portfolio;
  const marks = pf.marks || [];
  let spark = "";
  if (marks.length > 1) {
    const vals = marks.map(m => m.value);
    const min = Math.min(...vals), max = Math.max(...vals), span = (max - min) || 1;
    const pts = vals.map((v, i) =>
      `${(i / (vals.length - 1)) * 100},${58 - ((v - min) / span) * 52}`).join(" ");
    spark = `<svg class="spark" viewBox="0 0 100 64" preserveAspectRatio="none">
      <polyline points="${pts}" fill="none" stroke="#4d7cff" stroke-width="1.6"/></svg>`;
  }
  $("#portfolio").innerHTML =
    `<p>Started ${new Date(pf.started_at).toUTCString()} with <b>${fmt$(pf.start_value)}</b> in the
     <b>${pf.basket}</b> (buy-and-hold, marked to Chainlink NAV every agent run).
     Now worth <b>${fmt$(pf.value)}</b> — ${fmtPct(pf.pnl_pct)}.</p>${spark}
     <p class="mono">Holdings: ${Object.entries(pf.holdings)
       .map(([s, sh]) => `${s} × ${sh.toFixed(4)}`).join(" · ")}</p>`;

  // Token table
  const tbody = $("#tokens tbody");
  function render(filter) {
    tbody.innerHTML = D.tokens
      .filter(t => !filter || (t.symbol + " " + t.name).toLowerCase().includes(filter))
      .map(t => `<tr>
        <td><b>${t.symbol}</b> <span style="color:var(--dim)">${t.name}</span></td>
        <td>${fmt$(t.nav)}</td>
        <td>${t.supply.toLocaleString("en-US", { maximumFractionDigits: 2 })}</td>
        <td>${fmt$(t.mkt_value)}</td>
        <td>${fmtPct(t.momentum)}</td>
        <td><a href="https://basescan.org/token/${t.contract}" target="_blank" rel="noopener">${t.contract.slice(0, 8)}…</a></td>
      </tr>`).join("");
  }
  render("");
  $("#filter").addEventListener("input", (e) => render(e.target.value.toLowerCase()));

  const mb = D.baskets["Momentum Basket"];
  if (mb) $("#anchor").textContent =
    `publishBasket(0x${mb.digest_sha256}, "Momentum Basket", "<dashboard share link>")`;
})();
