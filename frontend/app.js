const toastEl = document.getElementById("toast");
let cachedCustomers = [];
let cachedAccounts = [];

function showToast(msg, isError = false) {
  toastEl.textContent = msg;
  toastEl.classList.remove("hidden", "error");
  if (isError) toastEl.classList.add("error");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 5000);
}

async function apiGet(url) {
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Operation failed");
  return data;
}

function fmtMoney(val) {
  return "₹" + Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtCompact(val) {
  const n = Number(val || 0);
  if (n >= 100000) return "₹" + (n / 100000).toFixed(1) + "L";
  if (n >= 1000) return "₹" + (n / 1000).toFixed(1) + "k";
  return "₹" + Math.round(n);
}

const VIEW_META = {
  overview: [
    "Branch Overview & Financial Intelligence",
    "Step 1: Register Customer → Step 2: Open Branch-Prefixed Account / FD / MF → Step 3: Transact via ATM, Cheque or NEFT"
  ],
  customers: [
    "Step 1: Customer Directory & KYC Management",
    "Register customers first so every account, FD, ATM card, and cheque book links to their CIF & Name"
  ],
  products: [
    "Step 2: Branch-Prefixed Accounts, FD & Mutual Funds",
    "Open accounts with matching branch prefix and preview exact interest & maturity returns"
  ],
  search: [
    "Step 3: Search Account & Inspect ATM Card / Cheque Book",
    "Search by Account Number, Customer Name, or CIF ID to view registered ATM PIN, Cheque Range, and FD Returns"
  ],
  transactions: [
    "Step 4: Deposit, ATM/Cheque Withdrawal & Fund Transfer",
    "Withdrawals verify registered ATM Card + 4-digit PIN or issued Cheque Leaf numbers"
  ],
  fraud: [
    "Risk & Suspicious Activity Monitor",
    "Automated rule engine + NumPy 3-standard-deviation outlier detection"
  ],
  reports: [
    "Market Rates & Financial Reports",
    "Ethical public FX/gold rate extraction and CSV, TXT, PDF & chart exports"
  ]
};

function switchTab(tabId) {
  document.querySelectorAll(".rail-link").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `tab-${tabId}`);
  });
  if (VIEW_META[tabId]) {
    document.getElementById("viewTitle").textContent = VIEW_META[tabId][0];
    document.getElementById("viewSubtitle").textContent = VIEW_META[tabId][1];
  }
}

document.querySelectorAll(".rail-link").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.querySelectorAll("[data-jump]").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.jump));
});

// Live Interest & Maturity Calculator
const productTypeSelect = document.getElementById("productTypeSelect");
const fdTenureSelect = document.getElementById("fdTenureSelect");
const initialDepositInput = document.getElementById("initialDepositInput");
const accountBranchSelect = document.getElementById("accountBranchSelect");
const customerSelectDropdown = document.getElementById("customerSelectDropdown");

customerSelectDropdown.addEventListener("change", () => {
  const selectedOpt = customerSelectDropdown.selectedOptions[0];
  if (selectedOpt && selectedOpt.dataset.branch) {
    accountBranchSelect.value = selectedOpt.dataset.branch;
  }
  updateReturnsPreview();
});

function refreshFundingAccountsDropdown() {
  const cid = customerSelectDropdown.value;
  const fundingSel = document.getElementById("fundingAccountSelect");
  const eligible = cachedAccounts.filter(
    (a) => a.customer_id === cid && (a.account_type === "Savings" || a.account_type === "Current") && a.status === "Active"
  );
  fundingSel.innerHTML =
    `<option value="">-- Auto-pick funded Savings / Current A/C --</option>` +
    eligible.map((a) =>
      `<option value="${a.account_number}">${a.account_type} ${a.account_number} (Bal: ${fmtMoney(a.balance)})</option>`
    ).join("");
}

