export function renderNodeDetails(id, nodes, edges, describe) {
  const node = nodes.get(id);
  document.getElementById("graph-selection").textContent = describe(node);
  const appointments = document.getElementById("doctor-appointments");
  appointments.hidden = node.label !== "Doctor";
  appointments.dataset.doctorId = node.label === "Doctor" ? node.source_id : "";

  const groups = new Map();
  const neighbors = new Set();
  for (const edge of edges) {
    const outgoing = edge.source === id;
    if (!outgoing && edge.target !== id) continue;
    const other = outgoing ? edge.target : edge.source;
    const direction = outgoing ? "→" : "←";
    const key = JSON.stringify([direction, edge.type, other]);
    const group = groups.get(key) ?? { direction, type: edge.type, other, count: 0 };
    group.count++;
    groups.set(key, group);
    neighbors.add(other);
  }

  const rows = [];
  for (const { direction, type, other, count } of groups.values()) {
    const row = document.createElement("li");
    const kind = document.createElement("code");
    kind.textContent = direction + " " + type;
    row.append(kind, " " + describe(nodes.get(other)));
    if (count > 1) {
      const total = document.createElement("span");
      total.className = "relationship-count";
      total.textContent = ` · ${count} ${type === "STAFFED_BY" ? "個班次" : "筆關係"}`;
      row.append(total);
    }
    rows.push(row);
  }
  if (!rows.length) {
    const row = document.createElement("li");
    row.textContent = "這個節點目前沒有可顯示的關係。";
    rows.push(row);
  }
  document.getElementById("graph-relationships").replaceChildren(...rows);
  return neighbors;
}
