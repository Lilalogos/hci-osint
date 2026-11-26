/* HCI OSINT frontend */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const COLORS = {
  Lab: "#3b82f6",
  Organization: "#8b5cf6",
  Individual: "#22c55e",
  Website: "#e6c07b",
  Domain: "#f07178",
  Location: "#7fd99a",
  Document: "#94a3b8",
  Email: "#fb923c",
  Phone: "#f472b6",
  SocialAccount: "#38bdf8",
  Username: "#c084fc",
};

const TYPE_LABELS = {
  Lab: "Лаборатория",
  Organization: "Организация",
  Individual: "Человек",
  Website: "Сайт",
  Domain: "Домен",
  Location: "Локация",
  Document: "Документ",
  Email: "Email",
  Phone: "Телефон",
  SocialAccount: "Соцсеть",
  Username: "Username",
};

const DEFAULT_VISIBLE_TYPES = new Set(["Lab", "Organization", "Individual"]);

/** Edge types that form the community graph (shown by default). */
const COMMUNITY_EDGE_TYPES = new Set([
  "PART_OF",
  "LEADS",
  "COAUTHOR",
  "POSSIBLE_DUPLICATE",
  "SAME_CITY",
  "SAME_DOMAIN",
  "SHARED_LEADER",
  "SIMILAR_NAME",
]);

/** web = org cobweb (default), graph = full detail, list = table */
let graphViewMode = "web";

const EDGE_INFO = {
  PART_OF: {
    title: "Входит в организацию",
    desc: "Лаборатория или подразделение относится к вузу / институту / организации.",
  },
  LEADS: {
    title: "Руководит",
    desc: "Человек указан как руководитель (директор, head, PI) этой лаборатории.",
  },
  HAS_WEBSITE: {
    title: "Есть сайт",
    desc: "У лаборатории есть веб-страница; стрелка ведёт к узлу сайта.",
  },
  ON_DOMAIN: {
    title: "На домене",
    desc: "Сайт размещён на этом домене (например, uni.edu).",
  },
  LOCATED_IN: {
    title: "Расположена в",
    desc: "Связь с городом или страной (география лаборатории).",
  },
  IN_CITY: {
    title: "В городе",
    desc: "Лаборатория или организация находится в указанном городе.",
  },
  IN_COUNTRY: {
    title: "В стране",
    desc: "Лаборатория или организация относится к указанной стране.",
  },
  COAUTHOR: {
    title: "Соавторы",
    desc: "Два руководителя / лаборатории вместе фигурируют в недавних публикациях (OpenAlex).",
  },
  POSSIBLE_DUPLICATE: {
    title: "Возможный дубликат",
    desc: "Похожие названия лабораторий или общие руководители — стоит проверить вручную.",
  },
  SAME_CITY: {
    title: "Один город",
    desc: "Организации связаны через лаборатории в одном городе — географический кластер.",
  },
  SAME_DOMAIN: {
    title: "Общий домен",
    desc: "Лаборатории организаций сидят на одном веб-домене.",
  },
  SHARED_LEADER: {
    title: "Общий руководитель",
    desc: "Один человек руководит лабораториями в разных организациях.",
  },
  SIMILAR_NAME: {
    title: "Похожие названия",
    desc: "Названия организаций похожи (возможные дубликаты или родственные структуры).",
  },
  AUTHORED: {
    title: "Авторство",
    desc: "Связь человека с публикацией / работой.",
  },
  HAS_EMAIL: {
    title: "Email",
    desc: "Найденный адрес электронной почты, связанный с узлом.",
  },
  HAS_PHONE: {
    title: "Телефон",
    desc: "Найденный телефонный номер, связанный с узлом.",
  },
  HAS_SOCIAL: {
    title: "Соцсеть",
    desc: "Аккаунт в социальной сети или на профессиональной платформе.",
  },
  HAS_USERNAME: {
    title: "Username",
    desc: "Обнаруженный ник / username, связанный с узлом.",
  },
  BREACHED: {
    title: "Утечка / breach",
    desc: "Связь с находкой об утечке данных (OSINT).",
  },
};

let cy = null;
let feedOffset = 0;
const FEED_PAGE = 100;
let labsListCache = [];
let labMap = null;
let labMapLayer = null;
// По умолчанию показываем только лаборатории и организации
const hiddenTypes = new Set(
  Object.keys(TYPE_LABELS).filter((t) => !DEFAULT_VISIBLE_TYPES.has(t))
);

// ---- tabs ----
$$("#tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$("#tabs button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    $$(".tab").forEach((t) => t.classList.remove("active"));
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "summary") loadSummary();
    if (btn.dataset.tab === "feed" && !$("#feedList").children.length) loadFeed(true);
    if (btn.dataset.tab === "osint") loadOsint();
    if (btn.dataset.tab === "map") {
      // Recreate/refresh after tab becomes visible (Leaflet needs non-zero size)
      setTimeout(() => {
        loadMap();
        setTimeout(() => labMap && labMap.invalidateSize(), 120);
      }, 40);
    }
    location.hash = btn.dataset.tab;
  });
});
if (location.hash) {
  const t = location.hash.slice(1);
  const btn = $(`#tabs button[data-tab="${t}"]`);
  if (btn) btn.click();
}

