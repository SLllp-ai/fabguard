const state = {
  autoMonitor: true,
  timerId: null,
  selectedCategory: "ALL",
  dashboard: null,
  activeDetailEqId: null,
  charts: {
    telemetry: null,
    faultsByEq: null,
    faultsByType: null,
    downtimeByEq: null,
  },
};

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 4200);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });

  if (tabName === "faults") loadFaults();
  if (tabName === "maintenance") loadMaintenance();
  if (tabName === "analytics") loadAnalytics();
}

function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}

function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
  if (id === "modal-detail") {
    state.activeDetailEqId = null;
  }
}

async function loadDashboard() {
  const data = await apiFetch("/api/dashboard");
  state.dashboard = data;
  renderSummary(data);
  renderAlertBanner(data.active_alerts);
  renderEquipmentGrid(data.equipment);
  renderActiveAlertsTab(data.active_alerts);
  populateEquipmentSelects(data.equipment);

  if (state.activeDetailEqId) {
    await refreshDetailModalChart(state.activeDetailEqId, false);
  }
}

function renderSummary(data) {
  const s = data.summary;
  document.getElementById("kpi-total").textContent = s.total;
  document.getElementById("kpi-normal").textContent = s.normal;
  document.getElementById("kpi-warning").textContent = s.warning;
  document.getElementById("kpi-fault-maint").textContent = s.critical + s.maintenance;
  document.getElementById("kpi-fault-maint-sub").textContent = `故障 ${s.critical} · 維修 ${s.maintenance}`;
  document.getElementById("kpi-avg-health").textContent = `${s.avg_health}%`;
  document.getElementById("last-sync-time").textContent = `最後更新：${data.server_time}`;

  document.getElementById("nav-alert-badge").textContent = s.active_alerts;
  document.getElementById("nav-maint-badge").textContent = s.open_maintenance;
}

