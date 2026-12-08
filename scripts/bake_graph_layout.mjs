// One-shot fcose, same options as the browser, written onto the graph files.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire("/tmp/hci-fcose/package.json");
globalThis.self = globalThis;
const cytoscape = require("cytoscape");
const fcose = require("cytoscape-fcose");

cytoscape.use(fcose);

const LAYOUT_EDGE_TYPES = new Set([
  "PART_OF",
  "LEADS",
  "COAUTHOR",
  "POSSIBLE_DUPLICATE",
  "SHARED_LEADER",
  "SAME_DOMAIN",
  "SAME_TOPIC",
]);

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "docs", "data", "graphs");

function bake(graph) {
  const elements = [];
  for (const node of graph.nodes || []) {
    elements.push({
      data: {
        id: node.id,
        type: node.type,
        lab_count: node.data?.lab_count || 0,
      },
    });
  }
  for (const edge of graph.edges || []) {
    if (!LAYOUT_EDGE_TYPES.has(edge.type)) continue;
    elements.push({
      data: { id: edge.id, source: edge.source, target: edge.target, type: edge.type },
    });
  }
  const cy = cytoscape({ elements, headless: true, styleEnabled: true });
  cy.nodes('[type = "Organization"]').forEach((org) => {
    const labsN = Number(org.data("lab_count") || 0);
    const deg = org.connectedEdges('[type = "PART_OF"]').length || org.degree();
    const size = Math.min(42, 22 + Math.sqrt(Math.max(labsN || deg, 1)) * 4.5);
    org.style("width", size);
    org.style("height", size);
  });
  cy.nodes('[type = "Lab"]').forEach((lab) => {
    const deg = Math.max(1, lab.degree());
    const size = Math.min(28, 14 + Math.sqrt(deg) * 3);
    lab.style("width", size);
    lab.style("height", size);
  });
  const n = cy.nodes().length;
  if (!n) {
    cy.destroy();
    return graph;
  }
  cy.layout({
    name: "fcose",
    quality: n > 1200 ? "default" : "proof",
    randomize: true,
    animate: false,
    nodeRepulsion: () => 8000,
    idealEdgeLength: () => 80,
    edgeElasticity: () => 0.7,
    nestingFactor: 0.1,
    gravity: 0.4,
    gravityRange: 3.8,
    gravityCompound: 1.0,
    gravityRangeCompound: 1.5,
    numIter: 3000,
    tile: true,
    tilingPaddingVertical: 15,
    tilingPaddingHorizontal: 15,
    packComponents: true,
    initialEnergyOnIncremental: 0.3,
    nodeDimensionsIncludeLabels: false,
    fit: false,
  }).run();
  const pos = new Map();
  cy.nodes().forEach((node) => {
    pos.set(node.id(), {
      x: Math.round(node.position("x") * 10) / 10,
      y: Math.round(node.position("y") * 10) / 10,
    });
  });
  cy.destroy();
  for (const node of graph.nodes || []) {
    const p = pos.get(node.id);
    if (!p) continue;
    node.data = node.data || {};
    node.data.x = p.x;
    node.data.y = p.y;
  }
  graph.layout = "fcose";
  return graph;
}

const names = process.argv.slice(2);
const files = names.length ? names : readdirSync(root).filter((name) => name.endsWith(".json"));
for (const name of files) {
  const path = name.includes("/") ? name : join(root, name);
  const started = Date.now();
  const graph = JSON.parse(readFileSync(path, "utf8"));
  bake(graph);
  writeFileSync(path, JSON.stringify(graph));
  console.log(`${name} nodes=${graph.nodes.length} ${Date.now() - started}ms`);
}
