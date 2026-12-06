import { NVL, d3ForceLayoutType } from "@neo4j-nvl/base";
import { ClickInteraction, DragNodeInteraction, PanInteraction, ZoomInteraction } from "@neo4j-nvl/interaction-handlers";
import { renderNodeDetails } from "./assets/relationships.js";

const byId = (id) => document.getElementById(id);
const stage = byId("graph-stage");
const picker = byId("selected-node");
const expandButton = byId("expand-node");
const styles = {
  Appointment: ["預約", "#7da5db"], Patient: ["病人", "#6dbeb0"], Doctor: ["醫師", "#a498d5"],
  PatrolCar: ["巡迴車", "#e1ac6e"], TimeSlot: ["時段", "#9ab5cb"], Location: ["地點", "#77bacb"],
  Area: ["區域", "#a4c9bd"], Clinic: ["診所", "#9bafda"], Specialty: ["科別", "#bea7d9"],
  CrewMember: ["車組", "#dbba8e"], Equipment: ["設備", "#c0c79d"], Route: ["路線", "#7fa0a8"],
  TrafficEvent: ["交通事件", "#d59881"], EmergencyAlert: ["緊急警報", "#d88b98"], Unavailability: ["不可用", "#b4a4a6"],
};
const expandable = { Patient: "patient", Appointment: "appointment", PatrolCar: "patrol_car" };
const nodes = new Map();
const edges = new Map();
let visualization;
let interactions = [];
let selectedId;
let onExpand;
let mayBeStale = false;
let isTruncated = false;

const describe = (node) => `${styles[node.label]?.[0] ?? node.label} #${node.source_id}`;
const fit = () => visualization?.fit([...nodes.keys()]);

function selectNode(id) {
  const node = nodes.get(id);
  if (!node) return;
  const updates = [{ id, selected: true }];
  if (selectedId && selectedId !== id) updates.push({ id: selectedId, selected: false });
  selectedId = id;
  visualization.addAndUpdateElementsInGraph(updates, []);
  picker.value = id;
  expandButton.hidden = !(node.label in expandable);
  renderNodeDetails(id, nodes, edges.values(), describe);
}

function expandNode(id) {
  const node = nodes.get(id);
  const type = expandable[node?.label];
  if (type) onExpand(type, node.source_id);
}

function startScene(graphNodes, graphEdges) {
  stage.replaceChildren();
  stage.tabIndex = 0;
  let fitPending = true;
  visualization = new NVL(stage, graphNodes, graphEdges, {
    instanceId: "healthcare",
    layout: d3ForceLayoutType,
    renderer: "canvas",
    disableTelemetry: true,
    styling: { selectedBorderColor: "#126276", defaultRelationshipColor: "#6f8591" },
  }, {
    onLayoutDone: () => {
      if (!fitPending) return;
      fitPending = false;
      requestAnimationFrame(fit);
    },
  });
  const click = new ClickInteraction(visualization);
  click.updateCallback("onNodeClick", ({ id }) => selectNode(id));
  click.updateCallback("onNodeDoubleClick", ({ id }) => expandNode(id));
  interactions = [
    click, new DragNodeInteraction(visualization), new PanInteraction(visualization), new ZoomInteraction(visualization),
  ];
}

byId("graph-fit").addEventListener("click", fit);
byId("zoom-in").addEventListener("click", () => visualization?.setZoom(visualization.getScale() * 1.22));
byId("zoom-out").addEventListener("click", () => visualization?.setZoom(visualization.getScale() / 1.22));
picker.addEventListener("change", () => selectNode(picker.value));
expandButton.addEventListener("click", () => expandNode(selectedId));
stage.addEventListener("keydown", (event) => {
  const offset = {
    ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20],
  }[event.key];
  if (!visualization || !selectedId || !offset) return;
  const { x, y } = visualization.getPositionById(selectedId);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return;
  event.preventDefault();
  visualization.setNodePositions([{ id: selectedId, x: x + offset[0], y: y + offset[1] }]);
});

export function renderNeighborhood(graph, { append = false, onExpand: expand } = {}) {
  onExpand = expand;
  if (!append) {
    for (const interaction of interactions) interaction.destroy();
    visualization?.destroy();
    visualization = null;
    selectedId = null;
    nodes.clear();
    edges.clear();
    mayBeStale = false;
    isTruncated = false;
  }

  const graphNodes = [];
  const graphEdges = [];
  for (const node of [graph.center, ...graph.nodes]) {
    if (nodes.has(node.id)) continue;
    nodes.set(node.id, node);
    graphNodes.push({
      id: node.id,
      captions: [
        { value: styles[node.label]?.[0] ?? node.label, styles: ["bold"] },
        { value: "#" + node.source_id },
      ],
      color: styles[node.label]?.[1] ?? "#9aabb5",
      size: node.id === graph.center.id ? 32 : 27,
    });
  }
  for (const edge of graph.edges) {
    if (edges.has(edge.id) || !nodes.has(edge.source) || !nodes.has(edge.target)) continue;
    edges.set(edge.id, edge);
    graphEdges.push({ id: "relationship:" + edge.id, from: edge.source, to: edge.target, type: edge.type });
  }
  if (!visualization) startScene(graphNodes, graphEdges);
  else if (graphNodes.length || graphEdges.length) visualization.addAndUpdateElementsInGraph(graphNodes, graphEdges);

  picker.replaceChildren(...[...nodes.values()].map((node) => new Option(describe(node), node.id)));
  selectNode(append ? selectedId ?? graph.center.id : graph.center.id);
  byId("graph-count").textContent = `${nodes.size} 個節點 · ${edges.size} 條關係`;
  mayBeStale ||= graph.graph_may_be_stale;
  isTruncated ||= graph.truncated;
  const status = byId("graph-status");
  status.textContent = [
    mayBeStale ? "部分資料可能仍在同步。" : "",
    isTruncated ? "已達回傳上限，圖中只顯示部分關係。" : "",
  ].filter(Boolean).join(" ");
  status.hidden = !status.textContent;
  stage.dataset.ready = "";
  byId("graph-tools").hidden = false;
  byId("graph-details").hidden = false;
  byId("nvl-inspector").hidden = false;
}