function renderAlertBanner(alerts) {
  const banner = document.getElementById("monitor-alert-banner");
  const list = document.getElementById("alert-banner-list");
  if (!alerts || alerts.length === 0) {
    banner.classList.add("hidden");
    list.innerHTML = "";
    return;
  }

  banner.classList.remove("hidden");
  document.getElementById("alert-banner-summary").textContent =
    `目前共有 ${alerts.length} 筆尚未結案的設備異常/預警事件`;

  list.innerHTML = alerts
    .slice(0, 3)
    .map(
      (a) => `
      <div class="alert-strip-item">
        <div>
          <span class="badge badge-${escapeHtml(a.severity)}">${escapeHtml(a.severity)}</span>
          <strong>${escapeHtml(a.equipment_id)} ${escapeHtml(a.equipment_name)}</strong>
          — ${escapeHtml(a.anomaly_type)}：${escapeHtml(a.message)}
        </div>
        <div style="display:flex;gap:8px;">
          ${
            a.status === "待處理"
              ? `<button class="btn btn-sm btn-primary" onclick="openMaintenanceFromFault(${a.id}, '${escapeHtml(
                  a.equipment_id
                )}', '${escapeHtml(a.anomaly_type)}')">派工維修</button>`
              : `<span class="badge badge-維修中">維修處理中</span>`
          }
        </div>
      </div>
    `
    )
    .join("");
}

function getMetricLevel(val, warn, crit) {
  if (val >= crit) return "crit";
  if (val >= warn) return "warn";
  return "";
}

function getPressureLevel(val, nominal, warnDelta, critDelta) {
  const diff = Math.abs(val - nominal);
  if (diff >= critDelta) return "crit";
  if (diff >= warnDelta) return "warn";
  return "";
}

function renderEquipmentGrid(equipmentList) {
  const grid = document.getElementById("equipment-grid");
  const filtered =
    state.selectedCategory === "ALL"
      ? equipmentList
      : equipmentList.filter((e) => e.category === state.selectedCategory);

  if (filtered.length === 0) {
    grid.innerHTML = `<div class="empty-state">此分類目前無設備資料</div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((eq) => {
      const tCls = getMetricLevel(eq.current_temp, eq.temp_warn, eq.temp_crit);
      const vCls = getMetricLevel(eq.current_vib, eq.vib_warn, eq.vib_crit);
      const pCls = getPressureLevel(
        eq.current_press,
        eq.press_nominal,
        eq.press_warn_delta,
        eq.press_crit_delta
      );

      let barColor = "#10b981";
      if (eq.health_score < 65) barColor = "#ef4444";
      else if (eq.health_score < 85) barColor = "#f59e0b";

      return `
      <article class="eq-card status-${escapeHtml(eq.status)}">
        <div class="eq-head">
          <div>
            <div class="eq-id">${escapeHtml(eq.id)} · ${escapeHtml(eq.category)}</div>
            <h3 class="eq-name">${escapeHtml(eq.name)}</h3>
            <div class="eq-meta">${escapeHtml(eq.location)}</div>
          </div>
          <div style="display:flex;flex-direction:column;align-items:flex-end;gap:5px;">
            <span class="badge badge-${escapeHtml(eq.status)}">${escapeHtml(eq.status)}</span>
            <span class="badge badge-${escapeHtml(eq.ai_risk_level)}">風險：${escapeHtml(
        eq.ai_risk_level
      )}</span>
          </div>
        </div>

        <div class="health-row">
          <div class="health-labels">
            <span>設備健康指數</span>
            <strong>${eq.health_score}%</strong>
          </div>
          <div class="health-bar-bg">
            <div class="health-bar-fill" style="width:${eq.health_score}%;background:${barColor};"></div>
          </div>
        </div>

        <div class="metrics-grid">
          <div class="metric-box ${tCls}">
            <div class="m-label">溫度</div>
            <div class="m-val">${eq.current_temp} ${escapeHtml(eq.temp_unit)}</div>
            <div class="m-limit">預警 ${eq.temp_warn} / 嚴重 ${eq.temp_crit}</div>
          </div>
          <div class="metric-box ${vCls}">
            <div class="m-label">震動</div>
            <div class="m-val">${eq.current_vib} ${escapeHtml(eq.vib_unit)}</div>
            <div class="m-limit">預警 ${eq.vib_warn} / 嚴重 ${eq.vib_crit}</div>
          </div>
          <div class="metric-box ${pCls}">
            <div class="m-label">壓力</div>
            <div class="m-val">${eq.current_press} ${escapeHtml(eq.press_unit)}</div>
            <div class="m-limit">基準 ${eq.press_nominal}±${eq.press_warn_delta}</div>
          </div>
        </div>

        <div class="eq-actions">
          <button class="btn btn-sm btn-secondary" onclick="openDetailModal('${escapeHtml(eq.id)}')">
            趨勢曲線與門檻
          </button>
          <button class="btn btn-sm btn-primary" onclick="openMaintenanceModalForEq('${escapeHtml(eq.id)}')">
            建立維修單
          </button>
        </div>
      </article>
      `;
    })
    .join("");
}

