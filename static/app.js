/* =====================================================
   FRAUDSHIELD — FRONTEND LOGIC
===================================================== */
const API = "";
let allTransactions = [];
let allAlerts = [];
let currentAlertFilter = "ALL";
let statsData = {};
let donutChart = null;

// ─── AUTH GUARD ───────────────────────────────────
(function () {
    if (sessionStorage.getItem('fs_authenticated') !== 'true') {
        window.location.href = '/login';
    }
    // Show username in topbar
    window.addEventListener('DOMContentLoaded', () => {
        const user = sessionStorage.getItem('fs_user') || 'User';
        const role = sessionStorage.getItem('fs_role') || '';
        const el = document.getElementById('topbar-username');
        if (el) el.textContent = user + (role ? ' • ' + role : '');
    });
})();

function logout() {
    fetch('/api/logout', { method: 'POST' })
        .finally(() => {
            sessionStorage.removeItem('fs_authenticated');
            sessionStorage.removeItem('fs_user');
            sessionStorage.removeItem('fs_role');
            window.location.href = '/login';
        });
}

// ─── NAVIGATION ───────────────────────────────────────
function showPage(name) {
    document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
    document.querySelectorAll(".nav-item").forEach(n => n.classList.remove("active"));
    document.getElementById("page-" + name)?.classList.add("active");
    document.getElementById("nav-" + name)?.classList.add("active");
    const titles = {
        dashboard: "Dashboard Overview",
        analyze: "Analyze Transaction",
        alerts: "Fraud & Suspicious Alerts",
        transactions: "All Transactions",
        assistant: "AI Fraud Assistant",
        architecture: "Cloud Architecture"
    };
    document.getElementById("page-title").textContent = titles[name] || "FraudShield";
    if (name === "alerts") renderAlerts();
    if (name === "transactions") renderTransactions();
    if (name === "architecture") { updateArchStats(); loadS3("fraud-alerts", document.querySelector(".bucket-tab")); }
    if (name === "assistant") { /* AI ready via .env key */ }
}

function toggleSidebar() {
    const sb = document.getElementById("sidebar");
    sb.style.transform = sb.style.transform === "translateX(-100%)" ? "translateX(0)" : "translateX(-100%)";
}

// ─── API HELPERS ──────────────────────────────────────
async function fetchJSON(url, method = "GET", body = null) {
    const opts = { method, headers: { "Content-Type": "application/json" } };
    if (body) opts.body = JSON.stringify(body);
    const res = await fetch(API + url, opts);
    if (!res.ok) throw new Error("HTTP " + res.status);
    return res.json();
}

// ─── STATS & DASHBOARD ────────────────────────────────
async function loadStats() {
    try {
        statsData = await fetchJSON("/api/stats");
        document.getElementById("stat-total").textContent = statsData.total_transactions;
        document.getElementById("stat-fraud").textContent = statsData.fraud_count;
        document.getElementById("stat-suspicious").textContent = statsData.suspicious_count;
        document.getElementById("stat-legit").textContent = statsData.legitimate_count;
        document.getElementById("fraud-rate").textContent = statsData.fraud_rate_percent + "% fraud rate";
        document.getElementById("stat-amount").textContent = "Rs." + formatNum(statsData.total_flagged_amount);
        document.getElementById("stat-lambda").textContent = statsData.lambda_invocations;
        document.getElementById("lambda-ms").textContent = "avg " + statsData.lambda_avg_ms + "ms";
        document.getElementById("mini-lambda").textContent = statsData.lambda_invocations + " calls";
        document.getElementById("mini-spark").textContent = statsData.spark_jobs + " jobs";
        document.getElementById("mini-s3-objects").textContent = statsData.s3_stats.alerts_count + " alerts";
        document.getElementById("donut-fraud-pct").textContent = statsData.fraud_rate_percent + "%";
        document.getElementById("alert-badge").textContent =
            (statsData.fraud_count || 0) + (statsData.suspicious_count || 0);
        drawDonut(statsData.fraud_count, statsData.suspicious_count, statsData.legitimate_count);
    } catch (e) { console.warn("Stats error:", e); }
}