// ---- cytoscape ----
function initCy() {
  cy = cytoscape({
    container: $("#cy"),
    style: [
      {
        selector: "node",
        style: {
          label: "",
          "background-color": "data(color)",
          color: "#e2e8f0",
          "font-size": 10,
          "font-weight": 500,
          "text-wrap": "wrap",
          "text-max-width": 120,
          "text-valign": "bottom",
          "text-margin-y": 8,
          "text-outline-width": 3,
          "text-outline-color": "#0f172a",
          "text-opacity": 0,
          width: 20,
          height: 20,
          "border-width": 2,
          "border-color": "rgba(196, 181, 253, 0.55)",
          "overlay-padding": 6,
          "overlay-opacity": 0,
        },
      },
      {
        selector: 'node[type = "Lab"]',
        style: {
          shape: "ellipse",
          width: 18,
          height: 18,
          "background-color": "#3b82f6",
          "border-color": "#93c5fd",
        },
      },
      {
        selector: 'node[type = "Organization"]',
        style: {
          shape: "round-rectangle",
          width: 28,
          height: 28,
          "font-size": 11,
          "font-weight": 700,
          "background-color": "#8b5cf6",
          "border-width": 2.5,
          "border-color": "#ddd6fe",
        },
      },
      {
        selector: 'node[type = "Individual"]',
        style: {
          shape: "ellipse",
          width: 12,
          height: 12,
          "font-size": 8,
          "background-color": "#22c55e",
          "border-color": "#86efac",
        },
      },
      {
        selector: "node:selected",
        style: {
          "border-width": 3,
          "border-color": "#ffffff",
          "z-index": 20,
        },
      },
      {
        selector: "node.dimmed",
        style: { opacity: 0.15 },
      },
      {
        selector: "node.highlight",
        style: {
          opacity: 1,
          "border-width": 3,
          "border-color": "#f5f3ff",
          "z-index": 15,
        },
      },
      {
        selector: "edge",
        style: {
          width: 1.2,
          "line-color": "#64748b",
          "target-arrow-color": "#64748b",
          "target-arrow-shape": "none",
          "curve-style": "bezier",
          "control-point-step-size": 40,
          label: "",
          events: "yes",
          opacity: 0.35,
        },
      },
      {
        selector: 'edge[type = "PART_OF"]',
        style: {
          width: 1.6,
          "line-color": "#a78bfa",
          "target-arrow-shape": "triangle",
          "target-arrow-color": "#a78bfa",
          "arrow-scale": 0.7,
          opacity: 0.45,
        },
      },
      {
        selector: 'edge[type = "LEADS"]',
        style: {
          width: 1.2,
          "line-color": "#c4b5fd",
          "target-arrow-shape": "triangle",
          "target-arrow-color": "#c4b5fd",
          "arrow-scale": 0.65,
          opacity: 0.4,
        },
      },
      {
        selector: "edge:selected, edge.highlight",
        style: {
          width: 2.8,
          "line-color": "#e9d5ff",
          "target-arrow-color": "#e9d5ff",
          opacity: 0.95,
          "z-index": 999,
        },
      },
      {
        selector: "edge.dimmed",
        style: { opacity: 0.05 },
      },
      {
        selector: 'edge[type = "COAUTHOR"]',
        style: {
          "line-color": "#f0abfc",
          width: 2,
          opacity: 0.5,
        },
      },
      {
        selector: 'edge[type = "POSSIBLE_DUPLICATE"]',
        style: {
          "line-color": "#fb7185",
          width: 1.2,
          "line-style": "dashed",
          opacity: 0.35,
        },
      },
      {
        selector: 'edge[type = "SAME_CITY"]',
        style: {
          "line-color": "#475569",
          width: 1,
          opacity: 0.22,
        },
      },
      {
        selector: 'edge[type = "SAME_DOMAIN"]',
        style: {
          "line-color": "#818cf8",
          width: 1.5,
          opacity: 0.4,
        },
      },
      {
        selector: 'edge[type = "SHARED_LEADER"]',
        style: {
          "line-color": "#e879f9",
          width: 2,
          opacity: 0.5,
        },
      },
      {
        selector: 'edge[type = "SIMILAR_NAME"]',
        style: {
          "line-color": "#6366f1",
          width: 1,
          "line-style": "dashed",
          opacity: 0.25,
        },
      },
    ],
    layout: { name: "preset", fit: true },
    wheelSensitivity: 0.25,
    minZoom: 0.15,
    maxZoom: 3.5,
  });

  cy.on("tap", "node", (evt) => {
    evt.stopPropagation();
    const node = evt.target;
    hideEdgePanel();
    highlightNeighborhood(node);
    showNode(node.id());
  });
  cy.on("dbltap", "node", (evt) => {
    expandNode(evt.target.id());
  });
  cy.on("tap", "edge", (evt) => {
    evt.stopPropagation();
    showEdge(evt.target);
  });
  cy.on("tap", (evt) => {
    if (evt.target === cy) {
      cy.$("edge:selected").unselect();
      clearNeighborhoodHighlight();
      hideEdgePanel();
    }
  });
  cy.on("mouseover", "node", (evt) => {
    const node = evt.target;
    node.style("label", "data(label)");
    node.style("text-opacity", 1);
    node.style("z-index", 999);
  });
  cy.on("mouseout", "node", () => {
    updateLabelDensity();
  });
  cy.on("zoom pan", () => updateLabelDensity());
  buildLegend();
}

function highlightNeighborhood(node) {
  if (!cy) return;
  const hood = node.closedNeighborhood();
  cy.batch(() => {
    cy.elements().addClass("dimmed").removeClass("highlight");
    hood.removeClass("dimmed").addClass("highlight");
    node.connectedEdges().addClass("highlight");
  });
}

