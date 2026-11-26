/**
 * HCI Lab Network — force-directed explorer
 * Data shape (OpenAlex-ready):
 *   nodes: { id, label, country, topic, size, website, city? }
 *   edges: { source, target, weight, type }
 */

const DATA_URL = "/static/network/data/sample.json";

const COUNTRY_COLORS = {
  USA: "#a78bfa",
  UK: "#60a5fa",
  Canada: "#34d399",
  "South Korea": "#f472b6",
  Japan: "#fb7185",
  China: "#fbbf24",
  Switzerland: "#2dd4bf",
  Finland: "#38bdf8",
  Sweden: "#818cf8",
  Netherlands: "#c084fc",
  France: "#f97316",
  Germany: "#4ade80",
  Denmark: "#e879f9",
  Australia: "#22d3ee",
};

const TOPIC_COLORS = {
  "Tangible / Media": "#c084fc",
  "Interaction Design": "#a78bfa",
  "Social Computing": "#60a5fa",
  Accessibility: "#34d399",
  "UX Research": "#2dd4bf",
  Visualization: "#fbbf24",
  "Design / AI": "#fb7185",
  "Mobile / Wearables": "#f472b6",
  "Ubiquitous Computing": "#38bdf8",
};

const FALLBACK = "#94a3b8";

const $ = (sel, el = document) => el.querySelector(sel);

function colorFor(node, byTopic) {
  if (byTopic) return TOPIC_COLORS[node.topic] || FALLBACK;
  return COUNTRY_COLORS[node.country] || FALLBACK;
}

function nodeRadius(size, minS, maxS) {
  const t = maxS === minS ? 0.5 : (size - minS) / (maxS - minS);
  return 10 + t * 28;
}

function edgeWidth(weight, maxW) {
  return 0.8 + (weight / Math.max(maxW, 1)) * 5.5;
}

/** Normalize payload from sample JSON or future OpenAlex adapter */
export function normalizeGraph(raw) {
  const nodes = (raw.nodes || []).map((n) => ({
    id: String(n.id),
    label: n.label || n.id,
    country: n.country || "—",
    topic: n.topic || "—",
    size: Number(n.size) || 1,
    website: n.website || "",
    city: n.city || "",
  }));
  const idSet = new Set(nodes.map((n) => n.id));
  const edges = (raw.edges || [])
    .filter((e) => idSet.has(e.source) && idSet.has(e.target) && e.source !== e.target)
    .map((e, i) => ({
      id: e.id || `e:${e.source}:${e.target}:${i}`,
      source: e.source,
      target: e.target,
      weight: Number(e.weight) || 1,
      type: e.type || "COAUTHOR",
    }));
  return { meta: raw.meta || {}, nodes, edges };
}

class NetworkApp {
  constructor() {
    this.raw = null;
    this.cy = null;
    this.colorByTopic = false;
    this.focusId = null;
    this.els = {
      status: $("#statusText"),
      search: $("#filterSearch"),
      country: $("#filterCountry"),
      topic: $("#filterTopic"),
      minWeight: $("#filterMinWeight"),
      minWeightLabel: $("#minWeightLabel"),
      colorByTopic: $("#colorByTopic"),
      detail: $("#detailPanel"),
      detailTitle: $("#detailTitle"),
      detailMeta: $("#detailMeta"),
      detailProps: $("#detailProps"),
      detailWebsite: $("#detailWebsite"),
      neighborList: $("#neighborList"),
      legendColors: $("#legendColors"),
      tooltip: $("#tooltip"),
    };
  }

  async init() {
    const res = await fetch(DATA_URL);
    if (!res.ok) throw new Error(`Failed to load ${DATA_URL}`);
    this.raw = normalizeGraph(await res.json());
    this.fillFilters();
    this.renderLegend();
    this.initCy();
    this.bindUi();
    this.applyFilters({ relayout: true });
    this.els.status.textContent = `${this.raw.nodes.length} labs · ${this.raw.edges.length} links`;
  }

  fillFilters() {
    const countries = [...new Set(this.raw.nodes.map((n) => n.country))].sort();
    const topics = [...new Set(this.raw.nodes.map((n) => n.topic))].sort();
    for (const c of countries) {
      const o = document.createElement("option");
      o.value = c;
      o.textContent = c;
      this.els.country.appendChild(o);
    }
    for (const t of topics) {
      const o = document.createElement("option");
      o.value = t;
      o.textContent = t;
      this.els.topic.appendChild(o);
    }
    const maxW = Math.max(...this.raw.edges.map((e) => e.weight), 1);
    this.els.minWeight.max = String(Math.min(50, maxW));
  }