function renderActiveAlertsTab(alerts) {
  const container = document.getElementById("active-alerts-container");
  if (!alerts || alerts.length === 0) {
    container.innerHTML = `<div class="empty-state">目前所有晶圓廠設備運作正常，無未結案的異常預警。</div>`;
    return;
  }

  container.innerHTML = alerts
    .map(
      (a) => `
    <div class="alert-card-row">
      <div style="flex:1;min-width:260px;">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap;">
          <span class="badge badge-${escapeHtml(a.severity)}">${escapeHtml(a.severity)}</span>
          <span class="badge badge-${escapeHtml(a.status)}">${escapeHtml(a.status)}</span>
          <strong>${escapeHtml(a.equipment_id)} — ${escapeHtml(a.equipment_name)}</strong>
          <span style="color:var(--muted);font-size:0.8rem;">(${escapeHtml(a.location)})</span>
        </div>
        <div style="font-size:0.92rem;margin-bottom:4px;">
          <strong>${escapeHtml(a.anomaly_type)}</strong>：${escapeHtml(a.message)}
        </div>
        <div style="font-size:0.8rem;color:var(--muted);">
          發生時間：${escapeHtml(a.occurred_at)} · 量測值：${a.measured_value} ${escapeHtml(
        a.unit
      )}（門檻：${a.threshold_value} ${escapeHtml(a.unit)}）
        </div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        ${
          !a.acknowledged
            ? `<button class="btn btn-sm btn-secondary" onclick="acknowledgeFault(${a.id})">確認警報</button>`
            : `<span style="font-size:0.8rem;color:var(--muted);padding:6px 8px;">已確認</span>`
        }
        ${
          a.status === "待處理"
            ? `<button class="btn btn-sm btn-primary" onclick="openMaintenanceFromFault(${a.id}, '${escapeHtml(
                a.equipment_id
              )}', '${escapeHtml(a.anomaly_type)}')">派工建立維修單</button>`
            : `<button class="btn btn-sm btn-secondary" onclick="switchTab('maintenance')">前往維修工單</button>`
        }
      </div>
    </div>
  `
    )
    .join("");
}

function populateEquipmentSelects(equipmentList) {
  const selects = [
    document.getElementById("inject-eq-select"),
    document.getElementById("maint-eq-select"),
  ];
  selects.forEach((sel) => {
    const prev = sel.value;
    sel.innerHTML = equipmentList
      .map((e) => `<option value="${escapeHtml(e.id)}">${escapeHtml(e.id)} - ${escapeHtml(e.name)}</option>`)
      .join("");
    if (prev) sel.value = prev;
  });

  const faultFilter = document.getElementById("fault-filter-eq");
  const prevFilter = faultFilter.value;
  faultFilter.innerHTML =
    `<option value="">全部設備</option>` +
    equipmentList
      .map((e) => `<option value="${escapeHtml(e.id)}">${escapeHtml(e.id)} - ${escapeHtml(e.name)}</option>`)
      .join("");
  if (prevFilter) faultFilter.value = prevFilter;
}

async function openDetailModal(eqId) {
  state.activeDetailEqId = eqId;
  openModal("modal-detail");
  await refreshDetailModalChart(eqId, true);
}

async function refreshDetailModalChart(eqId, populateForm) {
  const data = await apiFetch(`/api/equipment/${encodeURIComponent(eqId)}/telemetry?limit=30`);
  const eq = data.equipment;
  const rows = data.telemetry;

  document.getElementById("detail-title").textContent = `${eq.id} — ${eq.name}`;
  document.getElementById("detail-subtitle").textContent = `${eq.category} · ${eq.location} · 狀態：${eq.status} · 風險：${eq.ai_risk_level}`;

  document.getElementById("detail-metrics-bar").innerHTML = `
    <span class="badge badge-${escapeHtml(eq.status)}">狀態：${escapeHtml(eq.status)}</span>
    <span class="badge badge-低風險">健康度：${eq.health_score}%</span>
    <span class="badge badge-進行中">溫度：${eq.current_temp} ${escapeHtml(eq.temp_unit)}</span>
    <span class="badge badge-進行中">震動：${eq.current_vib} ${escapeHtml(eq.vib_unit)}</span>
    <span class="badge badge-進行中">壓力：${eq.current_press} ${escapeHtml(eq.press_unit)}</span>
  `;

  if (populateForm) {
    const form = document.getElementById("threshold-form");
    form.temp_warn.value = eq.temp_warn;
    form.temp_crit.value = eq.temp_crit;
    form.vib_warn.value = eq.vib_warn;
    form.vib_crit.value = eq.vib_crit;
    form.press_warn_delta.value = eq.press_warn_delta;
    form.press_crit_delta.value = eq.press_crit_delta;

    document.querySelectorAll(".unit-temp").forEach((el) => (el.textContent = eq.temp_unit));
    document.querySelectorAll(".unit-vib").forEach((el) => (el.textContent = eq.vib_unit));
    document.querySelectorAll(".unit-press").forEach((el) => (el.textContent = eq.press_unit));
  }

  const labels = rows.map((r) => r.timestamp.slice(11));
  const temps = rows.map((r) => r.temperature);
  const vibs = rows.map((r) => r.vibration);
  const presses = rows.map((r) => r.pressure);

  const ctx = document.getElementById("chart-eq-telemetry").getContext("2d");
  if (state.charts.telemetry) {
    state.charts.telemetry.destroy();
  }
  state.charts.telemetry = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: `溫度 (${eq.temp_unit})`,
          data: temps,
          borderColor: "#f59e0b",
          backgroundColor: "rgba(245, 158, 11, 0.15)",
          yAxisID: "yTemp",
          tension: 0.28,
        },
        {
          label: `震動 (${eq.vib_unit})`,
          data: vibs,
          borderColor: "#38bdf8",
          backgroundColor: "rgba(56, 189, 248, 0.15)",
          yAxisID: "ySub",
          tension: 0.28,
        },
        {
          label: `壓力 (${eq.press_unit})`,
          data: presses,
          borderColor: "#10b981",
          backgroundColor: "rgba(16, 185, 129, 0.15)",
          yAxisID: "ySub",
          tension: 0.28,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: "#cbd5e1" } } },
      scales: {
        x: { ticks: { color: "#8ea2c0" }, grid: { color: "rgba(255,255,255,0.06)" } },
        yTemp: {
          type: "linear",
          position: "left",
          ticks: { color: "#fbbf24" },
          grid: { color: "rgba(255,255,255,0.06)" },
        },
        ySub: {
          type: "linear",
          position: "right",
          ticks: { color: "#38bdf8" },
          grid: { drawOnChartArea: false },
        },
      },
    },
  });
}

async function loadFaults() {
  const params = new URLSearchParams();
  const q = document.getElementById("fault-search").value.trim();
  const eq = document.getElementById("fault-filter-eq").value;
  const type = document.getElementById("fault-filter-type").value;
  const status = document.getElementById("fault-filter-status").value;
  if (q) params.set("q", q);
  if (eq) params.set("equipment_id", eq);
  if (type) params.set("anomaly_type", type);
  if (status) params.set("status", status);

  const data = await apiFetch(`/api/faults?${params.toString()}`);
  const tbody = document.getElementById("faults-tbody");
  if (!data.faults.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">查無符合條件的故障紀錄</td></tr>`;
    return;
  }

  tbody.innerHTML = data.faults
    .map(
      (f) => `
    <tr>
      <td>#${f.id}</td>
      <td style="white-space:nowrap;">${escapeHtml(f.occurred_at)}</td>
      <td><strong>${escapeHtml(f.equipment_id)}</strong><br><span style="color:var(--muted);font-size:0.78rem;">${escapeHtml(f.equipment_name)}</span></td>
      <td>${escapeHtml(f.anomaly_type)}</td>
      <td><span class="badge badge-${escapeHtml(f.severity)}">${escapeHtml(f.severity)}</span></td>
      <td>${f.measured_value} / ${f.threshold_value} ${escapeHtml(f.unit)}</td>
      <td>${escapeHtml(f.message)}</td>
      <td><span class="badge badge-${escapeHtml(f.status)}">${escapeHtml(f.status)}</span></td>
      <td style="white-space:nowrap;">
        ${
          f.status === "待處理"
            ? `<button class="btn btn-sm btn-primary" onclick="openMaintenanceFromFault(${f.id}, '${escapeHtml(
                f.equipment_id
              )}', '${escapeHtml(f.anomaly_type)}')">派工維修</button>`
            : f.resolved_at
            ? `<span style="color:var(--muted);font-size:0.78rem;">結案：${escapeHtml(f.resolved_at)}</span>`
            : `<span style="color:var(--maint);font-size:0.78rem;">維修處理中</span>`
        }
      </td>
    </tr>
  `
    )
    .join("");
}

async function acknowledgeFault(faultId) {
  try {
    await apiFetch(`/api/faults/${faultId}/acknowledge`, { method: "POST" });
    showToast("異常警報已確認", "success");
    await loadDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function loadMaintenance() {
  const status = document.getElementById("maint-filter-status").value;
  const params = new URLSearchParams();
  if (status) params.set("status", status);

  const data = await apiFetch(`/api/maintenance?${params.toString()}`);
  const tbody = document.getElementById("maintenance-tbody");
  if (!data.maintenance.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">尚無維修工單紀錄</td></tr>`;
    return;
  }

  tbody.innerHTML = data.maintenance
    .map((m) => {
      const encoded = encodeURIComponent(JSON.stringify(m));
      return `
      <tr>
        <td>#${m.id}</td>
        <td><strong>${escapeHtml(m.equipment_id)}</strong><br><span style="color:var(--muted);font-size:0.78rem;">${escapeHtml(m.equipment_name)}</span></td>
        <td>${escapeHtml(m.engineer)}</td>
        <td>${escapeHtml(m.fault_cause)}</td>
        <td>${escapeHtml(m.repair_action)}${m.notes ? `<br><span style="color:var(--muted);font-size:0.78rem;">備註：${escapeHtml(m.notes)}</span>` : ""}</td>
        <td style="white-space:nowrap;">${m.downtime_minutes} 分鐘</td>
        <td style="white-space:nowrap;font-size:0.8rem;">開始：${escapeHtml(m.started_at)}<br>完成：${escapeHtml(m.completed_at || "處理中")}</td>
        <td><span class="badge badge-${escapeHtml(m.status)}">${escapeHtml(m.status)}</span></td>
        <td style="white-space:nowrap;">
          <button class="btn btn-sm btn-secondary" onclick="editMaintenance('${encoded}')">編輯 / 更新</button>
        </td>
      </tr>
    `;
    })
    .join("");
}