function clearNeighborhoodHighlight() {
  if (!cy) return;
  cy.elements().removeClass("dimmed highlight");
}

function buildLegend() {
  const body = $("#legendBody");
  if (!body) return;
  body.innerHTML = "";
  const types = ["Lab", "Organization", "Individual"];
  types.forEach((type) => {
    const color = COLORS[type];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "legend-item" + (hiddenTypes.has(type) ? " off" : "");
    btn.dataset.type = type;
    btn.innerHTML = `<span class="legend-dot" style="background:${color}"></span><span>${TYPE_LABELS[type] || type}</span>`;
    btn.onclick = () => toggleLegendType(type, btn);
    body.appendChild(btn);
  });
  const hint = document.createElement("div");
  hint.className = "legend-hint";
  hint.textContent =
    "Круг = лаб / человек · квадрат = организация. Клик подсвечивает соседей. Zoom — подписи.";
  body.appendChild(hint);
  const toggle = $("#legendToggle");
  if (toggle) {
    toggle.onclick = () => {
      const box = $("#graphLegend");
      box.classList.toggle("collapsed");
      toggle.setAttribute("aria-expanded", String(!box.classList.contains("collapsed")));
    };
  }
}

function toggleLegendType(type, btn) {
  if (hiddenTypes.has(type)) {
    hiddenTypes.delete(type);
    btn.classList.remove("off");
  } else {
    hiddenTypes.add(type);
    btn.classList.add("off");
  }
  applyLegendFilter();
  // Relayout visible subset so the graph doesn't stay as a broken sausage
  if (cy && cy.nodes(":visible").length > 0) {
    applyLayout();
  }
}

function applyLegendFilter() {
  if (!cy) return;
  cy.batch(() => {
    cy.nodes().forEach((n) => {
      const t = n.data("type");
      n.style("display", hiddenTypes.has(t) ? "none" : "element");
    });
    cy.edges().forEach((e) => {
      const src = e.source();
      const tgt = e.target();
      const endsHidden =
        src.style("display") === "none" || tgt.style("display") === "none";
      const isCommunity = COMMUNITY_EDGE_TYPES.has(e.data("type"));
      e.style("display", !endsHidden && isCommunity ? "element" : "none");
    });
  });
}

function hideEdgePanel() {
  const p = $("#edgePanel");
  if (p) p.hidden = true;
}

function showEdge(edge) {
  const panel = $("#edgePanel");
  if (!panel) return;
  const type = edge.data("type") || "";
  const info = EDGE_INFO[type] || {
    title: type || "Связь",
    desc: "Тип связи в графе OSINT.",
  };
  const src = edge.source();
  const tgt = edge.target();
  const srcLabel = src.data("full") || src.data("label") || src.id();
  const tgtLabel = tgt.data("full") || tgt.data("label") || tgt.id();
  const rawLabel = edge.data("rawLabel") || edge.data("label") || "";

  $("#nodePanel").hidden = true;
  panel.hidden = false;
  $("#edgeTitle").textContent = info.title;
  $("#edgeKind").textContent = type;
  $("#edgeDesc").textContent = info.desc;

  const props = $("#edgeProps");
  props.innerHTML = "";
  const rows = [
    ["От", `${TYPE_LABELS[src.data("type")] || src.data("type") || ""} · ${srcLabel}`],
    ["К", `${TYPE_LABELS[tgt.data("type")] || tgt.data("type") || ""} · ${tgtLabel}`],
  ];
  if (rawLabel) rows.push(["Подпись", rawLabel]);
  for (const [k, v] of rows) {
    const row = document.createElement("div");
    row.innerHTML = `<b>${k}</b><span></span>`;
    row.querySelector("span").textContent = v;
    props.appendChild(row);
  }

  const srcBtn = $("#edgeSrcBtn");
  const tgtBtn = $("#edgeTgtBtn");
  srcBtn.textContent = (TYPE_LABELS[src.data("type")] || "Источник").slice(0, 18);
  tgtBtn.textContent = (TYPE_LABELS[tgt.data("type")] || "Цель").slice(0, 18);
  srcBtn.onclick = () => {
    if (hiddenTypes.has(src.data("type"))) {
      // временно показать тип, чтобы открыть узел
      const btn = $(`#legendBody .legend-item[data-type="${src.data("type")}"]`);
      if (btn && hiddenTypes.has(src.data("type"))) toggleLegendType(src.data("type"), btn);
    }
    src.select();
    showNode(src.id());
  };
  tgtBtn.onclick = () => {
    if (hiddenTypes.has(tgt.data("type"))) {
      const btn = $(`#legendBody .legend-item[data-type="${tgt.data("type")}"]`);
      if (btn && hiddenTypes.has(tgt.data("type"))) toggleLegendType(tgt.data("type"), btn);
    }
    tgt.select();
    showNode(tgt.id());
  };

  cy.$("edge:selected").unselect();
  edge.select();
}

function toElements(payload) {
  const nodes = (payload.nodes || []).map((n) => ({
    data: {
      id: n.id,
      label: n.label.length > 40 ? n.label.slice(0, 38) + "…" : n.label,
      full: n.label,
      type: n.type,
      color: COLORS[n.type] || "#94a3b8",
      ...n.data,
    },
  }));
  const edges = (payload.edges || []).map((e) => ({
    data: {
      id: e.id,
      source: e.source,
      target: e.target,
      rawLabel: e.label || "",
      label: "",
      type: e.type,
      weight: e.data?.weight || 1,
      edgeData: e.data || {},
    },
  }));
  return [...nodes, ...edges];
}