function updateReturnsPreview() {
  const pType = productTypeSelect.value;
  document.getElementById("fdTenureField").style.display = pType === "FD" ? "flex" : "none";
  document.getElementById("mfSchemeField").style.display = pType === "MutualFund" ? "flex" : "none";
  document.getElementById("fundingSourceField").style.display = (pType === "FD" || pType === "MutualFund") ? "flex" : "none";
  refreshFundingAccountsDropdown();

  const branch = accountBranchSelect.value || "0402";
  const prodCodeMap = { Savings: "10", Current: "20", FD: "30", MutualFund: "40" };
  document.getElementById("prevPrefix").textContent = `${branch}${prodCodeMap[pType] || "10"}XXXXXXXX`;

  const principal = Math.max(0, parseFloat(initialDepositInput.value) || 0);
  let rate = 0;
  let interest = 0;
  let maturity = principal;

  if (pType === "Savings") {
    rate = 3.5;
    maturity = principal * Math.pow(1 + (rate / 100) / 4, 4);
    interest = maturity - principal;
  } else if (pType === "FD") {
    const months = parseInt(fdTenureSelect.value || "12", 10);
    const opt = fdTenureSelect.selectedOptions[0];
    rate = parseFloat(opt?.dataset?.rate || "7.10");
    const years = months / 12;
    maturity = principal * Math.pow(1 + (rate / 100) / 4, 4 * years);
    interest = maturity - principal;
  } else if (pType === "MutualFund") {
    rate = 12.4;
    maturity = principal * (1 + rate / 100);
    interest = maturity - principal;
  }

  document.getElementById("prevRate").textContent = pType === "MutualFund" ? `~${rate.toFixed(2)}% XIRR` : `${rate.toFixed(2)}% p.a.`;
  document.getElementById("prevInterest").textContent = fmtMoney(interest);
  document.getElementById("prevMaturity").textContent = fmtMoney(maturity);
}

[productTypeSelect, fdTenureSelect, initialDepositInput, accountBranchSelect].forEach((el) => {
  el.addEventListener("input", updateReturnsPreview);
  el.addEventListener("change", updateReturnsPreview);
});
updateReturnsPreview();

// Withdrawal channel toggle (ATM Card vs Cheque vs Slip)
const withdrawChannelSelect = document.getElementById("withdrawChannelSelect");
function updateWithdrawChannelUI() {
  const mode = withdrawChannelSelect.value;
  document.getElementById("atmFieldsGroup").classList.toggle("hidden", mode !== "ATM Card");
  document.getElementById("chequeFieldsGroup").classList.toggle("hidden", mode !== "Cheque");
}
withdrawChannelSelect.addEventListener("change", updateWithdrawChannelUI);
updateWithdrawChannelUI();

async function refreshAll() {
  try {
    // Pull the latest rows from Supabase before rendering dashboard data.
    // The backend refreshes its cache from the database on this endpoint.
    await apiGet("/api/refresh");
    const overview = await apiGet("/api/overview");

    document.getElementById("kpiCustomers").textContent = overview.customers_count;
    document.getElementById("kpiAccounts").textContent = overview.accounts_count;
    document.getElementById("kpiTxCount").textContent = overview.transactions_count;
    document.getElementById("kpiBalance").textContent = fmtMoney(overview.total_balance);
    document.getElementById("kpiFlagged").textContent = overview.flagged_count;

    const pb = overview.product_balances || {};
    document.getElementById("balSavings").textContent = fmtMoney(pb.Savings || 0);
    document.getElementById("balCurrent").textContent = fmtMoney(pb.Current || 0);
    document.getElementById("balFD").textContent = fmtMoney(pb.FD || 0);
    document.getElementById("balMF").textContent = fmtMoney(pb.MutualFund || 0);

    document.getElementById("queueInfo").textContent =
      `${overview.queue_size} queued (FIFO) · ${overview.stack_size} on stack (LIFO)`;

    await Promise.all([
      loadAnalysis(),
      loadCustomersAndAccounts(),
      loadTransactions(),
      loadStack(),
      loadFraud(),
      loadRates(),
    ]);
  } catch (err) {
    showToast(err.message, true);
  }
}