async function loadDashboardTransactions() {
    try {
        const data = await fetchJSON("/api/transactions?limit=8");
        allTransactions = data.transactions || [];
        renderDashboardTable(allTransactions.slice(0, 8));
        updateBarChart(allTransactions.slice(0, 20).reverse());
    } catch (e) { console.warn("Tx error:", e); }
}

// ─── DONUT CHART ──────────────────────────────────────
function drawDonut(fraud, suspicious, legit) {
    const canvas = document.getElementById("donutChart");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const total = fraud + suspicious + legit || 1;
    const slices = [
        { value: fraud / total, color: "#ff4d6d" },
        { value: suspicious / total, color: "#ffd166" },
        { value: legit / total, color: "#06d6a0" }
    ];
    ctx.clearRect(0, 0, 200, 200);
    let start = -Math.PI / 2;
    const cx = 100, cy = 100, r = 85, inner = 58;
    slices.forEach(s => {
        const angle = s.value * 2 * Math.PI;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, r, start, start + angle);
        ctx.closePath();
        ctx.fillStyle = s.color;
        ctx.fill();
        start += angle;
    });
    ctx.beginPath();
    ctx.arc(cx, cy, inner, 0, 2 * Math.PI);
    ctx.fillStyle = "#141827";
    ctx.fill();
}

// ─── BAR CHART ────────────────────────────────────────
function updateBarChart(txList) {
    const chart = document.getElementById("bar-chart");
    const labels = document.getElementById("bar-labels");
    if (!chart || !txList.length) return;
    chart.innerHTML = "";
    labels.innerHTML = "";
    const maxH = 120;
    txList.slice(-18).forEach(tx => {
        const score = tx.final_verdict?.combined_score || 0;
        const verdict = tx.final_verdict?.verdict || "LEGITIMATE";
        const color = verdict === "FRAUD" ? "#ff4d6d" : verdict === "SUSPICIOUS" ? "#ffd166" : "#06d6a0";
        const h = Math.max(6, Math.round(score * maxH));
        const bar = document.createElement("div");
        bar.className = "bar-item";
        bar.style.cssText = "height:" + h + "px;background:" + color + ";opacity:0.85;";
        bar.setAttribute("data-tip", (tx.transaction_id || "") + ": " + Math.round(score * 100) + "%");
        chart.appendChild(bar);
        const lbl = document.createElement("div");
        lbl.className = "bar-label";
        lbl.textContent = (tx.transaction_id || "").slice(-4);
        labels.appendChild(lbl);
    });
}

// ─── RENDER DASHBOARD TABLE ──────────────────────────
function renderDashboardTable(txList) {
    const tbody = document.getElementById("dashboard-tx-body");
    if (!tbody) return;
    tbody.innerHTML = txList.map(tx => {
        const v = tx.final_verdict || {};
        const ml = tx.ml_result || {};
        const rule = tx.rule_result || {};
        const scoreClass = v.combined_score > 0.7 ? "score-high" : v.combined_score > 0.4 ? "score-mid" : "score-low";
        return "<tr>" +
            "<td class='tx-id'>" + (tx.transaction_id || "—") + "</td>" +
            "<td class='amount-cell'>Rs." + formatNum(tx.transaction?.amount) + "</td>" +
            "<td>" + (tx.transaction?.merchant || "—") + "</td>" +
            "<td class='score-pill " + (ml.ensemble_score > 0.7 ? "score-high" : ml.ensemble_score > 0.4 ? "score-mid" : "score-low") + "'>" + pct(ml.ensemble_score) + "</td>" +
            "<td class='score-pill " + (rule.rule_risk_score > 0.7 ? "score-high" : rule.rule_risk_score > 0.4 ? "score-mid" : "score-low") + "'>" + pct(rule.rule_risk_score) + "</td>" +
            "<td class='score-pill " + scoreClass + "'>" + pct(v.combined_score) + "</td>" +
            "<td><span class='verdict-badge verdict-" + v.verdict + "'>" + (v.verdict || "—") + "</span></td>" +
            "<td><button class='btn-detail' onclick=\"openModal('" + tx.transaction_id + "')\">Details</button></td>" +
            "</tr>";
    }).join("");
}

