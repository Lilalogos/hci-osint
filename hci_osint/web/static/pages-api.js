/**
 * Static stand-in for /api/* so the same UI works on GitHub Pages.
 * Loaded only by the exported docs/index.html, before app.js.
 * File names come from manifest.json; each screen fetches only its own shard.
 */
(function () {
  const ROOT = new URL("../", document.currentScript.src);
  window.HCI_PAGES = true;

  const cache = {};
  const inflight = {};

  const SUGGEST_STOP = new Set([
    "university", "institute", "department", "center", "centre", "laboratory", "lab",
    "school", "college", "faculty", "research", "the", "and", "for", "of", "in", "at",
    "to", "de", "di", "und", "der", "des", "la", "le", "и", "для", "по", "из", "на",
    "лаборатория", "институт", "университет", "центр", "кафедра", "группа", "dept",
    "group", "team", "studio", "company", "inc", "ltd", "llc", "gmbh", "technology",
    "science", "computer", "engineering",
  ]);
  const AGGREGATORS = ["habr.com", "medium.com", "vc.ru", "dzen.ru", "news.ycombinator.com", "reddit.com", "telegraph.ph"];
  const GRAPH_LONG = {
    c: "country", ci: "city", lv: "level", ss: "site_status", o: "organization",
    oa: "openalex_id", mv: "possibly_moved", p12: "pub_count_12m", lc: "lab_count",
    tg: "tags", pt: "primary_tag",
  };

  function dataUrl(rel) {
    return new URL("data/" + rel, ROOT).href;
  }

  function loadJson(rel) {
    if (cache[rel]) return Promise.resolve(cache[rel]);
    if (inflight[rel]) return inflight[rel];
    inflight[rel] = fetch(dataUrl(rel))
      .then((r) => {
        if (!r.ok) throw new Error(rel + " HTTP " + r.status);
        return r.json();
      })
      .then((data) => {
        cache[rel] = data;
        return data;
      });
    return inflight[rel];
  }

  function manifest() {
    const stamp = (document.querySelector('meta[name="hci-build"]') || {}).content || "";
    return loadJson("manifest.json" + (stamp ? "?t=" + encodeURIComponent(stamp) : ""));
  }

  function refList(ref) {
    if (!ref) return [];
    return Array.isArray(ref) ? ref : [ref];
  }

  function asRows(data) {
    if (Array.isArray(data)) return data;
    if (data && Array.isArray(data.items)) return data.items;
    return [];
  }

  function mergeParts(parts) {
    const out = {};
    let sawObject = false;
    const rows = [];
    parts.forEach((part) => {
      if (Array.isArray(part)) {
        rows.push(...part);
        return;
      }
      if (!part || typeof part !== "object") return;
      sawObject = true;
      Object.keys(part).forEach((key) => {
        const value = part[key];
        if (Array.isArray(value)) out[key] = (out[key] || []).concat(value);
        else if (out[key] === undefined) out[key] = value;
      });
    });
    if (!sawObject) return rows;
    if (rows.length) out.items = (out.items || []).concat(rows);
    return out;
  }

  async function loadRef(ref) {
    const parts = await Promise.all(refList(ref).map((rel) => loadJson(rel)));
    if (parts.length === 1) return parts[0];
    return mergeParts(parts);
  }

  async function loadRows(ref) {
    return asRows(await loadRef(ref));
  }

  async function file(key) {
    const man = await manifest();
    const ref = (man.files || {})[key];
    if (!ref) throw new Error("missing " + key);
    return loadRef(ref);
  }

  function foldText(value) {
    return (value || "")
      .normalize("NFKD")
      .replace(/\p{M}/gu, "")
      .toLowerCase()
      .replace(/ё/g, "е");
  }

  function suggestShardKeys(folded, prefix) {
    const width = prefix || 2;
    const tokens = folded.match(/[a-z0-9\u0400-\u04ff]{2,}/g) || [];
    const keys = new Set();
    const addTok = (tok) => {
      if (SUGGEST_STOP.has(tok)) {
        if (tok.length >= 4) keys.add(tok.slice(0, 4));
      } else if (tok.length >= 2) keys.add(tok.slice(0, width));
    };
    if (tokens.length) tokens.forEach(addTok);
    else if (folded.length >= 2) keys.add(folded.slice(0, 2));
    return [...keys];
  }

  function shardWidth(map) {
    const key = Object.keys(map || {})[0] || "00";
    return key.length || 2;
  }

  function nodeKey(id, width) {
    const text = String(id || "");
    const part = text.includes(":") ? text.split(":")[1] : text;
    return (part.slice(0, width) || "##").toLowerCase();
  }

  async function tableFor(inline, index, id) {
    if (inline) return inline;
    if (!index) return {};
    if (typeof index === "string") return loadJson(index);
    const rel = index[nodeKey(id, 1)];
    return rel ? loadJson(rel) : {};
  }

  async function mappedRel(inline, index, id) {
    const table = await tableFor(inline, index, id);
    return table[nodeKey(id, shardWidth(table))] || null;
  }

  const shardCache = new Map();
  async function nodeRecord(id) {
    const man = await manifest();
    const rel = await mappedRel(man.nodes, man.nodes_index, id);
    if (!rel) return null;
    if (!shardCache.has(rel)) shardCache.set(rel, loadJson(rel));
    const shard = await shardCache.get(rel);
    return (shard && shard[id]) || null;
  }

  function expandGraph(payload) {
    if (!payload || !payload.ids) return payload;
    const ids = payload.ids || [];
    const types = payload.types || [];
    const nodes = [];
    (payload.nodes || []).forEach((row, i) => {
      if (!row || row.length < 3 || !ids[i]) return;
      const packed = row[2] || {};
      const data = {};
      Object.keys(packed).forEach((key) => {
        if (key === "x" || key === "y") data[key] = packed[key];
        else if (GRAPH_LONG[key]) data[GRAPH_LONG[key]] = packed[key];
      });
      nodes.push({ id: ids[i], type: row[0], label: row[1], data });
    });
    const edges = (payload.edges || []).map((row, i) => {
      const kind = typeof row[2] === "number" && types[row[2]] !== undefined ? types[row[2]] : row[2];
      const weight = row.length > 3 && row[3] ? row[3] : 1;
      return {
        id: "e" + i,
        source: ids[row[0]],
        target: ids[row[1]],
        type: kind,
        label: row.length > 4 && row[4] ? row[4] : kind,
        data: { weight },
      };
    });
    return {
      total_labs: payload.total_labs || 0,
      scope: payload.scope || "core",
      projection: payload.projection || "web",
      layout: payload.layout || "fcose",
      nodes,
      edges,
    };
  }

  function filterGraphLevel(graph, level) {
    if (!level) return graph;
    const drop = new Set(
      (graph.nodes || []).filter((n) => n.type === "Lab" && (n.data || {}).level !== level).map((n) => n.id)
    );
    if (!drop.size) return graph;
    const nodes = graph.nodes.filter((n) => !drop.has(n.id));
    const ids = new Set(nodes.map((n) => n.id));
    const edges = (graph.edges || []).filter((e) => ids.has(e.source) && ids.has(e.target));
    const linked = new Set();
    edges.forEach((e) => {
      linked.add(e.source);
      linked.add(e.target);
    });
    const kept = nodes.filter((n) => n.type === "Lab" || linked.has(n.id));
    return { ...graph, nodes: kept, edges, total_labs: kept.filter((n) => n.type === "Lab").length };
  }

  function isBlankCountry(value) {
    return value === "Без страны" || value === "__none__";
  }

  function countryMatches(actual, wanted) {
    if (!wanted) return true;
    const have = (actual || "").trim();
    if (isBlankCountry(wanted)) return !have;
    return have === wanted;
  }

  function splitCountry(value) {
    const text = (value || "").trim();
    if (!text || text === "Без страны" || text === "__none__" || text === "—" || text === "-") return [];
    const seen = new Set();
    const parts = [];
    text.split("/").forEach((bit) => {
      const name = bit.trim();
      if (!name || name === "Без страны" || name === "__none__" || seen.has(name)) return;
      seen.add(name);
      parts.push(name);
    });
    return parts;
  }

  function countrySelected(countries, wanted) {
    const want = (wanted || "").trim();
    if (!want) return true;
    const have = (countries || []).map((name) => (name || "").trim()).filter(Boolean);
    if (want === "Без страны" || want === "__none__" || want === "—" || want === "-") return !have.length;
    const parts = splitCountry(want);
    if (!parts.length) return !have.length;
    if (parts.length === 1) return have.indexOf(parts[0]) >= 0;
    return parts.every((part) => have.indexOf(part) >= 0);
  }

  function pubCountries(p) {
    if (Array.isArray(p.countries)) return p.countries;
    return splitCountry(p.country);
  }

  function graphFile(man, country) {
    const graphs = man.graphs || {};
    if (!country) return graphs.all;
    if (isBlankCountry(country)) return graphs["Без страны"] || graphs.all;
    return graphs[country] || graphs.all;
  }

  function fanMap(items) {
    const buckets = new Map();
    items.forEach((item) => {
      const key = [item.data.city || "", item.data.country || "", Number(item.lat).toFixed(3), Number(item.lon).toFixed(3)].join("|");
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(item);
    });
    const out = [];
    buckets.forEach((group) => {
      const n = group.length;
      group.forEach((item, i) => {
        let lat = Number(item.lat);
        let lon = Number(item.lon);
        if (n > 1) {
          const angle = (2 * Math.PI * i) / n;
          const ring = Math.floor(i / 12);
          const radius = 0.12 + 0.05 * ring + 0.008 * (i % 12);
          lat += radius * Math.cos(angle);
          lon += (radius * Math.sin(angle)) / Math.max(0.2, Math.cos((lat * Math.PI) / 180));
        }
        out.push({ ...item, lat, lon, city_count: n, base_lat: item.lat, base_lon: item.lon });
      });
    });
    return out;
  }

  function jsonResponse(obj, status) {
    return new Response(JSON.stringify(obj), {
      status: status || 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  function todayIso() {
    const d = new Date();
    const z = (n) => String(n).padStart(2, "0");
    return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate());
  }

  function sinceYears(years) {
    const d = new Date();
    d.setDate(d.getDate() - 365 * years);
    const z = (n) => String(n).padStart(2, "0");
    return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate());
  }

  function pubInWindow(p, since, until, includeUndated) {
    const published = p.published || "";
    if (!published) return !!includeUndated;
    if (since && published < since) return false;
    if (until && published > until) return false;
    return true;
  }

  function sortPubs(items) {
    const dated = items.filter((p) => p.published);
    const undated = items.filter((p) => !p.published);
    dated.sort((a, b) => (a.published < b.published ? 1 : a.published > b.published ? -1 : 0));
    return dated.concat(undated);
  }

  function labIdsFor(node) {
    if (!node) return [];
    if (node.type === "Lab") return [node.id];
    if (node.type !== "Individual") return [];
    const fromData = (node.data && node.data.labs) || [];
    if (fromData.length) return fromData.slice();
    return ((node.neighbors && node.neighbors.edges) || [])
      .filter((e) => e.type === "LEADS" && e.source === node.id)
      .map((e) => e.target);
  }

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "").toLowerCase();
    } catch (_) {
      return "";
    }
  }

  function isAggregator(url) {
    const host = hostOf(url);
    return AGGREGATORS.some((name) => host === name || host.endsWith("." + name));
  }

  let labelsP = null;
  function labLabels() {
    if (!labelsP) labelsP = file("lab_labels").catch(() => ({}));
    return labelsP;
  }

  function withLabs(list, labels) {
    return list.map((p) => ({
      ...p,
      labs: p.labs || (p.lab_ids || []).map((id) => ({ id, label: labels[id] || id })),
    }));
  }

  function windowKey(since, windows) {
    if (!since || !windows) return null;
    const asked = Date.parse(since + "T00:00:00Z");
    if (Number.isNaN(asked)) return null;
    let best = null;
    let bestDelta = Infinity;
    Object.keys(windows).forEach((years) => {
      const delta = Math.abs(Date.parse(windows[years].since + "T00:00:00Z") - asked);
      if (delta < bestDelta) {
        bestDelta = delta;
        best = years;
      }
    });
    return bestDelta <= 0.2 * 365 * 86400000 ? best : null;
  }

  let countryFeedP = null;
  function countryFeedTable(feed) {
    const map = feed && feed.by_country;
    if (!map) return Promise.resolve({});
    if (typeof map === "string") {
      if (!countryFeedP) countryFeedP = loadJson(map);
      return countryFeedP;
    }
    return Promise.resolve(map);
  }

  let pubsP = null;
  function allPubs() {
    if (!pubsP) {
      pubsP = manifest().then(async (man) => {
        const refs = [];
        Object.keys(man.pubs_years || {}).forEach((year) => {
          refList(man.pubs_years[year]).forEach((rel) => refs.push(rel));
        });
        const parts = await Promise.all(refs.map((rel) => loadJson(rel)));
        return parts.flatMap(asRows);
      });
    }
    return pubsP;
  }

  async function labPubs(labIds) {
    const man = await manifest();
    const rels = [...new Set((await Promise.all(labIds.map((id) => mappedRel(man.lab_pubs, man.lab_pubs_index, id)))).filter(Boolean))];
    const parts = await Promise.all(rels.map((rel) => loadRows(rel)));
    const want = new Set(labIds);
    const seen = new Set();
    const out = [];
    parts.flat().forEach((row) => {
      if (!row || seen.has(row.id)) return;
      if (!(row.lab_ids || []).some((id) => want.has(id))) return;
      seen.add(row.id);
      out.push(row);
    });
    return out;
  }

  const workerSrc = `
    const loaded = new Map();
    let topics = [];
    let monoNodes = null;
    let monoPubs = null;
    function foldText(value) {
      return (value || "").normalize("NFKD").replace(/\\p{M}/gu, "").toLowerCase().replace(/ё/g, "е");
    }
    function rowsOf(data) {
      if (Array.isArray(data)) return data;
      if (data && Array.isArray(data.items)) return data.items;
      return [];
    }
    function load(url) {
      if (!url) return Promise.resolve(null);
      if (loaded.has(url)) return loaded.get(url);
      const task = fetch(url).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); });
      loaded.set(url, task);
      return task;
    }
    async function rowsFrom(url, urls) {
      if (url) return rowsOf(await load(url));
      const parts = await Promise.all((urls || []).map(load));
      const byId = new Map();
      parts.forEach((data) => rowsOf(data).forEach((row) => {
        if (row && row.id && !byId.has(row.id)) byId.set(row.id, row);
      }));
      return [...byId.values()];
    }
    function paperHay(row) {
      const id = row.pub_type === "arxiv" ? row.id : "";
      return row.hay || foldText([row.title, row.title_ru, row.authors, id].filter(Boolean).join(" "));
    }
    function rankBand(title, extra, folded) {
      const foldedTitle = foldText(title);
      if (folded && foldedTitle.indexOf(folded) === 0) return 0;
      if (folded && foldedTitle.indexOf(folded) >= 0) return 1;
      if (folded && foldText(extra).indexOf(folded) >= 0) return 2;
      return 9;
    }
    function byRank(a, b) {
      return a._rank[0] - b._rank[0] || a._rank[1] - b._rank[1] || (a._rank[2] < b._rank[2] ? -1 : a._rank[2] > b._rank[2] ? 1 : 0);
    }
    function resultItem(kind, id, title, subtitle, rankText, url, folded, sighci) {
      return {
        type: kind,
        id: id,
        title: title,
        subtitle: subtitle,
        url: url || "",
        _rank: [rankBand(rankText, subtitle, folded), sighci ? 0 : 1, foldText(title)],
      };
    }
    function collectResults(query, nodes, pubs, arxivRows, topicRows) {
      const folded = foldText(query);
      const groups = { people: [], labs: [], organizations: [], topics: [], publications: [], arxiv: [] };
      (topicRows || []).forEach((topic) => {
        const phrases = [topic.ru, topic.en].concat(topic.aliases || []);
        const blob = foldText(phrases.join(" "));
        let hit = false;
        if (folded && folded.length < 2) hit = foldText(topic.ru).indexOf(folded) === 0 || foldText(topic.en).indexOf(folded) === 0;
        else if (folded) hit = blob.indexOf(folded) >= 0;
        if (!hit) return;
        groups.topics.push(resultItem("topics", topic.id, topic.ru || topic.en || "", topic.en || "", phrases.join(" "), "", folded, false));
      });
      if (folded.length < 2) return groups;
      (nodes || []).forEach((row) => {
        const hay = row.hay || foldText([row.label, row.name_ru, row.organization, row.country].filter(Boolean).join(" "));
        if (hay.indexOf(folded) < 0) return;
        const kind = row.type === "Individual" ? "people" : row.type === "Lab" ? "labs" : "organizations";
        const subtitle = [row.name_ru, row.organization, row.country].filter(Boolean).join(" · ");
        groups[kind].push(resultItem(kind, row.id, row.label || "", subtitle, [row.label, row.name_ru].filter(Boolean).join(" "), "", folded, !!row.sighci));
      });
      (pubs || []).forEach((row) => {
        if (paperHay(row).indexOf(folded) < 0) return;
        const year = (row.published || "").slice(0, 4);
        groups.publications.push(resultItem("publications", row.id, row.title || "", [row.authors, year].filter(Boolean).join(" · "), [row.title, row.title_ru].filter(Boolean).join(" "), row.url || "", folded, false));
      });
      (arxivRows || []).forEach((row) => {
        if (paperHay(row).indexOf(folded) < 0) return;
        const year = (row.published || "").slice(0, 4);
        groups.arxiv.push(resultItem("arxiv", row.id, row.title || "", [row.authors, year, "arXiv"].filter(Boolean).join(" · "), [row.title, row.title_ru].filter(Boolean).join(" "), row.url || "", folded, false));
      });
      return groups;
    }
    function pageResults(query, kind, offset, limit, nodes, pubs, arxivRows, topicRows) {
      const order = ["people", "labs", "organizations", "topics", "publications", "arxiv"];
      const groups = collectResults(query, nodes, pubs, arxivRows, topicRows);
      const counts = {};
      order.forEach((name) => { counts[name] = groups[name].length; });
      const chosen = order.indexOf(kind) >= 0 ? groups[kind].slice() : order.reduce((acc, name) => acc.concat(groups[name]), []);
      chosen.sort(byRank);
      const start = Math.max(0, offset || 0);
      const size = Math.min(50, Math.max(1, limit || 24));
      const items = chosen.slice(start, start + size).map((item) => ({
        type: item.type, id: item.id, title: item.title, subtitle: item.subtitle, url: item.url,
      }));
      return { q: query, total: chosen.length, counts: counts, items: items, offset: start, limit: size, near: [] };
    }
    function suggest(query, limit, nodes, pubs, topicRows, arxivRows) {
      const folded = foldText(query);
      const topicsOut = [];
      (topicRows || []).forEach((topic) => {
        const phrases = [topic.ru, topic.en].concat(topic.aliases || []);
        const blob = foldText(phrases.join(" "));
        let hit = false;
        if (!folded) hit = true;
        else if (folded.length < 2) hit = foldText(topic.ru).startsWith(folded) || foldText(topic.en).startsWith(folded);
        else hit = blob.includes(folded);
        if (hit) topicsOut.push({ id: topic.id, ru: topic.ru, en: topic.en, color: topic.color, authors_n: topic.authors_n || 0 });
      });
      const people = [];
      const labs = [];
      const organizations = [];
      if (folded.length >= 2) {
        const ranked = [];
        (nodes || []).forEach((row) => {
          const hay = row.hay || foldText([row.label, row.name_ru, row.organization, row.country].filter(Boolean).join(" "));
          if (!hay.includes(folded)) return;
          const starts = foldText(row.label).startsWith(folded) || foldText(row.name_ru).startsWith(folded);
          ranked.push([row.sighci ? 0 : 1, starts ? 0 : 1, foldText(row.label), row]);
        });
        ranked.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1));
        ranked.forEach((item) => {
          const row = item[3];
          const bucket = row.type === "Individual" ? people : row.type === "Lab" ? labs : organizations;
          if (bucket.length >= limit) return;
          bucket.push({ id: row.id, type: row.type, label: row.label, name_ru: row.name_ru, organization: row.organization, country: row.country, sighci: row.sighci });
        });
      }
      const publications = [];
      if (folded.length >= 2) {
        const rankedPubs = [];
        (pubs || []).forEach((row) => {
          const hay = row.hay || foldText((row.title || "") + " " + (row.title_ru || "") + " " + (row.authors || ""));
          if (!hay.includes(folded)) return;
          const titleFold = foldText((row.title || "") + " " + (row.title_ru || ""));
          rankedPubs.push([titleFold.includes(folded) ? 0 : 1, titleFold.startsWith(folded) ? 0 : 1, titleFold, row]);
        });
        rankedPubs.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1));
        rankedPubs.slice(0, limit).forEach((item) => {
          const row = item[3];
          publications.push({ id: row.id, title: row.title, title_ru: row.title_ru || "", authors: row.authors || "", published: row.published || "", url: row.url || "", pub_type: row.pub_type || "" });
        });
      }
      const arxiv = [];
      if (folded.length >= 2) {
        const rankedArxiv = [];
        (arxivRows || []).forEach((row) => {
          const hay = paperHay(row);
          if (hay.indexOf(folded) < 0) return;
          const titleFold = foldText((row.title || "") + " " + (row.title_ru || ""));
          rankedArxiv.push([titleFold.indexOf(folded) >= 0 ? 0 : 1, titleFold.indexOf(folded) === 0 ? 0 : 1, titleFold, row]);
        });
        rankedArxiv.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1));
        rankedArxiv.slice(0, limit).forEach((item) => {
          const row = item[3];
          arxiv.push({ id: row.id, title: row.title, title_ru: row.title_ru || "", authors: row.authors || "", published: row.published || "", url: row.url || "", pub_type: "arxiv" });
        });
      }
      return { q: query, topics: topicsOut.slice(0, 12), people, labs, organizations, publications, arxiv };
    }
    self.onmessage = async (ev) => {
      const msg = ev.data || {};
      try {
        if (msg.type === "warm") {
          if (msg.topicsUrl) {
            const data = await load(msg.topicsUrl);
            topics = (data && data.clusters) || (Array.isArray(data) ? data : []);
          }
          if (msg.topicUrls) {
            const parts = await Promise.all(msg.topicUrls.map(load));
            const merged = parts.length === 1 ? parts[0] : parts.reduce((acc, part) => {
              const clusters = (part && part.clusters) || [];
              acc.clusters = (acc.clusters || []).concat(clusters);
              return acc;
            }, {});
            topics = merged.clusters || [];
          }
          if (msg.nodesUrl) monoNodes = rowsOf(await load(msg.nodesUrl));
          if (msg.pubsUrl) monoPubs = rowsOf(await load(msg.pubsUrl));
          self.postMessage({ type: "ready", id: msg.id });
          return;
        }
        const nodes = msg.nodeUrls ? await rowsFrom(null, msg.nodeUrls) : (msg.nodesUrl ? rowsOf(await load(msg.nodesUrl)) : monoNodes);
        const pubs = msg.pubUrls ? await rowsFrom(null, msg.pubUrls) : (msg.pubsUrl ? rowsOf(await load(msg.pubsUrl)) : monoPubs);
        const arxivRows = msg.arxivUrls ? await rowsFrom(null, msg.arxivUrls) : (msg.arxivUrl ? rowsOf(await load(msg.arxivUrl)) : []);
        const payload = msg.type === "results"
          ? pageResults(msg.q || "", msg.kind || "", msg.offset || 0, msg.limit || 24, nodes, pubs, arxivRows, topics)
          : suggest(msg.q || "", msg.limit || 6, nodes, pubs, topics, arxivRows);
        self.postMessage({ type: "result", id: msg.id, payload: payload });
      } catch (err) {
        self.postMessage({ type: "error", id: msg.id, detail: String(err && err.message ? err.message : err) });
      }
    };
  `;

  let worker = null;
  let workerSeq = 0;
  const workerWait = new Map();

  function searchWorker() {
    if (worker) return worker;
    worker = new Worker(URL.createObjectURL(new Blob([workerSrc], { type: "text/javascript" })));
    worker.onmessage = (ev) => {
      const msg = ev.data || {};
      const pending = workerWait.get(msg.id);
      if (!pending) return;
      workerWait.delete(msg.id);
      if (msg.type === "error") pending.reject(new Error(msg.detail || "search"));
      else pending.resolve(msg.payload || msg);
    };
    return worker;
  }

  function askWorker(message) {
    const id = ++workerSeq;
    message.id = id;
    const task = new Promise((resolve, reject) => workerWait.set(id, { resolve, reject }));
    searchWorker().postMessage(message);
    return task;
  }

  let warmed = null;
  function warmSearch() {
    if (warmed) return warmed;
    warmed = manifest().then((man) => {
      const search = man.search || {};
      const topicsRef = (man.files || {}).topics;
      const message = { type: "warm" };
      const topicUrls = refList(topicsRef).map(dataUrl);
      if (topicUrls.length === 1) message.topicsUrl = topicUrls[0];
      else if (topicUrls.length) message.topicUrls = topicUrls;
      if (search.nodes && search.nodes.file) message.nodesUrl = dataUrl(search.nodes.file);
      if (search.pubs && search.pubs.file) message.pubsUrl = dataUrl(search.pubs.file);
      return askWorker(message);
    }).catch(() => null);
    return warmed;
  }

  document.addEventListener("focusin", (ev) => {
    const id = ev.target && ev.target.id;
    if (id === "finderInput" || id === "searchInput") warmSearch();
  }, true);

  async function suggestPayload(query, limit) {
    await warmSearch();
    const man = await manifest();
    const search = man.search || {};
    const folded = foldText(query);
    const message = { type: "suggest", q: query, limit };
    const nodes = search.nodes || {};
    const pubs = search.pubs || {};
    async function urlsFor(spec) {
      if (spec.file) return [dataUrl(spec.file)];
      let shards = spec.shards || {};
      if (typeof shards === "string") shards = await loadJson(shards);
      const keys = suggestShardKeys(folded, spec.prefix);
      return keys.flatMap((key) => refList(shards[key]).map(dataUrl));
    }
    if (nodes.file) message.nodesUrl = dataUrl(nodes.file);
    else message.nodeUrls = await urlsFor(nodes);
    if (folded.length >= 2) {
      if (pubs.file) message.pubsUrl = dataUrl(pubs.file);
      else message.pubUrls = await urlsFor(pubs);
      const arxiv = search.arxiv || {};
      if (arxiv.file) message.arxivUrl = dataUrl(arxiv.file);
      else if (arxiv.shards || arxiv.prefix) message.arxivUrls = await urlsFor(arxiv);
    }
    return askWorker(message);
  }

  async function resultsPayload(query, kind, offset, limit, withNear) {
    await warmSearch();
    const man = await manifest();
    const search = man.search || {};
    const folded = foldText(query);
    const message = { type: "results", q: query, kind: kind || "", offset: offset || 0, limit: limit || 24 };
    const nodes = search.nodes || {};
    const pubs = search.pubs || {};
    async function urlsFor(spec) {
      if (spec.file) return [dataUrl(spec.file)];
      let shards = spec.shards || {};
      if (typeof shards === "string") shards = await loadJson(shards);
      const keys = suggestShardKeys(folded, spec.prefix);
      return keys.flatMap((key) => refList(shards[key]).map(dataUrl));
    }
    if (nodes.file) message.nodesUrl = dataUrl(nodes.file);
    else message.nodeUrls = await urlsFor(nodes);
    if (folded.length >= 2) {
      if (pubs.file) message.pubsUrl = dataUrl(pubs.file);
      else message.pubUrls = await urlsFor(pubs);
      const arxiv = search.arxiv || {};
      if (arxiv.file) message.arxivUrl = dataUrl(arxiv.file);
      else if (arxiv.shards || arxiv.prefix) message.arxivUrls = await urlsFor(arxiv);
    }
    const payload = await askWorker(message);
    const total = Object.keys(payload.counts || {}).reduce((sum, key) => sum + (payload.counts[key] || 0), 0);
    if (withNear !== false && !total && folded.length > 3) {
      const shorter = await resultsPayload(query.slice(0, -1), "", 0, 6, false);
      payload.near = shorter.items || [];
    }
    return payload;
  }

  async function handle(url, init) {
    const method = ((init && init.method) || "GET").toUpperCase();
    const u = new URL(url, location.origin);
    const path = decodeURIComponent(u.pathname);
    const q = u.searchParams;

    if (method === "POST" && path === "/api/enrich") {
      return jsonResponse({ job_id: "pages-snapshot", status: "skipped", detail: "Энричеры доступны только на локальном сервере." });
    }
    if (method === "POST" && path === "/api/map/geocode") return jsonResponse({ status: "skipped" });
    if (method !== "GET") return jsonResponse({ detail: "method" }, 405);

    if (path === "/api/photos") {
      try { return jsonResponse(await file("photos")); } catch (_) { return jsonResponse({}); }
    }
    if (path === "/api/graph-photos") {
      const country = q.get("country") || "all";
      const rel = ((await manifest()).graph_photos || {})[country];
      if (!rel) return jsonResponse({});
      try { return jsonResponse(await loadJson(rel)); } catch (_) { return jsonResponse({}); }
    }
    if (path === "/api/stats") return jsonResponse((await file("meta")).stats);
    if (path === "/api/topics") return jsonResponse((await file("meta")).topics);
    if (path === "/api/countries") {
      const stats = (await file("meta")).stats || {};
      return jsonResponse((stats.countries || []).map((row) => {
        const name = (row.country || "").trim();
        return { country: name || "Без страны", count: row.count };
      }));
    }
    if (path === "/api/topic-library") {
      try { return jsonResponse(await file("topic_library")); }
      catch (_) { return jsonResponse({ sections: [], popular: [] }); }
    }
    if (path === "/api/books") {
      try { return jsonResponse(await file("books")); }
      catch (_) { return jsonResponse({ count: 0, books_n: 0, chapters_n: 0, books: [] }); }
    }
    if (path === "/api/journals") {
      try { return jsonResponse(await file("journals")); }
      catch (_) { return jsonResponse({ count: 0, journals: [] }); }
    }
    if (path === "/api/arxiv") {
      try { return jsonResponse(await file("arxiv")); }
      catch (_) { return jsonResponse({ count: 0, year: 2026, topics: [], papers: [] }); }
    }
    if (path === "/api/journals/works") {
      const rank = q.get("rank") || "";
      const man = await manifest();
      const ref = ((man.files || {}).journal_works || {})[rank];
      if (!ref) return jsonResponse({ detail: "not harvested" }, 404);
      return jsonResponse(await loadRef(ref));
    }
    if (path === "/api/arxiv/abstracts") {
      const page = q.get("page") || "1";
      if (!/^\d+$/.test(page)) return jsonResponse({}, 400);
      const man = await manifest();
      const ref = ((man.files || {}).arxiv_abs || {})[page];
      if (!ref) return jsonResponse({});
      return jsonResponse(await loadRef(ref));
    }
    if (path === "/api/search/results") {
      const query = q.get("q") || "";
      const kind = q.get("type") || "";
      const offset = Math.max(0, Number(q.get("offset") || 0) || 0);
      const limit = Math.min(50, Math.max(1, Number(q.get("limit") || 24) || 24));
      return jsonResponse(await resultsPayload(query, kind, offset, limit));
    }
    if (path === "/api/search" || path === "/api/suggest") {
      const query = q.get("q") || "";
      const limit = Number(q.get("limit") || (path === "/api/suggest" ? 6 : 30));
      const payload = await suggestPayload(query, limit);
      if (path === "/api/search") {
        return jsonResponse([].concat(payload.people, payload.labs, payload.organizations).slice(0, limit));
      }
      return jsonResponse(payload);
    }
    if (path === "/api/labs") {
      const country = q.get("country") || "";
      const level = q.get("level") || "";
      const query = (q.get("q") || "").toLowerCase();
      const limit = Number(q.get("limit") || 10000);
      let labs = (await file("labs")).slice();
      if (country) labs = labs.filter((n) => countryMatches((n.data || {}).country, country));
      if (level) labs = labs.filter((n) => (n.data || {}).level === level);
      if (query) {
        labs = labs.filter((n) => {
          const org = ((n.data || {}).organization || "").toLowerCase();
          return (n.label || "").toLowerCase().includes(query) || org.includes(query);
        });
      }
      return jsonResponse({ total: Math.min(labs.length, limit), items: labs.slice(0, limit) });
    }
    if (path === "/api/map") {
      const country = q.get("country") || "";
      const level = q.get("level") || "";
      const doc = await file("map");
      let items = (doc.items || []).slice();
      if (country) items = items.filter((n) => countryMatches((n.data || {}).country, country));
      if (level) items = items.filter((n) => (n.data || {}).level === level);
      const fanned = fanMap(items);
      return jsonResponse({
        total: country || level ? items.length : doc.total || items.length,
        mapped: fanned.length,
        missing: country || level ? 0 : doc.missing || 0,
        unique_cities: new Set(items.map((n) => ((n.data || {}).city || "") + "|" + ((n.data || {}).country || ""))).size,
        items: fanned,
      });
    }
    if (path === "/api/graph") {
      const man = await manifest();
      const rel = graphFile(man, q.get("country") || "");
      if (!rel) return jsonResponse({ nodes: [], edges: [], total_labs: 0 });
      const graph = expandGraph(await loadJson(rel));
      return jsonResponse(filterGraphLevel(graph, q.get("level") || ""));
    }
    if (path === "/api/feed") {
      const since = q.get("since") || "";
      const until = q.get("until") || todayIso();
      const query = (q.get("q") || "").toLowerCase();
      const country = q.get("country") || "";
      const labId = q.get("lab_id") || "";
      const source = q.get("source") || "";
      const pubType = q.get("pub_type") || "";
      const bucket = q.get("bucket") === "publications" ? "publications" : "updates";
      const onlyNew = q.get("only_new") === "true";
      const limit = Number(q.get("limit") || 100);
      const offset = Number(q.get("offset") || 0);
      const man = await manifest();
      const feed = man.feed || {};
      const standard = !query && !labId && !onlyNew && !pubType && (!source || source === "site");
      let win = null;
      if (standard && limit === (feed.page_size || 40) && offset % limit === 0) {
        const table = country ? (await countryFeedTable(feed))[country] : feed.windows;
        const years = windowKey(since, table);
        if (years) win = table[years];
      }
      if (win) {
        const refs = win[bucket] || [];
        const rel = refs[offset / limit];
        const items = rel ? asRows(await loadJson(rel)) : [];
        return jsonResponse({
          items,
          offset,
          limit,
          total: bucket === "publications" ? win.publications_total : win.updates_total,
          updates_total: win.updates_total,
          publications_total: win.publications_total,
          other_channels: win.other || {},
          channel: "site",
          bucket,
        });
      }
      const labels = await labLabels();
      let items = await allPubs();
      if (country) items = items.filter((p) => countrySelected(pubCountries(p), country));
      if (labId) items = items.filter((p) => (p.lab_ids || []).includes(labId));
      if (onlyNew) items = items.filter((p) => p.is_new);
      if (query) items = items.filter((p) => (p.title + " " + (p.authors || "")).toLowerCase().includes(query));
      if (!source || source === "site") {
        const updates = [];
        const papers = [];
        items.forEach((p) => {
          if (!(p.sources || []).includes("site_crawl")) return;
          if (isAggregator(p.url || "")) return;
          const title = (p.title || "").trim();
          if (title.startsWith("DOI ") || title.startsWith("arXiv ")) return;
          const published = p.published || "";
          const kind = p.pub_type || "";
          if (pubType && kind !== pubType) return;
          if (published && published > until) return;
          if (kind === "статья" || kind === "препринт") {
            if (published && since && published < since) return;
            papers.push(p);
          } else if (published && (!since || published >= since)) updates.push(p);
        });
        updates.sort((a, b) => (a.published < b.published ? 1 : -1));
        const papersSorted = sortPubs(papers);
        const chosen = bucket === "publications" ? papersSorted : updates;
        const other = {};
        if (country && !updates.length && !papersSorted.length) {
          items.forEach((p) => {
            if (!pubInWindow(p, since, until, false)) return;
            (p.sources || []).forEach((src) => {
              if (src === "openalex" || src === "dblp" || src === "arxiv" || src === "openalex_affiliation") {
                other[src] = (other[src] || 0) + 1;
              }
            });
          });
        }
        return jsonResponse({
          items: withLabs(chosen.slice(offset, offset + limit), labels),
          offset,
          limit,
          total: chosen.length,
          updates_total: updates.length,
          publications_total: papersSorted.length,
          other_channels: other,
          channel: "site",
          bucket,
        });
      }
      items = items.filter((p) => pubInWindow(p, since, until, false));
      if (source) items = items.filter((p) => (p.sources || []).includes(source));
      if (pubType) items = items.filter((p) => p.pub_type === pubType);
      return jsonResponse({
        items: withLabs(items.slice(offset, offset + limit), labels),
        offset,
        limit,
        total: items.length,
        channel: "source",
      });
    }
    if (path === "/api/checks/sites") {
      const status = q.get("status") || "";
      const country = q.get("country") || "";
      const rows = (await loadRows((await manifest()).files.sites)).filter((row) => {
        if (status && row.site_status !== status) return false;
        if (country && !countryMatches(row.country, country)) return false;
        return true;
      });
      return jsonResponse(rows);
    }
    if (path === "/api/checks/leaders") {
      const onlyMoved = q.get("only_moved") === "true";
      let rows = await loadRows((await manifest()).files.leaders);
      if (onlyMoved) rows = rows.filter((row) => row.possibly_moved);
      return jsonResponse(rows);
    }
    if (path === "/api/checks/duplicates") {
      return jsonResponse(await loadRows((await manifest()).files.dupes));
    }
    if (path === "/api/checks/osint") {
      const rows = await loadRows((await manifest()).files.osint);
      return jsonResponse(rows.slice(0, 2000));
    }

    const pubMatch = path.match(/^\/api\/node\/(.+)\/publications$/);
    if (pubMatch) {
      const node = await nodeRecord(pubMatch[1]);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      if (node.type !== "Lab" && node.type !== "Individual") {
        return jsonResponse({ detail: "Publications only for Lab or Individual" }, 400);
      }
      let years = Number(q.get("years") || 5);
      const limit = Number(q.get("limit") || 500);
      const offset = Number(q.get("offset") || 0);
      const query = (q.get("q") || "").toLowerCase();
      const until = todayIso();
      const labIds = labIdsFor(node);
      const pool = await labPubs(labIds);
      function collect(since, includeUndated) {
        return pool.filter((p) => {
          if (query && (p.title + " " + (p.authors || "")).toLowerCase().indexOf(query) < 0) return false;
          if (since !== null && !pubInWindow(p, since, until, includeUndated)) return false;
          return true;
        });
      }
      let since = years <= 0 ? null : sinceYears(years);
      let widened = false;
      let items = collect(since, since !== null);
      if (since && !items.length) {
        const older = collect(null, true);
        if (older.length) {
          items = older;
          since = null;
          years = 0;
          widened = true;
        }
      }
      items = sortPubs(items);
      const dated = items.filter((p) => p.published).length;
      return jsonResponse({
        node_id: node.id,
        label: node.label,
        type: node.type,
        years,
        since: since || "",
        until,
        widened,
        lab_ids: labIds,
        total: items.length,
        dated,
        undated: items.length - dated,
        offset,
        limit,
        items: items.slice(offset, offset + limit),
      });
    }

    const neighMatch = path.match(/^\/api\/node\/(.+)\/neighbors$/);
    if (neighMatch) {
      const id = neighMatch[1];
      const node = await nodeRecord(id);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      if (node.neighbors) return jsonResponse(node.neighbors);
      const man = await manifest();
      const rel = await mappedRel(man.neighbors, man.neighbors_index, id);
      if (!rel) return jsonResponse({ nodes: [], edges: [] });
      const shard = await loadJson(rel);
      return jsonResponse((shard && shard[id]) || { nodes: [], edges: [] });
    }

    const extrasMatch = path.match(/^\/api\/node\/(.+)\/extras$/);
    if (extrasMatch) {
      const node = await nodeRecord(extrasMatch[1]);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      const publications = node.publications || [];
      return jsonResponse({
        id: node.id,
        findings: node.findings || [],
        publications,
        publications_total_hint: publications.length,
      });
    }

    const nodeMatch = path.match(/^\/api\/node\/(.+)$/);
    if (nodeMatch) {
      const node = await nodeRecord(nodeMatch[1]);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      return jsonResponse({
        id: node.id,
        type: node.type,
        label: node.label,
        data: node.data || {},
        findings: [],
        publications: [],
        publications_total_hint: 0,
      });
    }

    return jsonResponse({ detail: "not found" }, 404);
  }

  const orig = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : input && input.url;
    if (url && (url.startsWith("/api/") || (url.includes("://") && new URL(url).pathname.startsWith("/api/")))) {
      const path = url.startsWith("/api/") ? url : new URL(url).pathname + new URL(url).search;
      return handle(path, init).catch((err) =>
        jsonResponse({ detail: String(err && err.message ? err.message : err) }, 500)
      );
    }
    return orig(input, init);
  };

  if ("serviceWorker" in navigator) {
    const sw = new URL("../sw.js", document.currentScript.src);
    navigator.serviceWorker.register(sw).catch(() => {});
  }
})();
