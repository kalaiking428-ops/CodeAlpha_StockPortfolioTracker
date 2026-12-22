const portAlert = document.getElementById("portAlert");
const tickerSelect = document.getElementById("tickerSelect");
const buyPriceInput = document.getElementById("buyPriceInput");

let tickersCache = [];

function showAlert(msg) { portAlert.textContent = msg; portAlert.classList.remove("hidden"); }
function hideAlert() { portAlert.classList.add("hidden"); }

document.getElementById("logoutBtn").onclick = async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
};

async function loadPortfolio() {
  const res = await fetch("/api/portfolio");
  if (!res.ok) return;
  const data = await res.json();
  tickersCache = data.tickers || [];
  const s = data.summary;

  if (!tickerSelect.options.length) {
    tickersCache.forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t.ticker;
      opt.textContent = `${t.ticker} — ${t.company_name} ($${Number(t.current_price).toFixed(2)})`;
      tickerSelect.appendChild(opt);
    });
    if (tickersCache.length) buyPriceInput.placeholder = tickersCache[0].current_price;
  }

  document.getElementById("kpiTotalVal").textContent = `$${s.total_value.toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
  document.getElementById("kpiCostVal").textContent = `$${s.total_cost.toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
  const pnlSign = s.total_pnl >= 0 ? "+" : "";
  document.getElementById("kpiPnlVal").textContent = `${pnlSign}$${s.total_pnl.toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
  document.getElementById("kpiPnlVal").style.color = s.total_pnl >= 0 ? "#34d399" : "#f87171";
  document.getElementById("kpiPnlPct").textContent = `${pnlSign}${s.total_pnl_pct}% return`;
  document.getElementById("kpiPositions").textContent = s.positions;

  const alloc = document.getElementById("allocBars");
  alloc.innerHTML = "";
  if (!s.holdings.length) {
    alloc.textContent = "Add a stock holding to view portfolio allocation.";
  } else {
    s.holdings.forEach((h) => {
      alloc.innerHTML += `
        <div class="alloc-row">
          <strong>${h.ticker}</strong>
          <div class="alloc-track"><div class="alloc-fill" style="width: ${h.allocation_pct}%;"></div></div>
          <span style="text-align:right;">${h.allocation_pct}%</span>
        </div>
      `;
    });
  }

  const tbody = document.getElementById("holdingsBody");
  tbody.innerHTML = "";
  if (!s.holdings.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="muted" style="text-align:center;">No holdings yet.</td></tr>';
    return;
  }
  s.holdings.forEach((h) => {
    const pSign = h.pnl >= 0 ? "+" : "";
    const pColor = h.pnl >= 0 ? "#34d399" : "#f87171";
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${h.ticker}</strong><div class="muted">${h.company_name}</div></td>
      <td>${h.quantity}</td>
      <td>$${Number(h.avg_buy_price).toFixed(2)}</td>
      <td>$${Number(h.current_price).toFixed(2)}</td>
      <td><strong>$${Number(h.market_value).toFixed(2)}</strong></td>
      <td style="color:${pColor}; font-weight:600;">${pSign}$${Number(h.pnl).toFixed(2)} (${pSign}${h.pnl_pct}%)</td>
      <td>${h.allocation_pct}%</td>
      <td><button class="btn btn-sm btn-danger" data-del="${h.id}">Remove</button></td>
    `;
    tbody.appendChild(tr);
  });
  tbody.querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => { await fetch(`/api/portfolio/holdings/${b.dataset.del}`, { method: "DELETE" }); loadPortfolio(); };
  });
}

tickerSelect.onchange = () => {
  const found = tickersCache.find((t) => t.ticker === tickerSelect.value);
  if (found) buyPriceInput.placeholder = found.current_price;
};

document.getElementById("holdingForm").onsubmit = async (e) => {
  e.preventDefault();
  hideAlert();
  const payload = {
    ticker: tickerSelect.value,
    quantity: Number(document.getElementById("qtyInput").value),
    notes: document.getElementById("notesInput").value,
  };
  if (buyPriceInput.value) payload.avg_buy_price = Number(buyPriceInput.value);
  const res = await fetch("/api/portfolio/holdings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const d = await res.json();
  if (!res.ok) showAlert(d.detail || "Could not save position.");
  else { buyPriceInput.value = ""; document.getElementById("notesInput").value = ""; loadPortfolio(); }
};

loadPortfolio();