// ─── RENDER ALERTS ────────────────────────────────────
function renderAlerts() {
    const container = document.getElementById("alerts-container");
    if (!container) return;
    let filtered = allAlerts.filter(a =>
        currentAlertFilter === "ALL" || a.final_verdict?.verdict === currentAlertFilter
    );
    if (!filtered.length) {
        container.innerHTML = "<div class='empty-state'><div class='empty-icon'>OK</div><p>No " + (currentAlertFilter === "ALL" ? "" : currentAlertFilter.toLowerCase() + " ") + "alerts found</p></div>";
        return;
    }
    container.innerHTML = filtered.map(tx => {
        const v = tx.final_verdict || {};
        const rules = tx.rule_result?.rules_triggered || [];
        return "<div class='alert-card verdict-" + v.verdict + "'>" +
            "<div class='alert-header'>" +
            "<div class='alert-tx-info'>" +
            "<h4>" + (tx.transaction_id || "") + " — Rs." + formatNum(tx.transaction?.amount) + " @ " + (tx.transaction?.merchant || "") + "</h4>" +
            "<p>Loc: " + (tx.transaction?.location || "—") + " | Hour: " + (tx.transaction?.hour || "—") + ":00 | Date: " + (tx.transaction?.date || "—") + "</p>" +
            "</div>" +
            "<div class='alert-meta'>" +
            "<span class='verdict-badge verdict-" + v.verdict + "'>" + v.verdict + "</span>" +
            "<span class='alert-score' style='color:" + v.color + "'>" + pct(v.combined_score) + "</span>" +
            "</div></div>" +
            "<div class='alert-rules'>" +
            rules.map(r => "<span class='alert-rule-tag severity-" + r.severity + "'>" + r.rule + "</span>").join("") +
            (!rules.length ? "<span class='alert-rule-tag'>ML anomaly detected</span>" : "") +
            "</div>" +
            "<div class='alert-explanation'>" + (tx.explanation || "No explanation available").slice(0, 320) + "...</div>" +
            "<div class='alert-actions'>" +
            "<button class='btn-action btn-block' onclick=\"handleAction('block', '" + tx.transaction_id + "')\">Block Card</button>" +
            "<button class='btn-action btn-investigate' onclick=\"handleAction('investigate', '" + tx.transaction_id + "')\">Investigate</button>" +
            "<button class='btn-action btn-approve' onclick=\"handleAction('approve', '" + tx.transaction_id + "')\">Approve</button>" +
            "<button class='btn-action' onclick=\"openModal('" + tx.transaction_id + "')\" style='background:var(--bg-elevated);color:var(--text-secondary);border:1px solid var(--border)'>Full Details</button>" +
            "</div></div>";
    }).join("");
}

function filterAlerts(type, btn) {
    currentAlertFilter = type;
    document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderAlerts();
}

function handleAction(action, txId) {
    const messages = {
        block: "Card blocked and customer notified!",
        investigate: "Case opened in fraud investigation queue.",
        approve: "Transaction approved and released."
    };
    showToast(messages[action], action === "block" ? "fraud" : action === "approve" ? "safe" : "suspicious");
}