  renderLegend() {
    const map = this.colorByTopic ? TOPIC_COLORS : COUNTRY_COLORS;
    const title = this.colorByTopic ? "Тема" : "Страна";
    const used = new Set(
      this.raw.nodes.map((n) => (this.colorByTopic ? n.topic : n.country))
    );
    this.els.legendColors.innerHTML = `<div class="legend-title">${title}</div><div class="legend-swatches"></div>`;
    const box = this.els.legendColors.querySelector(".legend-swatches");
    for (const [key, color] of Object.entries(map)) {
      if (!used.has(key)) continue;
      const row = document.createElement("div");
      row.className = "swatch";
      row.innerHTML = `<i style="background:${color}"></i><span></span>`;
      row.querySelector("span").textContent = key;
      box.appendChild(row);
    }
  }

  initCy() {
    this.cy = cytoscape({
      container: $("#cy"),
      style: [
        {
          selector: "node",
          style: {
            label: "",
            "background-color": "data(color)",
            "border-width": 2,
            "border-color": "rgba(255,255,255,0.18)",
            width: "data(r)",
            height: "data(r)",
            color: "#e8eef8",
            "font-size": 11,
            "font-weight": 600,
            "text-valign": "bottom",
            "text-margin-y": 8,
            "text-max-width": 120,
            "text-wrap": "wrap",
            "overlay-padding": 6,
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-width": 3,
            "border-color": "#fff",
            "background-color": "data(color)",
          },
        },
        {
          selector: "node.dim",
          style: { opacity: 0.18 },
        },
        {
          selector: "edge",
          style: {
            width: "data(w)",
            "line-color": "#94a3b8",
            "curve-style": "bezier",
            "control-point-step-size": 24,
            opacity: 0.72,
            "target-arrow-shape": "none",
          },
        },
        {
          selector: "edge.dim",
          style: { opacity: 0.08 },
        },
        {
          selector: "edge.highlight",
          style: {
            "line-color": "#c4b5fd",
            opacity: 1,
            width: 3,
          },
        },
      ],
      layout: { name: "preset" },
      wheelSensitivity: 0.28,
      minZoom: 0.2,
      maxZoom: 3.5,
    });

    this.cy.on("tap", "node", (evt) => {
      evt.stopPropagation();
      this.showDetail(evt.target);
    });
    this.cy.on("tap", (evt) => {
      if (evt.target === this.cy) this.clearFocus();
    });
    this.cy.on("mouseover", "node", (evt) => this.showTooltip(evt));
    this.cy.on("mousemove", "node", (evt) => this.moveTooltip(evt));
    this.cy.on("mouseout", "node", () => this.hideTooltip());
    this.cy.on("zoom pan", () => this.updateLabels());
  }

  bindUi() {
    $("#btnApply").onclick = () => this.applyFilters({ relayout: false });
    $("#btnReset").onclick = () => {
      this.els.search.value = "";
      this.els.country.value = "";
      this.els.topic.value = "";
      this.els.minWeight.value = "1";
      this.els.minWeightLabel.textContent = "1";
      this.els.colorByTopic.checked = false;
      this.colorByTopic = false;
      this.focusId = null;
      this.renderLegend();
      this.applyFilters({ relayout: true });
      this.hideDetail();
    };
    this.els.minWeight.oninput = () => {
      this.els.minWeightLabel.textContent = this.els.minWeight.value;
    };
    this.els.colorByTopic.onchange = () => {
      this.colorByTopic = this.els.colorByTopic.checked;
      this.renderLegend();
      this.applyFilters({ relayout: false });
    };
    this.els.search.addEventListener("keydown", (e) => {
      if (e.key === "Enter") this.applyFilters({ relayout: false });
    });
    $("#btnFit").onclick = () => this.cy.fit(undefined, 48);
    $("#btnRelayout").onclick = () => this.runLayout();
    $("#btnCloseDetail").onclick = () => this.clearFocus();
    $("#btnNeighbors").onclick = () => {
      if (!this.focusId) return;
      const node = this.cy.getElementById(this.focusId);
      if (node.nonempty()) this.focusNeighbors(node);
    };
  }

  currentFilter() {
    return {
      q: (this.els.search.value || "").trim().toLowerCase(),
      country: this.els.country.value,
      topic: this.els.topic.value,
      minWeight: Number(this.els.minWeight.value) || 1,
    };
  }

  applyFilters({ relayout }) {
    const f = this.currentFilter();
    const sizes = this.raw.nodes.map((n) => n.size);
    const minS = Math.min(...sizes);
    const maxS = Math.max(...sizes);
    const maxW = Math.max(...this.raw.edges.map((e) => e.weight), 1);

    const visibleNodes = this.raw.nodes.filter((n) => {
      if (f.country && n.country !== f.country) return false;
      if (f.topic && n.topic !== f.topic) return false;
      if (f.q) {
        const hay = `${n.label} ${n.city} ${n.country} ${n.topic}`.toLowerCase();
        if (!hay.includes(f.q)) return false;
      }
      return true;
    });
    const ids = new Set(visibleNodes.map((n) => n.id));
    const visibleEdges = this.raw.edges.filter(
      (e) => ids.has(e.source) && ids.has(e.target) && e.weight >= f.minWeight
    );

    const elements = [
      ...visibleNodes.map((n) => ({
        data: {
          ...n,
          color: colorFor(n, this.colorByTopic),
          r: nodeRadius(n.size, minS, maxS),
        },
      })),
      ...visibleEdges.map((e) => ({
        data: {
          ...e,
          w: edgeWidth(e.weight, maxW),
        },
      })),
    ];

    this.cy.elements().remove();
    this.cy.add(elements);
    if (relayout) this.runLayout();
    else {
      this.cy.fit(undefined, 48);
      this.updateLabels();
    }
    this.els.status.textContent = `${visibleNodes.length} labs · ${visibleEdges.length} links · min w≥${f.minWeight}`;
  }