function updateLabelDensity() {
  if (!cy) return;
  const zoom = cy.zoom();
  const orgs = cy.nodes(':visible[type = "Organization"]');
  const labs = cy.nodes(':visible[type = "Lab"]');
  const people = cy.nodes(':visible[type = "Individual"]');
  const showOrgLabels = zoom >= 0.55 || orgs.length <= 40;
  const showLabLabels = zoom >= 1.0 && labs.length <= 80;
  const showPeopleLabels = zoom >= 1.35 && people.length <= 50;
  cy.batch(() => {
    orgs.forEach((node) => {
      const big = Number(node.data("lab_count") || 0) >= 5 || node.degree() >= 8;
      const show = showOrgLabels || (zoom >= 0.4 && big);
      node.style("label", show ? "data(label)" : "");
      node.style("text-opacity", show ? 1 : 0);
    });
    labs.forEach((node) => {
      node.style("label", showLabLabels ? "data(label)" : "");
      node.style("text-opacity", showLabLabels ? 1 : 0);
    });
    people.forEach((node) => {
      node.style("label", showPeopleLabels ? "data(label)" : "");
      node.style("text-opacity", showPeopleLabels ? 1 : 0);
    });
  });
}

/** Weak geographic/name bridges stretch the graph into chains — keep visible, skip in physics. */
const LAYOUT_EDGE_TYPES = new Set([
  "PART_OF",
  "LEADS",
  "COAUTHOR",
  "POSSIBLE_DUPLICATE",
  "SHARED_LEADER",
  "SAME_DOMAIN",
]);

/**
 * Compact force-directed layout (tight springs + strong gravity).
 * Physics runs on structural edges only → org hubs, not city mega-chains.
 */
function layoutCommunityForce() {
  const nodes = cy.nodes(":visible");
  const allEdges = cy.edges(":visible").filter((e) =>
    COMMUNITY_EDGE_TYPES.has(e.data("type"))
  );
  const layoutEdges = allEdges.filter((e) => LAYOUT_EDGE_TYPES.has(e.data("type")));
  const n = nodes.length;
  if (!n) return;

  cy.batch(() => {
    nodes.filter('[type = "Organization"]').forEach((org) => {
      const labsN = Number(org.data("lab_count") || 0);
      const deg = org.connectedEdges('[type = "PART_OF"]').length || org.degree();
      const size = Math.min(42, 22 + Math.sqrt(Math.max(labsN || deg, 1)) * 4.5);
      org.style("width", size);
      org.style("height", size);
    });
    nodes.filter('[type = "Lab"]').forEach((lab) => {
      const deg = Math.max(1, lab.degree());
      const size = Math.min(28, 14 + Math.sqrt(deg) * 3);
      lab.style("width", size);
      lab.style("height", size);
    });
    allEdges.forEach((e) => {
      const w = Number(e.data("edgeData")?.weight || e.data("weight") || 1);
      const t = e.data("type");
      let base = 1.1;
      if (t === "PART_OF" || t === "LEADS") base = 1.3;
      else if (t === "COAUTHOR" || t === "SHARED_LEADER") base = 1.8;
      e.style("width", Math.min(3.5, base * Math.sqrt(Math.max(w, 1))));
    });
  });

  const physics = nodes.union(layoutEdges.length ? layoutEdges : allEdges);
  physics
    .layout({
      name: "fcose",
      quality: n > 1200 ? "default" : "proof",
      randomize: true,
      animate: n < 500,
      animationDuration: 1500,
      animationEasing: "ease-out",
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
      fit: true,
      padding: 40,
    })
    .run();
}

function applyLayout() {
  if (!cy) return;
  updateLabelDensity();
  try {
    layoutCommunityForce();
  } catch (err) {
    console.warn("fcose community layout failed", err);
    try {
      cy.elements(":visible").layout({ name: "cose", animate: false, fit: true }).run();
    } catch {
      cy.layout({ name: "grid", fit: true, padding: 30 }).run();
    }
  }
  updateLabelDensity();
  try {
    cy.fit(cy.elements(":visible"), 40);
  } catch {}
}