// ─── RENDER TRANSACTIONS TABLE ────────────────────────
function renderTransactions() {
    const q = (document.getElementById("tx-search")?.value || "").toLowerCase();
    const filtered = allTransactions.filter(tx =>
        (tx.transaction_id || "").toLowerCase().includes(q) ||
        (tx.transaction?.merchant || "").toLowerCase().includes(q)
    );
    const tbody = document.getElementById("all-tx-body");
    if (!tbody) return;
    tbody.innerHTML = filtered.map(tx => {
        const v = tx.final_verdict || {};
        const ml = tx.ml_result || {};
        const rule = tx.rule_result || {};
        return "<tr>" +
            "<td class='tx-id'>" + (tx.transaction_id || "—") + "</td>" +
            "<td style='font-size:11px;color:var(--text-muted)'>" + (tx.timestamp || "").slice(0, 16).replace("T", " ") + "</td>" +
            "<td class='amount-cell'>Rs." + formatNum(tx.transaction?.amount) + "</td>" +
            "<td>" + (tx.transaction?.merchant || "—") + "</td>" +
            "<td style='font-size:11px'>" + (tx.transaction?.category || "—") + "</td>" +
            "<td style='font-size:11px'>" + (tx.transaction?.location || "—") + "</td>" +
            "<td class='score-pill " + (ml.ensemble_score > 0.7 ? "score-high" : ml.ensemble_score > 0.4 ? "score-mid" : "score-low") + "'>" + pct(ml.ensemble_score) + "</td>" +
            "<td class='score-pill " + (rule.rule_risk_score > 0.7 ? "score-high" : rule.rule_risk_score > 0.4 ? "score-mid" : "score-low") + "'>" + pct(rule.rule_risk_score) + "</td>" +
            "<td><span class='verdict-badge verdict-" + v.verdict + "'>" + (v.verdict || "—") + "</span></td>" +
            "<td><button class='btn-detail' onclick=\"openModal('" + tx.transaction_id + "')\">View</button></td>" +
            "</tr>";
    }).join("");
}

function filterTransactions() { renderTransactions(); }

// ─── SIMULATE TRANSACTIONS ────────────────────────────
async function simulateFraud() {
    const btn = document.getElementById("btn-simulate-fraud");
    btn.disabled = true; btn.textContent = "Analyzing...";
    try {
        const result = await fetchJSON("/api/simulate", "POST", { force_fraud: true });
        allTransactions.unshift(result);
        allAlerts.unshift(result);
        await loadStats();
        updateBarChart(allTransactions.slice(0, 20));
        renderDashboardTable(allTransactions.slice(0, 8));
        document.getElementById("alert-badge").textContent = allAlerts.length;
        showToast("FRAUD Detected: " + result.transaction_id + " — Rs." + formatNum(result.transaction?.amount) + " @ " + result.transaction?.merchant, "fraud");
    } catch (e) { showToast("Failed to simulate transaction", "fraud"); }
    btn.disabled = false; btn.textContent = "Simulate Fraud";
}

async function simulateLegit() {
    const btn = document.getElementById("btn-simulate-legit");
    btn.disabled = true; btn.textContent = "...";
    try {
        const result = await fetchJSON("/api/simulate", "POST", { force_fraud: false });
        allTransactions.unshift(result);
        const v = result.final_verdict?.verdict;
        if (v !== "LEGITIMATE") allAlerts.unshift(result);
        await loadStats();
        updateBarChart(allTransactions.slice(0, 20));
        renderDashboardTable(allTransactions.slice(0, 8));
        const toastType = v === "FRAUD" ? "fraud" : v === "SUSPICIOUS" ? "suspicious" : "safe";
        showToast((v === "LEGITIMATE" ? "OK" : "ALERT") + " " + v + ": " + result.transaction_id + " — " + pct(result.final_verdict?.combined_score), toastType);
    } catch (e) { showToast("Failed to simulate", "suspicious"); }
    btn.disabled = false; btn.textContent = "Simulate Legit";
}

