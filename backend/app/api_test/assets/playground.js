"use strict";

const byId = (id) => document.getElementById(id);
const apiPrefix = document.querySelector('meta[name="api-prefix"]').content;
const appTimezone = document.querySelector('meta[name="app-timezone"]').content;
const graphRenderer = document.querySelector('meta[name="graph-renderer"]').content;
const graphForm = byId("graph-form");
const apiForm = byId("api-form");
const operation = byId("operation");
const statusPill = byId("http-status");
const operations = {
  options: { label: "需求 ID", path: (id) => `/care-requests/${id}/options` },
  doctors: { label: "需求 ID", path: (id) => `/care-requests/${id}/doctor-candidates` },
  cars: { label: "需求 ID", path: (id, slot) => `/care-requests/${id}/patrol-car-candidates?slot_id=${slot}` },
  appointment: { label: "預約 ID", path: (id) => `/appointments/${id}` },
  "doctor-appointments": {
    label: "醫師 ID", date: "optional", schedule: "appointments",
    path(id, _slot, date) {
      const query = new URLSearchParams({ doctor_id: id });
      if (date) query.set("date", date);
      return "/appointments?" + query;
    },
  },
  "doctor-slots": {
    label: "醫師 ID", date: "required", schedule: "slots",
    path(id, _slot, date) {
      const nextDay = new Date(date + "T00:00:00Z");
      nextDay.setUTCDate(nextDay.getUTCDate() + 1);
      const query = new URLSearchParams({
        starts_from: appDayStart(date),
        starts_before: appDayStart(nextDay.toISOString().slice(0, 10)),
        free_only: "true",
      });
      return `/doctors/${id}/slots?` + query;
    },
  },
  alternatives: { label: "預約 ID", path: (id) => `/appointments/${id}/alternatives` },
  status: { path: () => "/graph/sync-status" },
  events: { path: () => "/graph/sync-events?status=failed&limit=20" },
  health: { path: () => "/health" },
};
let busy = false;