function setGraphViewMode(mode) {
  const prev = graphViewMode;
  graphViewMode = mode;
  $$(".view-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === mode));
  const gw = $("#graphView");
  const lv = $("#listView");
  const showGraph = mode === "web" || mode === "graph";
  if (gw) gw.hidden = !showGraph;
  if (lv) lv.hidden = mode !== "list";
  if (showGraph && cy) {
    setTimeout(() => {
      cy.resize();
      cy.fit(undefined, 40);
    }, 50);
  }
  if (mode === "list") renderLabsList(labsListCache);
  // Reload when switching web ↔ detail (different projection)
  if ((mode === "web" || mode === "graph") && prev !== mode && prev !== "list") {
    loadGraph();
  } else if ((mode === "web" || mode === "graph") && prev === "list") {
    buildLegend();
  }
}

async function loadGraph() {
  const country = $("#countrySelect").value;
  const level = $("#levelSelect").value;
  const projection = graphViewMode === "graph" ? "full" : "web";
  const params = new URLSearchParams({
    limit: "10000",
    scope: "core",
    projection,
  });
  if (country) params.set("country", country);
  if (level) params.set("level", level);
  const btn = $("#loadGraphBtn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Загрузка…";
  }
  try {
    const [data, listData] = await Promise.all([
      fetch(`/api/graph?${params}`).then((r) => r.json()),
      fetch(
        `/api/labs?${new URLSearchParams({
          limit: "10000",
          ...(country ? { country } : {}),
          ...(level ? { level } : {}),
        })}`
      ).then((r) => r.json()),
    ]);
    labsListCache = listData.items || [];
    const labCount = data.total_labs ?? 0;
    const orgCount = (data.nodes || []).filter((n) => n.type === "Organization").length;
    const peopleCount = (data.nodes || []).filter((n) => n.type === "Individual").length;
    const byType = {};
    (data.edges || []).forEach((e) => {
      byType[e.type] = (byType[e.type] || 0) + 1;
    });
    cy.elements().remove();
    cy.add(toElements(data));
    buildLegend();
    applyLegendFilter();
    applyLayout();
    renderLabsList(labsListCache);
    const bridges =
      (byType.SAME_CITY || 0) +
      (byType.SAME_DOMAIN || 0) +
      (byType.SHARED_LEADER || 0) +
      (byType.SIMILAR_NAME || 0);
    const st = $("#jobStatus");
    if (st) {
      const modeLabel = projection === "web" ? "паутина орг" : "детали";
      st.textContent = `${modeLabel} · орг: ${orgCount} · лаб: ${labCount} · люди: ${peopleCount} · рёбер: ${(data.edges || []).length} · город-мостов: ${byType.SAME_CITY || 0}`;
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Загрузить";
    }
  }
}

function renderLabsList(items) {
  const tb = $("#labsListTable tbody");
  const countEl = $("#listCount");
  if (!tb) return;
  const q = ($("#listQ")?.value || "").trim().toLowerCase();
  let rows = items || [];
  if (q) {
    rows = rows.filter((n) => {
      const hay = [
        n.label,
        n.data?.organization,
        n.data?.country,
        n.data?.city,
        n.data?.level,
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }
  tb.innerHTML = "";
  const frag = document.createDocumentFragment();
  rows.forEach((n) => {
    const tr = document.createElement("tr");
    const site = n.data?.website
      ? `<a href="${escapeHtml(n.data.website)}" target="_blank" rel="noopener">сайт</a>`
      : "";
    const status = n.data?.site_status
      ? ` <span class="badge">${escapeHtml(n.data.site_status)}</span>`
      : "";
    tr.innerHTML = `
      <td><a href="#" data-id="${n.id}">${escapeHtml(n.label)}</a>${status}</td>
      <td>${escapeHtml(n.data?.organization || "")}</td>
      <td>${escapeHtml(n.data?.country || "")}</td>
      <td>${escapeHtml(n.data?.city || "")}</td>
      <td>${escapeHtml(n.data?.level || "")}</td>
      <td>${site}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(n.id);
    };
    frag.appendChild(tr);
  });
  tb.appendChild(frag);
  if (countEl) countEl.textContent = `показано ${rows.length} из ${(items || []).length}`;
}

async function expandNode(id) {
  const data = await fetch(`/api/node/${encodeURIComponent(id)}/neighbors?depth=1`).then((r) => r.json());
  cy.add(toElements(data));
  applyLayout();
}

async function focusNode(id) {
  // switch to graph tab
  $(`#tabs button[data-tab="graph"]`).click();
  const data = await fetch(`/api/node/${encodeURIComponent(id)}/neighbors?depth=1`).then((r) => r.json());
  if (!cy.getElementById(id).length) {
    cy.add(toElements(data));
  } else {
    cy.add(toElements(data));
  }
  applyLayout();
  const el = cy.getElementById(id);
  if (el.length) {
    cy.animate({ center: { eles: el }, zoom: 1.4 }, { duration: 300 });
    el.select();
  }
  showNode(id);
}

async function showNode(id) {
  const n = await fetch(`/api/node/${encodeURIComponent(id)}`).then((r) => r.json());
  hideEdgePanel();
  $("#nodePanel").hidden = false;
  $("#nodeTitle").textContent = n.label;
  $("#nodeType").textContent = n.type;
  const props = $("#nodeProps");
  props.innerHTML = "";
  const keys = [
    "organization", "country", "city", "level", "topic", "website", "site_status",
    "final_url", "openalex_id", "orcid", "works_count", "last_affiliation",
    "possibly_moved", "pub_count_12m", "content_match",
  ];
  for (const k of keys) {
    const v = n.data[k];
    if (v === undefined || v === null || v === "") continue;
    const row = document.createElement("div");
    row.innerHTML = `<b>${k}</b><span></span>`;
    const span = row.querySelector("span");
    if (typeof v === "string" && v.startsWith("http")) {
      span.innerHTML = `<a href="${v}" target="_blank" rel="noopener">${v}</a>`;
    } else {
      span.textContent = typeof v === "object" ? JSON.stringify(v) : String(v);
    }
    props.appendChild(row);
  }

  const btns = $("#enrichBtns");
  btns.innerHTML = "";
  const actions = [];
  if (n.type === "Lab" || n.type === "Website") actions.push(["links", "Проверить сайт"]);
  if (n.type === "Individual" || n.type === "Lab") actions.push(["openalex", "OpenAlex"]);
  if (n.type === "Individual") actions.push(["coauthors", "Соавторы"], ["pubs_openalex", "Публикации"], ["osint_socials", "Соцсети"]);
  if (n.type === "Lab") actions.push(["pubs_feeds", "RSS"], ["pubs_crawl", "Crawl"], ["osint_contacts", "Контакты"]);
  if (n.type === "Domain") actions.push(["osint_whois", "WHOIS"], ["osint_hudsonrock", "HudsonRock"]);
  if (n.type === "Email" || n.type === "Username") actions.push(["osint_hudsonrock", "HudsonRock"], ["osint_breaches", "Breaches"], ["osint_gravatar", "Gravatar"]);
  for (const [en, label] of actions) {
    const b = document.createElement("button");
    b.className = "btn";
    b.textContent = label;
    b.onclick = () => runEnrich(en, id);
    btns.appendChild(b);
  }

  const findings = $("#nodeFindings");
  findings.innerHTML = "";
  (n.findings || []).slice(0, 30).forEach((f) => {
    const d = document.createElement("div");
    d.className = "item";
    d.innerHTML = `<strong>${f.kind}</strong> — ${escapeHtml(f.value)}<small>${f.enricher} · ${Math.round((f.confidence || 0) * 100)}%</small>`;
    findings.appendChild(d);
  });

  const pubs = $("#nodePubs");
  pubs.innerHTML = "";
  (n.publications || []).forEach((p) => {
    const d = document.createElement("div");
    d.className = "item";
    const link = p.url ? `<a href="${p.url}" target="_blank">${escapeHtml(p.title)}</a>` : escapeHtml(p.title);
    d.innerHTML = `${link}<small>${p.published || ""} · ${p.venue || ""}</small>`;
    pubs.appendChild(d);
  });
}

function escapeHtml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

// ---- search ----
let searchTimer;
$("#searchInput").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const q = $("#searchInput").value.trim();
    const box = $("#searchResults");
    box.innerHTML = "";
    if (q.length < 2) return;
    const items = await fetch(`/api/search?q=${encodeURIComponent(q)}`).then((r) => r.json());
    items.forEach((it) => {
      const d = document.createElement("div");
      d.className = "item";
      d.innerHTML = `${escapeHtml(it.label)}<small>${it.type}${it.country ? " · " + it.country : ""}</small>`;
      d.onclick = () => focusNode(it.id);
      box.appendChild(d);
    });
  }, 250);
});

$("#loadGraphBtn").onclick = loadGraph;

// ---- countries ----
async function loadCountries() {
  const countries = await fetch("/api/countries").then((r) => r.json());
  for (const sel of ["#countrySelect", "#feedCountry", "#siteCountry", "#mapCountry"]) {
    const el = $(sel);
    if (!el) continue;
    countries.forEach((c) => {
      const o = document.createElement("option");
      o.value = c.country;
      o.textContent = `${c.country} (${c.count})`;
      el.appendChild(o);
    });
  }
}

// ---- map ----
function ensureMap() {
  const st = $("#mapStatus");
  if (typeof L === "undefined") {
    if (st) st.textContent = "Leaflet не загрузился (CDN). Обновите страницу.";
    return null;
  }
  const el = $("#labMap");
  if (!el) return null;
  if (labMap) {
    setTimeout(() => labMap.invalidateSize(), 50);
    return labMap;
  }
  // Init only when container has size (tab visible)
  if (el.clientHeight < 40) {
    el.style.minHeight = "70vh";
  }
  labMap = L.map(el, { worldCopyJump: true, preferCanvas: true }).setView([20, 10], 2);
  // OSM tiles — no API key (Carto dark_all now requires a key)
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    maxZoom: 18,
  }).addTo(labMap);
  labMapLayer = L.layerGroup().addTo(labMap);
  setTimeout(() => labMap.invalidateSize(), 100);
  return labMap;
}