// ─── ANALYZE FORM ─────────────────────────────────────
async function analyzeTransaction(e) {
    e.preventDefault();
    const btn = document.getElementById("btn-analyze");
    const btnText = document.getElementById("analyze-btn-text");
    btn.disabled = true;
    btnText.textContent = "Processing through Lambda...";
    const tx = {
        transaction_id: document.getElementById("f-txid").value || undefined,
        amount: parseFloat(document.getElementById("f-amount").value),
        merchant: document.getElementById("f-merchant").value,
        category: document.getElementById("f-category").value,
        hour: parseInt(document.getElementById("f-hour").value),
        location: document.getElementById("f-location").value,
        velocity_3h: parseInt(document.getElementById("f-velocity").value),
        merchant_risk_score: parseFloat(document.getElementById("f-mrisk").value),
        card_age_days: parseInt(document.getElementById("f-cardage").value),
        distance_from_home_km: parseFloat(document.getElementById("f-distance").value),
        country_mismatch: document.getElementById("f-country").checked ? 1 : 0,
        is_new_device: document.getElementById("f-newdevice").checked ? 1 : 0,
        date: new Date().toISOString().slice(0, 10)
    };
    try {
        const result = await fetchJSON("/api/analyze", "POST", { transaction: tx });
        allTransactions.unshift(result);
        if (result.final_verdict?.verdict !== "LEGITIMATE") allAlerts.unshift(result);
        displayResult(result);
        await loadStats();
    } catch (err) {
        showToast("Analysis failed: " + err.message, "fraud");
    }
    btn.disabled = false;
    btnText.textContent = "Analyze Transaction";
}

function displayResult(result) {
    const panel = document.getElementById("result-panel");
    panel.style.display = "block";
    const v = result.final_verdict || {};
    const ml = result.ml_result || {};
    const rule = result.rule_result || {};

    const header = document.getElementById("result-header");
    header.style.background = v.verdict === "FRAUD"
        ? "linear-gradient(135deg, rgba(255,77,109,0.15), rgba(255,77,109,0.05))"
        : v.verdict === "SUSPICIOUS"
            ? "linear-gradient(135deg, rgba(255,209,102,0.15), rgba(255,209,102,0.05))"
            : "linear-gradient(135deg, rgba(6,214,160,0.15), rgba(6,214,160,0.05))";

    document.getElementById("result-verdict-badge").textContent = v.verdict;
    document.getElementById("result-verdict-badge").style.color = v.color;
    document.getElementById("result-score-big").textContent = pct(v.combined_score);
    document.getElementById("result-score-big").style.color = v.color;

    setTimeout(() => {
        setBar("bar-rf", "val-rf", ml.rf_score, "#4dabf7");
        setBar("bar-iso", "val-iso", ml.isolation_score, "#be8cfe");
        setBar("bar-ensemble", "val-ensemble", ml.ensemble_score, null);
        setBar("bar-rule", "val-rule", rule.rule_risk_score, null);
    }, 100);

    const rulesList = document.getElementById("rules-list");
    const rules = rule.rules_triggered || [];
    rulesList.innerHTML = rules.length
        ? rules.map(r =>
            "<div class='rule-chip-item severity-" + r.severity + "'>" +
            "<span class='severity-badge severity-" + r.severity + "'>" + r.severity + "</span>" +
            "<span><strong>" + r.rule + "</strong> — " + r.detail + "</span>" +
            "</div>").join("")
        : "<div class='no-rules'>No rules triggered — transaction pattern is normal</div>";

    document.getElementById("explanation-text").innerHTML =
        "<div class='loading-dots'><span></span><span></span><span></span></div>";
    setTimeout(() => {
        document.getElementById("explanation-text").textContent = result.explanation || "Explanation not available.";
    }, 500);

    const featList = document.getElementById("features-list");
    const contribs = ml.feature_contributions || {};
    const sorted = Object.entries(contribs).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const maxVal = sorted[0]?.[1] || 1;
    featList.innerHTML = sorted.map(([k, val]) =>
        "<div class='feature-item'>" +
        "<span class='feature-name'>" + k + "</span>" +
        "<div class='feature-bar-wrap'><div class='feature-bar' style='width:" + Math.min(100, val / maxVal * 100) + "%'></div></div>" +
        "<span class='feature-val'>" + val.toFixed(4) + "</span>" +
        "</div>").join("");

    document.getElementById("lambda-time").textContent = result.lambda_duration_ms;

    const toastType = v.verdict === "FRAUD" ? "fraud" : v.verdict === "SUSPICIOUS" ? "suspicious" : "safe";
    showToast(v.verdict + ": " + result.transaction_id + " — Score: " + pct(v.combined_score), toastType);
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
}