const timeFormat = new Intl.DateTimeFormat("zh-TW", {
  timeZone: appTimezone, year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const zoneFormat = new Intl.DateTimeFormat("en", { timeZone: appTimezone, timeZoneName: "longOffset" });
const appointmentStatuses = {
  requested: "已提出", confirmed: "已確認", done: "已完成", cancelled: "已取消", rescheduled: "已改期",
};

function appDayStart(date) {
  const midnight = date + "T00:00:00";
  const offsetAt = (time) => zoneFormat.formatToParts(time)
    .find(({ type }) => type === "timeZoneName").value.slice(3) || "+00:00";
  const estimated = new Date(midnight + offsetAt(new Date(midnight + "Z")));
  return midnight + offsetAt(estimated);
}

function updateFields() {
  const spec = operations[operation.value];
  byId("record-field").hidden = !spec.label;
  byId("record-id").disabled = !spec.label;
  const previousLabel = byId("record-label").textContent;
  if (previousLabel !== spec.label && (previousLabel === "醫師 ID" || spec.label === "醫師 ID")) {
    byId("record-id").value = "";
  }
  byId("record-label").textContent = spec.label ?? "";
  const needsSlot = operation.value === "cars";
  byId("slot-field").hidden = !needsSlot;
  byId("slot-id").disabled = !needsSlot;
  byId("date-field").hidden = !spec.date;
  byId("schedule-date").disabled = !spec.date;
  byId("schedule-date").required = spec.date === "required";
  byId("date-label").textContent = spec.date === "required" ? "日期" : "日期（選填）";
}

function renderSchedule(data, kind) {
  const slots = kind === "slots";
  const items = slots ? data : data.items;
  if (!Array.isArray(items)) return;
  const total = slots ? items.length : data.total;
  const rows = items.map((item) => {
    const row = document.createElement("tr");
    const fields = [
      "#" + (slots ? item.slot_id : item.appointment_id),
      timeFormat.format(new Date(slots ? item.starts_at : item.scheduled_start)),
      timeFormat.format(new Date(slots ? item.ends_at : item.scheduled_end)),
      slots ? (item.slot_type === "emergency" ? "緊急時段" : "可用") : (appointmentStatuses[item.status] ?? item.status),
    ];
    for (const value of fields) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  });
  byId("schedule-heading").textContent = slots ? "醫師可用時段" : "醫師預約時間";
  const count = total > items.length ? `顯示 ${items.length} / ${total} 筆` : `${items.length} 筆`;
  byId("schedule-count").textContent = items.length ? count + " · " + appTimezone : "查無符合的資料。";
  byId("schedule-items").replaceChildren(...rows);
  byId("schedule-rows").hidden = !items.length;
  byId("schedule-panel").hidden = false;
  byId("schedule-heading").scrollIntoView({ block: "nearest" });
}

async function request(path, { graph = false, health = false, schedule = null } = {}) {
  if (busy) return;
  busy = true;
  const submitButtons = [graphForm.querySelector("button"), apiForm.querySelector("button")];
  for (const button of submitButtons) button.disabled = true;
  const url = new URL(".." + (health ? "" : apiPrefix) + path, location.href);
  const headers = { Accept: "application/json" };
  const token = byId("token").value.trim().replace(/^Bearer\s+/i, "");
  if (!health && token) headers.Authorization = "Bearer " + token;
  byId("endpoint").textContent = "GET " + url.pathname + url.search;
  statusPill.textContent = "處理中";
  statusPill.dataset.state = "";
  byId("activity").textContent = "等待伺服器回應…";
  byId("response").textContent = "—";
  byId("schedule-panel").hidden = true;

  try {
    const start = performance.now();
    const response = await fetch(url, { headers, signal: AbortSignal.timeout(30_000) });
    const raw = await response.text();
    let data;
    try {
      data = JSON.parse(raw);
    } catch {
      data = null;
    }
    statusPill.textContent = `HTTP ${response.status}`;
    statusPill.dataset.state = response.ok ? "ok" : "error";
    byId("activity").textContent = [`${Math.round(performance.now() - start)} ms`, data?.detail]
      .filter(Boolean).join(" · ");
    byId("response").textContent = data === null ? raw || "（無內容）" : JSON.stringify(data, null, 2);
    byId("response-panel").open = !(response.ok && ((graph && data?.center) || (schedule && data)));
    if (response.ok && schedule && data) renderSchedule(data, schedule);
    if (response.ok && graph && data?.center) {
      try {
        const { renderNeighborhood } = await import("./" + graphRenderer);
        renderNeighborhood(data, {
          append: graph === "expand",
          onExpand: (type, id) => request(graphPath(type, id, "1"), { graph: "expand" }),
        });
        byId("graph-heading").scrollIntoView({ block: "nearest" });
      } catch (error) {
        byId("response-panel").open = true;
        byId("activity").textContent += " · 圖形無法顯示（" + error.message + "）";
      }
    }
  } catch (error) {
    statusPill.textContent = "無法完成";
    statusPill.dataset.state = "error";
    byId("activity").textContent = error.name === "TimeoutError" ? "等待 API 回應逾時。" : "無法連線至 API。";
  } finally {
    busy = false;
    for (const button of submitButtons) button.disabled = false;
  }
}

function graphPath(type, id, depth) {
  const query = new URLSearchParams({
    entity_type: type,
    entity_id: id,
    depth,
    max_nodes: byId("max-nodes").value,
  });
  for (const type of byId("relationship-types").value.split(",").map((value) => value.trim().toUpperCase())) {
    if (type) query.append("relationship_types", type);
  }
  return "/graph/neighborhoods?" + query;
}

graphForm.addEventListener("submit", (event) => {
  event.preventDefault();
  request(graphPath(byId("entity-type").value, byId("entity-id").value, byId("graph-depth").value), { graph: "replace" });
});

apiForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const spec = operations[operation.value];
  const path = spec.path(byId("record-id").value, byId("slot-id").value, byId("schedule-date").value);
  request(path, { health: operation.value === "health", schedule: spec.schedule });
});

byId("doctor-appointments").addEventListener("click", ({ currentTarget }) => {
  if (busy) return;
  operation.value = "doctor-appointments";
  updateFields();
  byId("record-id").value = currentTarget.dataset.doctorId;
  apiForm.requestSubmit();
});

operation.addEventListener("change", updateFields);
updateFields();