async function loadMap() {
  const st = $("#mapStatus");
  // Wait a tick so #tab-map is visible and has height
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 30)));
  ensureMap();
  if (!labMap) {
    if (st) st.textContent = "карта не инициализирована";
    return;
  }
  labMap.invalidateSize();
  const country = $("#mapCountry")?.value || "";
  const level = $("#mapLevel")?.value || "";
  const params = new URLSearchParams({ limit: "10000" });
  if (country) params.set("country", country);
  if (level) params.set("level", level);
  if (st) st.textContent = "загрузка…";
  let data;
  try {
    const res = await fetch(`/api/map?${params}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (err) {
    if (st) st.textContent = `ошибка API карты: ${err.message || err}`;
    return;
  }
  labMapLayer.clearLayers();
  const bounds = [];
  (data.items || []).forEach((lab) => {
    if (lab.lat == null || lab.lon == null) return;
    const m = L.circleMarker([lab.lat, lab.lon], {
      radius: 5,
      color: "#1d4ed8",
      fillColor: "#38bdf8",
      fillOpacity: 0.8,
      weight: 1,
    });
    const site = lab.data?.website
      ? `<br/><a href="${lab.data.website}" target="_blank" rel="noopener">сайт</a>`
      : "";
    m.bindPopup(
      `<strong>${escapeHtml(lab.label)}</strong><br/>` +
        `${escapeHtml(lab.data?.organization || "")}<br/>` +
        `${escapeHtml(lab.data?.city || "")}, ${escapeHtml(lab.data?.country || "")}` +
        site +
        `<br/><button type="button" class="map-open" data-id="${lab.id}">Открыть в графе</button>`
    );
    m.on("popupopen", (e) => {
      const root = e.popup.getElement();
      const btn = root && root.querySelector(".map-open");
      if (btn) btn.onclick = () => focusNode(lab.id);
    });
    labMapLayer.addLayer(m);
    bounds.push([lab.lat, lab.lon]);
  });
  if (bounds.length) {
    try {
      labMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 6 });
    } catch {}
  }
  labMap.invalidateSize();
  if (st) {
    st.textContent =
      `на карте ${data.mapped} из ${data.total}` +
      (data.unique_cities != null ? ` · городов: ${data.unique_cities}` : "") +
      (data.missing ? ` · без координат: ${data.missing}` : "") +
      " · точки в одном городе разведены";
  }
}

async function startGeocode() {
  const st = $("#mapStatus");
  if (st) st.textContent = "геокодинг городов (OSM)… это займёт несколько минут";
  await fetch("/api/map/geocode", { method: "POST" });
}

// ---- feed ----
async function loadFeed(reset = false) {
  if (reset) {
    feedOffset = 0;
    $("#feedList").innerHTML = "";
  }
  const params = new URLSearchParams({
    limit: String(FEED_PAGE),
    offset: String(feedOffset),
  });
  const q = $("#feedQ").value.trim();
  if (q) params.set("q", q);
  if ($("#feedCountry").value) params.set("country", $("#feedCountry").value);
  if ($("#feedSource").value) params.set("source", $("#feedSource").value);
  if ($("#feedType").value) params.set("pub_type", $("#feedType").value);
  if ($("#feedNew").checked) params.set("only_new", "true");

  const data = await fetch(`/api/feed?${params}`).then((r) => r.json());
  const list = $("#feedList");
  data.items.forEach((p) => {
    const card = document.createElement("article");
    card.className = "feed-card";
    const labs = (p.labs || [])
      .map((l) => `<button data-lab="${l.id}">${escapeHtml(l.label)}</button>`)
      .join("");
    const badgeNew = p.is_new ? '<span class="badge new">новое</span>' : "";
    const abstract = p.abstract || (p.data && (p.data.abstract || p.data.summary)) || "";
    card.innerHTML = `
      <div class="meta">
        <span>${p.published || "—"}</span>
        <span class="badge">${escapeHtml(p.pub_type)}</span>
        <span>${escapeHtml((p.sources || []).join(", "))}</span>
        <span>${escapeHtml(p.country || "")}</span>
        ${badgeNew}
      </div>
      <h3>${p.url ? `<a href="${p.url}" target="_blank" rel="noopener">${escapeHtml(p.title)}</a>` : escapeHtml(p.title)}</h3>
      <div class="muted">${escapeHtml(p.authors || "")}</div>
      <div class="muted">${escapeHtml(p.venue || "")}${p.doi ? " · DOI " + escapeHtml(p.doi) : ""}</div>
      ${abstract ? `<p class="abstract">${escapeHtml(abstract)}</p>` : ""}
      <div class="labs">${labs}</div>
    `;
    card.querySelectorAll("button[data-lab]").forEach((b) => {
      b.onclick = () => focusNode(b.dataset.lab);
    });
    list.appendChild(card);
  });
  feedOffset += data.items.length;
  $("#feedMore").hidden = data.items.length < FEED_PAGE;
}
$("#feedLoad").onclick = () => loadFeed(true);
$("#feedMore").onclick = () => loadFeed(false);

// ---- tables ----
async function loadSites() {
  const params = new URLSearchParams({ limit: "10000" });
  if ($("#siteStatus").value) params.set("status", $("#siteStatus").value);
  if ($("#siteCountry").value) params.set("country", $("#siteCountry").value);
  const rows = await fetch(`/api/checks/sites?${params}`).then((r) => r.json());
  const tb = $("#sitesTable tbody");
  tb.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const badge =
      r.site_status === "жив"
        ? "alive"
        : r.site_status === "мёртв" || r.site_status === "ошибка"
        ? "dead"
        : "warn";
    tr.innerHTML = `
      <td><a href="#" data-id="${r.id}">${escapeHtml(r.label)}</a></td>
      <td>${escapeHtml(r.country || "")}</td>
      <td><span class="badge ${badge}">${escapeHtml(r.site_status)}</span></td>
      <td><a href="${r.website}" target="_blank">${escapeHtml(r.website || "")}</a></td>
      <td>${escapeHtml(r.final_url || "")}</td>
      <td>${r.status_code ?? ""}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(r.id);
    };
    tb.appendChild(tr);
  });
}
$("#sitesLoad").onclick = loadSites;