function setBar(barId, valId, score, color) {
    const bar = document.getElementById(barId);
    const val = document.getElementById(valId);
    if (bar && score !== undefined) {
        const pctVal = Math.round((score || 0) * 100);
        bar.style.width = pctVal + "%";
        if (color) bar.style.background = color;
        if (val) {
            val.textContent = pct(score);
            val.style.color = score > 0.7 ? "#ff4d6d" : score > 0.4 ? "#ffd166" : "#06d6a0";
        }
    }
}

// ─── PRESETS ──────────────────────────────────────────
function fillPreset(type) {
    const presets = {
        fraud: { amount: 45000, merchant: "CryptoExchange Pro", category: "Crypto", hour: 2, location: "Overseas", velocity: 15, mrisk: 0.92, cardage: 3, distance: 1500, country: true, newdevice: true },
        legit: { amount: 850, merchant: "BigBazaar", category: "Grocery", hour: 14, location: "Mumbai", velocity: 2, mrisk: 0.05, cardage: 1200, distance: 5, country: false, newdevice: false },
        suspicious: { amount: 7500, merchant: "Overseas Luxury Boutique", category: "Luxury", hour: 23, location: "Delhi", velocity: 7, mrisk: 0.75, cardage: 45, distance: 350, country: false, newdevice: true }
    };
    const p = presets[type];
    document.getElementById("f-amount").value = p.amount;
    document.getElementById("f-merchant").value = p.merchant;
    document.getElementById("f-category").value = p.category;
    document.getElementById("f-hour").value = p.hour;
    document.getElementById("f-location").value = p.location;
    document.getElementById("f-velocity").value = p.velocity;
    document.getElementById("f-mrisk").value = p.mrisk;
    document.getElementById("f-cardage").value = p.cardage;
    document.getElementById("f-distance").value = p.distance;
    document.getElementById("f-country").checked = p.country;
    document.getElementById("f-newdevice").checked = p.newdevice;
}

