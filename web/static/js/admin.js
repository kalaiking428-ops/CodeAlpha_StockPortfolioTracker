const adminAlert = document.getElementById("adminAlert");
const tabBtns = document.querySelectorAll("[data-admtab]");
const sections = {
  market: document.getElementById("admTabMarket"),
  holdings: document.getElementById("admTabHoldings"),
  users: document.getElementById("admTabUsers"),
  audit: document.getElementById("admTabAudit"),
};

function showAlert(msg, isError = true) {
  adminAlert.textContent = msg;
  adminAlert.className = `alert ${isError ? "alert-error" : "alert-success"}`;
}

document.getElementById("logoutBtn").onclick = async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
};

tabBtns.forEach((b) => {
  b.onclick = () => {
    tabBtns.forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    Object.entries(sections).forEach(([k, el]) => el.classList.toggle("hidden", k !== b.dataset.admtab));
    adminAlert.classList.add("hidden");
  };
});

async function loadOverview() {
  const res = await fetch("/api/admin/overview");
  if (!res.ok) return;
  const data = await res.json();
  const s = data.stats;
  document.getElementById("admUsersCount").textContent = s.total_users;
  document.getElementById("admActiveUsers").textContent = `${s.active_users} active`;
  document.getElementById("admAum").textContent = `$${Number(s.total_aum).toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
  document.getElementById("admHoldingsCount").textContent = `${s.total_holdings} positions`;
  document.getElementById("admTickersCount").textContent = s.total_tickers;

  const tb = document.getElementById("tickersBody");
  tb.innerHTML = "";
  (data.tickers || []).forEach((t) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${t.ticker}</strong></td>
      <td>${t.company_name}</td>
      <td class="muted">${t.sector}</td>
      <td><input class="input" type="number" step="0.01" min="0.01" id="p_${t.ticker}" value="${t.current_price}" style="width:110px;padding:5px 8px;"/></td>
      <td><button class="btn btn-sm btn-primary" data-saveprice="${t.ticker}">Save</button></td>
    `;
    tb.appendChild(tr);
  });
  tb.querySelectorAll("[data-saveprice]").forEach((btn) => {
    btn.onclick = async () => {
      const sym = btn.dataset.saveprice;
      const val = Number(document.getElementById(`p_${sym}`).value);
      const r = await fetch(`/api/admin/tickers/${sym}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ current_price: val }) });
      if (r.ok) { showAlert(`Updated ${sym} to $${val.toFixed(2)}.`, false); loadOverview(); }
    };
  });

  const hb = document.getElementById("admHoldingsBody");
  hb.innerHTML = "";
  (data.holdings || []).forEach((h) => {
    const mv = (Number(h.quantity) * Number(h.current_price)).toFixed(2);
    hb.innerHTML += `<tr><td>#${h.id}</td><td><strong>${h.username}</strong></td><td>${h.ticker}</td><td>${h.quantity}</td><td>$${Number(h.avg_buy_price).toFixed(2)}</td><td>$${Number(h.current_price).toFixed(2)}</td><td><strong>$${mv}</strong></td><td class="muted">${h.updated_at}</td></tr>`;
  });

  const ub = document.getElementById("admUsersBody");
  ub.innerHTML = "";
  (data.users || []).forEach((u) => {
    const active = Boolean(u.is_active);
    const nextRole = u.role === "admin" ? "user" : "admin";
    const tr = document.createElement("tr");
    tr.innerHTML = `<td><strong>${u.username}</strong></td><td>${u.full_name}</td><td><span class="role-badge ${u.role}">${u.role}</span></td><td><span class="status-pill ${active ? "active" : "inactive"}">${active ? "Active" : "Disabled"}</span></td><td style="display:flex;gap:6px;"><button class="btn btn-sm" data-act="${u.id}" data-next="${!active}">${active ? "Disable" : "Enable"}</button><button class="btn btn-sm" data-role="${u.id}" data-next="${nextRole}">Make ${nextRole}</button><button class="btn btn-sm btn-danger" data-delu="${u.id}">Delete</button></td>`;
    ub.appendChild(tr);
  });
  ub.querySelectorAll("[data-act]").forEach((b) => { b.onclick = async () => { const r = await fetch(`/api/admin/users/${b.dataset.act}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ is_active: b.dataset.next === "true" }) }); if (!r.ok) showAlert((await r.json()).detail); else loadOverview(); }; });
  ub.querySelectorAll("[data-role]").forEach((b) => { b.onclick = async () => { const r = await fetch(`/api/admin/users/${b.dataset.role}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ role: b.dataset.next }) }); if (!r.ok) showAlert((await r.json()).detail); else loadOverview(); }; });
  ub.querySelectorAll("[data-delu]").forEach((b) => { b.onclick = async () => { const r = await fetch(`/api/admin/users/${b.dataset.delu}`, { method: "DELETE" }); if (!r.ok) showAlert((await r.json()).detail); else loadOverview(); }; });

  const ab = document.getElementById("admAuditBody");
  ab.innerHTML = "";
  (data.audit_logs || []).forEach((a) => { ab.innerHTML += `<tr><td>#${a.id}</td><td><strong>${a.actor}</strong></td><td><span class="role-badge user">${a.action}</span></td><td>${a.details}</td><td class="muted">${a.created_at}</td></tr>`; });
}

document.getElementById("addTickerForm").onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/admin/tickers", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ ticker: document.getElementById("newTicker").value, company_name: document.getElementById("newCompany").value, sector: document.getElementById("newSector").value, current_price: Number(document.getElementById("newPrice").value) }) });
  const d = await r.json();
  if (!r.ok) showAlert(d.detail || "Failed"); else { showAlert(`Added ${d.ticker}.`, false); e.target.reset(); loadOverview(); }
};

document.getElementById("adminCreateUserForm").onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/admin/users", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ full_name: document.getElementById("newFullName").value, username: document.getElementById("newUsername").value, email: document.getElementById("newEmail").value, password: document.getElementById("newPassword").value, role: document.getElementById("newRole").value }) });
  const d = await r.json();
  if (!r.ok) showAlert(d.detail || "Failed"); else { showAlert(`Created '${d.user.username}'.`, false); e.target.reset(); loadOverview(); }
};

loadOverview();