function openMaintenanceModalForEq(eqId) {
  document.getElementById("maint-modal-title").textContent = "新增維修工單";
  document.getElementById("maint-form").reset();
  document.getElementById("maint-log-id").value = "";
  document.getElementById("maint-fault-id").value = "";
  document.getElementById("maint-eq-select").value = eqId;
  document.getElementById("maint-eq-select").disabled = false;
  document.getElementById("maint-downtime").value = "30";
  document.getElementById("maint-status").value = "進行中";
  openModal("modal-maintenance");
}

function openMaintenanceFromFault(faultId, eqId, anomalyType) {
  openMaintenanceModalForEq(eqId);
  document.getElementById("maint-modal-title").textContent = `派工處理異常 #${faultId}`;
  document.getElementById("maint-fault-id").value = String(faultId);
  document.getElementById("maint-cause").value = `${anomalyType} 異常待檢查原因`;
  document.getElementById("maint-action").value = `現場點檢 ${anomalyType} 相關模組與感測器`;
}

function editMaintenance(encodedJson) {
  const m = JSON.parse(decodeURIComponent(encodedJson));
  document.getElementById("maint-modal-title").textContent = `更新維修工單 #${m.id}`;
  document.getElementById("maint-log-id").value = String(m.id);
  document.getElementById("maint-fault-id").value = m.fault_id ? String(m.fault_id) : "";
  document.getElementById("maint-eq-select").value = m.equipment_id;
  document.getElementById("maint-eq-select").disabled = true;
  document.getElementById("maint-engineer").value = m.engineer;
  document.getElementById("maint-cause").value = m.fault_cause;
  document.getElementById("maint-action").value = m.repair_action;
  document.getElementById("maint-downtime").value = String(m.downtime_minutes);
  document.getElementById("maint-status").value = m.status;
  document.getElementById("maint-notes").value = m.notes || "";
  openModal("modal-maintenance");
}