// ─── MODAL ────────────────────────────────────────────
function openModal(txId) {
    const tx = allTransactions.find(t => t.transaction_id === txId);
    if (!tx) return;
    const v = tx.final_verdict || {};
    const ml = tx.ml_result || {};
    const rule = tx.rule_result || {};
    const t = tx.transaction || {};
    document.getElementById("modal-content").innerHTML =
        "<div style='margin-bottom:16px'>" +
        "<div style='display:flex;align-items:center;gap:12px;margin-bottom:4px'>" +
        "<h2 style='font-size:18px;font-weight:800'>" + txId + "</h2>" +
        "<span class='verdict-badge verdict-" + v.verdict + "'>" + v.verdict + "</span>" +
        "<span style='font-size:24px;font-weight:900;color:" + v.color + ";margin-left:auto'>" + pct(v.combined_score) + "</span>" +
        "</div>" +
        "<p style='font-size:12px;color:var(--text-secondary)'>Lambda: " + tx.lambda_duration_ms + "ms | " + (tx.timestamp || "").slice(0, 19).replace("T", " ") + "</p>" +
        "</div>" +
        "<div class='modal-section'><h4>Transaction Details</h4><div class='modal-kv'>" +
        kv("Amount", "Rs." + formatNum(t.amount)) +
        kv("Merchant", t.merchant) +
        kv("Category", t.category) +
        kv("Location", t.location) +
        kv("Hour", t.hour + ":00") +
        kv("Velocity (3h)", t.velocity_3h + " transactions") +
        kv("Card Age", t.card_age_days + " days") +
        kv("Distance from Home", (t.distance_from_home_km || 0).toFixed(0) + " km") +
        kv("Country Mismatch", t.country_mismatch ? "Yes" : "No") +
        kv("New Device", t.is_new_device ? "Yes" : "No") +
        kv("Merchant Risk", ((t.merchant_risk_score || 0) * 100).toFixed(0) + "%") +
        "</div></div>" +
        "<div class='modal-section'><h4>ML Scores</h4><div class='modal-kv'>" +
        kv("Random Forest", pct(ml.rf_score)) +
        kv("Isolation Forest", pct(ml.isolation_score)) +
        kv("Ensemble ML", pct(ml.ensemble_score)) +
        kv("Rule-Based", pct(rule.rule_risk_score)) +
        kv("Combined Score", pct(v.combined_score)) +
        "</div></div>" +
        "<div class='modal-section'><h4>Rules Triggered (" + (rule.rules_triggered || []).length + ")</h4>" +
        ((rule.rules_triggered || []).length
            ? rule.rules_triggered.map(r =>
                "<div class='rule-chip-item severity-" + r.severity + "' style='margin-bottom:6px'>" +
                "<span class='severity-badge severity-" + r.severity + "'>" + r.severity + "</span>" +
                "<span style='font-size:11px'><strong>" + r.rule + "</strong> — " + r.detail + "</span>" +
                "</div>").join("")
            : "<p style='font-size:12px;color:var(--green)'>No rules triggered</p>") +
        "</div>" +
        "<div class='modal-section'><h4>GenAI Explanation</h4>" +
        "<div class='explanation-text' style='font-size:12px'>" + (tx.explanation || "Not available") + "</div>" +
        "</div>";
    document.getElementById("modal-overlay").classList.add("open");
}

function closeModal() {
    document.getElementById("modal-overlay").classList.remove("open");
}

function kv(label, value) {
    return "<div class='modal-row'><span>" + label + "</span><span>" + value + "</span></div>";
}

// ─── AI CHAT ──────────────────────────────────────────
async function sendChat() {
    const input = document.getElementById("chat-input");
    const msg = input.value.trim();
    if (!msg) return;
    input.value = "";
    addMessage(msg, "user");
    const typingId = addTyping();
    try {
        const context = "Total transactions: " + statsData.total_transactions +
            ", Fraud detected: " + statsData.fraud_count +
            ", Fraud rate: " + statsData.fraud_rate_percent + "%";
        const data = await fetchJSON("/api/chat", "POST", { message: msg, context });
        removeTyping(typingId);
        addMessage(data.reply, "bot");
    } catch (err) {
        removeTyping(typingId);
        addMessage("Sorry, AI assistant is unavailable. Please check your GROQ_API_KEY in the .env file and restart the server.", "bot");
    }
}

function askSuggested(btn) {
    document.getElementById("chat-input").value = btn.textContent;
    sendChat();
}