async function loadLeaders() {
  const params = new URLSearchParams({ limit: "10000" });
  if ($("#leadersMoved").checked) params.set("only_moved", "true");
  const rows = await fetch(`/api/checks/leaders?${params}`).then((r) => r.json());
  const tb = $("#leadersTable tbody");
  tb.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const oa = r.openalex_id
      ? `<a href="${r.openalex_id}" target="_blank">${r.openalex_id.split("/").pop()}</a>`
      : r.status || "—";
    tr.innerHTML = `
      <td><a href="#" data-id="${r.id}">${escapeHtml(r.label)}</a></td>
      <td>${oa}</td>
      <td>${r.confidence != null ? Math.round(r.confidence * 100) + "%" : ""}</td>
      <td>${r.works_count ?? ""}</td>
      <td>${escapeHtml(r.last_affiliation || "")}</td>
      <td>${r.possibly_moved ? "⚠" : ""}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(r.id);
    };
    tb.appendChild(tr);
  });
}
$("#leadersLoad").onclick = loadLeaders;

async function loadOsint() {
  const rows = await fetch("/api/checks/osint").then((r) => r.json());
  const tb = $("#osintTable tbody");
  tb.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const badge = r.kind && r.kind.includes("hit") ? "dead" : r.kind && r.kind.includes("clean") ? "alive" : "";
    tr.innerHTML = `
      <td><a href="#" data-id="${r.node_id}">${escapeHtml(r.node_id)}</a></td>
      <td>${escapeHtml(r.enricher)}</td>
      <td><span class="badge ${badge}">${escapeHtml(r.kind)}</span></td>
      <td>${escapeHtml(r.value)}</td>
      <td>${Math.round((r.confidence || 0) * 100)}%</td>`;
    tr.querySelector("a").onclick = (e) => {
      e.preventDefault();
      focusNode(r.node_id);
    };
    tb.appendChild(tr);
  });
}
$("#osintLoad").onclick = loadOsint;

async function loadDupes() {
  const rows = await fetch("/api/checks/duplicates").then((r) => r.json());
  const tb = $("#dupesTable tbody");
  tb.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><a href="#" data-id="${r.node_id}">${escapeHtml(r.node_id)}</a></td>
      <td>${escapeHtml(r.kind)}</td>
      <td>${escapeHtml(r.value)}</td>
      <td>${Math.round((r.confidence || 0) * 100)}%</td>`;
    tr.querySelector("a").onclick = (e) => {
      e.preventDefault();
      focusNode(r.node_id);
    };
    tb.appendChild(tr);
  });
}
$("#dupesLoad").onclick = loadDupes;