  runLayout() {
    const n = this.cy.nodes().length;
    this.cy
      .layout({
        name: "fcose",
        quality: "proof",
        randomize: true,
        animate: true,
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
    this.updateLabels();
  }

  updateLabels() {
    const zoom = this.cy.zoom();
    const nodes = this.cy.nodes(":visible");
    const showAll = zoom >= 1.05 || nodes.length <= 18;
    nodes.forEach((node) => {
      const big = Number(node.data("size") || 0) >= 280;
      const show = showAll || (zoom >= 0.7 && big) || node.selected();
      node.style("label", show ? "data(label)" : "");
      node.style("text-opacity", show ? 1 : 0);
    });
  }

  showTooltip(evt) {
    const n = evt.target;
    const tip = this.els.tooltip;
    const deg = n.degree();
    tip.hidden = false;
    tip.innerHTML = `
      <strong></strong>
      <div class="line"></div>
      <div class="line"></div>
      <div class="line"></div>
    `;
    tip.querySelector("strong").textContent = n.data("label");
    const lines = tip.querySelectorAll(".line");
    lines[0].textContent = `${n.data("country")}${n.data("city") ? " · " + n.data("city") : ""}`;
    lines[1].textContent = `Тема: ${n.data("topic")}`;
    lines[2].textContent = `Публ.: ${n.data("size")} · связей: ${deg}`;
    this.moveTooltip(evt);
  }

  moveTooltip(evt) {
    const tip = this.els.tooltip;
    const stage = $(".stage").getBoundingClientRect();
    const oe = evt.originalEvent;
    if (!oe) return;
    tip.style.left = `${oe.clientX - stage.left}px`;
    tip.style.top = `${oe.clientY - stage.top}px`;
  }

  hideTooltip() {
    this.els.tooltip.hidden = true;
  }

  showDetail(node) {
    this.focusId = node.id();
    this.cy.elements().removeClass("dim highlight");
    node.select();
    this.els.detail.hidden = false;
    this.els.detailTitle.textContent = node.data("label");
    this.els.detailMeta.textContent = `${node.data("country")} · ${node.data("topic")}`;
    this.els.detailProps.innerHTML = "";
    const rows = [
      ["Город", node.data("city") || "—"],
      ["Публикации", String(node.data("size"))],
      ["Связей", String(node.degree())],
      ["ID", node.id()],
    ];
    for (const [k, v] of rows) {
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = `<b></b><span></span>`;
      row.querySelector("b").textContent = k;
      row.querySelector("span").textContent = v;
      this.els.detailProps.appendChild(row);
    }
    const site = node.data("website");
    const a = this.els.detailWebsite;
    if (site) {
      a.hidden = false;
      a.href = site;
    } else {
      a.hidden = true;
    }

    const neighbors = node
      .connectedEdges()
      .map((e) => {
        const other = e.source().id() === node.id() ? e.target() : e.source();
        return { node: other, weight: e.data("weight") || 1, type: e.data("type") };
      })
      .sort((a, b) => b.weight - a.weight);

    this.els.neighborList.innerHTML = "";
    for (const { node: other, weight } of neighbors) {
      const li = document.createElement("li");
      li.innerHTML = `<span></span><span class="w"></span>`;
      li.querySelector("span").textContent = other.data("label");
      li.querySelector(".w").textContent = weight;
      li.onclick = () => {
        this.cy.animate({ center: { eles: other }, zoom: 1.3 }, { duration: 280 });
        this.showDetail(other);
      };
      this.els.neighborList.appendChild(li);
    }
    this.updateLabels();
  }

  focusNeighbors(node) {
    const neighborhood = node.closedNeighborhood();
    this.cy.elements().addClass("dim");
    neighborhood.removeClass("dim");
    node.connectedEdges().addClass("highlight");
    this.cy.animate({ fit: { eles: neighborhood, padding: 60 } }, { duration: 320 });
  }

  hideDetail() {
    this.els.detail.hidden = true;
    this.els.neighborList.innerHTML = "";
  }

  clearFocus() {
    this.focusId = null;
    this.cy.elements().removeClass("dim highlight");
    this.cy.$(":selected").unselect();
    this.hideDetail();
    this.updateLabels();
  }
}

const app = new NetworkApp();
app.init().catch((err) => {
  console.error(err);
  const st = $("#statusText");
  if (st) st.textContent = "ошибка загрузки данных";
});