function renderSvgBreakdownFallback(data, period) {
  const wrap = document.getElementById("svgBreakdownFallback");
  if (!wrap) return;
  const rawStats = data.period_stats || [];
  const stats = period === "daily" && rawStats.length > 20 ? rawStats.slice(-20) : rawStats;
  const types = data.type_comparison || [];
  const topAcc = (data.top_accounts || []).slice(0, 5);
  const pLabel = { daily: "Daily", monthly: "Monthly", yearly: "Yearly" }[period] || "Monthly";
  const scopeLabel = data.scope_label || "All-Time";

  const makeVBarSvg = (title, items, colorFn) => {
    const W = 380, H = 250, padL = 56, padR = 14, padT = 32, padB = 56;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxV = Math.max(...items.map((x) => Number(x.val) || 0), 1);
    const gridLines = [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const y = padT + plotH * (1 - f);
      const lbl = Math.round(maxV * f).toLocaleString("en-IN");
      return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3"/>` +
             `<text x="${padL - 6}" y="${y + 3}" text-anchor="end" font-size="9" fill="#64748b">${lbl}</text>`;
    }).join("");
    const bw = items.length ? Math.min(44, (plotW / items.length) * 0.65) : 20;
    const step = items.length ? plotW / items.length : plotW;
    const labelStride = Math.max(1, Math.ceil(items.length / 6));
    const bars = items.map((it, i) => {
      const h = (Number(it.val) / maxV) * plotH;
      const x = padL + i * step + (step - bw) / 2;
      const y = padT + plotH - h;
      const lx = padL + i * step + step / 2;
      const showLbl = (i % labelStride === 0) || (i === items.length - 1 && items.length <= 12);
      const lblTag = showLbl
        ? `<text x="${lx}" y="${padT + plotH + 14}" text-anchor="end" transform="rotate(-35 ${lx} ${padT + plotH + 14})" font-size="9" fill="#334155">${it.label}</text>`
        : "";
      return `<rect x="${x}" y="${y}" width="${bw}" height="${Math.max(h, 1)}" rx="2" fill="${colorFn(it, i)}"><title>${it.label}: ${fmtMoney(it.val)}</title></rect>` + lblTag;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;background:#fff;">` +
      `<text x="${W / 2}" y="18" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">${title}</text>` +
      gridLines +
      `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#334155"/>` +
      `<line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="#334155"/>` +
      bars + `</svg>`;
  };

  const makeHBarSvg = (title, items) => {
    const W = 380, H = 250, padL = 114, padR = 20, padT = 32, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxV = Math.max(...items.map((x) => Number(x.val) || 0), 1);
    const grid = [0, 0.5, 1].map((f) => {
      const x = padL + plotW * f;
      const lbl = Math.round(maxV * f).toLocaleString("en-IN");
      return `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + plotH}" stroke="#e2e8f0" stroke-dasharray="3,3"/>` +
             `<text x="${x}" y="${padT + plotH + 16}" text-anchor="middle" font-size="9" fill="#64748b">${lbl}</text>`;
    }).join("");
    const step = items.length ? plotH / items.length : plotH;
    const bh = Math.min(24, step * 0.6);
    const bars = items.map((it, i) => {
      const w = (Number(it.val) / maxV) * plotW;
      const y = padT + i * step + (step - bh) / 2;
      return `<rect x="${padL}" y="${y}" width="${Math.max(w, 2)}" height="${bh}" rx="2" fill="#7c3aed"><title>${it.label}: ${fmtMoney(it.val)}</title></rect>` +
             `<text x="${padL - 6}" y="${y + bh / 2 + 3}" text-anchor="end" font-size="8.5" fill="#334155">${it.label}</text>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;background:#fff;">` +
      `<text x="${W / 2}" y="18" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">${title}</text>` +
      grid +
      `<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#334155"/>` +
      `<line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="#334155"/>` +
      bars + `</svg>`;
  };

  const typeColorMap = { Deposit: "#10b981", Withdrawal: "#f43f5e", Transfer: "#3b82f6" };
  const dailyTitle = period === "daily" && rawStats.length > 20 ? `${pLabel} Volume (Recent Days)` : `${pLabel} Volume`;
  const svg1 = makeVBarSvg(dailyTitle, stats.map((s) => ({ label: s.period, val: s.total })), () => "#2563eb");
  const svg2 = makeVBarSvg(`Type Comparison (${scopeLabel})`, types.map((t) => ({ label: t.tx_type, val: t.total_amount })), (it) => typeColorMap[it.label] || "#64748b");
  const svg3 = makeHBarSvg(`Top 5 Accounts (${scopeLabel})`, topAcc.map((a) => ({ label: a.account_number, val: a.total_volume })));

  wrap.innerHTML = `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;">${svg1}${svg2}${svg3}</div>`;
  wrap.classList.remove("hidden");
}

async function loadAnalysis() {
  const period = document.getElementById("periodSelect").value;
  const data = await apiGet(`/api/analysis?period=${encodeURIComponent(period)}`);

  const nk = data.numpy_kpis || {};
  document.getElementById("npTotal").textContent = fmtMoney(nk.total_volume || 0);
  document.getElementById("npMean").textContent = fmtMoney(nk.mean_amount || 0);
  document.getElementById("npMedian").textContent = fmtMoney(nk.median_amount || 0);
  document.getElementById("npStd").textContent = fmtMoney(nk.std_amount || 0);
  document.getElementById("npMax").textContent = fmtMoney(nk.max_amount || 0);
  document.getElementById("npP95").textContent = fmtMoney(nk.p95_amount || 0);

  const mplImg = document.getElementById("mplBreakdownImg");
  const svgWrap = document.getElementById("svgBreakdownFallback");
  if (mplImg) {
    mplImg.onerror = () => {
      mplImg.classList.add("hidden");
      renderSvgBreakdownFallback(data, period);
    };
    mplImg.onload = () => {
      mplImg.classList.remove("hidden");
      if (svgWrap) svgWrap.classList.add("hidden");
    };
    mplImg.src = `/api/analysis/chart?period=${encodeURIComponent(period)}&t=${Date.now()}`;
  }

  const chartEl = document.getElementById("barChart");
  chartEl.innerHTML = "";
  const stats = data.period_stats || [];
  if (!stats.length) {
    chartEl.innerHTML = `<p class="card-sub">Connected to Supabase. Register a customer and open an account to view live charts.</p>`;
  } else {
    const maxTotal = Math.max(...stats.map((s) => Number(s.total)), 1);
    stats.forEach((s) => {
      const pct = Math.max(8, Math.round((Number(s.total) / maxTotal) * 100));
      const col = document.createElement("div");
      col.className = "bar-col";
      col.innerHTML = `
        <span class="bar-val">${fmtCompact(s.total)}</span>
        <div class="bar-stick" style="height:${pct}%" title="${s.period}: ${fmtMoney(s.total)}"></div>
        <span class="bar-lbl">${s.period}</span>
      `;
      chartEl.appendChild(col);
    });
  }

  document.querySelector("#periodStatsTable tbody").innerHTML = stats
    .map((s) => `
      <tr>
        <td><code>${s.period}</code></td>
        <td class="num">${s.count}</td>
        <td class="num">${fmtMoney(s.total)}</td>
        <td class="num">${fmtMoney(s.average)}</td>
        <td class="num">${fmtMoney(s.max)}</td>
        <td class="num">${fmtMoney(s.min)}</td>
      </tr>
    `)
    .join("");

  document.querySelector("#typeCompTable tbody").innerHTML = (data.type_comparison || [])
    .map((t) => `
      <tr>
        <td><strong>${t.tx_type}</strong></td>
        <td class="num">${t.count}</td>
        <td class="num">${fmtMoney(t.total_amount)}</td>
        <td class="num">${fmtMoney(t.average_amount)}</td>
      </tr>
    `)
    .join("");

  document.querySelector("#topAccTable tbody").innerHTML = (data.top_accounts || [])
    .map((a) => `
      <tr>
        <td><code>${a.account_number}</code></td>
        <td class="num">${a.tx_count}</td>
        <td class="num">${fmtMoney(a.total_volume)}</td>
      </tr>
    `)
    .join("");
}

function populateCustomerDropdown() {
  const prevVal = customerSelectDropdown.value;
  const hasCustomers = cachedCustomers.length > 0;

  document.getElementById("noCustomerGate").classList.toggle("hidden", hasCustomers);
  document.getElementById("accountCreationCard").style.opacity = hasCustomers ? "1" : "0.55";

  customerSelectDropdown.innerHTML = `<option value="">-- Select Registered Customer --</option>` +
    cachedCustomers.map((c) =>
      `<option value="${c.customer_id}" data-branch="${c.branch_code}">${c.name} (${c.customer_id} · Branch ${c.branch_code})</option>`
    ).join("");

  if (prevVal) customerSelectDropdown.value = prevVal;
}

function openAccountForCustomer(customerId, branchCode) {
  switchTab("products");
  customerSelectDropdown.value = customerId;
  if (branchCode) accountBranchSelect.value = branchCode;
  updateReturnsPreview();
}
window.openAccountForCustomer = openAccountForCustomer;

function renderCustomersTable(filterText = "") {
  const q = filterText.trim().toLowerCase();
  const filtered = q
    ? cachedCustomers.filter((c) =>
        c.customer_id.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.phone.includes(q) ||
        c.email.toLowerCase().includes(q)
      )
    : cachedCustomers;

  if (!filtered.length) {
    document.querySelector("#customersTable tbody").innerHTML =
      `<tr><td colspan="7" class="card-sub">No customers registered yet. Add a customer above first.</td></tr>`;
    return;
  }

  document.querySelector("#customersTable tbody").innerHTML = filtered
    .map((c) => {
      const accTags = (c.accounts || [])
        .map((a) => `<span class="pill pill-sav">${a.account_type}: ${a.account_number}</span>`)
        .join(" ") || "<span class='card-sub'>No accounts yet</span>";
      return `
        <tr>
          <td><code>${c.customer_id}</code></td>
          <td><strong>${c.name}</strong><br><span class="card-sub">${c.address}</span></td>
          <td><code>Branch ${c.branch_code}</code></td>
          <td><code>${c.phone}</code><br><span class="card-sub">${c.email}</span></td>
          <td>${accTags}</td>
          <td class="num"><strong>${fmtMoney(c.total_holdings)}</strong></td>
          <td class="btn-row">
            <button class="btn btn-outline btn-sm" onclick="openAccountForCustomer('${c.customer_id}', '${c.branch_code}')">+ Open A/C</button>
            <button class="btn btn-outline btn-sm" onclick="openEditCustomerModal('${c.customer_id}')">Edit</button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderAccountsTable(productFilter = "ALL") {
  const filtered = productFilter === "ALL"
    ? cachedAccounts
    : cachedAccounts.filter((a) => a.account_type === productFilter);

  if (!filtered.length) {
    document.querySelector("#accountsTable tbody").innerHTML =
      `<tr><td colspan="8" class="card-sub">No accounts found. Register a customer first, then open an account above.</td></tr>`;
    return;
  }

  const badgeMap = { Savings: "pill-sav", Current: "pill-cur", FD: "pill-fd", MutualFund: "pill-mf" };

  document.querySelector("#accountsTable tbody").innerHTML = filtered
    .map((a) => {
      let metaLine = `${a.interest_rate}% p.a.`;
      if (a.account_type === "FD") metaLine = `${a.tenure_months}m @ ${a.interest_rate}% · Matures ${a.maturity_date}`;
      if (a.account_type === "MutualFund") metaLine = `${a.scheme_name} (~${a.interest_rate}% XIRR)`;
      if (a.account_type === "Savings") metaLine = `3.50% p.a. (1Y Est.) · ATM ..${(a.atm_card_number || "").slice(-4)}`;
      if (a.account_type === "Current") metaLine = `0% Business A/C · CHQ ${a.cheque_start_no}-${a.cheque_end_no}`;
      const nextStatus = a.status === "Active" ? "Frozen" : "Active";
      const statusPill = a.status === "Active" ? "pill-ok" : "pill-flag";

      return `
        <tr>
          <td><code>${a.account_number}</code><br><span class="card-sub">IFSC: ${a.ifsc_code}</span></td>
          <td><strong>${a.customer_name}</strong><br><code>${a.customer_id}</code></td>
          <td><span class="pill ${badgeMap[a.account_type] || "pill-sav"}">${a.account_type}</span></td>
          <td class="num"><strong>${fmtMoney(a.balance)}</strong></td>
          <td class="num text-emerald"><strong>+${fmtMoney(a.interest_earned)}</strong></td>
          <td class="num"><strong>${fmtMoney(a.maturity_amount)}</strong></td>
          <td><span class="card-sub">${metaLine}</span></td>
          <td>
            <span class="pill ${statusPill}">${a.status}</span>
            <button class="btn btn-outline btn-sm" style="margin-left:4px;" onclick="toggleAccountStatus('${a.account_number}', '${nextStatus}')">${nextStatus === "Frozen" ? "Freeze" : "Activate"}</button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderSearchAccountCards(accountsList) {
  const container = document.getElementById("searchCardsGrid");
  if (!accountsList.length) {
    container.innerHTML = `<p class="card-sub">No matching accounts found.</p>`;
    return;
  }

  container.innerHTML = accountsList.map((a) => {
    const hasInstruments = a.account_type === "Savings" || a.account_type === "Current";
    const instrumentBlock = hasInstruments
      ? `
        <div><span>Registered ATM Card</span><code>${a.atm_card_number}</code></div>
        <div><span>ATM PIN (For Testing)</span><code>${a.atm_pin}</code></div>
        <div><span>Cheque Book Range</span><code>${a.cheque_start_no} – ${a.cheque_end_no}</code></div>
        <div><span>Cleared Cheques</span><code>${(a.used_cheques || []).length ? a.used_cheques.join(", ") : "None yet"}</code></div>
      `
      : `
        <div><span>Interest / Return Rate</span><strong>${a.interest_rate}% p.a.</strong></div>
        <div><span>Interest / Gain</span><strong class="text-emerald">+${fmtMoney(a.interest_earned)}</strong></div>
        <div><span>Maturity Value</span><strong>${fmtMoney(a.maturity_amount)}</strong></div>
        <div><span>Maturity Date</span><code>${a.maturity_date || "-"}</code></div>
      `;

    return `
      <div class="acc-detail-card">
        <div class="acc-card-top">
          <div>
            <strong>${a.customer_name}</strong> <span class="card-sub">(${a.customer_id})</span>
            <div><code>A/C: ${a.account_number}</code> · <code>IFSC: ${a.ifsc_code}</code></div>
          </div>
          <span class="pill pill-ok">${a.account_type}</span>
        </div>
        <div class="acc-card-grid">
          <div><span>Current Balance</span><strong>${fmtMoney(a.balance)}</strong></div>
          <div><span>Branch Code</span><code>${a.branch_code} (Prefix ${a.branch_code}...)</code></div>
          ${instrumentBlock}
        </div>
      </div>
    `;
  }).join("");
}

async function loadCustomersAndAccounts() {
  const [{ customers }, { accounts }] = await Promise.all([
    apiGet("/api/customers"),
    apiGet("/api/accounts"),
  ]);
  cachedCustomers = customers;
  cachedAccounts = accounts;
  populateCustomerDropdown();
  renderCustomersTable(document.getElementById("customerSearchInput").value);
  renderAccountsTable(document.getElementById("productFilterSelect").value);
  renderSearchAccountCards(cachedAccounts);
}

async function loadTransactions(accountFilter = "") {
  const url = accountFilter
    ? `/api/transactions?account=${encodeURIComponent(accountFilter)}`
    : "/api/transactions";
  const { transactions } = await apiGet(url);

  if (!transactions.length) {
    document.querySelector("#transactionsTable tbody").innerHTML =
      `<tr><td colspan="7" class="card-sub">No transactions recorded yet.</td></tr>`;
    return;
  }

  document.querySelector("#transactionsTable tbody").innerHTML = transactions
    .map((t) => {
      const badge = t.status === "Flagged"
        ? `<span class="pill pill-flag">Flagged</span>`
        : `<span class="pill pill-ok">${t.status}</span>`;
      const modeTag = t.instrument_number ? `${t.channel} (${t.instrument_number})` : t.channel;
      return `
        <tr>
          <td><code>${t.reference_id}</code></td>
          <td><code>${t.timestamp.replace("T", " ")}</code></td>
          <td><strong>${t.tx_type}</strong><br><span class="card-sub">${modeTag}</span></td>
          <td>${t.account_holder_name || "-"}</td>
          <td class="num">${fmtMoney(t.amount)}</td>
          <td>${t.source_account ? `<code>${t.source_account}</code>` : "—"} &rarr; ${t.destination_account ? `<code>${t.destination_account}</code>` : "—"}</td>
          <td>${badge}</td>
        </tr>
      `;
    })
    .join("");
}

async function loadStack() {
  const { stack, queue } = await apiGet("/api/stack");
  document.querySelector("#stackTable tbody").innerHTML = stack
    .slice(0, 6)
    .map((t) => {
      const badge = t.status === "Flagged"
        ? `<span class="pill pill-flag">Flagged</span>`
        : `<span class="pill pill-ok">${t.status}</span>`;
      return `
        <tr>
          <td><code>${t.reference_id}</code></td>
          <td>${t.tx_type} (${t.channel})</td>
          <td class="num">${fmtMoney(t.amount)}</td>
          <td>${badge}</td>
        </tr>
      `;
    })
    .join("");

  const qBody = document.querySelector("#pendingQueueTable tbody");
  if (qBody) {
    if (!queue || !queue.length) {
      qBody.innerHTML = `<tr><td colspan="4" class="card-sub">Pending FIFO queue is empty.</td></tr>`;
    } else {
      qBody.innerHTML = queue
        .map((q) => `
          <tr>
            <td><code>${q.reference_id}</code></td>
            <td><strong>${q.tx_type}</strong></td>
            <td class="num">${fmtMoney(q.amount)}</td>
            <td><code>${q.source_account || "—"}</code> &rarr; <code>${q.destination_account || "—"}</code></td>
          </tr>
        `)
        .join("");
    }
  }
}

async function loadFraud() {
  const { flagged } = await apiGet("/api/fraud");
  if (!flagged.length) {
    document.querySelector("#fraudTable tbody").innerHTML =
      `<tr><td colspan="6" class="card-sub">No suspicious transactions flagged.</td></tr>`;
    return;
  }
  document.querySelector("#fraudTable tbody").innerHTML = flagged
    .map((f) => `
      <tr>
        <td><code>${f.reference_id}</code></td>
        <td><code>${f.timestamp.replace("T", " ")}</code></td>
        <td><strong>${f.tx_type}</strong></td>
        <td class="num">${fmtMoney(f.amount)}</td>
        <td><code>${f.source_account}</code> &rarr; <code>${f.destination_account}</code></td>
        <td><span class="pill pill-flag">${f.reasons.join(" · ")}</span></td>
      </tr>
    `)
    .join("");
}

// Event Listeners
document.getElementById("periodSelect").addEventListener("change", loadAnalysis);
document.getElementById("customerSearchInput").addEventListener("input", (e) => renderCustomersTable(e.target.value));
document.getElementById("productFilterSelect").addEventListener("change", (e) => renderAccountsTable(e.target.value));

document.getElementById("runAccountSearchBtn").addEventListener("click", async () => {
  try {
    const q = document.getElementById("accountSearchQuery").value.trim();
    const { accounts } = await apiGet(`/api/accounts?q=${encodeURIComponent(q)}`);
    renderSearchAccountCards(accounts);
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("clearAccountSearchBtn").addEventListener("click", () => {
  document.getElementById("accountSearchQuery").value = "";
  renderSearchAccountCards(cachedAccounts);
});

document.getElementById("createCustomerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/customers", body);
    showToast(res.message);
    e.target.reset();
    await refreshAll();
    // Auto-select new customer on Step 2
    customerSelectDropdown.value = res.customer.customer_id;
    accountBranchSelect.value = res.customer.branch_code;
    updateReturnsPreview();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("verifiedDeleteForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/customers/delete", body);
    showToast(res.message);
    e.target.reset();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("closeSingleAccBtn").addEventListener("click", async () => {
  const customer_name = document.getElementById("delCustNameInput").value.trim();
  const account_number = document.getElementById("delAccNumInput").value.trim();
  if (!customer_name || !account_number) {
    return showToast("Enter both Customer Name and Account Number.", true);
  }
  try {
    const res = await apiPost("/api/accounts/close", { customer_name, account_number });
    showToast(res.message);
    document.getElementById("verifiedDeleteForm").reset();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("openAccountForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const selectedCust = customerSelectDropdown.value;
    const selectedBranch = accountBranchSelect.value;
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/accounts", body);
    showToast(`${res.message} (A/C: ${res.account.account_number})`);
    document.getElementById("initialDepositInput").value = "";
    await refreshAll();
    if (selectedCust) customerSelectDropdown.value = selectedCust;
    if (selectedBranch) accountBranchSelect.value = selectedBranch;
    updateReturnsPreview();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("depositForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/transactions/deposit", body);
    showToast(res.message, res.transaction.status === "Flagged");
    e.target.reset();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("withdrawForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/transactions/withdraw", body);
    showToast(res.message, res.transaction.status === "Flagged");
    e.target.reset();
    updateWithdrawChannelUI();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("transferForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/transactions/transfer", body);
    showToast(res.message, res.transaction.status === "Flagged");
    e.target.reset();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("enqueueForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/queue/enqueue", body);
    showToast(res.message);
    e.target.reset();
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("processQueueBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/queue/process");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("undoStackBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/stack/undo");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("filterHistoryBtn").addEventListener("click", () => {
  const acc = document.getElementById("filterAccountInput").value.trim();
  loadTransactions(acc).catch((e) => showToast(e.message, true));
});

document.getElementById("resetHistoryBtn").addEventListener("click", () => {
  document.getElementById("filterAccountInput").value = "";
  loadTransactions().catch((e) => showToast(e.message, true));
});

function formatMarketRates(rates) {
  const eurRow = rates.find((x) => x.Pair && x.Pair.startsWith("EUR / INR"));
  const eurInr = eurRow ? parseFloat(String(eurRow.Rate).replace(/[₹,]/g, "")) : 89.32;

  return rates.map((r) => {
    let pair = r.Pair;
    let rate = String(r.Rate || "");
    if (pair === "EUR / JPY") {
      const jpyPerEur = parseFloat(rate.replace(/[₹,]/g, ""));
      if (jpyPerEur > 0 && eurInr > 0) {
        pair = "100 JPY / INR (Japanese Yen)";
        rate = fmtMoney((eurInr / jpyPerEur) * 100);
      }
    } else if (!rate.includes("₹") && !rate.includes("%")) {
      const num = parseFloat(rate.replace(/,/g, ""));
      if (!Number.isNaN(num)) rate = fmtMoney(num);
    }
    return { ...r, Pair: pair, Rate: rate };
  });
}

function renderMarketTicker(rates, mode) {
  const track = document.getElementById("marketTickerTrack");
  const source = document.getElementById("marketTickerSource");
  const firstGroup = document.createElement("div");
  firstGroup.className = "ticker-group";

  const addRateItems = (group, isDuplicate = false) => {
    if (isDuplicate) group.setAttribute("aria-hidden", "true");
    rates.forEach((rate) => {
      const item = document.createElement("span");
      item.className = "ticker-item";
      const pair = document.createElement("span");
      pair.className = "ticker-pair";
      pair.textContent = rate.Pair.startsWith("Gold")
        ? "Gold · 24K / 10g"
        : rate.Pair.startsWith("100 JPY")
          ? "100 JPY / INR"
          : rate.Pair.startsWith("RBI Repo")
            ? "RBI Repo Rate"
            : rate.Pair.split(" (")[0];
      const value = document.createElement("strong");
      value.className = "ticker-value";
      value.textContent = rate.Rate;
      const provider = document.createElement("small");
      provider.className = "ticker-provider";
      provider.textContent = rate.Source.includes("ECB")
        ? "ECB"
        : rate.Source.replace(/ Benchmark$/, "");
      item.append(pair, value, provider);
      group.append(item);
    });
  };

  addRateItems(firstGroup);
  const duplicateGroup = firstGroup.cloneNode(true);
  duplicateGroup.setAttribute("aria-hidden", "true");
  track.replaceChildren(firstGroup, duplicateGroup);
  source.textContent = mode.includes("Live Web") ? "ECB live · INR" : "Rates snapshot · INR";
}

async function loadRates() {
  try {
    const { rates, mode } = await apiGet("/api/rates");
    document.getElementById("ratesSourceNote").textContent = mode;
    const formatted = formatMarketRates(rates);
    renderMarketTicker(formatted, mode);

    document.querySelector("#ratesTable tbody").innerHTML = formatted
      .map((r) => `
        <tr>
          <td><strong>${r.Pair}</strong></td>
          <td class="num"><strong>${r.Rate}</strong></td>
          <td>${r.Source}</td>
          <td><code>${r.Updated}</code></td>
        </tr>
      `)
      .join("");
  } catch (err) {
    document.getElementById("ratesSourceNote").textContent = err.message;
    document.getElementById("marketTickerSource").textContent = "Rates unavailable";
  }
}

document.getElementById("marketTickerToggle").addEventListener("click", (event) => {
  const button = event.currentTarget;
  const paused = button.getAttribute("aria-pressed") !== "true";
  button.setAttribute("aria-pressed", String(paused));
  button.setAttribute("aria-label", paused ? "Resume rate ticker" : "Pause rate ticker");
  button.textContent = paused ? "▶" : "Ⅱ";
  document.querySelector(".market-ticker").classList.toggle("is-paused", paused);
});

document.getElementById("refreshRatesBtn").addEventListener("click", async () => {
  await loadRates();
  showToast("Market & FX rates updated.");
});

function renderExportResult(res) {
  document.getElementById("exportOutput").textContent = JSON.stringify(res.files, null, 2);
  const dlBox = document.getElementById("exportDownloads");
  const downloads = res.downloads || {};
  dlBox.innerHTML = Object.entries(downloads)
    .map(([k, url]) => `<a class="download-pill" href="${url}" target="_blank" download>Download ${k.toUpperCase()}</a>`)
    .join("");

  const chartImg = document.getElementById("exportChartPreview");
  const firstChart = downloads.period_chart || downloads.type_chart;
  if (firstChart) {
    chartImg.src = firstChart;
    chartImg.classList.remove("hidden");
  } else {
    chartImg.classList.add("hidden");
  }
}

document.getElementById("statementForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/reports/statement", body);
    renderExportResult(res);
    showToast(res.message);
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("exportSummaryBtn").addEventListener("click", async () => {
  try {
    const period = document.getElementById("reportPeriodSelect").value;
    const res = await apiPost("/api/reports/summary", { period });
    renderExportResult(res);
    showToast(res.message);
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("exportFraudBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/reports/suspicious");
    showToast(`${res.message} (${res.files.txt})`);
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("runFraudScanBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/fraud/scan");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("processAllQueueBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/queue/process_all");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Account status toggle & Edit Customer Modal
window.toggleAccountStatus = async (account_number, status) => {
  try {
    const res = await apiPost("/api/accounts/status", { account_number, status });
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
};

window.openEditCustomerModal = (customerId) => {
  const c = cachedCustomers.find((x) => x.customer_id === customerId);
  if (!c) return;
  document.getElementById("editCustId").value = c.customer_id;
  document.getElementById("editCustName").value = c.name;
  document.getElementById("editCustPhone").value = c.phone;
  document.getElementById("editCustEmail").value = c.email;
  document.getElementById("editCustAddress").value = c.address;
  document.getElementById("editCustomerModal").classList.remove("hidden");
};

["closeEditCustModalBtn", "cancelEditCustBtn"].forEach((id) => {
  document.getElementById(id).addEventListener("click", () => {
    document.getElementById("editCustomerModal").classList.add("hidden");
  });
});

document.getElementById("editCustomerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = Object.fromEntries(new FormData(e.target).entries());
    const res = await apiPost("/api/customers/update", body);
    document.getElementById("editCustomerModal").classList.add("hidden");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

document.getElementById("seedDemoBtn").addEventListener("click", async () => {
  try {
    const res = await apiPost("/api/supabase/seed");
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
});

refreshAll();