function addMessage(text, role) {
    const container = document.getElementById("chat-container");
    const div = document.createElement("div");
    div.className = "chat-message " + role + "-message";
    div.innerHTML =
        "<div class='msg-avatar'>" + (role === "bot" ? "Bot" : "You") + "</div>" +
        "<div class='msg-bubble'>" + text.replace(/\n/g, "<br>") + "</div>";
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

function addTyping() {
    const container = document.getElementById("chat-container");
    const id = "typing-" + Date.now();
    const div = document.createElement("div");
    div.className = "chat-message bot-message";
    div.id = id;
    div.innerHTML = "<div class='msg-avatar'>Bot</div><div class='msg-bubble typing'><div class='loading-dots'><span></span><span></span><span></span></div></div>";
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
    return id;
}

function removeTyping(id) { document.getElementById(id)?.remove(); }

// ─── ARCHITECTURE PAGE ────────────────────────────────
function updateArchStats() {
    if (!statsData.lambda_invocations) return;
    document.getElementById("arch-lambda-stat").textContent = statsData.lambda_invocations + " invocations";
    document.getElementById("arch-s3-stat").textContent = (statsData.s3_stats?.total_uploaded || 0) + " objects";
    document.getElementById("arch-spark-stat").textContent = statsData.spark_jobs + " jobs run";
    document.getElementById("arch-alerts-stat").textContent = (statsData.fraud_count + statsData.suspicious_count) + " alerts";
}

async function loadS3(bucket, tabEl) {
    document.querySelectorAll(".bucket-tab").forEach(t => t.classList.remove("active"));
    if (tabEl) tabEl.classList.add("active");
    const container = document.getElementById("s3-objects");
    if (!container) return;
    container.innerHTML = "<div style='padding:12px;color:var(--text-muted);font-size:12px'>Loading...</div>";
    try {
        const data = await fetchJSON("/api/s3/objects?bucket=" + bucket);
        const items = data.objects || [];
        container.innerHTML = items.length
            ? items.map(obj =>
                "<div class='s3-item'>" +
                "<span class='s3-key'>" + (obj.key || "unknown") + "</span>" +
                "<span class='s3-ts'>" + (obj.timestamp || "").slice(0, 19).replace("T", " ") + "</span>" +
                "</div>").join("")
            : "<div class='empty-state' style='padding:20px'><div class='empty-icon' style='font-size:24px'>S3</div><p style='font-size:12px'>No objects in this bucket yet</p></div>";
    } catch (e) {
        container.innerHTML = "<div style='padding:12px;color:var(--red);font-size:12px'>Failed to load S3 objects</div>";
    }
}

// ─── TOAST ────────────────────────────────────────────
function showToast(msg, type) {
    if (!type) type = "safe";
    const container = document.getElementById("toast-container");
    const toast = document.createElement("div");
    toast.className = "toast toast-" + type;
    toast.textContent = msg;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = "0";
        toast.style.transform = "translateX(20px)";
        toast.style.transition = "all 0.3s ease";
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ─── UTILITIES ────────────────────────────────────────
function pct(val) { return val !== undefined ? Math.round((val || 0) * 100) + "%" : "—"; }
function formatNum(num) {
    if (!num && num !== 0) return "—";
    return parseFloat(num).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// ─── INIT & POLLING ───────────────────────────────────
let retries = 0;
async function init() {
    try {
        await loadStats();
        await loadDashboardTransactions();
        const alertData = await fetchJSON("/api/alerts?limit=50");
        allAlerts = alertData.alerts || [];
        document.getElementById("alert-badge").textContent = allAlerts.length;
        showToast("FraudShield initialized — monitoring active", "safe");
    } catch (e) {
        retries++;
        if (retries < 10) setTimeout(init, 1500);
    }
}

setInterval(async () => {
    await loadStats();
    const data = await fetchJSON("/api/transactions?limit=50").catch(() => ({ transactions: [] }));
    allTransactions = data.transactions || [];
    if (document.getElementById("page-dashboard").classList.contains("active")) {
        renderDashboardTable(allTransactions.slice(0, 8));
        updateBarChart(allTransactions.slice(0, 20));
    }
    const alertData = await fetchJSON("/api/alerts?limit=50").catch(() => ({ alerts: [] }));
    allAlerts = alertData.alerts || [];
    document.getElementById("alert-badge").textContent = allAlerts.length;
}, 10000);

window.addEventListener("DOMContentLoaded", () => {
    showPage("dashboard");
    setTimeout(init, 800);
});