function formatStamp(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
    if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
    return d.toLocaleString("ru-RU", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso.slice(0, 16);
  }
}

function updateDataStamp(s) {
  const el = $("#dataStamp");
  if (!el) return;
  const stamp = s.last_feed || s.last_run;
  el.textContent = stamp ? `данные: ${formatStamp(stamp)}` : "";
}

async function loadSummary() {
  const s = await fetch("/api/stats").then((r) => r.json());
  updateDataStamp(s);
  const cards = $("#summaryCards");
  if (!cards) return s;
  cards.innerHTML = "";
  const items = [
    ["Лаборатории", s.nodes_by_type?.Lab || 0],
    ["Люди", s.nodes_by_type?.Individual || 0],
    ["Организации", s.nodes_by_type?.Organization || 0],
    ["Рёбра", s.edges],
    ["Публикации", s.publications],
    ["Новые", s.new_publications],
  ];
  items.forEach(([l, n]) => {
    const d = document.createElement("div");
    d.className = "card";
    d.innerHTML = `<div class="n">${n}</div><div class="l">${l}</div>`;
    cards.appendChild(d);
  });
  const json = $("#summaryJson");
  if (json) json.textContent = JSON.stringify(s, null, 2);
  return s;
}

async function refreshData() {
  const btn = $("#refreshBtn");
  if (btn) btn.disabled = true;
  $("#jobStatus").textContent = "Обновление ленты и сайтов…";
  try {
    await runEnrich("refresh", null);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function reloadActiveTab() {
  const active = $("#tabs button.active");
  const tab = active?.dataset?.tab;
  if (tab === "feed") loadFeed(true);
  else if (tab === "sites") loadSites();
  else if (tab === "leaders") loadLeaders();
  else if (tab === "dupes") loadDupes();
  else if (tab === "osint") loadOsint();
  else if (tab === "graph") loadGraph();
  else if (tab === "map") loadMap();
  loadSummary();
}

$$("[data-enrich-all]").forEach((btn) => {
  btn.onclick = () => runEnrich(btn.dataset.enrichAll, null);
});

async function runEnrich(enricher, nodeId) {
  $("#jobStatus").textContent = `Запуск ${enricher}…`;
  const body = { enricher };
  if (nodeId) body.node_id = nodeId;
  const res = await fetch("/api/enrich", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((r) => r.json());
  $("#jobStatus").textContent = `job ${res.job_id}`;
}

// ---- SSE ----
function connectEvents() {
  const es = new EventSource("/api/events");
  es.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      if (data.type === "progress") {
        $("#jobStatus").textContent = `${data.done}/${data.total} ${data.message}`;
      } else if (data.type === "job") {
        $("#jobStatus").textContent = `${data.job_id}: ${data.status}`;
        if (data.status === "done" && data.node_id) {
          showNode(data.node_id);
          expandNode(data.node_id);
        }
        if (data.status === "done") {
          loadSummary();
          if (data.refresh) reloadActiveTab();
        }
      }
    } catch {}
  };
  es.onerror = () => {
    es.close();
    setTimeout(connectEvents, 3000);
  };
}

// boot
initCy();
$("#refreshBtn") && ($("#refreshBtn").onclick = refreshData);
$$(".view-btn").forEach((b) => {
  b.onclick = () => setGraphViewMode(b.dataset.view);
});
$("#listQ") &&
  $("#listQ").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => renderLabsList(labsListCache), 150);
  });
$("#mapLoad") && ($("#mapLoad").onclick = loadMap);
$("#mapGeocode") &&
  ($("#mapGeocode").onclick = async () => {
    await startGeocode();
    // refresh map after a while; geocode runs in background
    setTimeout(loadMap, 5000);
  });
setGraphViewMode("web");

loadCountries().then(() => {
  fetch("/api/stats")
    .then((r) => r.json())
    .then((s) => {
      updateDataStamp(s);
      // Default: USA cobweb — dense city clusters; «все» тоже работает в режиме Паутина
      if ((s.nodes_by_type?.Lab || 0) > 0) {
        const usa = [...$("#countrySelect").options].find((o) => o.value === "США");
        $("#countrySelect").value = usa ? "США" : "";
        loadGraph();
      }
      loadSummary();
    });
});
connectEvents();
