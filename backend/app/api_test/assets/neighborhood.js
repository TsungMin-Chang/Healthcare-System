import { renderNodeDetails } from "./relationships.js";

export const renderNeighborhood = (() => {
  const stage = document.getElementById("graph-stage");
  const canvas = document.getElementById("graph-edges");
  const layer = document.getElementById("graph-nodes");
  const context = canvas.getContext("2d");
  const labels = {
    Appointment: "預約", Patient: "病人", Doctor: "醫師", PatrolCar: "巡迴車",
    TimeSlot: "時段", Location: "地點", Area: "區域", Clinic: "診所",
    Specialty: "科別", CrewMember: "車組", Equipment: "設備", Route: "路線",
    TrafficEvent: "交通事件", EmergencyAlert: "緊急警報", Unavailability: "不可用",
  };
  const nodes = new Map();
  const buttons = new Map();
  const positions = new Map();
  const view = { x: 0, y: 0, scale: 1 };
  let edges = [];
  let selected = null;
  let gesture = null;
  let frame = 0;
  const nodeRadius = 35;

  const describe = (node) => (labels[node.label] ?? node.label) + " #" + node.source_id;

  function draw() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      layer.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
      if (!context) return;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const width = Math.round(stage.clientWidth * ratio);
      const height = Math.round(stage.clientHeight * ratio);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.clearRect(0, 0, width, height);
      context.setTransform(ratio * view.scale, 0, 0, ratio * view.scale, ratio * view.x, ratio * view.y);
      for (const edge of edges) {
        const source = positions.get(edge.source);
        const target = positions.get(edge.target);
        const dx = target.x - source.x;
        const dy = target.y - source.y;
        const distance = Math.hypot(dx, dy);
        if (distance <= 2 * nodeRadius) continue;
        const ux = dx / distance;
        const uy = dy / distance;
        const x = target.x - ux * (nodeRadius + 2);
        const y = target.y - uy * (nodeRadius + 2);
        const active = edge.source === selected || edge.target === selected;
        context.strokeStyle = active ? "#155e75" : "#a8b7c7";
        context.fillStyle = context.strokeStyle;
        context.lineWidth = (active ? 1.8 : 1) / view.scale;
        context.beginPath();
        context.moveTo(source.x + ux * nodeRadius, source.y + uy * nodeRadius);
        context.lineTo(x, y);
        context.stroke();
        context.beginPath();
        context.moveTo(x, y);
        context.lineTo(x - ux * 8 + uy * 4, y - uy * 8 - ux * 4);
        context.lineTo(x - ux * 8 - uy * 4, y - uy * 8 + ux * 4);
        context.fill();
      }
    });
  }

  function moveNode(id, x, y) {
    positions.set(id, { x, y });
    const button = buttons.get(id);
    button.style.left = x + "px";
    button.style.top = y + "px";
  }

  function fit() {
    if (!positions.size) return;
    const xs = [...positions.values()].map(({ x }) => x);
    const ys = [...positions.values()].map(({ y }) => y);
    const left = Math.min(...xs);
    const right = Math.max(...xs);
    const top = Math.min(...ys);
    const bottom = Math.max(...ys);
    view.scale = Math.max(0.04, Math.min(1.15, (stage.clientWidth - 20) / (right - left + 100),
      (stage.clientHeight - 20) / (bottom - top + 100)));
    view.x = (stage.clientWidth - (left + right) * view.scale) / 2;
    view.y = (stage.clientHeight - (top + bottom) * view.scale) / 2;
    draw();
  }

  function zoom(factor, x = stage.clientWidth / 2, y = stage.clientHeight / 2) {
    if (!positions.size) return;
    const scale = Math.max(Math.min(0.22, view.scale), Math.min(3, view.scale * factor));
    const change = scale / view.scale;
    view.x = x - (x - view.x) * change;
    view.y = y - (y - view.y) * change;
    view.scale = scale;
    draw();
  }

  function selectNode(id) {
    selected = id;
    const neighbors = renderNodeDetails(id, nodes, edges, describe);
    for (const [nodeId, button] of buttons) {
      button.setAttribute("aria-pressed", String(nodeId === id));
      button.classList.toggle("muted-node", nodeId !== id && !neighbors.has(nodeId));
    }
    draw();
  }

  function placeInRings(ids, radius) {
    let offset = 0;
    while (offset < ids.length) {
      const count = Math.min(ids.length - offset, Math.floor(2 * Math.PI * radius / 120));
      for (let index = 0; index < count; index++) {
        const angle = 2 * Math.PI * index / count - Math.PI / 2;
        moveNode(ids[offset + index], radius * Math.cos(angle), radius * Math.sin(angle));
      }
      offset += count;
      radius += 112;
    }
    return radius;
  }

  stage.addEventListener("pointerdown", (event) => {
    if (gesture || !positions.size || event.button !== 0) return;
    const button = event.target.closest(".graph-node");
    const id = button?.dataset.nodeId;
    const origin = positions.get(id) ?? view;
    gesture = { id, pointerId: event.pointerId, x: event.clientX, y: event.clientY, origin: { ...origin } };
    (button ?? stage).setPointerCapture(event.pointerId);
    stage.classList.add("dragging");
  });
  stage.addEventListener("pointermove", (event) => {
    if (gesture?.pointerId !== event.pointerId) return;
    const dx = event.clientX - gesture.x;
    const dy = event.clientY - gesture.y;
    if (gesture.id) {
      moveNode(gesture.id, gesture.origin.x + dx / view.scale, gesture.origin.y + dy / view.scale);
    } else {
      view.x = gesture.origin.x + dx;
      view.y = gesture.origin.y + dy;
    }
    draw();
  });
  stage.addEventListener("lostpointercapture", (event) => {
    if (gesture?.pointerId !== event.pointerId) return;
    gesture = null;
    stage.classList.remove("dragging");
  });
  stage.addEventListener("wheel", (event) => {
    if (!positions.size) return;
    event.preventDefault();
    const bounds = stage.getBoundingClientRect();
    zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX - bounds.left, event.clientY - bounds.top);
  }, { passive: false });
  stage.addEventListener("keydown", (event) => {
    const id = event.target.closest(".graph-node")?.dataset.nodeId;
    const offset = {
      ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20],
    }[event.key];
    if (!id || !offset) return;
    event.preventDefault();
    const { x, y } = positions.get(id);
    moveNode(id, x + offset[0], y + offset[1]);
    draw();
  });
  document.getElementById("zoom-in").addEventListener("click", () => zoom(1.22));
  document.getElementById("zoom-out").addEventListener("click", () => zoom(1 / 1.22));
  document.getElementById("graph-fit").addEventListener("click", fit);
  new ResizeObserver(fit).observe(stage);

  return (graph) => {
    nodes.clear();
    buttons.clear();
    positions.clear();
    layer.replaceChildren();
    const center = graph.center.id;
    for (const node of [graph.center, ...graph.nodes]) nodes.set(node.id, node);
    edges = graph.edges.filter((edge) => nodes.has(edge.source) && nodes.has(edge.target));
    for (const [id, node] of nodes) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "graph-node";
      button.dataset.nodeId = id;
      button.dataset.nodeType = node.label;
      button.classList.toggle("center-node", id === center);
      const title = document.createElement("span");
      title.textContent = labels[node.label] ?? node.label;
      const identifier = document.createElement("code");
      identifier.textContent = "#" + node.source_id;
      button.append(title, identifier);
      button.addEventListener("click", () => selectNode(id));
      buttons.set(id, button);
      layer.append(button);
    }
    const adjacent = new Set();
    for (const edge of edges) {
      if (edge.source === center) adjacent.add(edge.target);
      if (edge.target === center) adjacent.add(edge.source);
    }
    adjacent.delete(center);
    moveNode(center, 0, 0);
    const outer = [...nodes.keys()].filter((id) => id !== center && !adjacent.has(id));
    placeInRings(outer, placeInRings([...adjacent], 125));
    document.getElementById("graph-count").textContent = `${nodes.size} 個節點 · ${edges.length} 條關係`;
    const status = document.getElementById("graph-status");
    status.textContent = [
      graph.graph_may_be_stale ? "部分資料可能仍在同步。" : "",
      graph.truncated ? "已達回傳上限，圖中只顯示部分關係。" : "",
    ].filter(Boolean).join(" ");
    status.hidden = !status.textContent;
    stage.dataset.ready = "";
    document.getElementById("graph-tools").hidden = false;
    document.getElementById("graph-details").hidden = false;
    selectNode(center);
    fit();
  };
})();
