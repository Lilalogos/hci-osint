/**
 * Static stand-in for /api/* so the same UI works on GitHub Pages.
 * Loaded only by the exported docs/index.html, before app.js.
 */
(function () {
  const ROOT = new URL("../", document.currentScript.src);
  window.HCI_PAGES = true;

  const cache = {};
  const inflight = {};

  function loadJson(rel) {
    if (cache[rel]) return Promise.resolve(cache[rel]);
    if (inflight[rel]) return inflight[rel];
    inflight[rel] = fetch(new URL("data/" + rel, ROOT))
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

  const manifest = () => loadJson("manifest.json");
  const meta = () => loadJson("meta.json");
  /** Full nodes.json — only as last-resort fallback (Phase B uses shards / lite indexes). */
  const nodesP = () => loadJson("nodes.json");
  const labsLiteP = () => loadJson("labs-lite.json");
  const labLabelsP = () => loadJson("lab-labels.json");
  const leadersLiteP = () => loadJson("leaders-lite.json");

  const SUGGEST_STOP = new Set([
    "university",
    "institute",
    "department",
    "center",
    "centre",
    "laboratory",
    "lab",
    "school",
    "college",
    "faculty",
    "research",
    "the",
    "and",
    "for",
    "of",
    "in",
    "at",
    "to",
    "de",
    "di",
    "und",
    "der",
    "des",
    "la",
    "le",
    "и",
    "для",
    "по",
    "из",
    "на",
    "лаборатория",
    "институт",
    "университет",
    "центр",
    "кафедра",
    "группа",
    "dept",
    "group",
    "team",
    "studio",
    "company",
    "inc",
    "ltd",
    "llc",
    "gmbh",
    "technology",
    "science",
    "computer",
    "engineering",
  ]);

  function nodeShardKey(id) {
    const text = String(id || "");
    const part = text.includes(":") ? text.split(":")[1] : text;
    return (part.slice(0, 2) || "##").toLowerCase();
  }

  async function nodeById(id) {
    try {
      const shard = await loadJson("nodes/" + nodeShardKey(id) + ".json");
      if (shard && shard[id]) return shard[id];
    } catch (_) {
      /* fall through */
    }
    const nodes = await nodesP();
    return nodes.find((n) => n.id === id) || null;
  }

  async function nodesByIds(ids) {
    const want = [...new Set(ids.filter(Boolean))];
    const byKey = new Map();
    want.forEach((id) => {
      const key = nodeShardKey(id);
      if (!byKey.has(key)) byKey.set(key, []);
      byKey.get(key).push(id);
    });
    const out = new Map();
    await Promise.all(
      [...byKey.entries()].map(async ([key, list]) => {
        try {
          const shard = await loadJson("nodes/" + key + ".json");
          list.forEach((id) => {
            if (shard && shard[id]) out.set(id, shard[id]);
          });
        } catch (_) {
          /* ignore missing shard */
        }
      })
    );
    if (out.size < want.length) {
      const missing = want.filter((id) => !out.has(id));
      if (missing.length) {
        const nodes = await nodesP();
        const bag = new Map(nodes.map((n) => [n.id, n]));
        missing.forEach((id) => {
          if (bag.has(id)) out.set(id, bag.get(id));
        });
      }
    }
    return out;
  }

  function suggestShardKeys(folded) {
    const tokens = folded.match(/[a-z0-9\u0400-\u04ff]{2,}/g) || [];
    const keys = new Set();
    const addTok = (tok) => {
      if (SUGGEST_STOP.has(tok)) {
        if (tok.length >= 4) keys.add(tok.slice(0, 4));
      } else if (tok.length >= 2) {
        keys.add(tok.slice(0, 2));
      }
    };
    if (tokens.length) tokens.forEach(addTok);
    else if (folded.length >= 2) keys.add(folded.slice(0, 2));
    return [...keys];
  }

  function rowHay(row) {
    if (row.hay) return row.hay;
    return foldText([row.label, row.name_ru, row.organization, row.country].filter(Boolean).join(" "));
  }

  function foldText(value) {
    return (value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/ё/g, "е");
  }

  function placeKey(value) {
    let text = foldText(value)
      .replace(/&amp;/g, " and ")
      .replace(/&/g, " and ")
      .replace(/[''`’]/g, "")
      .replace(/[-–—/·•]/g, " ")
      .replace(/[^a-z0-9\u0400-\u04ff]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (text.startsWith("the ")) text = text.slice(4);
    return text;
  }

  function levenshtein(a, b) {
    const row = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i += 1) {
      let prev = row[0];
      row[0] = i;
      for (let j = 1; j <= b.length; j += 1) {
        const next = a[i - 1] === b[j - 1] ? prev : Math.min(prev, row[j - 1], row[j]) + 1;
        prev = row[j];
        row[j] = next;
      }
    }
    return row[b.length];
  }

  function sameInstitution(left, right) {
    const a = placeKey(left);
    const b = placeKey(right);
    if (!a || !b) return false;
    if (a === b) return true;
    if (a.endsWith(" sigchi") && a.slice(0, -7).trim() === b) return true;
    if (b.endsWith(" sigchi") && b.slice(0, -7).trim() === a) return true;
    const bare = (value) => placeKey(String(value || "").replace(/\([^)]*\)/g, " "));
    const notes = (value) =>
      [...String(value || "").matchAll(/\(([^)]*)\)/g)].map((match) => placeKey(match[1]));
    const initials = (key) =>
      key
        .split(" ")
        .filter((word) => word && !["of", "the", "and", "for", "de", "di", "und"].includes(word))
        .map((word) => word[0])
        .join("");
    const alias = (note, base) => {
      if (!note) return false;
      if (
        ["компания", "некоммерческая", "независимая лаборатория", "research", "company", "nonprofit", "non profit"].includes(
          note
        )
      ) {
        return true;
      }
      const compact = base.replace(/ /g, "");
      if (note.length >= 2 && note.length <= 12 && /^[a-z]+$/.test(note) && (note === initials(base) || note === compact)) {
        return true;
      }
      return /^[a-z]+$/.test(compact) && compact.length <= 6 && note.length > compact.length + 4;
    };
    const bareA = bare(left);
    const bareB = bare(right);
    const parenNotes = notes(left).concat(notes(right));
    if (bareA && bareA === bareB && parenNotes.length && parenNotes.every((note) => alias(note, bareA))) return true;
    const at = new Set(a.split(" "));
    const bt = new Set(b.split(" "));
    const diff = new Set([...at, ...bt].filter((token) => at.has(token) !== bt.has(token)));
    for (const pair of [
      ["bern", "bergen"],
      ["fribourg", "freiburg"],
    ]) {
      if (pair.every((token) => diff.has(token))) return false;
    }
    const sortedA = [...at].sort().join(" ");
    const sortedB = [...bt].sort().join(" ");
    const denom = Math.max(sortedA.length, sortedB.length);
    if (!denom) return true;
    return (1 - levenshtein(sortedA, sortedB) / denom) * 100 >= 96;
  }

  function foldSameInstitutions(graph) {
    const byId = new Map((graph.nodes || []).map((node) => [node.id, node]));
    const retarget = new Map();
    (graph.edges || []).forEach((edge) => {
      if (edge.type !== "PART_OF") return;
      const lab = byId.get(edge.source);
      const org = byId.get(edge.target);
      if (!lab || !org || lab.type !== "Lab" || org.type !== "Organization") return;
      if (sameInstitution(lab.label, org.label)) retarget.set(lab.id, org.id);
    });
    if (!retarget.size) return graph;
    const nodes = (graph.nodes || []).filter((node) => !retarget.has(node.id));
    const alive = new Set(nodes.map((node) => node.id));
    const seen = new Set();
    const edges = [];
    (graph.edges || []).forEach((edge) => {
      const source = retarget.get(edge.source) || edge.source;
      const target = retarget.get(edge.target) || edge.target;
      if (!source || !target || source === target || !alive.has(source) || !alive.has(target)) return;
      const key = source + "|" + target + "|" + edge.type;
      if (seen.has(key)) return;
      seen.add(key);
      edges.push(Object.assign({}, edge, { source, target }));
    });
    return Object.assign({}, graph, {
      nodes,
      edges,
      total_labs: nodes.filter((node) => node.type === "Lab").length,
    });
  }

  async function suggestNodesForQuery(folded) {
    const keys = suggestShardKeys(folded);
    if (!keys.length) return [];
    const parts = await Promise.all(
      keys.map((key) => loadJson("suggest/" + key + ".json").catch(() => []))
    );
    const byId = new Map();
    parts.flat().forEach((row) => {
      if (row && row.id && !byId.has(row.id)) byId.set(row.id, row);
    });
    if (!byId.size) {
      // Fallback for older snapshots without shards.
      try {
        const all = await loadJson("suggest-nodes.json");
        all.forEach((row) => {
          if (row && row.id && !byId.has(row.id)) byId.set(row.id, row);
        });
      } catch (_) {
        /* empty */
      }
    }
    return [...byId.values()];
  }

  async function suggestTopicsIndex() {
    if (cache.suggestTopics) return cache.suggestTopics;
    const topicsFile = await loadJson("sighci-topics.json").catch(() => ({ clusters: [] }));
    cache.suggestTopics = topicsFile.clusters || [];
    return cache.suggestTopics;
  }

  async function suggestPubsIndex() {
    if (cache.suggestPubs) return cache.suggestPubs;
    cache.suggestPubs = await loadJson("pub-index.json").catch(() => []);
    return cache.suggestPubs;
  }

  async function suggestPayload(query, limit) {
    const folded = foldText(query);
    const topicRows = await suggestTopicsIndex();
    const topics = [];
    for (const topic of topicRows) {
      const phrases = [topic.ru, topic.en].concat(topic.aliases || []);
      const blob = foldText(phrases.join(" "));
      let hit = false;
      if (!folded) hit = true;
      else if (folded.length < 2) hit = foldText(topic.ru).startsWith(folded) || foldText(topic.en).startsWith(folded);
      else hit = blob.includes(folded);
      if (hit) topics.push({ id: topic.id, ru: topic.ru, en: topic.en, color: topic.color, authors_n: topic.authors_n || 0 });
    }
    const people = [];
    const labs = [];
    const organizations = [];
    if (folded.length >= 2) {
      const nodes = await suggestNodesForQuery(folded);
      const ranked = [];
      for (const row of nodes) {
        const hay = rowHay(row);
        if (!hay.includes(folded)) continue;
        const starts = foldText(row.label).startsWith(folded) || foldText(row.name_ru).startsWith(folded);
        ranked.push([row.sighci ? 0 : 1, starts ? 0 : 1, foldText(row.label), row]);
      }
      ranked.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1));
      for (const item of ranked) {
        const row = item[3];
        const bucket = row.type === "Individual" ? people : row.type === "Lab" ? labs : organizations;
        if (bucket.length >= limit) continue;
        bucket.push({
          id: row.id,
          type: row.type,
          label: row.label,
          name_ru: row.name_ru,
          organization: row.organization,
          country: row.country,
          sighci: row.sighci,
        });
      }
    }
    const publications = [];
    if (folded.length >= 2) {
      try {
        const pubs = await suggestPubsIndex();
        const rankedPubs = [];
        for (const row of pubs) {
          const hay = row.hay || foldText(`${row.title || ""} ${row.title_ru || ""} ${row.authors || ""}`);
          if (!hay.includes(folded)) continue;
          const titleFold = row.title_fold || foldText(`${row.title || ""} ${row.title_ru || ""}`);
          rankedPubs.push([titleFold.includes(folded) ? 0 : 1, titleFold.startsWith(folded) ? 0 : 1, titleFold, row]);
        }
        rankedPubs.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1));
        for (const item of rankedPubs.slice(0, limit)) {
          const row = item[3];
          publications.push({
            id: row.id,
            title: row.title,
            title_ru: row.title_ru || "",
            authors: row.authors || "",
            published: row.published || "",
            url: row.url || "",
            pub_type: row.pub_type || "",
          });
        }
      } catch (_) {
        // Names and topics already returned; publications can arrive later.
      }
    }
    return { q: query, topics: topics.slice(0, 12), people, labs, organizations, publications };
  }
  const edgesP = () => loadJson("edges.json");
  const findingsP = () => loadJson("findings.json");
  const mapP = () => loadJson("map.json");

  async function pubs() {
    if (cache.pubs) return cache.pubs;
    const man = await manifest();
    const parts = await Promise.all((man.pubs || []).map((name) => loadJson(name)));
    cache.pubs = parts.flat();
    return cache.pubs;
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

  function labPayload(n) {
    const d = n.data || {};
    const keys = [
      "country",
      "city",
      "level",
      "site_status",
      "organization",
      "website",
      "topic",
      "openalex_id",
      "possibly_moved",
      "pub_count_12m",
      "tags",
      "primary_tag",
    ];
    const data = {};
    keys.forEach((k) => {
      if (d[k] !== undefined) data[k] = d[k];
    });
    return { id: n.id, type: n.type, label: n.label, data };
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

  async function labIdsFor(node) {
    if (!node) return [];
    if (node.type === "Lab") return [node.id];
    if (node.type !== "Individual") return [];
    const fromData = (node.data && node.data.labs) || [];
    if (fromData.length) return fromData.slice();
    const edges = await edgesP();
    return edges
      .filter((e) => e.type === "LEADS" && e.source === node.id)
      .map((e) => e.target);
  }

  async function pubsForLabs(labIds, since, until, includeUndated, limit) {
    const all = await pubs();
    const want = new Set(labIds);
    const seen = new Set();
    const out = [];
    for (const p of all) {
      if (seen.has(p.id)) continue;
      const ids = p.lab_ids || [];
      if (!ids.some((id) => want.has(id))) continue;
      if (!pubInWindow(p, since, until, includeUndated)) continue;
      seen.add(p.id);
      out.push(p);
      if (out.length >= limit) break;
    }
    return sortPubs(out).slice(0, limit);
  }

  function filterGraphLevel(graph, level) {
    if (!level) return graph;
    const drop = new Set(
      (graph.nodes || [])
        .filter((n) => n.type === "Lab" && (n.data || {}).level !== level)
        .map((n) => n.id)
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
    return {
      ...graph,
      nodes: kept,
      edges,
      total_labs: kept.filter((n) => n.type === "Lab").length,
    };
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

  function fanMap(items) {
    const buckets = new Map();
    items.forEach((item) => {
      const key =
        (item.data.city || "") +
        "|" +
        (item.data.country || "") +
        "|" +
        Number(item.lat).toFixed(3) +
        "|" +
        Number(item.lon).toFixed(3);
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
          // Wider rings so same-city labs stay separable at the default map zoom.
          const ring = Math.floor(i / 12);
          const radius = 0.12 + 0.05 * ring + 0.008 * (i % 12);
          lat = lat + radius * Math.cos(angle);
          lon = lon + (radius * Math.sin(angle)) / Math.max(0.2, Math.cos((lat * Math.PI) / 180));
        }
        out.push({
          ...item,
          lat,
          lon,
          city_count: n,
          base_lat: item.lat,
          base_lon: item.lon,
        });
      });
    });
    return out;
  }

  async function handle(url, init) {
    const method = ((init && init.method) || "GET").toUpperCase();
    const u = new URL(url, location.origin);
    const path = decodeURIComponent(u.pathname);
    const q = u.searchParams;

    if (method === "POST" && path === "/api/enrich") {
      return jsonResponse({
        job_id: "pages-snapshot",
        status: "skipped",
        detail: "Энричеры доступны только на локальном сервере.",
      });
    }
    if (method === "POST" && path === "/api/map/geocode") {
      return jsonResponse({ status: "skipped" });
    }
    if (method !== "GET") return jsonResponse({ detail: "method" }, 405);

    if (path === "/api/photos") {
      try {
        return jsonResponse(await loadJson("photos.json"));
      } catch {
        return jsonResponse({});
      }
    }
    if (path === "/api/stats") return jsonResponse((await meta()).stats);
    if (path === "/api/topics") return jsonResponse((await meta()).topics);
    if (path === "/api/topic-library") {
      try {
        return jsonResponse(await loadJson("topic-library.json"));
      } catch {
        return jsonResponse({ sections: [], popular: [] });
      }
    }
    if (path === "/api/journals/works") {
      const rank = q.get("rank") || "";
      try {
        return jsonResponse(await loadJson("journal-works/" + rank + ".json"));
      } catch {
        return jsonResponse({ detail: "not harvested" }, 404);
      }
    }
    if (path === "/api/arxiv/abstracts") {
      const page = q.get("page") || "1";
      if (!/^\d+$/.test(page)) return jsonResponse({}, 400);
      try {
        return jsonResponse(await loadJson("arxiv-abs/" + page + ".json"));
      } catch {
        return jsonResponse({});
      }
    }
    if (path === "/api/arxiv") {
      try {
        return jsonResponse(await loadJson("arxiv-index.json"));
      } catch {
        return jsonResponse({ count: 0, year: 2026, topics: [], papers: [] });
      }
    }
    if (path === "/api/journals") {
      try {
        return jsonResponse(await loadJson("journals.json"));
      } catch {
        return jsonResponse({ count: 0, journals: [] });
      }
    }
    if (path === "/api/books") {
      try {
        return jsonResponse(await loadJson("books.json"));
      } catch {
        return jsonResponse({ count: 0, books_n: 0, chapters_n: 0, books: [] });
      }
    }
    if (path === "/api/countries") {
      const rows = ((await meta()).stats.countries || []).map((row) => ({
        country: (row.country || "").trim() ? row.country : "Без страны",
        count: row.count,
      }));
      return jsonResponse(rows);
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
      let labs;
      try {
        labs = (await labsLiteP()).slice();
      } catch (_) {
        const nodes = await nodesP();
        labs = nodes.filter((n) => n.type === "Lab").map(labPayload);
      }
      if (country) labs = labs.filter((n) => countryMatches((n.data || {}).country, country));
      if (level) labs = labs.filter((n) => (n.data || {}).level === level);
      if (query) {
        labs = labs.filter((n) => {
          const org = ((n.data || {}).organization || "").toLowerCase();
          return n.label.toLowerCase().includes(query) || org.includes(query);
        });
      }
      labs = labs.slice(0, limit);
      return jsonResponse({
        total: labs.length,
        items: labs.map((n) => (n.data && n.type ? n : labPayload(n))),
      });
    }

    if (path === "/api/map") {
      const country = q.get("country") || "";
      const level = q.get("level") || "";
      const doc = await mapP();
      let items = (doc.items || []).slice();
      if (country) items = items.filter((n) => countryMatches((n.data || {}).country, country));
      if (level) items = items.filter((n) => (n.data || {}).level === level);
      const fanned = fanMap(items);
      return jsonResponse({
        total: country || level ? items.length : doc.total || items.length,
        mapped: fanned.length,
        missing: country || level ? 0 : doc.missing || 0,
        unique_cities: new Set(items.map((n) => (n.data.city || "") + "|" + (n.data.country || ""))).size,
        items: fanned,
      });
    }

    if (path === "/api/graph") {
      const country = q.get("country") || "";
      const level = q.get("level") || "";
      const man = await manifest();
      const file = (country && man.graphs[country]) || man.graphs.all;
      const graph = await loadJson(file);
      return jsonResponse(filterGraphLevel(graph, level));
    }

    if (path === "/api/feed") {
      const since = q.get("since") || "";
      const until = q.get("until") || todayIso();
      const query = (q.get("q") || "").toLowerCase();
      const country = q.get("country") || "";
      const labId = q.get("lab_id") || "";
      const source = q.get("source") || "";
      const pubType = q.get("pub_type") || "";
      const bucket = q.get("bucket") || "";
      const onlyNew = q.get("only_new") === "true";
      const limit = Number(q.get("limit") || 100);
      const offset = Number(q.get("offset") || 0);
      let labels = new Map();
      try {
        labels = new Map(Object.entries(await labLabelsP()));
      } catch (_) {
        const nodes = await nodesP();
        labels = new Map(nodes.filter((n) => n.type === "Lab").map((n) => [n.id, n.label]));
      }
      const withLabs = (list) =>
        list.map((p) => ({
          ...p,
          labs: (p.lab_ids || []).map((id) => ({ id, label: labels.get(id) || id })),
        }));
      let items = await pubs();
      if (country) items = items.filter((p) => countryMatches(p.country, country));
      if (labId) items = items.filter((p) => (p.lab_ids || []).includes(labId));
      if (onlyNew) items = items.filter((p) => p.is_new);
      if (query) {
        items = items.filter((p) =>
          (p.title + " " + (p.authors || "")).toLowerCase().includes(query)
        );
      }
      const aggregators = ["habr.com", "medium.com", "vc.ru", "dzen.ru", "news.ycombinator.com", "reddit.com"];
      const hostOf = (url) => {
        try {
          return new URL(url).hostname.replace(/^www\./, "").toLowerCase();
        } catch {
          return "";
        }
      };
      const isAggregator = (url) => {
        const host = hostOf(url);
        return aggregators.some((h) => host === h || host.endsWith("." + h));
      };
      if (!source || source === "site") {
        const cacheKey = [since, until, query, country, labId, pubType, onlyNew].join("|");
        if (!cache.siteFeed || cache.siteFeed.key !== cacheKey) {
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
          const isPaper = kind === "статья" || kind === "препринт";
          if (isPaper) {
            if (published && since && published < since) return;
            papers.push(p);
          } else if (published && (!since || published >= since)) {
            updates.push(p);
          }
        });
        updates.sort((a, b) => (a.published < b.published ? 1 : -1));
        const dated = papers.filter((p) => p.published);
        const undated = papers.filter((p) => !p.published);
        dated.sort((a, b) => (a.published < b.published ? 1 : -1));
        const papersSorted = dated.concat(undated);
        cache.siteFeed = { key: cacheKey, updates, papers: papersSorted };
        }
        const updates = cache.siteFeed.updates;
        const papersSorted = cache.siteFeed.papers;
        const chosen = bucket === "publications" ? papersSorted : updates;
        const page = withLabs(chosen.slice(offset, offset + limit));
        return jsonResponse({
          items: page,
          offset,
          limit,
          total: chosen.length,
          updates_total: updates.length,
          publications_total: papersSorted.length,
          channel: "site",
          bucket: bucket === "publications" ? "publications" : "updates",
        });
      }
      items = items.filter((p) => pubInWindow(p, since, until, false));
      if (source) items = items.filter((p) => (p.sources || []).includes(source));
      if (pubType) items = items.filter((p) => p.pub_type === pubType);
      const page = withLabs(items.slice(offset, offset + limit));
      return jsonResponse({ items: page, offset, limit, channel: "source" });
    }

    if (path === "/api/checks/sites") {
      const status = q.get("status") || "";
      const country = q.get("country") || "";
      let labs;
      try {
        labs = await labsLiteP();
      } catch (_) {
        labs = (await nodesP()).filter((n) => n.type === "Lab");
      }
      const rows = [];
      labs.forEach((n) => {
        const d = n.data || {};
        if (!d.website) return;
        const st = d.site_status || "не проверен";
        if (status && st !== status) return;
        if (country && !countryMatches(d.country, country)) return;
        rows.push({
          id: n.id,
          label: n.label,
          country: d.country,
          website: d.website,
          site_status: st,
          final_url: d.final_url,
          status_code: d.status_code,
          content_match: d.content_match,
          site_error: d.site_error,
        });
      });
      return jsonResponse(rows);
    }

    if (path === "/api/checks/leaders") {
      const onlyMoved = q.get("only_moved") === "true";
      let rows;
      try {
        rows = (await leadersLiteP()).slice();
      } catch (_) {
        rows = [];
        (await nodesP()).forEach((n) => {
          if (n.type !== "Individual") return;
          const d = n.data || {};
          if (d.source === "hci-topic" && d.role === "автор") return;
          rows.push({
            id: n.id,
            label: n.label,
            openalex_id: d.openalex_id,
            confidence: d.openalex_confidence,
            orcid: d.orcid,
            works_count: d.works_count,
            cited_by_count: d.cited_by_count,
            last_affiliation: d.last_affiliation,
            possibly_moved: d.possibly_moved,
            labs: d.labs || [],
            status: d.openalex_status,
          });
        });
      }
      if (onlyMoved) rows = rows.filter((r) => r.possibly_moved);
      return jsonResponse(rows);
    }

    if (path === "/api/checks/duplicates" || path === "/api/checks/osint") {
      const grouped = await findingsP();
      let rows = [];
      Object.keys(grouped).forEach((id) => {
        rows = rows.concat(grouped[id] || []);
      });
      if (path.endsWith("/duplicates")) {
        rows = rows.filter((r) => r.enricher === "dupes");
        return jsonResponse(rows);
      }
      const enrichers = new Set([
        "osint_contacts",
        "osint_socials",
        "osint_gravatar",
        "osint_whois",
        "osint_hudsonrock",
        "osint_breaches",
      ]);
      rows = rows.filter((r) => enrichers.has(r.enricher));
      rows.sort((a, b) => {
        const ah = (a.kind || "").includes("hit") ? 0 : 1;
        const bh = (b.kind || "").includes("hit") ? 0 : 1;
        if (ah !== bh) return ah - bh;
        return (a.created_at || "") < (b.created_at || "") ? 1 : -1;
      });
      return jsonResponse(rows.slice(0, 2000));
    }

    const pubMatch = path.match(/^\/api\/node\/(.+)\/publications$/);
    if (pubMatch) {
      const node = await nodeById(pubMatch[1]);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      if (node.type !== "Lab" && node.type !== "Individual") {
        return jsonResponse({ detail: "Publications only for Lab or Individual" }, 400);
      }
      let years = Number(q.get("years") || 5);
      const limit = Number(q.get("limit") || 500);
      const offset = Number(q.get("offset") || 0);
      const query = (q.get("q") || "").toLowerCase();
      const until = todayIso();
      const labIds = await labIdsFor(node);
      const all = await pubs();
      const want = new Set(labIds);

      function collect(since, includeUndated) {
        const seen = new Set();
        const out = [];
        for (const p of all) {
          if (seen.has(p.id)) continue;
          if (!(p.lab_ids || []).some((id) => want.has(id))) continue;
          if (query) {
            const hay = (p.title + " " + (p.authors || "")).toLowerCase();
            if (!hay.includes(query)) continue;
          }
          if (since !== null && !pubInWindow(p, since, until, includeUndated)) continue;
          seen.add(p.id);
          out.push(p);
        }
        return out;
      }

      let since = years <= 0 ? null : sinceYears(years);
      let widened = false;
      let items = collect(since, since !== null);
      if (since && !items.length) {
        const allItems = collect(null, true);
        if (allItems.length) {
          items = allItems;
          since = null;
          years = 0;
          widened = true;
        }
      }
      items = sortPubs(items);
      const dated = items.filter((p) => p.published).length;
      const undated = items.length - dated;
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
        undated,
        offset,
        limit,
        items: items.slice(offset, offset + limit),
      });
    }

    const neighMatch = path.match(/^\/api\/node\/(.+)\/neighbors$/);
    if (neighMatch) {
      const id = neighMatch[1];
      const node = await nodeById(id);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      const edges = await edgesP();
      const rel = edges.filter((e) => e.source === id || e.target === id);
      const ids = new Set([id]);
      rel.forEach((e) => {
        ids.add(e.source);
        ids.add(e.target);
      });
      const byId = await nodesByIds([...ids]);
      const slimKeys = [
        "country",
        "level",
        "site_status",
        "organization",
        "openalex_id",
        "possibly_moved",
        "pub_count_12m",
      ];
      return jsonResponse(
        foldSameInstitutions({
          nodes: [...ids].map((nid) => {
            const n = byId.get(nid);
            if (!n) return { id: nid, type: "", label: nid, data: {} };
            const data = {};
            slimKeys.forEach((k) => {
              data[k] = (n.data || {})[k];
            });
            return { id: n.id, type: n.type, label: n.label, data };
          }),
          edges: rel,
        })
      );
    }

    const extrasMatch = path.match(/^\/api\/node\/(.+)\/extras$/);
    if (extrasMatch) {
      const node = await nodeById(extrasMatch[1]);
      if (!node) return jsonResponse({ detail: "Node not found" }, 404);
      const grouped = await findingsP();
      const findings = grouped[node.id] || [];
      let publications = [];
      if (node.type === "Lab" || node.type === "Individual") {
        const since = sinceYears(5);
        const until = todayIso();
        const labIds = await labIdsFor(node);
        publications = await pubsForLabs(labIds, since, until, true, node.type === "Lab" ? 12 : 40);
        if (!publications.length) {
          publications = await pubsForLabs(labIds, null, null, true, node.type === "Lab" ? 12 : 40);
        }
        publications = publications.slice(0, 12);
      }
      return jsonResponse({
        id: node.id,
        findings,
        publications,
        publications_total_hint: publications.length,
      });
    }

    const nodeMatch = path.match(/^\/api\/node\/(.+)$/);
    if (nodeMatch) {
      const node = await nodeById(nodeMatch[1]);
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
    if (url && (url.startsWith("/api/") || url.includes("://") && new URL(url).pathname.startsWith("/api/"))) {
      const path = url.startsWith("/api/") ? url : new URL(url).pathname + new URL(url).search;
      return handle(path, init).catch((err) =>
        jsonResponse({ detail: String(err && err.message ? err.message : err) }, 500)
      );
    }
    return orig(input, init);
  };
})();