async function loadAnalytics() {
  const data = await apiFetch("/api/analytics");
  const k = data.kpis;
  document.getElementById("ana-total-faults").textContent = k.total_faults;
  document.getElementById("ana-open-faults").textContent = k.unresolved_faults;
  document.getElementById("ana-total-downtime").textContent = `${k.total_downtime_minutes} 分鐘`;
  document.getElementById("ana-mttr").textContent = `${k.avg_mttr_minutes} 分鐘`;

  const insightsList = document.getElementById("analytics-insights-list");
  insightsList.innerHTML = data.insights.length
    ? data.insights.map((txt) => `<li>${escapeHtml(txt)}</li>`).join("")
    : `<li>尚無足夠歷史資料產生分析建議。</li>`;

  // 1. Faults by Equipment
  const ctxEq = document.getElementById("chart-faults-by-eq").getContext("2d");
  if (state.charts.faultsByEq) state.charts.faultsByEq.destroy();
  state.charts.faultsByEq = new Chart(ctxEq, {
    type: "bar",
    data: {
      labels: data.by_equipment.map((x) => x.equipment_id),
      datasets: [
        {
          label: "異常次數",
          data: data.by_equipment.map((x) => x.fault_count),
          backgroundColor: "#3b82f6",
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#cbd5e1" } } },
      scales: {
        x: { ticks: { color: "#cbd5e1" }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { stepSize: 1, color: "#8ea2c0" }, grid: { color: "rgba(255,255,255,0.06)" } },
      },
    },
  });

  // 2. Faults by Type
  const ctxType = document.getElementById("chart-faults-by-type").getContext("2d");
  if (state.charts.faultsByType) state.charts.faultsByType.destroy();
  state.charts.faultsByType = new Chart(ctxType, {
    type: "doughnut",
    data: {
      labels: data.by_type.map((x) => x.anomaly_type),
      datasets: [
        {
          data: data.by_type.map((x) => x.count),
          backgroundColor: ["#f59e0b", "#ef4444", "#38bdf8", "#a855f7"],
          borderColor: "#11192b",
          borderWidth: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom", labels: { color: "#cbd5e1" } } },
    },
  });

  // 3. Downtime by Equipment
  const ctxDt = document.getElementById("chart-downtime-by-eq").getContext("2d");
  if (state.charts.downtimeByEq) state.charts.downtimeByEq.destroy();
  state.charts.downtimeByEq = new Chart(ctxDt, {
    type: "bar",
    data: {
      labels: data.by_equipment.map((x) => `${x.equipment_id} (${x.equipment_name})`),
      datasets: [
        {
          label: "累計停機時間 (分鐘)",
          data: data.by_equipment.map((x) => x.total_downtime),
          backgroundColor: "#f59e0b",
          borderRadius: 6,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#cbd5e1" } } },
      scales: {
        x: { beginAtZero: true, ticks: { color: "#8ea2c0" }, grid: { color: "rgba(255,255,255,0.06)" } },
        y: { ticks: { color: "#cbd5e1" }, grid: { display: false } },
      },
    },
  });
}

async function runSimulationTick(silent = false) {
  try {
    const res = await apiFetch("/api/simulate/tick", { method: "POST" });
    const newFaults = res.results.flatMap((r) => r.created_faults || []);
    if (newFaults.length > 0) {
      newFaults.forEach((f) =>
        showToast(`[異常警報] ${f.equipment_id} ${f.anomaly_type}：${f.message}`, "warning")
      );
    } else if (!silent) {
      showToast("已完成所有設備感測數據採樣與健康分析", "success");
    }
    await loadDashboard();
  } catch (err) {
    if (!silent) showToast(err.message, "error");
  }
}

function startAutoMonitor() {
  stopAutoMonitor();
  state.timerId = setInterval(() => {
    if (state.autoMonitor) {
      runSimulationTick(true);
    }
  }, 4500);
}

function stopAutoMonitor() {
  if (state.timerId) {
    clearInterval(state.timerId);
    state.timerId = null;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  // Navigation tabs
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-jump-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.jumpTab));
  });

  // Category filter pills
  document.querySelectorAll("#category-filter-pills .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document
        .querySelectorAll("#category-filter-pills .pill")
        .forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.selectedCategory = pill.dataset.category;
      if (state.dashboard) renderEquipmentGrid(state.dashboard.equipment);
    });
  });

  // Modal close handlers
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });

  // Topbar actions
  document.getElementById("btn-toggle-auto").addEventListener("click", (e) => {
    state.autoMonitor = !state.autoMonitor;
    const dot = document.getElementById("sim-pulse-dot");
    const txt = document.getElementById("sim-status-text");
    if (state.autoMonitor) {
      dot.classList.remove("paused");
      txt.textContent = "即時監控中";
      e.target.textContent = "暫停自動採樣";
    } else {
      dot.classList.add("paused");
      txt.textContent = "監控已暫停";
      e.target.textContent = "恢復自動採樣";
    }
  });

  document.getElementById("btn-manual-tick").addEventListener("click", () => runSimulationTick(false));
  document.getElementById("btn-open-inject").addEventListener("click", () => openModal("modal-inject"));

  // Inject Fault Form
  document.getElementById("inject-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const res = await apiFetch("/api/simulate/inject", {
        method: "POST",
        body: JSON.stringify({
          equipment_id: fd.get("equipment_id"),
          fault_type: fd.get("fault_type"),
          severity: fd.get("severity"),
        }),
      });
      closeModal("modal-inject");
      showToast(res.message, "warning");
      await loadDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Threshold Form
  document.getElementById("threshold-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeDetailEqId) return;
    const fd = new FormData(e.target);
    try {
      await apiFetch(`/api/equipment/${encodeURIComponent(state.activeDetailEqId)}/thresholds`, {
        method: "PUT",
        body: JSON.stringify({
          temp_warn: Number(fd.get("temp_warn")),
          temp_crit: Number(fd.get("temp_crit")),
          vib_warn: Number(fd.get("vib_warn")),
          vib_crit: Number(fd.get("vib_crit")),
          press_warn_delta: Number(fd.get("press_warn_delta")),
          press_crit_delta: Number(fd.get("press_crit_delta")),
        }),
      });
      showToast("預警門檻已成功更新", "success");
      await loadDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Maintenance Form
  document.getElementById("btn-new-maintenance").addEventListener("click", () => {
    const firstEq = state.dashboard?.equipment?.[0]?.id || "LITHO-01";
    openMaintenanceModalForEq(firstEq);
  });

  document.getElementById("maint-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const logId = document.getElementById("maint-log-id").value;
    const faultIdRaw = document.getElementById("maint-fault-id").value;
    const payload = {
      equipment_id: document.getElementById("maint-eq-select").value,
      fault_id: faultIdRaw ? Number(faultIdRaw) : null,
      engineer: document.getElementById("maint-engineer").value.trim(),
      fault_cause: document.getElementById("maint-cause").value.trim(),
      repair_action: document.getElementById("maint-action").value.trim(),
      downtime_minutes: Number(document.getElementById("maint-downtime").value),
      status: document.getElementById("maint-status").value,
      notes: document.getElementById("maint-notes").value.trim(),
    };

    try {
      if (logId) {
        await apiFetch(`/api/maintenance/${logId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        showToast("維修工單已更新", "success");
      } else {
        await apiFetch("/api/maintenance", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        showToast("維修工單已建立", "success");
      }
      closeModal("modal-maintenance");
      await loadDashboard();
      await loadMaintenance();
      await loadFaults();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Fault filters & analytics refresh
  document.getElementById("btn-refresh-faults").addEventListener("click", loadFaults);
  document.getElementById("fault-search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadFaults();
  });
  document.getElementById("maint-filter-status").addEventListener("change", loadMaintenance);
  document.getElementById("btn-refresh-analytics").addEventListener("click", loadAnalytics);

  await loadDashboard();
  startAutoMonitor();
});
