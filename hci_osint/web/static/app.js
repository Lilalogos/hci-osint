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
  Lab: hciTr("Лаборатория"),
  Organization: hciTr("Организация"),
  Individual: hciTr("Человек"),
  Website: hciTr("Сайт"),
  Domain: hciTr("Домен"),
  Location: hciTr("Локация"),
  Document: hciTr("Документ"),
  Email: "Email",
  Phone: hciTr("Телефон"),
  SocialAccount: hciTr("Соцсеть"),
  Username: "Username",
};

/** Hover help for node fields, findings, enrichers (shared with OSINT glossary). */
const NODE_TYPE_HELP = {
  Lab: hciTr("Лаборатория / группа / центр HCI из каталога Excel."),
  Organization: hciTr("Вуз, институт или организация, к которой относится лаборатория."),
  Individual: hciTr("Человек (обычно руководитель / PI), связанный с лабораторией ребром LEADS."),
  Website: hciTr("Веб-страница лаборатории."),
  Domain: hciTr("Домен сайта (например uni.edu) — для WHOIS и OSINT."),
  Email: hciTr("Адрес почты, найденный на сайте или через OSINT."),
  Phone: hciTr("Телефон, найденный на сайте лаборатории."),
  SocialAccount: hciTr("Профиль в соцсети, привязанный к username / человеку."),
  Username: hciTr("Ник для проверки в соцсетях и утечках."),
  Location: hciTr("Город или страна как узел географии."),
  Document: hciTr("Публикация или документ в графе."),
};

const FIELD_HELP = {
  тема: hciTr("HCI-тема лаборатории (primary_tag) из словаря тем + OpenAlex. Доп. теги через «·»."),
  organization: hciTr("Название вуза / организации из исходного каталога."),
  country: hciTr("Страна лаборатории (как в Excel)."),
  city: hciTr("Город лаборатории."),
  level: hciTr("Уровень: лаборатория/группа или центр/институт."),
  topic: hciTr("Свободное описание тематики из Excel (сырой текст, не тег)."),
  website: hciTr("URL сайта лаборатории из каталога."),
  site_status: hciTr("Результат проверки сайта: жив / мёртв / редирект / ошибка / смена домена."),
  final_url: hciTr("Куда реально ведёт сайт после редиректов."),
  openalex_id: hciTr("ID автора в OpenAlex — академический профиль учёного."),
  orcid: hciTr("ORCID исследователя, если найден через OpenAlex."),
  works_count: hciTr("Число работ, связанных с этим узлом в нашей БД / OpenAlex."),
  last_affiliation: hciTr("Последняя аффилиация человека по данным OpenAlex."),
  name_ru: hciTr("Имя по-русски из каталога лауреатов SIGCHI."),
  sighci_awards: hciTr("Награды SIGCHI: тип и год."),
  sighci_cluster: hciTr("Тема лауреата в ландшафте SIGCHI."),
  sighci_note: hciTr("Пометка из каталога SIGCHI."),
  cited_by: hciTr("Число цитирований в каталоге SIGCHI (Google Scholar)."),
  possibly_moved: hciTr("true, если аффилиация OpenAlex не совпадает с вузом лаборатории (возможный переезд)."),
  pub_count_12m: hciTr("Сколько публикаций лаборатории за последние 12 месяцев попало в ленту."),
  content_match: hciTr("Насколько контент финального URL похож на ожидания (проверка сайта)."),
  tags: hciTr("Список HCI-тегов лаборатории (до 3)."),
  primary_tag: hciTr("Главная HCI-тема лаборатории."),
  tag_confidence: hciTr("Уверенность tagger’а по каждому тегу (0–1)."),
};

const FINDING_HELP = {
  openalex_match:
    hciTr("Сопоставление человека с автором OpenAlex. Ссылка = успех; not_found = в этом прогоне не нашли (старые записи могут остаться)."),
  affiliation_drift:
    hciTr("Аффилиация в OpenAlex расходится с организацией лаборатории — возможный переезд."),
  social_account:
    hciTr("Найденный профиль в соцсети по username. Уверенность часто ~60%: эвристика, проверяйте вручную."),
  social_link: hciTr("Ссылка на соцсеть, вытащенная с HTML сайта лаборатории."),
  email: hciTr("Email, извлечённый со страниц сайта лаборатории."),
  phone: hciTr("Телефон, извлечённый со страниц сайта."),
  gravatar: hciTr("Найден аватар/профиль Gravatar по хешу email."),
  whois: hciTr("WHOIS-данные домена (регистратор, даты, контакты registrant)."),
  whois_error: hciTr("WHOIS не удалось получить (сеть, rate-limit, приватность)."),
  hudsonrock_hit:
    hciTr("Совпадение в Hudson Rock (stealer-логи): email/username/домен светился в инфе. Красный hit в таблице OSINT."),
  hudsonrock_clean: hciTr("В Hudson Rock совпадений нет — «чисто» для этого идентификатора."),
  breach_hit:
    hciTr("Email/username найден в утечках (HIBP и/или Dehashed). Красный hit — сигнал риска, не приговор."),
  breach_clean: hciTr("В HIBP/Dehashed совпадений нет (нужны API-ключи)."),
  shared_leader:
    hciTr("Один человек указан руководителем нескольких лабораторий (возможные дубли или сеть групп)."),
  fuzzy_name: hciTr("Похожие названия лабораторий — кандидат в дубликаты."),
  coauthor: hciTr("Связь соавторства по публикациям OpenAlex."),
  site_status: hciTr("Зафиксирован статус проверки сайта."),
  pubs_fetched: hciTr("Сколько публикаций скачано энричером."),
  lab_tags: hciTr("Лаборатории проставлены HCI-теги (словарь тем + OpenAlex)."),
};

const ENRICHER_HELP = {
  openalex: hciTr("Ищет человека в OpenAlex по имени и аффилиации."),
  coauthors: hciTr("Строит рёбра COAUTHOR между людьми/лабами по совместным работам."),
  pubs_openalex: hciTr("Тянет публикации лаборатории/автора из OpenAlex."),
  osint_socials: hciTr("Пробует username в соцсетях (и опционально Maigret/Sherlock)."),
  osint_contacts: hciTr("Парсит email/телефон/соцссылки с HTML сайтов лаб."),
  osint_whois: hciTr("WHOIS по доменам."),
  osint_hudsonrock: hciTr("Проверка email/username/домена в stealer-логах Hudson Rock."),
  osint_breaches: hciTr("Проверка утечек через HIBP / Dehashed (нужны ключи)."),
  osint_gravatar: hciTr("Ищет Gravatar по email."),
  links: hciTr("Проверяет, жив ли сайт лаборатории."),
  dupes: hciTr("Ищет дубли и общих руководителей."),
  topics: hciTr("Размечает лаборатории HCI-темами и рёбрами SAME_TOPIC."),
};

const OSINT_COLUMN_HELP = {
  Узел: hciTr("ID узла графа, к которому относится находка. Клик открывает карточку."),
  Энричер: hciTr("Модуль, который сделал находку (osint_*, openalex, dupes…)."),
  Тип: hciTr("Вид находки. Красный badge = hit (утечка/stealer); зелёный = clean; без цвета = обычный факт."),
  Значение: hciTr("Что именно нашли: URL, email, краткое описание hit’а."),
  "Увер.": hciTr("Уверенность энричера 0–100%. Для соцсетей часто эвристика (~60%)."),
};

function helpTip(text) {
  if (!text) return "";
  const tip = escapeHtml(text);
  return `<button type="button" class="help-hint" data-tip="${tip}" aria-label="${hciTr("Справка")}" tabindex="0" onclick="event.preventDefault()">?</button>`;
}

function helpLabel(key, label) {
  const tip = FIELD_HELP[key] || FINDING_HELP[key] || ENRICHER_HELP[key] || "";
  return `${escapeHtml(label || key)}${helpTip(tip)}`;
}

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
  "SAME_TOPIC",
]);

/** HCI topic taxonomy (filled from /api/topics). */
let TOPIC_COLORS = {};
let TOPIC_LABELS = {};

function shownName(item) {
  if (window.hciLang === "en" && item && item.name_en) return item.name_en;
  return (item && item.name) || "";
}

function shownTopic(tag) {
  if (typeof topicName === "function") return topicName(tag, TOPIC_LABELS[tag]);
  return TOPIC_LABELS[tag] || tag || "";
}
let TOPIC_TAGS = [];
/** Master themes layer: OFF by default. */
let topicsEnabled = false;
let colorByTopic = true;

/** web = паутина, list = таблица */
let graphViewMode = "web";

const EDGE_INFO = {
  PART_OF: {
    title: hciTr("Входит в организацию"),
    desc: hciTr("Лаборатория или подразделение относится к вузу / институту / организации."),
  },
  LEADS: {
    title: hciTr("Руководит"),
    desc: hciTr("Человек указан как руководитель (директор, head, PI) этой лаборатории."),
  },
  HAS_WEBSITE: {
    title: hciTr("Есть сайт"),
    desc: hciTr("У лаборатории есть веб-страница; стрелка ведёт к узлу сайта."),
  },
  ON_DOMAIN: {
    title: hciTr("На домене"),
    desc: hciTr("Сайт размещён на этом домене (например, uni.edu)."),
  },
  LOCATED_IN: {
    title: hciTr("Расположена в"),
    desc: hciTr("Связь с городом или страной (география лаборатории)."),
  },
  IN_CITY: {
    title: hciTr("В городе"),
    desc: hciTr("Лаборатория или организация находится в указанном городе."),
  },
  IN_COUNTRY: {
    title: hciTr("В стране"),
    desc: hciTr("Лаборатория или организация относится к указанной стране."),
  },
  COAUTHOR: {
    title: hciTr("Соавторы"),
    desc: hciTr("Два руководителя / лаборатории вместе фигурируют в недавних публикациях (OpenAlex)."),
  },
  POSSIBLE_DUPLICATE: {
    title: hciTr("Возможный дубликат"),
    desc: hciTr("Похожие названия лабораторий или общие руководители — стоит проверить вручную."),
  },
  SAME_CITY: {
    title: hciTr("Один город"),
    desc: hciTr("Организации связаны через лаборатории в одном городе — географический кластер."),
  },
  SAME_DOMAIN: {
    title: hciTr("Общий домен"),
    desc: hciTr("Лаборатории организаций сидят на одном веб-домене."),
  },
  SHARED_LEADER: {
    title: hciTr("Общий руководитель"),
    desc: hciTr("Один человек руководит лабораториями в разных организациях."),
  },
  SIMILAR_NAME: {
    title: hciTr("Похожие названия"),
    desc: hciTr("Названия организаций похожи (возможные дубликаты или родственные структуры)."),
  },
  SAME_TOPIC: {
    title: hciTr("Общая тема"),
    desc: hciTr("Лаборатории пересекаются по HCI-тегам (словарь тем + OpenAlex concepts)."),
  },
  AUTHORED: {
    title: hciTr("Авторство"),
    desc: hciTr("Связь человека с публикацией / работой."),
  },
  HAS_EMAIL: {
    title: "Email",
    desc: hciTr("Найденный адрес электронной почты, связанный с узлом."),
  },
  HAS_PHONE: {
    title: hciTr("Телефон"),
    desc: hciTr("Найденный телефонный номер, связанный с узлом."),
  },
  HAS_SOCIAL: {
    title: hciTr("Соцсеть"),
    desc: hciTr("Аккаунт в социальной сети или на профессиональной платформе."),
  },
  HAS_USERNAME: {
    title: "Username",
    desc: hciTr("Обнаруженный ник / username, связанный с узлом."),
  },
  BREACHED: {
    title: hciTr("Утечка / breach"),
    desc: hciTr("Связь с находкой об утечке данных (OSINT)."),
  },
};

let cy = null;
let photoById = {};
let feedOffset = 0;
const FEED_PAGE = 200;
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
    btn.scrollIntoView({ inline: "nearest", block: "nearest" });
    $$(".tab").forEach((t) => t.classList.remove("active"));
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "graph" && cy) {
      setTimeout(() => {
        cy.resize();
        cy.fit(cy.elements(":visible"), 40);
      }, 40);
    }
    if (btn.dataset.tab === "topics") loadTopicLibrary();
    if (btn.dataset.tab === "shelf") loadShelf();
    if (btn.dataset.tab === "journals") loadJournals();
    if (btn.dataset.tab === "arxiv") loadArxiv();
    if (btn.dataset.tab === "leaders") loadLeaders();
    if (btn.dataset.tab === "sites") loadSites();
    if (btn.dataset.tab === "dupes") loadDupes();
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
    if (!routeLock) location.hash = btn.dataset.tab;
  });
});
let routeLock = false;
if (location.hash) {
  // Wait until the rest of the script has initialized. A click here would
  // call loaders that are declared further down.
  setTimeout(() => applyRoute(), 0);
}
window.addEventListener("hashchange", () => applyRoute());

// ---- cytoscape ----
function initCy() {
  cy = cytoscape({
    container: $("#cy"),
    textureOnViewport: false,
    hideEdgesOnViewport: false,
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
        selector: "node[?mark]",
        style: {
          "background-image": "data(mark)",
          "background-fit": "contain",
          "background-clip": "node",
          "background-width": "88%",
          "background-height": "88%",
        },
      },
      {
        selector: 'node[?mark][type = "Lab"]',
        style: { width: 32, height: 32 },
      },
      {
        selector: 'node[?mark][type = "Organization"]',
        style: { width: 36, height: 36 },
      },
      {
        selector: 'node[?mark][type = "Individual"]',
        style: { width: 22, height: 22 },
      },
      {
        selector: "node[?photo]",
        style: {
          width: 28,
          height: 28,
          "background-image": "data(photo)",
          "background-fit": "cover",
          "background-clip": "node",
          "background-image-crossorigin": "anonymous",
          "border-width": 2,
          "border-color": "#86efac",
        },
      },
      {
        selector: 'node[?photo][type != "Individual"]',
        style: {
          "background-fit": "contain",
          "background-color": "#f8fafc",
          "border-color": "#e2e8f0",
          width: 32,
          height: 32,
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
      {
        selector: 'edge[type = "SAME_TOPIC"]',
        style: {
          "line-color": "#fbbf24",
          width: 1.4,
          opacity: 0.4,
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
    scheduleLabelDensity();
  });
  cy.on("zoom pan", () => {
    scheduleLabelDensity();
  });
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
  if (topicsEnabled && TOPIC_TAGS.length) {
    const sep = document.createElement("div");
    sep.className = "legend-hint";
    sep.textContent = hciTr("Темы — клик: только эта тема:");
    body.appendChild(sep);
    const activeTopic = ($("#topicSelect")?.value || "").trim();
    const present = new Set();
    if (cy) {
      cy.nodes('[type = "Lab"]').forEach((n) => {
        const t = n.data("primary_tag");
        if (t) present.add(t);
        const tags = n.data("tags") || [];
        if (Array.isArray(tags)) tags.forEach((x) => present.add(x));
      });
    }
    TOPIC_TAGS.filter((t) => present.has(t) || present.size === 0).forEach((tag) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "legend-item legend-topic" + (activeTopic === tag ? " active" : "") +
        (activeTopic && activeTopic !== tag ? " off" : "");
      btn.dataset.topic = tag;
      btn.title =
        activeTopic === tag
          ? hciTr("Сбросить фильтр темы")
          : `${hciTr("Оставить только «")}${shownTopic(tag)}»`;
      btn.innerHTML = `<span class="legend-dot" style="background:${
        TOPIC_COLORS[tag] || "#94a3b8"
      }"></span><span>${shownTopic(tag)}</span>`;
      btn.onclick = () => selectTopicFromLegend(tag);
      body.appendChild(btn);
    });
  }
  const hint = document.createElement("div");
  hint.className = "legend-hint";
  hint.textContent = topicsEnabled
    ? hciTr("Клик по теме в легенде фильтрует граф. Повторный клик — сброс.")
    : hciTr("Круг = лаб / человек · квадрат = организация. Включите «Темы» для раскраски.");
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
  const topicFilter =
    topicsEnabled ? ($("#topicSelect")?.value || "").trim() : "";
  cy.batch(() => {
    cy.nodes().forEach((n) => {
      const t = n.data("type");
      let show = !hiddenTypes.has(t);
      if (show && topicFilter && t === "Lab") {
        const tags = n.data("tags") || [];
        const primary = n.data("primary_tag");
        const hit =
          primary === topicFilter ||
          (Array.isArray(tags) && tags.includes(topicFilter));
        show = hit;
      }
      if (show && topicFilter && (t === "Organization" || t === "Individual")) {
        show = true;
      }
      n.style("display", show ? "element" : "none");
    });
    if (topicFilter) {
      cy.nodes().forEach((n) => {
        const t = n.data("type");
        if (t !== "Organization" && t !== "Individual") return;
        if (n.style("display") === "none") return;
        const hasVisibleLab = n.connectedEdges().some((e) => {
          const other = e.source().id() === n.id() ? e.target() : e.source();
          return (
            other.data("type") === "Lab" && other.style("display") !== "none"
          );
        });
        if (!hasVisibleLab) n.style("display", "none");
      });
    }
    cy.edges().forEach((e) => {
      const src = e.source();
      const tgt = e.target();
      const endsHidden =
        src.style("display") === "none" || tgt.style("display") === "none";
      const et = e.data("type");
      const isCommunity = COMMUNITY_EDGE_TYPES.has(et);
      // SAME_TOPIC only when themes layer is on
      const topicEdgeOk = et !== "SAME_TOPIC" || topicsEnabled;
      e.style(
        "display",
        !endsHidden && isCommunity && topicEdgeOk ? "element" : "none"
      );
    });
  });
  applyTopicColors();
}

function applyTopicColors() {
  if (!cy) return;
  const on =
    topicsEnabled &&
    colorByTopic &&
    ($("#colorByTopic")?.checked !== false);
  cy.batch(() => {
    cy.nodes('[type = "Lab"]').forEach((lab) => {
      if (on) {
        const tag = lab.data("primary_tag");
        const c = (tag && TOPIC_COLORS[tag]) || COLORS.Lab || "#3b82f6";
        lab.style("background-color", c);
        lab.style("border-color", c);
      } else {
        lab.style("background-color", COLORS.Lab || "#3b82f6");
        lab.style("border-color", "#93c5fd");
      }
    });
  });
}

function selectTopicFromLegend(tag) {
  if (!topicsEnabled) return;
  const sel = $("#topicSelect");
  const cur = (sel?.value || "").trim();
  const next = cur === tag ? "" : tag;
  if (sel) sel.value = next;
  applyLegendFilter();
  buildLegend();
  if (cy && cy.nodes(":visible").length) applyLayout();
  const st = $("#jobStatus");
  if (st && next) {
    st.textContent = `${hciTr("тема:")} ${shownTopic(next)}`;
  }
}

function setTopicsEnabled(on) {
  topicsEnabled = !!on;
  const btn = $("#topicsToggle");
  const state = $("#topicsToggleState");
  const controls = $("#topicControls");
  if (btn) btn.setAttribute("aria-checked", String(topicsEnabled));
  if (state) state.textContent = topicsEnabled ? hciTr("вкл") : hciTr("выкл");
  if (controls) controls.hidden = !topicsEnabled;
  if (!topicsEnabled && $("#topicSelect")) {
    $("#topicSelect").value = "";
  }
  applyLegendFilter();
  buildLegend();
  if (cy && cy.nodes(":visible").length) applyLayout();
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
    title: type || hciTr("Связь"),
    desc: hciTr("Тип связи в графе OSINT."),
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
    [hciTr("От"), `${TYPE_LABELS[src.data("type")] || src.data("type") || ""} · ${srcLabel}`],
    [hciTr("К"), `${TYPE_LABELS[tgt.data("type")] || tgt.data("type") || ""} · ${tgtLabel}`],
  ];
  if (rawLabel) rows.push([hciTr("Подпись"), rawLabel]);
  for (const [k, v] of rows) {
    const row = document.createElement("div");
    row.innerHTML = `<b>${k}</b><span></span>`;
    row.querySelector("span").textContent = v;
    props.appendChild(row);
  }

  const srcBtn = $("#edgeSrcBtn");
  const tgtBtn = $("#edgeTgtBtn");
  srcBtn.textContent = (TYPE_LABELS[src.data("type")] || hciTr("Источник")).slice(0, 18);
  tgtBtn.textContent = (TYPE_LABELS[tgt.data("type")] || hciTr("Цель")).slice(0, 18);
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

/** On-screen pixels before a portrait is worth a request. The overview stays monograms. */
function toElements(payload) {
  const nodes = (payload.nodes || []).map((n) => {
    const data = {
      id: n.id,
      label: n.label.length > 40 ? n.label.slice(0, 38) + "…" : n.label,
      full: n.label,
      type: n.type,
      color: COLORS[n.type] || "#94a3b8",
      ...n.data,
    };
    delete data.photo;
    if (n.type === "Organization" || n.type === "Lab" || n.type === "Individual") {
      data.mark = monogramUri(n.label);
    } else delete data.mark;
    const element = { data };
    if (Number.isFinite(n.data?.x) && Number.isFinite(n.data?.y)) {
      element.position = { x: n.data.x, y: n.data.y };
    }
    return element;
  });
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

let labelFrame = 0;
function scheduleLabelDensity() {
  if (labelFrame) return;
  labelFrame = requestAnimationFrame(() => {
    labelFrame = 0;
    updateLabelDensity();
  });
}

function setAllGraphMotion(on) {
  if (!cy || typeof cy.renderer !== "function") return;
  const renderer = cy.renderer();
  if (!renderer) return;
  renderer.textureOnViewport = !!on;
  renderer.hideEdgesOnViewport = !!on;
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
  "SAME_TOPIC",
]);

/** Resolve /static/... both on FastAPI and GitHub Pages (base path aware). */
function staticAsset(rel) {
  const el = document.querySelector('script[src*="app.js"]');
  if (el && el.src) {
    return new URL(rel, el.src.replace(/[^/]*$/, "")).href;
  }
  return `/static/${rel}`;
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing?.dataset.loaded === "1") {
      resolve();
      return;
    }
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error(src)), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => {
      script.dataset.loaded = "1";
      resolve();
    };
    script.onerror = () => reject(new Error(src));
    document.head.appendChild(script);
  });
}

let cytoLoading = null;
function ensureCytoscape() {
  if (typeof cytoscape !== "undefined") return Promise.resolve();
  if (!cytoLoading) {
    cytoLoading = loadScript(staticAsset("vendor/cytoscape-3.30.2.min.js"));
  }
  return cytoLoading;
}

let fcoseReady = false;
let fcoseLoading = null;
function ensureFcose() {
  if (fcoseReady) return Promise.resolve();
  if (!fcoseLoading) {
    fcoseLoading = ensureCytoscape()
      .then(() => loadScript(staticAsset("vendor/layout-base-2.0.1.min.js")))
      .then(() => loadScript(staticAsset("vendor/cose-base-2.2.0.min.js")))
      .then(() => loadScript(staticAsset("vendor/cytoscape-fcose-2.1.0.js")))
      .then(() => {
        fcoseReady = true;
      });
  }
  return fcoseLoading;
}

let leafletLoading = null;
function ensureLeaflet() {
  if (typeof L !== "undefined") return Promise.resolve();
  if (!leafletLoading) {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = staticAsset("vendor/leaflet-1.9.4.css");
    document.head.appendChild(css);
    leafletLoading = loadScript(staticAsset("vendor/leaflet-1.9.4.js"));
  }
  return leafletLoading;
}

let layoutToken = 0;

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
      let size = Math.min(42, 22 + Math.sqrt(Math.max(labsN || deg, 1)) * 4.5);
      if (org.data("photo") || org.data("mark")) size = Math.max(size, 34);
      org.style("width", size);
      org.style("height", size);
    });
    nodes.filter('[type = "Lab"]').forEach((lab) => {
      const deg = Math.max(1, lab.degree());
      let size = Math.min(28, 14 + Math.sqrt(deg) * 3);
      if (lab.data("photo") || lab.data("mark")) size = Math.max(size, 32);
      lab.style("width", size);
      lab.style("height", size);
    });
    allEdges.forEach((e) => {
      const w = Number(e.data("edgeData")?.weight || e.data("weight") || 1);
      const t = e.data("type");
      let base = 1.1;
      if (t === "PART_OF" || t === "LEADS") base = 1.3;
      else if (t === "COAUTHOR" || t === "SHARED_LEADER") base = 1.8;
      else if (t === "SAME_TOPIC") base = 1.5;
      e.style("width", Math.min(3.5, base * Math.sqrt(Math.max(w, 1))));
    });
  });

  const baked =
    nodes.length > 0 &&
    nodes.every((node) => Number.isFinite(node.data("x")) && Number.isFinite(node.data("y")));
  if (baked) {
    nodes.layout({ name: "preset", fit: true, padding: 40 }).run();
    return "preset";
  }
  if (!fcoseReady) return "need-fcose";

  const physics = nodes.union(layoutEdges.length ? layoutEdges : allEdges);
  physics
    .layout({
      name: "fcose",
      quality: n > 1200 ? "default" : "proof",
      randomize: true,
      animate: n < 500,
      animationDuration: 1500,
      animationEasing: "ease-out",
      nodeRepulsion: () => 14000,
      idealEdgeLength: () => 140,
      edgeElasticity: () => 0.7,
      nestingFactor: 0.1,
      gravity: 0.28,
      gravityRange: 4.2,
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
  const token = ++layoutToken;
  const finish = () => {
    updateLabelDensity();
    try {
      cy.fit(cy.elements(":visible"), 40);
    } catch {}
  };
  try {
    const mode = layoutCommunityForce();
    if (mode === "need-fcose") {
      ensureFcose()
        .then(() => {
          if (token !== layoutToken || !cy) return;
          layoutCommunityForce();
          finish();
        })
        .catch((err) => console.warn("fcose community layout failed", err));
      return;
    }
  } catch (err) {
    console.warn("fcose community layout failed", err);
    try {
      cy.elements(":visible").layout({ name: "cose", animate: false, fit: true }).run();
    } catch {
      cy.layout({ name: "grid", fit: true, padding: 30 }).run();
    }
  }
  finish();
}

function setGraphViewMode(mode) {
  const prev = graphViewMode;
  graphViewMode = mode === "list" ? "list" : "web";
  $$("[data-view].view-btn").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === graphViewMode)
  );
  const gw = $("#graphView");
  const lv = $("#listView");
  const showGraph = graphViewMode === "web";
  if (gw) gw.hidden = !showGraph;
  if (lv) lv.hidden = graphViewMode !== "list";
  if (showGraph && cy) {
    setTimeout(() => {
      cy.resize();
      cy.fit(undefined, 40);
    }, 50);
  }
  if (graphViewMode === "list") loadLabsList();
  else if (prev === "list") buildLegend();
}

async function loadGraph() {
  const country = $("#countrySelect").value;
  const level = $("#levelSelect").value;
  const params = new URLSearchParams({
    limit: "10000",
    scope: "core",
    projection: "web",
  });
  if (country) params.set("country", country);
  if (level) params.set("level", level);
  const st = $("#jobStatus");
  if (st) st.textContent = hciTr("Загрузка графа…");
  try {
    await ensureCytoscape();
    if (!cy) initCy();
    setAllGraphMotion(!country);
    startPhotoPack();
    const data = await fetch(`/api/graph?${params}`).then((r) => r.json());
    labsListCache = [];
    labsListKey = "";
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
    requestAnimationFrame(() => finishBoot());
    if (graphViewMode === "list") loadLabsList();
    if (st) {
      st.textContent = `${hciTr("паутина")} · ${hciTr("орг:")} ${orgCount} · ${hciTr("лаб:")} ${labCount} · ${hciTr("люди:")} ${peopleCount} · ${hciTr("рёбер:")} ${(data.edges || []).length} · ${hciTr("темы:")} ${byType.SAME_TOPIC || 0} · ${hciTr("город-мостов:")} ${byType.SAME_CITY || 0}`;
    }
    applyTopicColors();
    schedulePhotos();
    refreshGraphPhotos();
  } catch (err) {
    if (st) st.textContent = hciTr("Не удалось загрузить граф");
    console.warn("loadGraph", err);
    finishBoot();
  }
}

let labsListKey = "";
let labsListLoading = null;

async function loadLabsList() {
  const country = $("#countrySelect").value;
  const level = $("#levelSelect").value;
  const key = `${country}|${level}`;
  if (labsListKey === key && labsListCache.length) {
    renderLabsList(labsListCache);
    return;
  }
  if (!labsListLoading || labsListKey !== key) {
    labsListKey = key;
    const countEl = $("#listCount");
    if (countEl) countEl.textContent = hciTr("загрузка…");
    labsListLoading = fetch(
      `/api/labs?${new URLSearchParams({
        limit: "10000",
        ...(country ? { country } : {}),
        ...(level ? { level } : {}),
      })}`
    )
      .then((r) => r.json())
      .then((data) => {
        if (labsListKey !== key) return labsListCache;
        labsListCache = data.items || [];
        return labsListCache;
      })
      .catch(() => {
        if (labsListKey === key) labsListLoading = null;
        return [];
      });
  }
  await labsListLoading;
  if (graphViewMode === "list" && labsListKey === key) renderLabsList(labsListCache);
}

function renderLabsList(items) {
  const tb = $("#labsListTable tbody");
  const countEl = $("#listCount");
  if (!tb) return;
  const q = ($("#listQ")?.value || "").trim();
  let rows = items || [];
  const topicFilter = topicsEnabled
    ? ($("#topicSelect")?.value || "").trim()
    : "";
  if (topicFilter) {
    rows = rows.filter((n) => {
      const tags = n.data?.tags || [];
      return (
        n.data?.primary_tag === topicFilter ||
        (Array.isArray(tags) && tags.includes(topicFilter))
      );
    });
  }
  if (searchTokens(q).length) {
    rows = rows.filter((n) => {
      const hay = [
        n.label,
        n.data?.organization,
        n.data?.country,
        n.data?.city,
        n.data?.level,
        ...(n.data?.tags || []),
        n.data?.primary_tag,
      ].join(" ");
      return hasAllTokens(hay, q);
    });
  }
  paintRows(tb, rows, (n) => {
    const tr = document.createElement("tr");
    const site = n.data?.website
      ? `<a href="${escapeHtml(n.data.website)}" target="_blank" rel="noopener">${hciTr("сайт")}</a>`
      : "";
    const status = n.data?.site_status
      ? ` <span class="badge">${escapeHtml(hciTr(n.data.site_status))}</span>`
      : "";
    const face = faceHtml(n.label, n.data?.photo || photoById[n.id] || "", "lab");
    tr.innerHTML = `
      <td><span class="who">${face}<a href="#" data-id="${n.id}">${escapeHtml(n.label)}</a>${status}</span></td>
      <td>${escapeHtml(n.data?.organization || "")}</td>
      <td>${escapeHtml(countryName(n.data?.country || ""))}</td>
      <td>${escapeHtml(n.data?.city || "")}</td>
      <td>${escapeHtml(hciTr(n.data?.level || ""))}</td>
      <td>${site}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(n.id);
    };
    return tr;
  });
  if (countEl) countEl.textContent = `${hciTr("показано")} ${rows.length} ${hciTr("из")} ${(items || []).length}`;
}

function paintHtml(host, htmlRows, chunk) {
  const size = chunk || 150;
  const token = (host._paintToken = (host._paintToken || 0) + 1);
  host.innerHTML = "";
  let index = 0;
  const step = () => {
    if (!host.isConnected || host._paintToken !== token) return;
    host.insertAdjacentHTML("beforeend", htmlRows.slice(index, index + size).join(""));
    index += size;
    if (index < htmlRows.length) requestAnimationFrame(step);
  };
  step();
}

function paintRows(host, rows, draw, chunk) {
  const size = chunk || 150;
  const token = (host._paintToken = (host._paintToken || 0) + 1);
  host.replaceChildren();
  let index = 0;
  const step = () => {
    if (!host.isConnected || host._paintToken !== token) return;
    const frag = document.createDocumentFragment();
    const end = Math.min(rows.length, index + size);
    for (; index < end; index++) frag.appendChild(draw(rows[index]));
    host.appendChild(frag);
    if (index < rows.length) requestAnimationFrame(step);
  };
  step();
}

function ringNewNodes(data, aroundId) {
  const known = new Set(cy.nodes().map((node) => node.id()));
  cy.add(toElements(data));
  const fresh = (data.nodes || []).map((node) => node.id).filter((id) => !known.has(id));
  if (!fresh.length) return;
  refreshGraphPhotos();
  const around = cy.getElementById(aroundId);
  const base = around.length ? around.position() : { x: 0, y: 0 };
  fresh.forEach((id, i) => {
    const node = cy.getElementById(id);
    if (!node.length) return;
    const ang = (Math.PI * 2 * i) / fresh.length;
    node.position({
      x: base.x + Math.cos(ang) * 72,
      y: base.y + Math.sin(ang) * 72,
    });
  });
}

async function expandNode(id) {
  const data = await fetch(`/api/node/${encodeURIComponent(id)}/neighbors?depth=1`).then((r) => r.json());
  ringNewNodes(data, id);
}

let nodePanelToken = 0;

function localNodeStub(id) {
  const el = cy?.getElementById(id);
  if (!el || !el.length) return null;
  const data = {};
  [
    "organization",
    "country",
    "city",
    "level",
    "topic",
    "website",
    "site_status",
    "openalex_id",
    "possibly_moved",
    "pub_count_12m",
    "tags",
    "primary_tag",
    "photo",
  ].forEach((key) => {
    const value = el.data(key);
    if (value !== undefined) data[key] = value;
  });
  return {
    id,
    type: el.data("type") || "",
    label: el.data("full") || el.data("label") || id,
    data,
    findings: [],
    publications: [],
  };
}

function fillNodeExtras(n) {
  const findings = $("#nodeFindings");
  if (findings) {
    findings.innerHTML = "";
    (n.findings || []).slice(0, 30).forEach((f) => {
      const d = document.createElement("div");
      d.className = "item clickable";
      d.title = hciTr("Открыть детали находки");
      const kindTip = FINDING_HELP[f.kind] || hciTr("Тип находки энричера.");
      d.innerHTML = `<strong>${escapeHtml(f.kind)}</strong>${helpTip(kindTip)} — ${escapeHtml(
        f.value
      )}<small>${escapeHtml(f.enricher)} · ${Math.round((f.confidence || 0) * 100)}%</small>`;
      d.onclick = (e) => {
        if (e.target.closest(".help-hint")) return;
        openFindingModal(f, n.label);
      };
      findings.appendChild(d);
    });
    if (!(n.findings || []).length) {
      findings.innerHTML = `<div class="muted" style="font-size:0.8rem">${hciTr("Находок пока нет.")}</div>`;
    }
  }
  const pubs = $("#nodePubs");
  if (!pubs) return;
  pubs.innerHTML = "";
  (n.publications || []).forEach((p) => {
    const d = document.createElement("div");
    d.className = "item";
    const link = p.url
      ? `<a href="${escapeHtml(p.url)}" target="_blank" rel="noopener">${escapeHtml(p.title)}</a>`
      : escapeHtml(p.title);
    d.innerHTML = `${link}<small>${escapeHtml(p.published || "")} · ${escapeHtml(
      p.venue || ""
    )}</small>`;
    pubs.appendChild(d);
  });
  if (!(n.publications || []).length) {
    pubs.innerHTML = `<div class="muted" style="font-size:0.8rem">${hciTr("Нет публикаций в превью.")} ${
      n.type === "Lab" || n.type === "Individual"
        ? hciTr("Попробуйте «Все за 5 лет» или энричер публикаций.")
        : ""
    }</div>`;
  }
}

function fillNodePanel(n) {
  if (!n || !n.id) return;
  $("#nodeTitle").textContent = n.label || n.id;
  const typeHelp = NODE_TYPE_HELP[n.type] || hciTr("Тип узла в графе OSINT.");
  $("#nodeType").innerHTML = `${escapeHtml(n.type || "")}${helpTip(typeHelp)}`;
  const props = $("#nodeProps");
  if (!props) return;
  props.innerHTML = "";
  const photoUrl = (n.data && n.data.photo) || photoById[n.id] || "";
  const panel = $("#nodePanel");
  const oldAvatar = panel && panel.querySelector(".node-avatar, .mark.node-mark");
  if (oldAvatar) oldAvatar.remove();
  const holder = document.createElement("div");
  holder.innerHTML = faceHtml(n.label || "", photoUrl, entityKind(n.type), "node-mark");
  if (holder.firstElementChild) props.before(holder.firstElementChild);
  if (n.data?.primary_tag) {
    const row = document.createElement("div");
    const label = shownTopic(n.data.primary_tag);
    const color = TOPIC_COLORS[n.data.primary_tag] || "#94a3b8";
    const extras = (n.data.tags || [])
      .filter((t) => t !== n.data.primary_tag)
      .map((t) => shownTopic(t))
      .join(", ");
    row.innerHTML = `<b>${helpLabel("тема", hciTr("тема"))}</b><span><button type="button" class="topic-link" data-topic="tag:${escapeHtml(n.data.primary_tag)}"><span class="legend-dot" style="background:${color};display:inline-block;vertical-align:middle;margin-right:6px"></span>${escapeHtml(label)}</button>${extras ? " · " + escapeHtml(extras) : ""}</span>`;
    const topicBtn = row.querySelector("[data-topic]");
    if (topicBtn) topicBtn.onclick = () => openTopic(topicBtn.dataset.topic);
    props.appendChild(row);
  }
  const keys = [
    "organization", "country", "city", "level", "topic", "website", "site_status",
    "final_url", "openalex_id", "orcid", "works_count", "last_affiliation",
    "name_ru", "sighci_awards", "sighci_cluster", "sighci_note", "cited_by",
    "possibly_moved", "pub_count_12m", "content_match",
  ];
  for (const k of keys) {
    const v = n.data?.[k];
    if (v === undefined || v === null || v === "") continue;
    const row = document.createElement("div");
    row.innerHTML = `<b>${helpLabel(k, k)}</b><span></span>`;
    const span = row.querySelector("span");
    if (typeof v === "string" && v.startsWith("http")) {
      span.innerHTML = `<a href="${v}" target="_blank" rel="noopener">${escapeHtml(v)}</a>`;
    } else {
      let text = typeof v === "object" ? JSON.stringify(v) : String(v);
      if (k === "country") text = countryName(text);
      else if (k === "level" || k === "site_status") text = hciTr(text);
      span.textContent = text;
    }
    props.appendChild(row);
  }

  const btns = $("#enrichBtns");
  if (btns) {
    btns.innerHTML = "";
    const actions = [];
    if (n.type === "Lab" || n.type === "Website") actions.push(["links", hciTr("Проверить сайт")]);
    if (n.type === "Individual" || n.type === "Lab") actions.push(["openalex", "OpenAlex"]);
    if (n.type === "Individual") actions.push(["coauthors", hciTr("Соавторы")], ["pubs_openalex", hciTr("Публикации")], ["osint_socials", hciTr("Соцсети")]);
    if (n.type === "Lab") actions.push(["pubs_feeds", "RSS"], ["pubs_crawl", "Crawl"], ["osint_contacts", hciTr("Контакты")]);
    if (n.type === "Domain") actions.push(["osint_whois", "WHOIS"], ["osint_hudsonrock", "HudsonRock"]);
    if (n.type === "Email" || n.type === "Username") actions.push(["osint_hudsonrock", "HudsonRock"], ["osint_breaches", "Breaches"], ["osint_gravatar", "Gravatar"]);
    for (const [en, label] of actions) {
      const wrap = document.createElement("span");
      wrap.className = "enrich-btn-wrap";
      const b = document.createElement("button");
      b.className = "btn";
      b.textContent = label;
      b.onclick = () => runEnrich(en, n.id);
      wrap.appendChild(b);
      if (ENRICHER_HELP[en]) {
        const tip = document.createElement("span");
        tip.innerHTML = helpTip(ENRICHER_HELP[en]);
        wrap.appendChild(tip.firstElementChild);
      }
      btns.appendChild(wrap);
    }
  }

  const findingsHead = $("#nodeFindings")?.previousElementSibling;
  if (findingsHead && findingsHead.tagName === "H4") {
    findingsHead.innerHTML = `${hciTr("Находки")}${helpTip(
      hciTr("Клик по находке открывает карточку доказательств. Записи накапливаются.")
    )}`;
  }
  const pubsHead = $("#pubsHeadRow h4");
  if (pubsHead) {
    pubsHead.innerHTML = `${hciTr("Публикации")}${helpTip(
      hciTr("Превью. Кнопка «Все за 5 лет» — полный список с ссылками.")
    )}`;
  }
  const allPubsBtn = $("#btnAllPubs");
  if (allPubsBtn) {
    const canPubs = n.type === "Lab" || n.type === "Individual";
    allPubsBtn.hidden = !canPubs;
    allPubsBtn.onclick = () => openPublicationsModal(n.id, n.label, 5);
  }
  fillNodeExtras(n);
}

async function focusNode(id) {
  $(`#tabs button[data-tab="graph"]`).click();
  showNode(id);
  const el = cy?.getElementById(id);
  if (el?.length) {
    cy.animate({ center: { eles: el.closedNeighborhood() }, zoom: 1.2 }, { duration: 250 });
    el.select();
  }
  try {
    const data = await fetch(`/api/node/${encodeURIComponent(id)}/neighbors?depth=1`).then((r) => r.json());
    const lab = (data.nodes || []).find((node) => node.type === "Lab");
    ringNewNodes(data, lab && cy.getElementById(lab.id).length ? lab.id : id);
    const again = cy.getElementById(id);
    if (again.length) {
      cy.animate({ center: { eles: again.closedNeighborhood() }, zoom: 1.2 }, { duration: 250 });
      again.select();
    }
  } catch (err) {
    console.warn("focusNode neighbors", err);
  }
}

async function showNode(id) {
  const token = ++nodePanelToken;
  hideEdgePanel();
  $("#nodePanel").hidden = false;
  const stub = localNodeStub(id);
  if (stub) fillNodePanel(stub);
  else {
    $("#nodeTitle").textContent = hciTr("Загрузка…");
    $("#nodeType").textContent = "";
    const props = $("#nodeProps");
    if (props) props.innerHTML = "";
    const findings = $("#nodeFindings");
    if (findings) findings.innerHTML = `<div class="muted" style="font-size:0.8rem">${hciTr("Загрузка…")}</div>`;
    const pubs = $("#nodePubs");
    if (pubs) pubs.innerHTML = "";
  }
  try {
    const response = await fetch(`/api/node/${encodeURIComponent(id)}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const n = await response.json();
    if (token !== nodePanelToken) return;
    if (!n || !n.id) throw new Error(n?.detail || "empty");
    fillNodePanel(n);
    fetch(`/api/node/${encodeURIComponent(id)}/extras`)
      .then((r) => (r.ok ? r.json() : null))
      .then((extra) => {
        if (!extra || token !== nodePanelToken) return;
        fillNodeExtras({
          ...n,
          findings: extra.findings || [],
          publications: extra.publications || [],
        });
      })
      .catch(() => {});
  } catch (err) {
    if (token !== nodePanelToken) return;
    if (!stub) {
      $("#nodeTitle").textContent = hciTr("Не удалось открыть карточку");
      $("#nodeType").textContent = "";
      const findings = $("#nodeFindings");
      if (findings) {
        findings.innerHTML = `<div class="muted" style="font-size:0.8rem">${hciTr("Попробуйте ещё раз.")}</div>`;
      }
    }
    console.warn("showNode", err);
  }
}

/** ---- Modal: finding evidence / publications ---- */
function closeModal() {
  const m = $("#appModal");
  if (m) m.hidden = true;
}

function openModal(title, sub, bodyHtml, actionsHtml = "") {
  const m = $("#appModal");
  if (!m) return;
  $("#modalTitle").textContent = title;
  $("#modalSub").innerHTML = sub || "";
  $("#modalBody").innerHTML = bodyHtml;
  $("#modalActions").innerHTML = actionsHtml || "";
  m.hidden = false;
}

function collectEvidenceLinks(f) {
  const links = [];
  const push = (href, label) => {
    if (!href || typeof href !== "string") return;
    const h = href.trim();
    if (!/^https?:\/\//i.test(h) && !h.startsWith("openalex.org")) return;
    const url = h.startsWith("http") ? h : `https://${h}`;
    if (links.some((x) => x.href === url)) return;
    links.push({ href: url, label: label || url });
  };
  push(f.value, hciTr("Значение"));
  push(f.source, hciTr("Источник"));
  const d = f.data || {};
  for (const [k, v] of Object.entries(d)) {
    if (typeof v === "string") push(v, k);
    if (k === "orcid" && v) push(String(v), "ORCID");
  }
  if (f.kind === "openalex_match" && f.value && f.value.startsWith("http")) {
    push(f.value, "OpenAlex");
  }
  if (f.kind === "social_account" || f.kind === "social_link") push(f.value, hciTr("Профиль"));
  if (f.kind === "gravatar" && f.value) push(f.value, "Gravatar");
  return links;
}

function renderFindingBody(f) {
  const help = FINDING_HELP[f.kind] || hciTr("Находка энричера.");
  const badge =
    f.kind && f.kind.includes("hit")
      ? "dead"
      : f.kind && f.kind.includes("clean")
        ? "alive"
        : "";
  const links = collectEvidenceLinks(f);
  const d = f.data || {};
  let extra = "";

  if (Array.isArray(d.stealers) && d.stealers.length) {
    extra += `<div class="modal-section"><h4>Stealer-${hciTr("логи (Hudson Rock)")}</h4>
      <table class="modal-table"><thead><tr>
        <th>Family</th><th>OS</th><th>${hciTr("Дата")}</th><th>IP</th><th>Host</th>
      </tr></thead><tbody>
      ${d.stealers
        .slice(0, 25)
        .map(
          (s) => `<tr>
          <td>${escapeHtml(s.stealer_family || "—")}</td>
          <td>${escapeHtml(s.os || "—")}</td>
          <td>${escapeHtml(s.date_compromised || "—")}</td>
          <td>${escapeHtml(s.ip || "—")}</td>
          <td>${escapeHtml(s.computer_name || "—")}</td>
        </tr>`
        )
        .join("")}
      </tbody></table></div>`;
  }
  if (Array.isArray(d.hibp) && d.hibp.length) {
    extra += `<div class="modal-section"><h4>${hciTr("Утечки HIBP")}</h4><ul>${d.hibp
      .slice(0, 30)
      .map((b) => {
        if (typeof b === "string") return `<li>${escapeHtml(b)}</li>`;
        const name = b.Name || b.name || JSON.stringify(b);
        const date = b.BreachDate || b.breach_date || "";
        return `<li><strong>${escapeHtml(name)}</strong>${
          date ? ` · ${escapeHtml(date)}` : ""
        }</li>`;
      })
      .join("")}</ul></div>`;
  }
  if (d.dehashed) {
    extra += `<div class="modal-section"><h4>Dehashed</h4><pre class="code" style="margin:0;max-height:180px">${escapeHtml(
      JSON.stringify(d.dehashed, null, 2).slice(0, 2000)
    )}</pre></div>`;
  }

  const kvKeys = [
    "display_name",
    "works_count",
    "cited_by_count",
    "orcid",
    "last_affiliation",
    "possibly_moved",
    "org_queried",
    "expected_org",
    "score",
    "query",
    "org",
    "total",
  ];
  const kvRows = kvKeys
    .filter((k) => d[k] !== undefined && d[k] !== null && d[k] !== "")
    .map(
      (k) =>
        `<b>${escapeHtml(k)}</b><span>${escapeHtml(
          typeof d[k] === "object" ? JSON.stringify(d[k]) : String(d[k])
        )}</span>`
    )
    .join("");

  const known = new Set([
    ...kvKeys,
    "stealers",
    "hibp",
    "dehashed",
    "dehashed_error",
  ]);
  const rest = Object.keys(d).filter((k) => !known.has(k));
  let restHtml = "";
  if (rest.length) {
    const slim = {};
    rest.forEach((k) => {
      slim[k] = d[k];
    });
    restHtml = `<div class="modal-section"><h4>${hciTr("Прочие данные")}</h4>
      <pre class="code" style="margin:0;max-height:200px">${escapeHtml(
        JSON.stringify(slim, null, 2).slice(0, 4000)
      )}</pre></div>`;
  }

  return `
    <div class="modal-meta">
      <span class="badge ${badge}">${escapeHtml(f.kind)}</span>
      <span class="badge">${escapeHtml(f.enricher || "")}</span>
      <span class="badge">${Math.round((f.confidence || 0) * 100)}%</span>
      ${f.created_at ? `<span class="badge">${escapeHtml(String(f.created_at).slice(0, 19))}</span>` : ""}
    </div>
    <p style="margin:0 0 0.6rem">${escapeHtml(help)}</p>
    <div class="modal-kv">
      <b>value</b><span>${
        /^https?:\/\//i.test(f.value || "")
          ? `<a href="${escapeHtml(f.value)}" target="_blank" rel="noopener">${escapeHtml(
              f.value
            )}</a>`
          : escapeHtml(f.value || "—")
      }</span>
      ${
        f.source
          ? `<b>source</b><span>${
              /^https?:\/\//i.test(f.source)
                ? `<a href="${escapeHtml(f.source)}" target="_blank" rel="noopener">${escapeHtml(
                    f.source
                  )}</a>`
                : escapeHtml(f.source)
            }</span>`
          : ""
      }
      ${kvRows}
    </div>
    ${
      links.length
        ? `<div class="modal-section"><h4>${hciTr("Ссылки доказательств")}</h4>
      <div class="modal-links">${links
        .map(
          (l) =>
            `<a href="${escapeHtml(l.href)}" target="_blank" rel="noopener">${escapeHtml(
              l.label
            )}</a>`
        )
        .join("")}</div></div>`
        : ""
    }
    ${extra}
    ${restHtml}
  `;
}

function openFindingModal(f, nodeLabel = "") {
  const actions = collectEvidenceLinks(f)
    .slice(0, 3)
    .map(
      (l) =>
        `<a class="btn" href="${escapeHtml(l.href)}" target="_blank" rel="noopener">${escapeHtml(
          l.label.length > 28 ? l.label.slice(0, 26) + "…" : l.label
        )}</a>`
    )
    .join("");
  openModal(
    f.kind || hciTr("Находка"),
    nodeLabel ? `${hciTr("узел:")} ${escapeHtml(nodeLabel)}` : "",
    renderFindingBody(f),
    actions
  );
}

async function openPublicationsModal(nodeId, label, years = 5) {
  openModal(
    hciTr("Публикации"),
    `${escapeHtml(label || nodeId)} · ${hciTr("загрузка…")}`,
    `<div class="modal-empty">${hciTr("Загрузка…")}</div>`,
    ""
  );
  const render = async (y) => {
    const data = await fetch(
      `/api/node/${encodeURIComponent(nodeId)}/publications?years=${y}&limit=1000`
    ).then((r) => r.json());
    if (data.detail) {
      $("#modalBody").innerHTML = `<div class="modal-empty">${escapeHtml(
        String(data.detail)
      )}</div>`;
      return;
    }
    const activeY = Number(data.years ?? y);
    const undatedHint =
      data.undated > 0 ? ` · ${hciTr("без даты:")} ${data.undated}` : "";
    const rangeHint = data.since
      ? `${escapeHtml(data.since)} → ${escapeHtml(data.until)}`
      : `${hciTr("все годы")} → ${escapeHtml(data.until || "")}`;
    const widenedHint = data.widened
      ? hciTr(" · показаны все (за выбранный период пусто)")
      : "";
    $("#modalSub").innerHTML = `${escapeHtml(data.label || label)} · ${
      data.total
    } ${hciTr("шт.")}${undatedHint}${widenedHint} · ${rangeHint}`;
    const yearBtns = [1, 2, 3, 5]
      .map(
        (n) =>
          `<button type="button" class="btn ghost${
            n === activeY ? " active" : ""
          }" data-years="${n}">${n} г.</button>`
      )
      .join("");
    const allBtn = `<button type="button" class="btn ghost${
      activeY === 0 ? " active" : ""
    }" data-years="0">${hciTr("Все")}</button>`;
    const toolbar = `<div class="modal-toolbar">
      ${yearBtns}${allBtn}
      <span class="muted" style="font-size:0.78rem;margin-left:auto">${hciTr("клик по заголовку")} → ${hciTr("источник")}</span>
    </div>`;
    const items = data.items || [];
    const list = items.length
      ? items
          .map((p) => {
            const title = p.url
              ? `<a href="${escapeHtml(p.url)}" target="_blank" rel="noopener">${escapeHtml(
                  p.title || "—"
                )}</a>`
              : escapeHtml(p.title || "—");
            const doi = p.doi
              ? ` · <a href="https://doi.org/${escapeHtml(
                  p.doi
                )}" target="_blank" rel="noopener">doi</a>`
              : "";
            return `<div class="pub-modal-item">${title}
              <div class="meta">${escapeHtml(p.published || hciTr("без даты"))} · ${escapeHtml(
                p.venue || p.pub_type || ""
              )}${doi}
              ${p.authors ? `<br>${escapeHtml(String(p.authors).slice(0, 180))}` : ""}
              </div></div>`;
          })
          .join("")
      : `<div class="modal-empty">${hciTr("Нет публикаций за выбранный период. Запустите энричеры публикаций.")}</div>`;
    $("#modalBody").innerHTML = toolbar + list;
    $$("#modalBody [data-years]").forEach((b) => {
      b.onclick = () => render(Number(b.dataset.years));
    });
  };
  try {
    await render(years);
  } catch (e) {
    $("#modalBody").innerHTML = `<div class="modal-empty">${hciTr("Ошибка загрузки")}</div>`;
  }
}

function entityKind(type) {
  if (type === "Organization") return "org";
  if (type === "Lab") return "lab";
  if (type === "Individual") return "person";
  return "";
}

function initials(name) {
  const words = String(name || "")
    .replace(/&#\w+;/g, " ")
    .split(/[^0-9A-Za-z\u0400-\u04FF]+/)
    .filter((word) => word && !/^(of|the|and|de|di|und|for|для|и)$/i.test(word));
  if (!words.length) return "•";
  const second = words.length > 1 ? words[1][0] : words[0][1] || "";
  return (words[0][0] + second).toUpperCase();
}

const markUris = new Map();
function monogramUri(name) {
  const letters = initials(name).replace(/[&<>"']/g, "");
  const cached = markUris.get(letters);
  if (cached) return cached;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><text x="32" y="44" text-anchor="middle" font-family="Segoe UI,sans-serif" font-size="32" font-weight="700" fill="#ffffff">${letters}</text></svg>`;
  const uri = `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
  markUris.set(letters, uri);
  return uri;
}

function faceHtml(name, photo, kind, size) {
  const letters = escapeHtml(initials(name));
  const cls = ["mark", kind || "", size || ""].filter(Boolean).join(" ");
  const img = photo
    ? `<img alt="" src="${escapeHtml(photo)}" width="40" height="40" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
    : "";
  return `<span class="${cls}" aria-hidden="true">${letters}${img}</span>`;
}

function finishBoot() {
  const el = document.getElementById("boot");
  if (!el || el.classList.contains("boot-done")) return;
  el.classList.add("boot-done");
  el.setAttribute("aria-busy", "false");
  setTimeout(() => el.remove(), 400);
}

function escapeHtml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderOsintGlossary() {
  const host = $("#osintGlossary");
  if (!host) return;
  const section = (title, entries) => {
    const items = Object.entries(entries)
      .map(
        ([k, v]) =>
          `<li><code>${escapeHtml(k)}</code><span class="gloss-desc">${escapeHtml(v)}</span></li>`
      )
      .join("");
    return `<h4>${escapeHtml(title)}</h4><ul class="osint-glossary-list">${items}</ul>`;
  };
  host.innerHTML =
    section(hciTr("Типы узлов"), NODE_TYPE_HELP) +
    section(hciTr("Поля карточки"), FIELD_HELP) +
    section(hciTr("Типы находок"), FINDING_HELP) +
    section(hciTr("Энричеры"), ENRICHER_HELP) +
    section(hciTr("Колонки таблицы OSINT"), OSINT_COLUMN_HELP);
}

// ---- search (Russian and English, with topic suggestions) ----
let searchTimer;
let suggestItems = [];
let suggestActive = -1;

function suggestButton(item) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "finder-item";
  const kind = item.kind === "topic" ? "topic" : item.kind === "pub" || item.kind === "arxiv" ? "journal" : entityKind(item.type);
  const title = item.label || item.title || item.ru || "";
  const face = faceHtml(title, (item.id && photoById[item.id]) || "", kind, "tiny");
  if (item.kind === "topic") {
    btn.innerHTML = `${face}<span>${escapeHtml(item.ru)}</span><small>${escapeHtml(item.en)}</small>`;
    btn.onclick = () => {
      closeSuggest();
      openTopic(item.id);
    };
  } else if (item.kind === "pub" || item.kind === "arxiv") {
    const year = item.published ? item.published.slice(0, 4) : "";
    const tail = item.kind === "arxiv" ? [item.authors, year, "arXiv"] : [item.authors, year];
    btn.innerHTML = `${face}<span>${escapeHtml(item.title)}</span><small>${escapeHtml(tail.filter(Boolean).join(" · "))}</small>`;
    btn.onclick = () => {
      closeSuggest();
      if (item.kind === "arxiv") openArxivPaper(item.id);
      else if (item.url) window.open(item.url, "_blank", "noopener");
    };
  } else {
    const extra = item.name_ru && item.name_ru !== item.label ? item.name_ru : item.organization || item.country || "";
    const kind = item.sighci ? hciTr("лауреат") : item.type === "Individual" ? hciTr("человек") : item.type === "Lab" ? hciTr("лаборатория") : hciTr("организация");
    btn.innerHTML = `${face}<span>${escapeHtml(item.label)}</span><small>${escapeHtml(extra ? extra + " · " + kind : kind)}</small>`;
    btn.onclick = () => {
      closeSuggest();
      focusNode(item.id);
    };
  }
  return btn;
}

function renderSuggest(box, data) {
  if (!box) return;
  box.innerHTML = "";
  suggestItems = [];
  const groups = [
    [hciTr("Темы"), (data.topics || []).map((topic) => ({ ...topic, kind: "topic" }))],
    [hciTr("Публикации"), (data.publications || []).map((pub) => ({ ...pub, kind: "pub" }))],
    ["arXiv", (data.arxiv || []).map((paper) => ({ ...paper, kind: "arxiv" }))],
    [hciTr("Лауреаты и люди"), data.people || []],
    [hciTr("Лаборатории"), data.labs || []],
    [hciTr("Организации"), data.organizations || []],
  ];
  let any = false;
  groups.forEach(([title, rows]) => {
    if (!rows.length) return;
    any = true;
    const group = document.createElement("div");
    group.className = "finder-group";
    const heading = document.createElement("h4");
    heading.textContent = title;
    group.appendChild(heading);
    rows.forEach((row) => {
      const btn = suggestButton(row);
      suggestItems.push(btn);
      group.appendChild(btn);
    });
    box.appendChild(group);
  });
  if (!any) {
    const empty = document.createElement("p");
    empty.className = "finder-empty";
    empty.textContent = hciTr("Ничего не нашлось. Можно писать по-русски или по-английски: имя, вуз или тему.");
    box.appendChild(empty);
  }
  const query = (data.q || "").trim();
  if (query) {
    const more = document.createElement("button");
    more.type = "button";
    more.className = "finder-more";
    more.innerHTML = `<span>${hciTr("Ещё")}</span><kbd>Enter</kbd>`;
    more.onclick = () => {
      box.hidden = true;
      const finder = $("#finderInput");
      if (finder) finder.setAttribute("aria-expanded", "false");
      openSearchPage(query, "", 0);
    };
    suggestItems.push(more);
    box.appendChild(more);
  }
  box.hidden = false;
  suggestActive = -1;
}

function markSuggest(index) {
  suggestActive = index;
  suggestItems.forEach((btn, i) => btn.classList.toggle("active", i === index));
  if (suggestItems[index]) suggestItems[index].scrollIntoView({ block: "nearest" });
}

function closeSuggest() {
  const box = $("#finderSuggest");
  if (box) box.hidden = true;
  const input = $("#finderInput");
  if (input) input.setAttribute("aria-expanded", "false");
}

let suggestSeq = 0;
async function runSuggest(q, box) {
  if (!box) return;
  const seq = ++suggestSeq;
  box.hidden = false;
  box.innerHTML = `<p class="finder-empty">${hciTr("ищу…")}</p>`;
  const input = $("#finderInput");
  if (input && box.id === "finderSuggest") input.setAttribute("aria-expanded", "true");
  try {
    const response = await fetch(`/api/suggest?q=${encodeURIComponent(q)}`);
    if (seq !== suggestSeq) return;
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (seq !== suggestSeq) return;
    renderSuggest(box, data);
  } catch (err) {
    if (seq !== suggestSeq) return;
    box.innerHTML = `<p class="finder-empty">${hciTr("Поиск не ответил. Попробуйте ещё раз.")}</p>`;
    console.warn("suggest", err);
  }
}

function bindSuggest(input, box, { emptyShowsTopics }) {
  if (!input || !box) return;
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const q = input.value.trim();
      if (!q && !emptyShowsTopics) {
        box.innerHTML = "";
        box.hidden = true;
        return;
      }
      runSuggest(q, box);
    }, 160);
  });
  input.addEventListener("focus", () => {
    if (emptyShowsTopics && !input.value.trim()) runSuggest("", box);
  });
  input.addEventListener("keydown", (event) => {
    const open = !box.hidden && suggestItems.length;
    if (event.key === "ArrowDown" && open) {
      event.preventDefault();
      markSuggest(Math.min(suggestItems.length - 1, suggestActive + 1));
    } else if (event.key === "ArrowUp" && open) {
      event.preventDefault();
      markSuggest(Math.max(0, suggestActive - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (!box.hidden && suggestActive >= 0 && suggestItems[suggestActive]) {
        suggestItems[suggestActive].click();
      } else {
        closeSuggest();
        const other = input.id === "finderInput" ? $("#searchInput") : $("#finderInput");
        if (other) other.value = input.value;
        openSearchPage(input.value.trim(), "", 0);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      box.hidden = true;
      input.setAttribute("aria-expanded", "false");
    }
  });
}

bindSuggest($("#finderInput"), $("#finderSuggest"), { emptyShowsTopics: true });
bindSuggest($("#searchInput"), $("#searchResults"), { emptyShowsTopics: false });
function openFinderResults() {
  closeSuggest();
  openSearchPage(($("#finderInput")?.value || "").trim(), "", 0);
}
$("#finderGo")?.addEventListener("click", openFinderResults);
$("#finderEnter")?.addEventListener("click", openFinderResults);

const SEARCH_KINDS = [
  ["", hciTr("Все")],
  ["people", hciTr("Люди")],
  ["labs", hciTr("Лаборатории")],
  ["organizations", hciTr("Организации")],
  ["topics", hciTr("Темы")],
  ["publications", hciTr("Публикации")],
  ["arxiv", "arXiv"],
];
const SEARCH_KIND_LABEL = {
  people: hciTr("человек"),
  labs: hciTr("лаборатория"),
  organizations: hciTr("организация"),
  topics: hciTr("тема"),
  publications: hciTr("публикация"),
  arxiv: "arXiv",
};
let searchSeq = 0;

function readRoute() {
  const raw = decodeURIComponent((location.hash || "").replace(/^#/, ""));
  if (raw === "search" || raw.startsWith("search?")) {
    const params = new URLSearchParams(raw.includes("?") ? raw.slice(raw.indexOf("?") + 1) : "");
    return {
      tab: "search",
      q: params.get("q") || "",
      type: params.get("type") || "",
      offset: Math.max(0, Number(params.get("offset") || 0) || 0),
    };
  }
  return { tab: raw.split("?")[0] || "graph" };
}

function searchHash(q, type, offset) {
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (type) params.set("type", type);
  if (offset) params.set("offset", String(offset));
  return "#search?" + params.toString();
}

function showTab(name) {
  $$("#tabs button").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === name));
  $$(".tab").forEach((pane) => pane.classList.remove("active"));
  const pane = $(`#tab-${name}`);
  if (pane) pane.classList.add("active");
}

function applyRoute() {
  const route = readRoute();
  if (route.tab === "search") {
    showTab("search");
    renderSearch(route);
    return;
  }
  const btn = $(`#tabs button[data-tab="${route.tab}"]`);
  if (!btn) return;
  if (!btn.classList.contains("active")) {
    routeLock = true;
    btn.click();
    routeLock = false;
  }
}

function openSearchPage(q, type, offset) {
  const next = searchHash(q, type || "", offset || 0);
  if (location.hash === next) renderSearch(readRoute());
  else location.hash = next;
}

function highlightQuery(text, query) {
  const raw = text || "";
  const needle = foldSearch(query);
  if (!needle) return escapeHtml(raw);
  const at = foldSearch(raw).indexOf(needle);
  if (at < 0) return escapeHtml(raw);
  return (
    escapeHtml(raw.slice(0, at)) +
    "<mark>" +
    escapeHtml(raw.slice(at, at + needle.length)) +
    "</mark>" +
    escapeHtml(raw.slice(at + needle.length))
  );
}

function openSearchHit(item) {
  if (!item) return;
  if (item.type === "people" || item.type === "labs" || item.type === "organizations") focusNode(item.id);
  else if (item.type === "topics") openTopic(item.id);
  else if (item.type === "arxiv") openArxivPaper(item.id);
  else if (item.url) window.open(item.url, "_blank", "noopener");
}

function openArxivPaper(id) {
  const input = $("#arxivQ");
  if (input) input.value = id || "";
  arxivIdFilter = null;
  setArxivMode("papers", false);
  const tab = $(`#tabs button[data-tab="arxiv"]`);
  if (tab) tab.click();
  else loadArxiv();
}

async function renderSearch(route) {
  const root = $("#searchPage");
  if (!root) return;
  const seq = ++searchSeq;
  const q = route.q || "";
  const finder = $("#finderInput");
  const side = $("#searchInput");
  if (finder && finder.value !== q && document.activeElement !== finder) finder.value = q;
  if (side && side.value !== q && document.activeElement !== side) side.value = q;
  if (!q) {
    root.innerHTML = `<p class="search-empty">${hciTr("Введите запрос и нажмите Enter.")}</p>`;
    return;
  }
  root.innerHTML = `<p class="search-empty">${hciTr("Ищу «")}${escapeHtml(q)}»…</p>`;
  let data;
  try {
    const params = new URLSearchParams({ q, offset: String(route.offset || 0), limit: "24" });
    if (route.type) params.set("type", route.type);
    const response = await fetch(`/api/search/results?${params}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    data = await response.json();
  } catch (err) {
    if (seq !== searchSeq) return;
    root.innerHTML = `<p class="search-empty">${hciTr("Поиск не ответил. Попробуйте ещё раз.")}</p>`;
    console.warn("search results", err);
    return;
  }
  if (seq !== searchSeq) return;
  const counts = data.counts || {};
  const totalAll = SEARCH_KINDS.reduce((sum, [key]) => sum + (key ? counts[key] || 0 : 0), 0);
  const chips = SEARCH_KINDS.map(([key, label]) => {
    const n = key ? counts[key] || 0 : totalAll;
    const active = (route.type || "") === key ? " active" : "";
    return `<button type="button" class="search-chip${active}" data-search-type="${escapeHtml(key)}">${escapeHtml(label)} <span>${n}</span></button>`;
  }).join("");
  const rows = (data.items || [])
    .map((item) => {
      const kind = SEARCH_KIND_LABEL[item.type] || item.type || "";
      return `<button type="button" class="search-row" data-search-id="${escapeHtml(item.id || "")}">
        <span class="search-kind">${escapeHtml(kind)}</span>
        <span><strong>${highlightQuery(item.title, q)}</strong><small>${highlightQuery(item.subtitle || "", q)}</small></span>
      </button>`;
    })
    .join("");
  const near = (data.near || [])
    .map((item) => {
      const kind = SEARCH_KIND_LABEL[item.type] || "";
      return `<button type="button" class="search-row" data-search-id="${escapeHtml(item.id || "")}" data-search-near="1">
        <span class="search-kind">${escapeHtml(kind)}</span>
        <span><strong>${highlightQuery(item.title, q.slice(0, -1))}</strong><small>${escapeHtml(item.subtitle || "")}</small></span>
      </button>`;
    })
    .join("");
  const more =
    (route.offset || 0) + (data.items || []).length < (data.total || 0)
      ? `<button type="button" class="btn search-more" data-search-more>${hciTr("Ещё")}</button>`
      : "";
  const back =
    (route.offset || 0) > 0
      ? `<button type="button" class="btn ghost search-more" data-search-back>${hciTr("Назад")}</button>`
      : "";
  const body = data.total
    ? rows || `<p class="search-empty">${hciTr("На этой странице записей нет.")}</p>`
    : totalAll
      ? `<p class="search-empty">${hciTr("В этом типе ничего нет")}</p>`
      : `<p class="search-empty">${hciTr("Ничего не найдено")}</p>${near ? `<p class="search-note">${hciTr("Ближайшие варианты")}</p>${near}` : ""}`;
  root.innerHTML = `
    <div class="search-head">
      <h2>${escapeHtml(q)}</h2>
      <span class="muted">${data.total || 0}</span>
    </div>
    <div class="search-types">${chips}</div>
    ${body}
    <div class="search-pager">${back}${more}</div>
  `;
  const byId = new Map();
  (data.items || []).forEach((item) => byId.set(item.id, item));
  (data.near || []).forEach((item) => byId.set(item.id, item));
  root.querySelectorAll("[data-search-type]").forEach((btn) => {
    btn.onclick = () => openSearchPage(q, btn.dataset.searchType || "", 0);
  });
  root.querySelector("[data-search-more]")?.addEventListener("click", () => {
    openSearchPage(q, route.type, (route.offset || 0) + (data.limit || 24));
  });
  root.querySelector("[data-search-back]")?.addEventListener("click", () => {
    openSearchPage(q, route.type, Math.max(0, (route.offset || 0) - (data.limit || 24)));
  });
  root.querySelectorAll(".search-row").forEach((btn) => {
    btn.onclick = () => openSearchHit(byId.get(btn.dataset.searchId));
  });
}
document.addEventListener("click", (event) => {
  const bar = document.querySelector(".finder-bar");
  if (bar && !bar.contains(event.target)) closeSuggest();
});

$("#countrySelect").onchange = () => loadGraph();
$("#levelSelect").onchange = () => loadGraph();

// ---- topics + countries ----
async function loadTopics() {
  try {
    const data = await fetch("/api/topics").then((r) => r.json());
    TOPIC_TAGS = data.tags || [];
    TOPIC_LABELS = data.labels_ru || {};
    TOPIC_COLORS = data.colors || {};
    const sel = $("#topicSelect");
    if (sel) {
      TOPIC_TAGS.forEach((tag) => {
        const o = document.createElement("option");
        o.value = tag;
        o.textContent = shownTopic(tag);
        sel.appendChild(o);
      });
      sel.onchange = () => {
        applyLegendFilter();
        buildLegend();
        if (cy && cy.nodes(":visible").length) applyLayout();
      };
    }
    const cb = $("#colorByTopic");
    if (cb) {
      cb.onchange = () => {
        colorByTopic = cb.checked;
        applyTopicColors();
        buildLegend();
      };
    }
    const toggle = $("#topicsToggle");
    if (toggle) {
      toggle.onclick = () => setTopicsEnabled(!topicsEnabled);
    }
    setTopicsEnabled(false);
  } catch (e) {
    console.warn("topics catalog", e);
  }
}

async function loadCountries() {
  const countries = await fetch("/api/countries").then((r) => r.json());
  for (const sel of ["#countrySelect", "#feedCountry", "#siteCountry", "#mapCountry"]) {
    const el = $(sel);
    if (!el) continue;
    countries.forEach((c) => {
      const name = (c.country || "").trim() || "Без страны";
      const o = document.createElement("option");
      o.value = name;
      o.textContent = `${countryName(name)} (${c.count})`;
      el.appendChild(o);
    });
  }
}

// ---- map ----
async function ensureMap() {
  const st = $("#mapStatus");
  try {
    await ensureLeaflet();
  } catch {
    if (st) st.textContent = hciTr("Leaflet не загрузился (CDN). Обновите страницу.");
    return null;
  }
  if (typeof L === "undefined") {
    if (st) st.textContent = hciTr("Leaflet не загрузился (CDN). Обновите страницу.");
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
  if (!mapCanvas) mapCanvas = L.canvas({ padding: 0.5 });
  labMap = L.map(el, { worldCopyJump: true, preferCanvas: true, renderer: mapCanvas }).setView([20, 10], 2);
  // OSM tiles — no API key (Carto dark_all now requires a key)
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    maxZoom: 18,
  }).addTo(labMap);
  labMapLayer = L.layerGroup().addTo(labMap);
  setTimeout(() => labMap.invalidateSize(), 100);
  return labMap;
}

let mapDataPromise = null;
let mapCanvas = null;
let mapDrawToken = 0;

function prefetchMap() {
  if (mapDataPromise) return mapDataPromise;
  mapDataPromise = fetch("/api/map?" + new URLSearchParams({ limit: "10000" }))
    .then((r) => {
      if (!r.ok) throw new Error("map");
      return r.json();
    })
    .catch((err) => {
      mapDataPromise = null;
      throw err;
    });
  return mapDataPromise;
}

async function loadMap() {
  const st = $("#mapStatus");
  // Wait a tick so #tab-map is visible and has height
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 30)));
  await ensureMap();
  if (!labMap) {
    if (st) st.textContent = hciTr("карта не инициализирована");
    return;
  }
  labMap.invalidateSize();
  const country = $("#mapCountry")?.value || "";
  const level = $("#mapLevel")?.value || "";
  const params = new URLSearchParams({ limit: "10000" });
  if (country) params.set("country", country);
  if (level) params.set("level", level);
  if (st) st.textContent = hciTr("загрузка…");
  let data;
  try {
    if (!country && !level) {
      data = await prefetchMap();
    } else {
      const res = await fetch(`/api/map?${params}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    }
  } catch (err) {
    if (st) st.textContent = `${hciTr("ошибка API карты:")} ${err.message || err}`;
    return;
  }
  const token = ++mapDrawToken;
  labMapLayer.clearLayers();
  const items = (data.items || []).filter((lab) => lab.lat != null && lab.lon != null);
  const bounds = [];
  const markers = [];
  items.forEach((lab) => {
    const photo = photoById[lab.id] || lab.data?.photo || "";
    const marker = L.circleMarker([lab.lat, lab.lon], {
      renderer: mapCanvas,
      radius: 4,
      weight: 1,
      color: "#0f3d4a",
      fillColor: "#2dd4bf",
      fillOpacity: 0.92,
    });
    const site = lab.data?.website
      ? `<br/><a href="${escapeHtml(lab.data.website)}" target="_blank" rel="noopener">${hciTr("сайт")}</a>`
      : "";
    marker.bindPopup(
      `<div class="map-pop">${faceHtml(lab.label, photo, "lab", "tiny")}` +
        `<strong>${escapeHtml(lab.label)}</strong><br/>` +
        `${escapeHtml(lab.data?.organization || "")}<br/>` +
        `${escapeHtml(lab.data?.city || "")}, ${escapeHtml(countryName(lab.data?.country || ""))}` +
        site +
        `<br/><button type="button" class="map-open" data-id="${lab.id}">${hciTr("Открыть в графе")}</button></div>`
    );
    marker.on("popupopen", (event) => {
      const root = event.popup.getElement();
      const btn = root && root.querySelector(".map-open");
      if (btn) btn.onclick = () => focusNode(lab.id);
    });
    markers.push(marker);
    bounds.push([lab.lat, lab.lon]);
  });
  if (token !== mapDrawToken) return;
  markers.forEach((marker) => labMapLayer.addLayer(marker));
  if (bounds.length) {
    try {
      labMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 6 });
    } catch {}
  }
  labMap.invalidateSize();
  if (st) {
    st.textContent =
      `${hciTr("на карте")} ${data.mapped} ${hciTr("из")} ${data.total}` +
      (data.unique_cities != null ? ` · ${hciTr("городов:")} ${data.unique_cities}` : "") +
      (data.missing ? ` · ${hciTr("без координат:")} ${data.missing}` : "") +
      hciTr(" · точки в одном городе разведены");
  }
}

async function startGeocode() {
  const st = $("#mapStatus");
  if (window.HCI_PAGES) {
    if (st) st.textContent = hciTr("Координаты уже в снимке. Уточнение геокодинга — только на локальном сервере.");
    return;
  }
  if (st) st.textContent = hciTr("геокодинг городов (OSM)… это займёт несколько минут");
  await fetch("/api/map/geocode", { method: "POST" });
}

// ---- feed ----
function feedSinceIso() {
  const years = Number($("#feedYears")?.value ?? 5);
  if (!years) return "";
  const d = new Date();
  d.setFullYear(d.getFullYear() - years);
  return d.toISOString().slice(0, 10);
}

async function refreshFeedCoverage() {
  const el = $("#feedCoverage");
  if (!el) return;
  try {
    const s = await fetch("/api/stats").then((r) => r.json());
    const labs = s.labs_with_publications ?? "—";
    const total = s.labs_total ?? s.nodes_by_type?.Lab ?? "—";
    const p5 = s.publications_since_5y ?? s.publications_since_2y ?? "—";
    const siteLabs = s.labs_with_site ?? "—";
    el.textContent = `${hciTr("публикации в базе у")} ${labs}/${total} ${hciTr("лаб (все источники)")} · ${hciTr("со страниц лабораторий:")} ${siteLabs}/${total}`;
  } catch {
    el.textContent = "";
  }
}

function renderFeedCard(p) {
  const card = document.createElement("article");
  card.className = "feed-card";
  const labs = (p.labs || [])
    .map(
      (l) =>
        `<button data-lab="${l.id}">${faceHtml(l.label, photoById[l.id] || "", "lab", "tiny")}${escapeHtml(l.label)}</button>`
    )
    .join("");
  const badgeNew = p.is_new ? hciTr("<span class=\"badge new\">новое</span>") : "";
  const abstract = p.abstract || (p.data && (p.data.abstract || p.data.summary)) || "";
  card.innerHTML = `
    <div class="meta">
      <span>${p.published || hciTr("без даты")}</span>
      <span class="badge">${escapeHtml(hciTr(p.pub_type || ""))}</span>
      <span>${escapeHtml((p.countries && p.countries.length ? p.countries.map(countryName).join(" / ") : countryName(p.country || "")) || "")}</span>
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
  return card;
}

function appendFeedCards(host, items) {
  items.forEach((p) => host.appendChild(renderFeedCard(p)));
}

let feedMode = "updates";
let feedSeq = 0;
let feedQTimer = 0;

const FEED_SOURCE_LABEL = {
  openalex: "OpenAlex",
  dblp: "DBLP",
  arxiv: "arXiv",
  openalex_affiliation: hciTr("аффилиации OpenAlex"),
};

function paintFeedModeCounts(updates, papers) {
  const updatesBtn = document.querySelector('[data-feed-mode="updates"]');
  const papersBtn = document.querySelector('[data-feed-mode="publications"]');
  if (updatesBtn && updates != null) updatesBtn.textContent = `${hciTr("Обновления (")}${updates})`;
  if (papersBtn && papers != null) papersBtn.textContent = `${hciTr("Публикации (")}${papers})`;
}

function wireFeedSwitch(host) {
  host.querySelectorAll("[data-feed-switch]").forEach((btn) => {
    btn.onclick = () => {
      const sel = $("#feedSource");
      if (sel) sel.value = btn.dataset.feedSwitch || "";
      loadFeed(true);
    };
  });
}

function feedEmptyHtml(data, siteMode) {
  const updates = data.updates_total || 0;
  const papers = data.publications_total || 0;
  const other = data.other_channels || {};
  const bits = Object.entries(other).filter(([, n]) => n);
  if (siteMode && !updates && !papers && bits.length) {
    const lines = bits
      .map(([src, n]) => `В ${src === "openalex_affiliation" ? hciTr("аффилиациях OpenAlex") : FEED_SOURCE_LABEL[src] || src} — ${n} ${hciTr("публикаций")}`)
      .join(". ");
    const buttons = bits
      .map(([src]) => {
        const label = FEED_SOURCE_LABEL[src] || src;
        return `<button type="button" class="btn ghost" data-feed-switch="${src}">${hciTr("Открыть")} ${label}</button>`;
      })
      .join("");
    return `<div class="feed-empty"><p>${hciTr("На сайтах лабораторий ничего не найдено.")} ${lines}.</p><div class="btn-row">${buttons}</div></div>`;
  }
  return `<p class="muted">${hciTr("Ничего не найдено")}</p>`;
}

function syncFeedModeControls() {
  const siteMode = !$("#feedSource")?.value;
  const toggle = $("#feedModeToggle");
  const typeSel = $("#feedType");
  if (toggle) toggle.hidden = !siteMode;
  if (typeSel) typeSel.hidden = siteMode;
}

async function loadFeed(reset = false) {
  const seq = ++feedSeq;
  const host = $("#feedList");
  if (reset) {
    feedOffset = 0;
    if (host) host.innerHTML = `<p class="muted">${hciTr("Загрузка…")}</p>`;
    const more = $("#feedMore");
    if (more) more.hidden = true;
    refreshFeedCoverage();
  }
  syncFeedModeControls();
  const siteMode = !$("#feedSource").value;
  const pageSize = siteMode ? 40 : FEED_PAGE;
  const params = new URLSearchParams({
    limit: String(pageSize),
    offset: String(feedOffset),
  });
  const q = $("#feedQ").value.trim();
  if (q) params.set("q", q);
  if ($("#feedCountry").value) params.set("country", $("#feedCountry").value);
  if ($("#feedSource").value) params.set("source", $("#feedSource").value);
  if (!siteMode && $("#feedType").value) params.set("pub_type", $("#feedType").value);
  const since = feedSinceIso();
  if (since) params.set("since", since);
  if (siteMode) params.set("bucket", feedMode === "publications" ? "publications" : "updates");

  try {
    const res = await fetch(`/api/feed?${params}`);
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    if (seq !== feedSeq) return;
    if (data.detail && !Array.isArray(data.items)) throw new Error(String(data.detail));
    const items = data.items || [];
    if (reset && host) host.innerHTML = "";
    if (reset && !items.length && host) {
      host.innerHTML = feedEmptyHtml(data, siteMode);
      wireFeedSwitch(host);
    } else if (host) {
      appendFeedCards(host, items);
    }
    feedOffset += items.length;
    const total = data.total ?? feedOffset;
    const more = $("#feedMore");
    if (more) more.hidden = feedOffset >= total || !items.length;
    const countEl = $("#feedCount");
    if (countEl) {
      const y = $("#feedYears")?.value;
      const period = !y || y === "0" ? hciTr("все даты") : `${y} г.`;
      const kind = siteMode
        ? feedMode === "publications"
          ? hciTr("публикации со страниц")
          : "обновления на сайтах"
        : hciTr("записи");
      countEl.textContent = `${kind}: ${total} · ${hciTr("показано")} ${feedOffset} · ${period}`;
    }
    if (siteMode) paintFeedModeCounts(data.updates_total, data.publications_total);
  } catch (err) {
    if (seq !== feedSeq) return;
    if (host) {
      host.innerHTML = `<div class="feed-empty"><p>${hciTr("Не удалось загрузить ленту.")}</p><button type="button" class="btn" id="feedRetry">${hciTr("Повторить")}</button></div>`;
      const retry = $("#feedRetry");
      if (retry) retry.onclick = () => loadFeed(true);
    }
    const more = $("#feedMore");
    if (more) more.hidden = true;
    const countEl = $("#feedCount");
    if (countEl) countEl.textContent = "";
  }
}
$("#feedLoad").onclick = () => loadFeed(true);
$("#feedQ") &&
  $("#feedQ").addEventListener("input", () => {
    clearTimeout(feedQTimer);
    feedQTimer = setTimeout(() => loadFeed(true), 300);
  });
$("#feedQ") &&
  $("#feedQ").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    clearTimeout(feedQTimer);
    loadFeed(true);
  });
$("#feedMore").onclick = () => loadFeed(false);
$("#feedCountry") && ($("#feedCountry").onchange = () => loadFeed(true));
$("#feedYears") && ($("#feedYears").onchange = () => loadFeed(true));
$("#feedSource") && ($("#feedSource").onchange = () => loadFeed(true));
$("#feedType") && ($("#feedType").onchange = () => loadFeed(true));
function setFeedMode(mode) {
  feedMode = mode === "publications" ? "publications" : "updates";
  $$("[data-feed-mode]").forEach((b) => {
    const on = b.dataset.feedMode === feedMode;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
}
$$("[data-feed-mode]").forEach((b) => {
  b.onclick = () => {
    const next = b.dataset.feedMode || "updates";
    if (next === feedMode) return;
    setFeedMode(next);
    loadFeed(true);
  };
});

// ---- tables ----
async function loadSites() {
  const tb0 = $("#sitesTable tbody");
  if (tb0) tb0.innerHTML = `<tr><td colspan="6" class="muted">${hciTr("Загрузка…")}</td></tr>`;
  const params = new URLSearchParams({ limit: "10000" });
  if ($("#siteStatus").value) params.set("status", $("#siteStatus").value);
  if ($("#siteCountry").value) params.set("country", $("#siteCountry").value);
  const rows = await fetch(`/api/checks/sites?${params}`).then((r) => r.json());
  const tb = $("#sitesTable tbody");
  paintRows(tb, rows, (r) => {
    const tr = document.createElement("tr");
    const badge =
      r.site_status === "жив"
        ? "alive"
        : r.site_status === "мёртв" || r.site_status === "ошибка"
        ? "dead"
        : "warn";
    tr.innerHTML = `
      <td><span class="who">${faceHtml(r.label, photoById[r.id] || "", "lab")}<a href="#" data-id="${r.id}">${escapeHtml(r.label)}</a></span></td>
      <td>${escapeHtml(countryName(r.country || ""))}</td>
      <td><span class="badge ${badge}">${escapeHtml(hciTr(r.site_status || ""))}</span></td>
      <td><a href="${r.website}" target="_blank">${escapeHtml(r.website || "")}</a></td>
      <td>${escapeHtml(r.final_url || "")}</td>
      <td>${r.status_code ?? ""}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(r.id);
    };
    return tr;
  });
}
$("#sitesLoad").onclick = loadSites;

let leadersCache = null;
let leadersLoading = null;
let leadersFilter = "all";

function renderLeaders() {
  const all = leadersCache || [];
  const moved = all.filter((r) => r.possibly_moved);
  const rows = leadersFilter === "moved" ? moved : all;
  const tb = $("#leadersTable tbody");
  if (!tb) return;
  paintRows(tb, rows, (r) => {
    const tr = document.createElement("tr");
    const oa = r.openalex_id
      ? `<a href="${r.openalex_id}" target="_blank">${r.openalex_id.split("/").pop()}</a>`
      : r.status || "—";
    const face = faceHtml(r.label, r.photo || photoById[r.id] || "", "person");
    tr.innerHTML = `
      <td><span class="who">${face}<a href="#" data-id="${r.id}">${escapeHtml(r.label)}</a></span></td>
      <td>${oa}</td>
      <td>${r.confidence != null ? Math.round(r.confidence * 100) + "%" : ""}</td>
      <td>${r.works_count ?? ""}</td>
      <td>${escapeHtml(r.last_affiliation || "")}</td>
      <td>${r.possibly_moved ? "⚠" : ""}</td>`;
    tr.querySelector("a[data-id]").onclick = (e) => {
      e.preventDefault();
      focusNode(r.id);
    };
    return tr;
  });
  const hint = $("#leadersHint");
  if (hint) {
    hint.textContent = leadersFilter === "moved"
      ? `${hciTr("возможный переезд:")} ${moved.length} ${hciTr("из")} ${all.length} — ${hciTr("аффилиация OpenAlex не совпадает с вузом лаборатории")}`
      : `${all.length} ${hciTr("человек")} · ${hciTr("возможный переезд у")} ${moved.length}`;
  }
}

async function loadLeaders() {
  if (!leadersCache) {
    if (!leadersLoading) {
      const hint = $("#leadersHint");
      if (hint) hint.textContent = hciTr("Загрузка списка…");
      leadersLoading = fetch("/api/checks/leaders?limit=10000")
        .then((r) => r.json())
        .then((rows) => {
          leadersCache = Array.isArray(rows) ? rows : [];
          return leadersCache;
        })
        .catch(() => {
          leadersLoading = null;
          leadersCache = [];
          return leadersCache;
        });
    }
    await leadersLoading;
  }
  renderLeaders();
}
$$("[data-leaders]").forEach((b) => {
  b.onclick = () => {
    leadersFilter = b.dataset.leaders === "moved" ? "moved" : "all";
    $$("[data-leaders]").forEach((x) => {
      const on = x.dataset.leaders === leadersFilter;
      x.classList.toggle("active", on);
      x.setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (leadersCache) renderLeaders();
    else loadLeaders();
  };
});

function createPhotoLayer(cy, loadPack) {
  const BATCH = 400;
  let packPromise = null;
  let token = 0;

  async function apply() {
    const mine = ++token;
    if (!packPromise) packPromise = loadPack().catch(() => ({}));
    const pack = await packPromise;
    if (mine !== token || cy.destroyed()) return;
    const todo = cy.nodes().filter((n) => pack[n.id()] && n.data("photo") !== pack[n.id()]);
    let index = 0;
    const step = () => {
      if (mine !== token || cy.destroyed()) return;
      cy.batch(() => todo.slice(index, index + BATCH).forEach((n) => n.data("photo", pack[n.id()])));
      index += BATCH;
      if (index < todo.length) requestAnimationFrame(step);
    };
    step();
  }

  return { refresh: apply, reset() { packPromise = null; return apply(); } };
}

let photoLayer = null;

function loadGraphPhotoPack() {
  const country = $("#countrySelect").value || "all";
  const url = window.HCI_PAGES ? `/api/graph-photos?country=${encodeURIComponent(country)}` : "/api/photos";
  return fetch(url)
    .then((response) => response.json())
    .then((data) => (data && !Array.isArray(data) ? data : {}));
}

function startPhotoPack() {
  if (!cy) return;
  if (!photoLayer) photoLayer = createPhotoLayer(cy, loadGraphPhotoPack);
  photoLayer.reset();
}

function refreshGraphPhotos() {
  if (photoLayer) photoLayer.refresh();
}

async function loadPhotos() {
  try {
    const data = await fetch("/api/photos").then((r) => r.json());
    photoById = data && !Array.isArray(data) ? data : {};
  } catch {
    photoById = {};
  }
  photosReady = true;
  if (leadersCache) renderLeaders();
}

let photosScheduled = false;
let photosReady = false;
function schedulePhotos() {
  if (photosReady) return;
  if (photosScheduled) return;
  photosScheduled = true;
  // After the graph is on screen. requestIdleCallback at parse time used to
  // start these downloads in parallel with the graph.
  setTimeout(() => {
    loadPhotos().catch(() => {});
  }, 2000);
}

let topicLibrary = null;
let topicLibraryLoading = null;
let topicCurrent = "";

function findTopic(id) {
  if (!topicLibrary) return null;
  return (
    (topicLibrary.added || []).find((item) => item.id === id) ||
    (topicLibrary.sections || []).find((item) => item.id === id) ||
    (topicLibrary.popular || []).find((item) => item.id === id) ||
    null
  );
}

async function loadTopicLibrary() {
  if (!topicLibrary) {
    if (!topicLibraryLoading) {
      const main = $("#topicMain");
      if (main && !topicCurrent) main.innerHTML = `<p class="muted">${hciTr("Загрузка тем…")}</p>`;
      topicLibraryLoading = fetch("/api/topic-library")
        .then((r) => r.json())
        .then((data) => {
          topicLibrary = data && Array.isArray(data.sections) ? data : { sections: [], popular: [], sighci: [] };
          return topicLibrary;
        })
        .catch(() => {
          topicLibraryLoading = null;
          topicLibrary = { sections: [], popular: [] };
          return topicLibrary;
        });
    }
    await topicLibraryLoading;
  }
  renderTopicNav();
  if (topicCurrent) showTopic(topicCurrent);
  else if (topicLibrary.sections && topicLibrary.sections[0]) showTopic(topicLibrary.sections[0].id);
}

function topicHay(item) {
  return [
    item.name,
    item.name_en,
    ...(item.aliases || []),
    ...(item.labs || []).map((lab) => `${lab.label} ${lab.organization}`),
    ...(item.authors || []).map((person) => `${person.label} ${person.name_ru || ""}`),
  ]
    .join(" ")
    .toLowerCase()
    .replace(/ё/g, "е");
}

function renderTopicNav() {
  if (!topicLibrary) return;
  const q = ($("#topicQ")?.value || "").trim();
  const paint = (el, items) => {
    if (!el) return;
    el.innerHTML = "";
    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      if (searchTokens(q).length && !hasAllTokens(topicHay(item), q)) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "topic-link" + (item.id === topicCurrent ? " active" : "");
      const count = item.kind === "added" ? item.authors_n || (item.authors || []).length : (item.labs || []).length;
      btn.innerHTML = `<span class="topic-num">${item.n}</span><span>${escapeHtml(shownName(item))}</span><span class="topic-meta">${count}</span>`;
      btn.onclick = () => showTopic(item.id);
      frag.appendChild(btn);
    });
    el.appendChild(frag);
  };
  paint($("#topicAdded"), topicLibrary.added || []);
  paint($("#topicSections"), topicLibrary.sections || []);
  paint($("#topicPopular"), topicLibrary.popular || []);
}

function showTopic(id) {
  topicCurrent = id;
  const item = findTopic(id);
  renderTopicNav();
  const main = $("#topicMain");
  if (!main) return;
  if (!item) {
    main.innerHTML = `<p class="muted">${hciTr("Тема не найдена.")}</p>`;
    return;
  }
  const elsewhere = (item.authors || []).filter((person) => person.elsewhere).length;
  const labRows = (item.labs || [])
    .map(
      (lab) => `<div class="topic-row"><span class="topic-num">${lab.n}</span><span class="who">${faceHtml(lab.label, photoById[lab.id] || "", "lab")}<a href="#" data-node="${lab.id}">${escapeHtml(lab.label)}</a></span><span class="muted">${escapeHtml(lab.organization || lab.country || "")}</span></div>`
    )
    .join("");
  const orgRows = (item.organizations || [])
    .map(
      (org) => `<div class="topic-row"><span class="who">${faceHtml(org.name, "", "org")}<span>${escapeHtml(org.name)}</span></span><span class="topic-meta">${org.labs}</span></div>`
    )
    .join("");
  const authorRows = (item.authors || [])
    .map((person) => {
      const face = faceHtml(person.label, person.photo || photoById[person.id] || "", "person");
      const badge = person.elsewhere ? `<span class="elsewhere">${hciTr("другая лаборатория")}</span>` : "";
      const lab = person.lab
        ? `<a href="#" data-node="${person.lab_id}">${escapeHtml(person.lab)}</a>`
        : `<span class="muted">${escapeHtml(person.organization || "")}</span>`;
      return `<div class="topic-row"><span class="who">${face}<a href="#" data-node="${person.id}">${escapeHtml(person.label)}</a></span>${badge}${lab}</div>`;
    })
    .join("");
  const pubRows = (item.publications || [])
    .map((pub) => {
      const title = pub.url
        ? `<a href="${escapeHtml(pub.url)}" target="_blank" rel="noopener">${escapeHtml(pub.title)}</a>`
        : escapeHtml(pub.title);
      return `<div class="topic-row"><span class="muted">${escapeHtml(pub.published || "")}</span><span>${title}<div class="muted">${escapeHtml(pub.authors || "")}</div></span></div>`;
    })
    .join("");
  main.innerHTML = `
    <p class="topic-kicker">${item.kind === "added" ? hciTr("Новая тема") : item.kind === "section" ? hciTr("Раздел") : hciTr("Популярная тема")} № ${item.n}${window.hciLang !== "en" && item.name_en && item.name_en !== item.name ? " · " + escapeHtml(item.name_en) : ""}</p>
    <h2>${escapeHtml(shownName(item))}</h2>
    <p class="topic-stats">${(item.labs || []).length} ${hciTr("лаб")} · ${(item.organizations || []).length} ${hciTr("организаций")} · ${item.authors_n || (item.authors || []).length} ${hciTr("авторов")}${elsewhere ? ` · ${hciTr("из других лаб")} ${elsewhere}` : ""} · ${item.pubs_n || 0} ${hciTr("публикаций")}</p>
    <div class="topic-block"><h3>${hciTr("Лаборатории")}</h3>${labRows || `<p class="muted">${hciTr("Нет лабораторий с этой основной темой.")}</p>`}</div>
    <div class="topic-block"><h3>${hciTr("Организации")}</h3>${orgRows || `<p class="muted">${hciTr("Нет организаций.")}</p>`}</div>
    <div class="topic-block"><h3>${hciTr("Авторы")}</h3><p class="topic-note">${hciTr("Отметка «другая лаборатория» — человек пишет по теме, а основная тема его лаборатории другая.")}${(item.authors_n || 0) > (item.authors || []).length ? ` ${hciTr("Показаны")} ${(item.authors || []).length} ${hciTr("из")} ${item.authors_n}.` : ""}</p>${authorRows || `<p class="muted">${hciTr("Нет авторов.")}</p>`}</div>
    <div class="topic-block"><h3>${hciTr("Публикации")}</h3><p class="topic-note">${hciTr("Показаны")} ${ (item.publications || []).length } ${hciTr("из")} ${item.pubs_n || 0}.</p>${pubRows || `<p class="muted">${hciTr("В названиях и аннотациях эта тема не встретилась.")}</p>`}</div>
  `;
  main.querySelectorAll("[data-node]").forEach((link) => {
    link.onclick = (event) => {
      event.preventDefault();
      if (link.dataset.node) focusNode(link.dataset.node);
    };
  });
}

function openTopic(id) {
  topicCurrent = id;
  const tab = $(`#tabs button[data-tab="topics"]`);
  if (tab && !tab.classList.contains("active")) tab.click();
  else loadTopicLibrary();
}

$("#topicQ") &&
  $("#topicQ").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(renderTopicNav, 120);
  });

let shelfBooks = null;
let shelfLoading = null;
let shelfTopic = "";
let shelfKind = "all";
let shelfShown = 80;
const SHELF_PAGE = 80;

function shelfMatchesTopic(book, item) {
  if (!item) return true;
  if (item.kind === "section") return (book.tags || []).includes(item.key);
  const names = [item.name, item.name_en].concat(item.aliases || []).map((value) => (value || "").toLowerCase());
  return (book.topics || []).some((topic) => names.includes(topic.toLowerCase()));
}

function shelfFiltered() {
  const q = ($("#shelfQ")?.value || "").trim();
  const item = shelfTopic ? findTopic(shelfTopic) : null;
  return (shelfBooks?.books || []).filter((book) => {
    if (shelfKind !== "all" && book.kind !== shelfKind) return false;
    if (!shelfMatchesTopic(book, item)) return false;
    if (!searchTokens(q).length) return true;
    const hay = [
      book.title,
      book.authors,
      book.venue,
      ...(book.labs || []).map((lab) => `${lab.label} ${lab.organization}`),
      ...(book.people || []).map((person) => person.label),
    ].join(" ");
    return hasAllTokens(hay, q);
  });
}

let shelfCounts = null;

function shelfTopicCount(item) {
  if (!topicLibrary || !shelfBooks) return 0;
  if (!shelfCounts) {
    shelfCounts = {};
    const books = shelfBooks.books || [];
    for (const topic of [...(topicLibrary.sections || []), ...(topicLibrary.popular || [])]) {
      let n = 0;
      for (const book of books) if (shelfMatchesTopic(book, topic)) n += 1;
      shelfCounts[topic.id] = n;
    }
  }
  return shelfCounts[item.id] || 0;
}

function renderShelfNav() {
  if (!topicLibrary) return;
  const q = ($("#shelfTopicQ")?.value || "").trim().toLowerCase();
  const paint = (el, items) => {
    if (!el) return;
    el.innerHTML = "";
    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      if (q && !topicHay(item).includes(q)) return;
      const count = shelfBooks ? shelfTopicCount(item) : 0;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "topic-link" + (item.id === shelfTopic ? " active" : "");
      btn.innerHTML = `<span class="topic-num">${item.n}</span><span>${escapeHtml(shownName(item))}</span><span class="topic-meta">${count}</span>`;
      btn.onclick = () => {
        shelfTopic = item.id === shelfTopic ? "" : item.id;
        shelfShown = SHELF_PAGE;
        renderShelf();
      };
      frag.appendChild(btn);
    });
    el.appendChild(frag);
  };
  paint($("#shelfSections"), topicLibrary.sections || []);
  paint($("#shelfPopular"), topicLibrary.popular || []);
}

const SHELF_CLOTH = [
  { cloth: "#1e3a5f", ink: "#f4efe4", edge: "#12243b" },
  { cloth: "#6e2b2b", ink: "#f6efe6", edge: "#451919" },
  { cloth: "#1f4d3a", ink: "#f3efe4", edge: "#123226" },
  { cloth: "#5c3d0e", ink: "#fff6e4", edge: "#3b2708" },
  { cloth: "#2c2416", ink: "#f3ead7", edge: "#18140c" },
  { cloth: "#3d2a4a", ink: "#f6f0ea", edge: "#241833" },
  { cloth: "#14343a", ink: "#e7f4f2", edge: "#0c2226" },
  { cloth: "#f3ead7", ink: "#2a2118", edge: "#d4c4a8" },
];

function shelfHash(value) {
  let hash = 0;
  const text = value || "";
  for (let i = 0; i < text.length; i += 1) hash = (hash * 33 + text.charCodeAt(i)) >>> 0;
  return hash;
}

function bookIsbn(book) {
  const raw = `${book.url || ""} ${book.id || ""}`;
  const match = raw.match(/97[89][-\d]{10,}/);
  if (!match) return "";
  const digits = match[0].replace(/\D/g, "");
  return digits.length >= 13 ? digits.slice(0, 13) : "";
}

function coverUrl(book) {
  if (book.cover) return book.cover;
  const isbn = bookIsbn(book);
  if (!isbn) return "";
  return `https://books.google.com/books/content?vid=ISBN${isbn}&printsec=frontcover&img=1&zoom=2`;
}

function shelfColumns() {
  const el = document.querySelector(".shelf-main");
  const width = el ? el.clientWidth : 0;
  if (width < 200) return shelfPerRow || 6;
  return Math.max(3, Math.floor((width - 28) / 126));
}

let shelfPerRow = 0;

function shelfCaption(book) {
  const el = $("#shelfCaption");
  if (!el) return;
  if (!book) {
    el.textContent = hciTr("Наведите на книгу — здесь появятся авторы и лаборатория.");
    return;
  }
  const labs = (book.labs || [])
    .map((lab) => `<a href="#" data-node="${lab.id}">${escapeHtml(lab.label)}</a>`)
    .join(", ");
  const people = (book.people || [])
    .map((person) => `<a href="#" data-node="${person.id}">${escapeHtml(person.label)}</a>`)
    .join(", ");
  const kind = book.kind === "book" ? hciTr("книга") : hciTr("глава");
  el.innerHTML = `${escapeHtml(book.title)} · ${escapeHtml(book.year ? String(book.year) : hciTr("без года"))} · ${kind}${people ? " · " + people : ""}${labs ? " · " + labs : ""}`;
  el.querySelectorAll("[data-node]").forEach((link) => {
    link.onclick = (event) => {
      event.preventDefault();
      if (link.dataset.node) focusNode(link.dataset.node);
    };
  });
}

function volumeHtml(book) {
  const cloth = SHELF_CLOTH[shelfHash(book.id) % SHELF_CLOTH.length];
  const tall = book.kind === "book";
  const height = tall ? 156 + (shelfHash(book.title) % 3) * 12 : 142;
  const width = tall ? 112 : 86;
  const author = (book.authors || "").split(",")[0].trim();
  const cover = coverUrl(book);
    const photo = cover
    ? `<img alt="" src="${escapeHtml(cover)}" width="${width}" height="${height}" loading="lazy" decoding="async" referrerpolicy="no-referrer" />`
    : "";
  const tag = book.url ? "a" : "button";
  const href = book.url ? ` href="${escapeHtml(book.url)}" target="_blank" rel="noopener"` : ` type="button"`;
  return `<${tag} class="volume" data-bid="${escapeHtml(book.id)}"${href} style="--cloth:${cloth.cloth};--ink:${cloth.ink};--edge:${cloth.edge};--w:${width}px;--h:${height}px"><span class="volume-spine"></span><span class="volume-face">${photo}<span class="volume-title">${escapeHtml(book.title)}</span><span class="volume-by">${escapeHtml(author)}</span></span></${tag}>`;
}

function bindShelfCovers(list) {
  list.querySelectorAll(".volume-face img").forEach((img) => {
    const accept = () => {
      const src = img.getAttribute("src") || "";
      const stored = src.includes("/photos/covers/");
      const placeholder = img.naturalWidth === 575 && img.naturalHeight === 750;
      if ((stored || !placeholder) && img.naturalWidth > 40) img.closest(".volume")?.classList.add("has-photo");
      else img.remove();
    };
    img.onerror = () => img.remove();
    const ready = () => (img.decode ? img.decode().then(accept).catch(() => img.remove()) : accept());
    if (img.complete) ready();
    else img.onload = ready;
  });
}

function renderShelf() {
  renderShelfNav();
  const list = $("#shelfList");
  const countEl = $("#shelfCount");
  const more = $("#shelfMore");
  if (!list) return;
  const rows = shelfFiltered();
  const topic = shelfTopic ? findTopic(shelfTopic) : null;
  if (countEl) {
    const kind =
      shelfKind === "book" ? hciTr("книг") : shelfKind === "chapter" ? hciTr("глав") : hciTr("изданий");
    countEl.textContent = topic
      ? `${rows.length} ${kind} · ${topic.name}`
      : `${rows.length} ${kind}`;
  }
  const slice = rows.slice(0, shelfShown);
  if (!slice.length) {
    list.innerHTML = `<p class="muted">${hciTr("По этому фильтру книг нет.")}</p>`;
    shelfCaption(null);
  } else {
    const per = shelfColumns();
    shelfPerRow = per;
    const planks = [];
    for (let i = 0; i < slice.length; i += per) planks.push(slice.slice(i, i + per));
    list.innerHTML = planks
      .map(
        (plank) =>
          `<div class="plank">${plank.map(volumeHtml).join("")}<div class="board" aria-hidden="true"></div></div>`
      )
      .join("");
    bindShelfCovers(list);
  }
  if (more) more.hidden = rows.length <= shelfShown;
  if (!list.dataset.bound) {
    list.dataset.bound = "1";
    list.addEventListener("mouseover", (event) => {
      const volume = event.target.closest(".volume");
      if (!volume) return;
      const book = (shelfBooks?.books || []).find((item) => item.id === volume.dataset.bid);
      if (book) shelfCaption(book);
    });
    list.addEventListener("focusin", (event) => {
      const volume = event.target.closest(".volume");
      if (!volume) return;
      const book = (shelfBooks?.books || []).find((item) => item.id === volume.dataset.bid);
      if (book) shelfCaption(book);
    });
    const watch = list.parentElement;
    if (watch && !watch.dataset.shelfWatch) {
      watch.dataset.shelfWatch = "1";
      new ResizeObserver(() => {
        const next = shelfColumns();
        if (next !== shelfPerRow && shelfBooks) renderShelf();
      }).observe(watch);
    }
  }
}

async function loadShelf() {
  if (!topicLibrary) await loadTopicLibrary();
  if (!shelfBooks) {
    if (!shelfLoading) {
      const list = $("#shelfList");
      if (list) list.innerHTML = `<p class="muted">${hciTr("Собираем полку…")}</p>`;
      shelfLoading = fetch("/api/books")
        .then((r) => r.json())
        .then((data) => {
          shelfBooks = data && Array.isArray(data.books) ? data : { books: [] };
          return shelfBooks;
        })
        .catch(() => {
          shelfLoading = null;
          shelfBooks = { books: [] };
          return shelfBooks;
        });
    }
    await shelfLoading;
  }
  renderShelf();
}

$("#shelfQ") &&
  $("#shelfQ").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      shelfShown = SHELF_PAGE;
      renderShelf();
    }, 120);
  });
$("#shelfTopicQ") &&
  $("#shelfTopicQ").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(renderShelfNav, 120);
  });
$$("[data-shelf-kind]").forEach((btn) => {
  btn.onclick = () => {
    shelfKind = btn.dataset.shelfKind || "all";
    shelfShown = SHELF_PAGE;
    $$("[data-shelf-kind]").forEach((other) => {
      const on = other === btn;
      other.classList.toggle("active", on);
      other.setAttribute("aria-pressed", on ? "true" : "false");
    });
    renderShelf();
  };
});
$("#shelfMore") &&
  ($("#shelfMore").onclick = () => {
    shelfShown += SHELF_PAGE;
    renderShelf();
  });

async function loadOsint() {
  const tb0 = $("#osintTable tbody");
  if (tb0) tb0.innerHTML = `<tr><td colspan="5" class="muted">${hciTr("Загрузка…")}</td></tr>`;
  const rows = await fetch("/api/checks/osint").then((r) => r.json());
  const tb = $("#osintTable tbody");
  const thead = $("#osintTable thead tr");
  if (thead && !thead.dataset.helped) {
    thead.dataset.helped = "1";
    thead.innerHTML = Object.entries(OSINT_COLUMN_HELP)
      .map(([col, tip]) => `<th>${escapeHtml(col)}${helpTip(tip)}</th>`)
      .join("");
  }
  tb.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.style.cursor = "pointer";
    tr.title = hciTr("Открыть детали находки");
    const badge =
      r.kind && r.kind.includes("hit")
        ? "dead"
        : r.kind && r.kind.includes("clean")
          ? "alive"
          : "";
    const kindTip = FINDING_HELP[r.kind] || hciTr("Тип находки OSINT.");
    const enTip = ENRICHER_HELP[r.enricher] || hciTr("Энричер, создавший запись.");
    tr.innerHTML = `
      <td><a href="#" data-id="${escapeHtml(r.node_id)}">${escapeHtml(r.node_id)}</a></td>
      <td>${escapeHtml(r.enricher)}${helpTip(enTip)}</td>
      <td><span class="badge ${badge}">${escapeHtml(r.kind)}</span>${helpTip(kindTip)}</td>
      <td>${escapeHtml(r.value)}</td>
      <td>${Math.round((r.confidence || 0) * 100)}%${helpTip(
        hciTr("Уверенность энричера 0–100%.")
      )}</td>`;
    tr.querySelector("a").onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      focusNode(r.node_id);
    };
    tr.onclick = (e) => {
      if (e.target.closest(".help-hint") || e.target.closest("a")) return;
      openFindingModal(r, r.node_id);
    };
    tb.appendChild(tr);
  });
}
$("#osintLoad").onclick = loadOsint;

$("#modalClose") && ($("#modalClose").onclick = closeModal);
$("#modalBackdrop") && ($("#modalBackdrop").onclick = closeModal);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});

async function loadDupes() {
  const tb0 = $("#dupesTable tbody");
  if (tb0) tb0.innerHTML = `<tr><td colspan="4" class="muted">${hciTr("Загрузка…")}</td></tr>`;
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
  el.textContent = stamp ? `${hciTr("данные:")} ${formatStamp(stamp)}` : "";
}

async function loadSummary() {
  const s = await fetch("/api/stats").then((r) => r.json());
  updateDataStamp(s);
  const cards = $("#summaryCards");
  if (!cards) return s;
  cards.innerHTML = "";
  const items = [
    [hciTr("Лаборатории"), s.nodes_by_type?.Lab || 0],
    [hciTr("Люди"), s.nodes_by_type?.Individual || 0],
    [hciTr("Организации"), s.nodes_by_type?.Organization || 0],
    [hciTr("Рёбра"), s.edges],
    [hciTr("Публикации"), s.publications],
    [hciTr("Пуб. за 5 лет"), s.publications_since_5y ?? s.publications_since_2y ?? "—"],
    [hciTr("Лаб с пуб."), `${s.labs_with_publications ?? "—"}/${s.labs_total ?? s.nodes_by_type?.Lab ?? "—"}`],
    [hciTr("Новые"), s.new_publications],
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

const JOURNAL_TYPES = {
  journal: hciTr("журнал"),
  "trade journal": hciTr("отраслевой"),
  "conference and proceedings": hciTr("конференция"),
  "book series": hciTr("серия"),
};
let journalRows = null;

let journalsLoading = null;

async function loadJournals() {
  if (!journalRows) {
    const count = $("#journalCount");
    if (count && !journalsLoading) count.textContent = hciTr("загрузка…");
    if (!journalsLoading) {
      journalsLoading = fetch("/api/journals")
        .then((r) => r.json())
        .then((data) => data.journals || [])
        .catch(() => []);
    }
    journalRows = await journalsLoading;
  }
  renderJournals();
}

function whenIdle(fn, timeout) {
  const ric = window.requestIdleCallback;
  if (ric) ric(() => fn(), { timeout: timeout || 1500 });
  else setTimeout(fn, Math.min(timeout || 40, 200));
}

function preloadSections() {
  /* Phase A: no eager prefetch — tabs load on demand */
}

function renderJournals() {
  const q = ($("#journalQ")?.value || "").trim();
  const quartile = $("#journalQart")?.value || "";
  const kind = $("#journalType")?.value || "";
  const rows = (journalRows || []).filter((row) => {
    if (searchTokens(q).length && !hasAllTokens(row.title || "", q)) return false;
    if (quartile === "none") return !row.quartile;
    if (quartile && row.quartile !== quartile) return false;
    if (kind && row.type !== kind) return false;
    return true;
  });
  const body = $("#journalsTable tbody");
  if (!body) return;
  const htmlRows = rows.map((row) => {
      const qart = row.quartile ? `<span class="badge q-${row.quartile}">${row.quartile}</span>` : "";
      const href = `https://www.scimagojr.com/journalsearch.php?q=${encodeURIComponent(row.title)}&tip=jou`;
      const sjr = row.sjr == null ? "" : Number(row.sjr).toFixed(3);
      const n = row.hci_works == null ? "" : ` (${row.hci_works})`;
      return `<tr>
        <td class="num">${row.rank}</td>
        <td><span class="who">${faceHtml(row.title, "", "journal")}<a href="${href}" target="_blank" rel="noopener">${escapeHtml(row.title)}</a></span></td>
        <td>${escapeHtml(JOURNAL_TYPES[row.type] || row.type)}</td>
        <td class="num">${sjr}</td>
        <td>${qart}</td>
        <td class="num">${row.h_index}</td>
        <td class="num">${Number(row.docs_2025).toLocaleString("ru-RU")}</td>
        <td class="num">${Number(row.citations_3y).toLocaleString("ru-RU")}</td>
        <td class="num">${Number(row.cites_per_doc_2y).toFixed(2)}</td>
        <td><button type="button" class="hci-btn" data-rank="${row.rank}">${hciTr("статьи")}${n}</button></td>
      </tr>`;
  });
  paintHtml(body, htmlRows);
  const count = $("#journalCount");
  if (count) count.textContent = `${rows.length} ${hciTr("из")} ${(journalRows || []).length}`;
}

async function openJournalWorks(rank) {
  const box = $("#journalDetail");
  if (!box) return;
  box.hidden = false;
  box.innerHTML = `<p class="muted">${hciTr("Загрузка статей журнала")} ${rank}…</p>`;
  const response = await fetch(`/api/journals/works?rank=${rank}`);
  if (!response.ok) {
    box.innerHTML = `<p class="muted">${hciTr("Список статей этого журнала ещё собирается.")}</p>`;
    return;
  }
  const data = await response.json();
  const works = data.works || [];
  const home = data.homepage
    ? `<a href="${escapeHtml(data.homepage)}" target="_blank" rel="noopener">${hciTr("сайт журнала")}</a>`
    : "";
  const items = works
    .map((work) => {
      const href = work.url || (work.doi ? `https://doi.org/${work.doi}` : "");
      const title = href
        ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(work.title)}</a>`
        : escapeHtml(work.title);
      return `<div class="journal-work">${title}<div class="meta">${escapeHtml(work.year || "")} ${escapeHtml(work.authors || "")}</div></div>`;
    })
    .join("");
  box.innerHTML = `<div class="journal-head"><strong>${escapeHtml(data.title || "")}</strong> <span class="muted">${works.length} ${hciTr("статей с темой HCI, 2016–2026")}</span> ${home}<button type="button" id="journalDetailClose">${hciTr("закрыть")}</button></div>${items || hciTr("<p class=\"muted\">За эти годы статей с темой HCI не нашлось.</p>")}`;
  box.querySelector("#journalDetailClose")?.addEventListener("click", () => {
    box.hidden = true;
    box.innerHTML = "";
  });
  box.scrollIntoView({ block: "nearest" });
}

$("#journalsTable")?.addEventListener("click", (event) => {
  const button = event.target.closest(".hci-btn");
  if (!button) return;
  openJournalWorks(button.dataset.rank);
});

$("#journalQ") && $("#journalQ").addEventListener("input", () => journalRows && renderJournals());
$("#journalQart") && $("#journalQart").addEventListener("change", () => journalRows && renderJournals());
$("#journalType") && $("#journalType").addEventListener("change", () => journalRows && renderJournals());

const ARXIV_MONTHS = [hciTr("января"), hciTr("февраля"), hciTr("марта"), hciTr("апреля"), hciTr("мая"), hciTr("июня"), hciTr("июля"), hciTr("августа"), hciTr("сентября"), hciTr("октября"), hciTr("ноября"), hciTr("декабря")];
let arxivPayload = null;
let arxivLoading = null;
let arxivTopic = "";
let arxivPage = 1;
let arxivTopicsOpen = false;
const ARXIV_PAGE = 100;
let arxivMode = "papers";
let arxivIdFilter = null;
let arxivCoverage = null;
let arxivCoverageLoading = null;
let arxivCoverageRows = new Map();
let arxivMissingKind = "labs";
let arxivMissingShown = 200;
const AX_LAB = "Лаборатория / группа";
const AX_CENTER = "Центр / институт / подразделение";
const AX_ORG = "Организация";
const AX_KINDS = [
  ["labs", hciTr("Лаборатории и группы")],
  ["centers", hciTr("Центры и подразделения")],
  ["orgs", hciTr("Организации")],
  ["people", hciTr("Люди")],
];

function ruDate(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!match) return iso || "";
  return `${Number(match[3])} ${ARXIV_MONTHS[Number(match[2]) - 1]} ${match[1]}`;
}

function foldSearch(value) {
  return String(value || "")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/ё/g, "е");
}

function searchTokens(value) {
  return foldSearch(value).match(/[a-z0-9\u0400-\u04ff]+/g) || [];
}

function hasAllTokens(text, query) {
  const tokens = searchTokens(query);
  if (!tokens.length) return true;
  return tokens.every((token) => foldSearch(text).includes(token));
}

async function loadArxiv() {
  if (!arxivPayload) {
    const count = $("#arxivCount");
    if (count && !arxivLoading) count.textContent = hciTr("загрузка…");
    if (!arxivLoading) {
      arxivLoading = fetch("/api/arxiv")
        .then((response) => response.json())
        .catch(() => ({ count: 0, topics: [], papers: [] }));
    }
    const data = await arxivLoading;
    if (!(data.papers || []).length) {
      arxivLoading = null;
      arxivPayload = { count: 0, topics: [], papers: [] };
      renderArxiv();
      arxivPayload = null;
      return;
    }
    const labelById = Object.fromEntries((data.topics || []).map((topic) => [topic.id, topic.label]));
    const labelEn = Object.fromEntries((data.topics || []).map((topic) => [topic.id, topic.label_en || ""]));
    (data.papers || []).forEach((paper, index) => {
      paper._absPage = Math.floor(index / ARXIV_PAGE) + 1;
      paper._hayBase = foldSearch(
        [
          paper.id,
          paper.title,
          paper.title_ru,
          (Array.isArray(paper.authors) ? paper.authors : [paper.authors || ""]).join(" "),
          (paper.subjects || []).map((subject) => `${subject.code} ${subject.name}`).join(" "),
          (paper.keywords || []).join(" "),
          (paper.topics || []).map((tag) => `${tag} ${labelById[tag] || ""} ${(labelEn[tag] || "")}`).join(" "),
        ].join("\n")
      );
      paper._hay = paper._hayBase;
    });
    arxivById = new Map((data.papers || []).map((paper) => [paper.id, paper]));
    arxivPayload = data;
  }
  renderArxivView();
  scheduleArxivAbsBackfill();
  loadArxivCoverage().then(() => renderArxivView({ keepScroll: true }));
}

function loadArxivCoverage() {
  if (!arxivCoverageLoading) {
    arxivCoverageLoading = fetch("/api/arxiv/coverage")
      .then((response) => (response.ok ? response.json() : {}))
      .catch(() => ({}))
      .then((data) => {
        const coverage = data && Array.isArray(data.rows) ? data : { units: [], people: [], rows: [], stats: {} };
        coverage.unitPapers = coverage.units.map(() => []);
        coverage.personPapers = coverage.people.map(() => []);
        coverage.rows.forEach(([paperId, personIds, unitIds]) => {
          personIds.forEach((index) => coverage.personPapers[index]?.push(paperId));
          unitIds.forEach((index) => coverage.unitPapers[index]?.push(paperId));
        });
        arxivCoverageRows = new Map(coverage.rows.map((row) => [row[0], row]));
        arxivCoverage = coverage;
        (arxivPayload?.papers || []).forEach((paper) => {
          const row = arxivCoverageRows.get(paper.id);
          if (!row || !row[2].length) return;
          const extra = "\n" + foldSearch(row[2].map((index) => `${coverage.units[index].l} ${coverage.units[index].o || ""}`).join("\n"));
          paper._hayBase += extra;
          paper._hay += extra;
        });
        return coverage;
      });
  }
  return arxivCoverageLoading;
}

function renderArxivView(options = {}) {
  if (arxivMode === "missing") renderArxivMissing();
  else renderArxiv(options);
}

function setArxivMode(mode, render = true) {
  arxivMode = mode === "missing" ? "missing" : "papers";
  $$("[data-ax-mode]").forEach((button) => {
    const on = button.dataset.axMode === arxivMode;
    button.classList.toggle("active", on);
    button.setAttribute("aria-pressed", on ? "true" : "false");
  });
  const missing = arxivMode === "missing";
  const list = $("#arxivList");
  const box = $("#arxivMissing");
  if (list) list.hidden = missing;
  if (box) box.hidden = !missing;
  const topics = $("#arxivTopics");
  if (topics) topics.hidden = missing;
  const topicQ = $("#arxivTopicQ");
  if (topicQ) topicQ.hidden = missing;
  const input = $("#arxivQ");
  if (input) {
    input.placeholder = missing
      ? hciTr("имя, лаборатория, организация или страна…")
      : hciTr("название, перевод, автор, тема или слова из аннотации…");
  }
  if (render) {
    arxivScrollTop();
    renderArxivView();
  }
}

function axPersonPlace(person, units) {
  const own = person.u.map((index) => units[index]).filter(Boolean);
  const lab = own.find((unit) => unit.v !== AX_ORG);
  const org = own.find((unit) => unit.v === AX_ORG);
  const place = [lab ? lab.l : "", org ? org.l : lab?.o || ""].filter(Boolean).join(" · ");
  return { place, country: (org || lab)?.c || "" };
}

function arxivMissingRows(kind) {
  const coverage = arxivCoverage;
  if (kind === "people") {
    return coverage.people
      .map((person, index) => ({ person, index }))
      .filter(({ person }) => !person.g)
      .map(({ person, index }) => {
        const where = axPersonPlace(person, coverage.units);
        return { kind: "person", index, label: person.n, org: where.place, country: where.country, papers: person.p, authors: 0 };
      });
  }
  const level = kind === "labs" ? AX_LAB : kind === "centers" ? AX_CENTER : AX_ORG;
  return coverage.units
    .map((unit, index) => ({ unit, index }))
    .filter(({ unit }) => unit.v === level && !unit.g)
    .map(({ unit, index }) => ({ kind: "unit", index, label: unit.l, org: unit.o || "", country: unit.c || "", papers: unit.p, authors: unit.a }));
}

function renderArxivMissing() {
  const box = $("#arxivMissing");
  const count = $("#arxivCount");
  if (!box) return;
  const lead = $("#arxivLead");
  if (!arxivCoverage) {
    box.innerHTML = `<p class="muted">${hciTr("Загрузка разметки авторов…")}</p>`;
    loadArxivCoverage().then(() => {
      if (arxivMode === "missing") renderArxivMissing();
    });
    return;
  }
  const coverage = arxivCoverage;
  if (!coverage.rows.length) {
    box.innerHTML = `<p class="muted">${hciTr("Разметка авторов arXiv ещё не собрана.")}</p>`;
    if (count) count.textContent = "";
    return;
  }
  const stats = coverage.stats || {};
  const missingOf = (name) => (stats[name] ? stats[name].total - stats[name].in_graph : 0);
  if (lead) {
    lead.innerHTML = `${hciTr("Кто и откуда пишет статьи cs.HC 2026 года, но не отмечен на графе. Аффилиации авторов взяты из OpenAlex, они нашлись у")} ${coverage.with_affiliation} ${hciTr("из")} ${coverage.papers} ${hciTr("статей. Нажмите на строку, чтобы открыть статьи.")}`;
  }
  const query = ($("#arxivQ")?.value || "").trim();
  if (!coverage._rows) coverage._rows = {};
  if (!coverage._rows[arxivMissingKind]) {
    coverage._rows[arxivMissingKind] = arxivMissingRows(arxivMissingKind).sort(
      (a, b) => b.papers - a.papers || a.label.localeCompare(b.label)
    );
  }
  const all = coverage._rows[arxivMissingKind];
  const rows = query ? all.filter((row) => hasAllTokens(`${row.label} ${row.org} ${row.country}`, query)) : all;
  if (count) count.textContent = query ? `${rows.length} ${hciTr("из")} ${all.length}` : `${all.length}`;
  const kinds = AX_KINDS.map(
    ([key, label]) =>
      `<button type="button" data-ax-kind="${key}" class="${key === arxivMissingKind ? "active" : ""}">${label} <span class="n">${missingOf(key)}</span></button>`
  ).join("");
  const isPeople = arxivMissingKind === "people";
  const head = isPeople
    ? `<tr><th>${hciTr("Автор")}</th><th>${hciTr("Подразделение и организация")}</th><th>${hciTr("Страна")}</th><th class="num">${hciTr("Статей")}</th></tr>`
    : `<tr><th>${hciTr("Название")}</th><th>${arxivMissingKind === "orgs" ? "" : hciTr("Организация")}</th><th>${hciTr("Страна")}</th><th class="num">${hciTr("Статей")}</th><th class="num">${hciTr("Авторов")}</th></tr>`;
  const shown = rows.slice(0, arxivMissingShown);
  const body = shown
    .map((row) => {
      const tail = isPeople ? "" : `<td class="num">${row.authors}</td>`;
      return `<tr data-ax-row="${row.kind}" data-index="${row.index}" tabindex="0"><td>${escapeHtml(row.label)}</td><td class="muted">${escapeHtml(row.org)}</td><td class="muted">${escapeHtml(countryName(row.country))}</td><td class="num">${row.papers}</td>${tail}</tr>`;
    })
    .join("");
  const totals = ["labs", "centers", "orgs", "people"]
    .map((name) => (stats[name] ? `${stats[name].in_graph} ${hciTr("из")} ${stats[name].total}` : ""));
  const more = rows.length > shown.length
    ? `<button type="button" class="ax-more" data-ax-more>${hciTr("показать ещё")} ${Math.min(200, rows.length - shown.length)} ${hciTr("из")} ${rows.length - shown.length}</button>`
    : "";
  box.innerHTML = `<div class="ax-section ax-missing">
    <div class="ax-topics ax-kinds">${kinds}</div>
    <p class="muted ax-tally">${hciTr("Уже в графе: лабораторий и групп")} ${totals[0]}, ${hciTr("центров и подразделений")} ${totals[1]}, ${hciTr("организаций")} ${totals[2]}, ${hciTr("авторов")} ${totals[3]}.</p>
    ${rows.length ? `<table class="ax-miss-table"><thead>${head}</thead><tbody>${body}</tbody></table>${more}` : `<p class="muted">${hciTr("Ничего не нашлось.")}</p>`}
  </div>`;
  requestAnimationFrame(syncArxivRail);
}

function openArxivRows(kind, index) {
  const coverage = arxivCoverage;
  if (!coverage) return;
  const isPerson = kind === "person";
  const item = isPerson ? coverage.people[index] : coverage.units[index];
  if (!item) return;
  const ids = (isPerson ? coverage.personPapers[index] : coverage.unitPapers[index]) || [];
  const label = isPerson ? item.n : item.o ? `${item.l} · ${item.o}` : item.l;
  arxivIdFilter = { label, ids: new Set(ids) };
  arxivTopic = "";
  arxivPage = 1;
  const input = $("#arxivQ");
  if (input) input.value = "";
  setArxivMode("papers");
}

$("#arxivMode")?.addEventListener("click", (event) => {
  const button = event.target.closest("[data-ax-mode]");
  if (!button || button.dataset.axMode === arxivMode) return;
  const input = $("#arxivQ");
  if (input) input.value = "";
  arxivIdFilter = null;
  setArxivMode(button.dataset.axMode);
});

$("#arxivMissing")?.addEventListener("click", (event) => {
  const kind = event.target.closest("[data-ax-kind]");
  if (kind) {
    arxivMissingKind = kind.dataset.axKind;
    arxivMissingShown = 200;
    renderArxivMissing();
    return;
  }
  if (event.target.closest("[data-ax-more]")) {
    arxivMissingShown += 200;
    renderArxivMissing();
    return;
  }
  const row = event.target.closest("[data-ax-row]");
  if (row) openArxivRows(row.dataset.axRow, Number(row.dataset.index));
});

$("#arxivMissing")?.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  const row = event.target.closest("[data-ax-row]");
  if (row) openArxivRows(row.dataset.axRow, Number(row.dataset.index));
});

const arxivAbsReady = new Set();
const arxivAbsInflight = new Map();
let arxivById = new Map();
let arxivBackfillStarted = false;

function loadAbsPage(page) {
  if (arxivAbsReady.has(page)) return Promise.resolve();
  if (arxivAbsInflight.has(page)) return arxivAbsInflight.get(page);
  const task = fetch(`/api/arxiv/abstracts?page=${page}`)
    .then((response) => (response.ok ? response.json() : {}))
    .then((data) => {
      applyAbsPage(page, data || {});
      arxivAbsReady.add(page);
    })
    .catch(() => {})
    .finally(() => arxivAbsInflight.delete(page));
  arxivAbsInflight.set(page, task);
  return task;
}

function applyAbsPage(page, data) {
  let touched = false;
  (arxivPayload?.papers || []).forEach((paper) => {
    if (paper._absPage !== page || paper._absLoaded) return;
    const row = data[paper.id] || {};
    paper.abstract = row.abstract || "";
    paper.abstract_ru = row.abstract_ru || "";
    paper._absLoaded = true;
    paper._hay = `${paper._hayBase}\n${foldSearch(`${paper.abstract}\n${paper.abstract_ru}`)}`;
    touched = true;
  });
  if (!touched || !$("#tab-arxiv")?.classList.contains("active")) return;
  const query = foldSearch(($("#arxivQ")?.value || "").trim());
  if (query) {
    clearTimeout(arxivAbsRenderTimer);
    arxivAbsRenderTimer = setTimeout(() => renderArxiv({ keepScroll: true }), 250);
  } else fillVisibleAbstracts();
}

let arxivAbsRenderTimer = 0;

function scheduleArxivAbsBackfill() {
  if (arxivBackfillStarted || !arxivPayload) return;
  arxivBackfillStarted = true;
  const pages = arxivPayload.pages || Math.ceil((arxivPayload.papers || []).length / ARXIV_PAGE);
  const pump = (page) => {
    if (page > pages) return;
    whenIdle(() => {
      loadAbsPage(page).then(() => pump(page + 1));
    });
  };
  pump(1);
}

function fillVisibleAbstracts() {
  document.querySelectorAll("#arxivList .ax-card").forEach((card) => {
    const paper = arxivById.get(card.dataset.id);
    if (!paper?._absLoaded) return;
    const pending = card.querySelector(".ax-abs-pending");
    if (!pending && card.querySelector(".ax-abs, .ax-abs-ru")) return;
    const html = abstractBlock(paper);
    if (pending) pending.outerHTML = html;
    else if (html) card.insertAdjacentHTML("beforeend", html);
  });
  syncArxivRail();
}

function arxivMatches(paper, query, topic) {
  if (arxivIdFilter && !arxivIdFilter.ids.has(paper.id)) return false;
  if (topic && !(paper.topics || []).includes(topic)) return false;
  if (query && !hasAllTokens(paper._hay || "", query)) return false;
  return true;
}

function arxivAuthorsHtml(paper) {
  const authors = paper.authors || [];
  const row = arxivCoverageRows.get(paper.id);
  const people = arxivCoverage?.people || [];
  const shown = authors.slice(0, 8).map((name, i) => {
    const person = row ? people[row[1][i]] : null;
    if (!person) return escapeHtml(name);
    return person.g
      ? `<a href="#" class="ax-au in" data-node="${escapeHtml(person.g)}" title="${hciTr("Есть в графе — открыть")}">${escapeHtml(name)}</a>`
      : `<span class="ax-au off" title="${hciTr("Нет в графе")}">${escapeHtml(name)}</span>`;
  });
  const extra = authors.length > 8 ? ` ${hciTr("и ещё")} ${authors.length - 8}` : "";
  return shown.join(", ") + extra;
}

function arxivUnitsHtml(paper) {
  const row = arxivCoverageRows.get(paper.id);
  if (!row || !row[2].length) return "";
  const units = arxivCoverage.units;
  const chips = row[2].slice(0, 8).map((index) => {
    const unit = units[index];
    const text = escapeHtml(unit.o ? `${unit.l} · ${unit.o}` : unit.l);
    const level = escapeHtml(hciTr(unit.v || ""));
    return unit.g
      ? `<a href="#" class="ax-unit in" data-node="${escapeHtml(unit.g)}" title="${level} · ${hciTr("есть в графе — открыть")}">${text}</a>`
      : `<span class="ax-unit off" title="${level} · ${hciTr("нет в графе")}">${text}</span>`;
  });
  const extra = row[2].length > 8 ? `<span class="ax-unit more">${hciTr("ещё")} ${row[2].length - 8}</span>` : "";
  return `<div class="ax-units">${chips.join("")}${extra}</div>`;
}

function arxivCard(paper) {
  const authorsHtml = arxivAuthorsHtml(paper);
  const subjects = (paper.subjects || [])
    .map((subject) => `${escapeHtml(subject.name)} (${escapeHtml(subject.code)})`)
    .join(" · ");
  const topicById = new Map((arxivPayload.topics || []).map((topic) => [topic.id, topic]));
  const keywordSet = new Set((paper.keywords || []).map((word) => foldSearch(word)));
  const pills = (paper.topics || [])
    .filter((tag) => {
      const topic = topicById.get(tag);
      if (!topic || tag === "Other") return false;
      if (topic.kind === "keyword" && keywordSet.has(foldSearch(topic.label_en || topic.label))) return false;
      return true;
    })
    .slice(0, 8)
    .map((tag) => {
      const topic = topicById.get(tag);
      const label = window.hciLang === "en" ? topic.label_en || topic.label : topic.label;
      return `<span>${escapeHtml(label)}</span>`;
    })
    .join("");
  const keywords = (paper.keywords || []).slice(0, 8).map((word) => `<span>${escapeHtml(word)}</span>`).join("");
  const translation = window.hciLang === "en" || !paper.title_ru
    ? ""
    : `<div class="ax-ru">${escapeHtml(paper.title_ru)}</div>`;
  return `<article class="ax-card" data-id="${escapeHtml(paper.id)}">
    <a class="ax-title" href="${escapeHtml(paper.url)}" target="_blank" rel="noopener">${escapeHtml(paper.title)}</a>
    ${translation}
    <div class="ax-meta">${escapeHtml(ruDate(paper.published))}${authorsHtml ? ` · ${authorsHtml}` : ""}${subjects ? ` · ${subjects}` : ""} · <a href="${escapeHtml(paper.pdf)}" target="_blank" rel="noopener">pdf</a></div>
    ${arxivUnitsHtml(paper)}
    ${keywords ? `<div class="ax-pills">${keywords}</div>` : ""}
    ${pills ? `<div class="ax-pills">${pills}</div>` : ""}
    ${abstractBlock(paper)}
  </article>`;
}

function abstractBlock(paper) {
  if (!paper._absLoaded) return `<p class="ax-abs-pending muted">${hciTr("Аннотация загружается…")}</p>`;
  const abstract = paper.abstract
    ? `<p class="ax-abs"><span class="ax-label">${hciTr("Аннотация")}</span>${escapeHtml(paper.abstract)}</p>`
    : "";
  const abstractRu = window.hciLang === "en" || !paper.abstract_ru
    ? ""
    : `<p class="ax-abs-ru"><span class="ax-label">${hciTr("Перевод аннотации")}</span>${escapeHtml(paper.abstract_ru)}</p>`;
  return abstract + abstractRu;
}

function arxivPager(page, pages) {
  if (pages <= 1) return "";
  const buttons = [`<button type="button" data-page="${page - 1}" ${page === 1 ? "disabled" : ""}>${hciTr("назад")}</button>`];
  const windowStart = Math.max(1, Math.min(page - 3, pages - 6));
  const windowEnd = Math.min(pages, windowStart + 6);
  for (let number = windowStart; number <= windowEnd; number += 1) {
    buttons.push(
      `<button type="button" data-page="${number}" class="${number === page ? "active" : ""}">${number}</button>`
    );
  }
  buttons.push(`<button type="button" data-page="${page + 1}" ${page === pages ? "disabled" : ""}>${hciTr("дальше")}</button>`);
  buttons.push(`<span class="ax-pages">${page} ${hciTr("из")} ${pages}, ${hciTr("по")} ${ARXIV_PAGE}</span>`);
  return `<div class="ax-pager">${buttons.join("")}</div>`;
}

function arxivTopicButton(topic, total) {
  if (!topic) {
    return `<button type="button" data-topic="" class="${arxivTopic ? "" : "active"}">${hciTr("Все темы")} <span class="n">${total}</span></button>`;
  }
  const label = window.hciLang === "en" ? topic.label_en || topic.label : topic.label;
  return `<button type="button" data-topic="${escapeHtml(topic.id)}" data-kind="${escapeHtml(topic.kind || "")}" class="${arxivTopic === topic.id ? "active" : ""}">${escapeHtml(label)} <span class="n">${topic.n}</span></button>`;
}

function arxivScrollTop() {
  const body = $("#arxivBody");
  if (body) body.scrollTop = 0;
  syncArxivRail();
}

function syncArxivRail() {
  const body = $("#arxivBody");
  const rail = $("#arxivRail");
  const thumb = $("#arxivThumb");
  if (!body || !rail || !thumb) return;
  const max = body.scrollHeight - body.clientHeight;
  const track = rail.clientHeight;
  if (track <= 0) return;
  const thumbH = max <= 0 ? track : Math.max(48, Math.round(track * (body.clientHeight / body.scrollHeight)));
  const top = max <= 0 ? 0 : (body.scrollTop / max) * (track - thumbH);
  thumb.style.height = `${thumbH}px`;
  thumb.style.transform = `translateY(${top}px)`;
}

let arxivDrag = null;
$("#arxivBody")?.addEventListener("scroll", syncArxivRail, { passive: true });
window.addEventListener("resize", syncArxivRail);
$("#arxivRail")?.addEventListener("pointerdown", (event) => {
  const body = $("#arxivBody");
  const rail = $("#arxivRail");
  const thumb = $("#arxivThumb");
  if (!body || !rail || !thumb) return;
  const max = body.scrollHeight - body.clientHeight;
  const track = rail.clientHeight;
  const thumbH = thumb.getBoundingClientRect().height;
  if (event.target !== thumb) {
    const y = event.clientY - rail.getBoundingClientRect().top;
    const span = Math.max(1, track - thumbH);
    body.scrollTop = Math.min(1, Math.max(0, (y - thumbH / 2) / span)) * max;
  }
  arxivDrag = { startY: event.clientY, startScroll: body.scrollTop, max, track, thumbH };
  thumb.classList.add("drag");
  rail.setPointerCapture(event.pointerId);
});
$("#arxivRail")?.addEventListener("pointermove", (event) => {
  if (!arxivDrag) return;
  const body = $("#arxivBody");
  const span = arxivDrag.track - arxivDrag.thumbH;
  if (!body || span <= 0) return;
  body.scrollTop = arxivDrag.startScroll + ((event.clientY - arxivDrag.startY) / span) * arxivDrag.max;
});
function endArxivDrag(event) {
  arxivDrag = null;
  $("#arxivThumb")?.classList.remove("drag");
  if (event) $("#arxivRail")?.releasePointerCapture?.(event.pointerId);
}
$("#arxivRail")?.addEventListener("pointerup", endArxivDrag);
$("#arxivRail")?.addEventListener("pointercancel", endArxivDrag);
$("#arxivRail")?.addEventListener("wheel", (event) => {
  const body = $("#arxivBody");
  if (!body) return;
  body.scrollTop += event.deltaY;
  event.preventDefault();
}, { passive: false });

function renderArxiv(options = {}) {
  const list = $("#arxivList");
  const count = $("#arxivCount");
  const topicsBox = $("#arxivTopics");
  if (!list || !arxivPayload) return;
  const body = $("#arxivBody");
  const keptScroll = options.keepScroll && body ? body.scrollTop : null;
  const papers = arxivPayload.papers || [];
  const topics = arxivPayload.topics || [];
  const query = foldSearch(($("#arxivQ")?.value || "").trim());
  const topicQuery = foldSearch(($("#arxivTopicQ")?.value || "").trim());
  if (topicsBox) {
    const visible = topics.filter((topic) => {
      const blob = foldSearch(`${topic.label} ${topic.label_en || ""} ${topic.id}`);
      return !searchTokens(topicQuery).length || hasAllTokens(blob, topicQuery);
    });
    const chips = [arxivTopicButton(null, papers.length)];
    if (arxivTopicsOpen) {
      chips.push(`<button type="button" class="ax-more" data-topics-toggle>${hciTr("свернуть")}</button>`);
      visible.forEach((topic) => chips.push(arxivTopicButton(topic)));
      topicsBox.classList.add("open");
    } else {
      const active = topics.find((topic) => topic.id === arxivTopic);
      if (active) chips.push(arxivTopicButton(active));
      chips.push(`<button type="button" class="ax-more" data-topics-toggle>${hciTr("ещё")} ${visible.length}</button>`);
      topicsBox.classList.remove("open");
    }
    topicsBox.innerHTML = chips.join("");
  }
  const matched = papers.filter((paper) => arxivMatches(paper, query, arxivTopic));
  const pages = Math.max(1, Math.ceil(matched.length / ARXIV_PAGE));
  if (arxivPage > pages) arxivPage = pages;
  if (arxivPage < 1) arxivPage = 1;
  if (count) {
    const noun = papers.length === matched.length ? `${papers.length} ${hciTr("статей")}` : `${matched.length} ${hciTr("из")} ${papers.length}`;
    const pageLabel = pages > 1 ? `${noun} · ${hciTr("стр.")} ${arxivPage}/${pages}` : noun;
    const absPages = arxivPayload.pages || Math.ceil(papers.length / ARXIV_PAGE);
    const absNote = query && arxivAbsReady.size < absPages ? hciTr(" · аннотации ещё присоединяются") : "";
    count.textContent = pageLabel + absNote;
  }
  const lead = $("#arxivLead");
  if (lead && papers.length) {
    const marks = arxivCoverage?.rows?.length
      ? ` ${hciTr("Авторы и их подразделения размечены по графу:")} <span class="ax-au in">${hciTr("зелёные")}</span> ${hciTr("есть в графе,")} <span class="ax-au off">${hciTr("с пунктиром")}</span> ${hciTr("нет.")}`
      : "";
    lead.innerHTML = `${hciTr("Все")} ${papers.length} ${hciTr("статей рубрики cs.HC за 2026 год, по")} ${ARXIV_PAGE} ${hciTr("на странице. Темы — разделы arXiv, ключевые слова статей и области HCI. Под названием — перевод, ниже аннотация и её перевод.")}${marks} ${hciTr("Источник:")} <a href="https://arxiv.org/list/cs.HC/2026" target="_blank" rel="noopener">arxiv.org/list/cs.HC/2026</a>.`;
  }
  if (!papers.length) {
    list.innerHTML = `<p class="muted">${hciTr("Список cs.HC за 2026 год ещё собирается.")}</p>`;
    return;
  }
  if (!matched.length) {
    list.innerHTML = `<p class="muted">${hciTr("Ничего не нашлось.")}</p>`;
    return;
  }
  const start = (arxivPage - 1) * ARXIV_PAGE;
  const slice = matched.slice(start, start + ARXIV_PAGE);
  const topic = topics.find((item) => item.id === arxivTopic);
  const headingText = arxivIdFilter
    ? arxivIdFilter.label
    : topic
      ? window.hciLang === "en"
        ? topic.label_en || topic.label
        : topic.label
      : "";
  const back = arxivIdFilter ? ` <button type="button" class="ax-more" data-ax-back>← ${hciTr("назад к списку «Нет в графе»")}</button>` : "";
  const heading = headingText ? `<h2>${escapeHtml(headingText)}<span class="n">${matched.length}</span>${back}</h2>` : "";
  const pager = arxivPager(arxivPage, pages);
  list.innerHTML = `<div class="ax-section">${heading}${pager}${slice.map(arxivCard).join("")}${pager}</div>`;
  if (keptScroll != null && body) body.scrollTop = keptScroll;
  const needed = [...new Set(slice.map((paper) => paper._absPage).filter(Boolean))];
  needed.forEach((page) => loadAbsPage(page));
  requestAnimationFrame(syncArxivRail);
}

let arxivSearchTimer = 0;
$("#arxivQ")?.addEventListener("input", () => {
  if (!arxivPayload) return;
  clearTimeout(arxivSearchTimer);
  arxivSearchTimer = setTimeout(() => {
    arxivPage = 1;
    arxivMissingShown = 200;
    renderArxivView();
  }, 160);
});
$("#arxivTopicQ")?.addEventListener("input", () => {
  if (!arxivPayload) return;
  if (($("#arxivTopicQ")?.value || "").trim()) arxivTopicsOpen = true;
  renderArxiv();
});
$("#arxivTopics")?.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button || !arxivPayload) return;
  if (button.hasAttribute("data-topics-toggle")) {
    arxivTopicsOpen = !arxivTopicsOpen;
    if (arxivTopicsOpen) arxivScrollTop();
    renderArxiv();
    return;
  }
  arxivTopic = button.dataset.topic || "";
  arxivIdFilter = null;
  arxivPage = 1;
  arxivScrollTop();
  renderArxiv();
});
$("#arxivList")?.addEventListener("click", (event) => {
  const node = event.target.closest("[data-node]");
  if (node) {
    event.preventDefault();
    focusNode(node.dataset.node);
    return;
  }
  if (event.target.closest("[data-ax-back]")) {
    arxivIdFilter = null;
    setArxivMode("missing");
    return;
  }
  const button = event.target.closest("[data-page]");
  if (!button || button.disabled) return;
  const next = Number(button.dataset.page);
  if (!Number.isFinite(next) || next < 1) return;
  arxivPage = next;
  arxivScrollTop();
  renderArxiv();
});

async function refreshData() {
  const btn = $("#refreshBtn");
  if (btn) btn.disabled = true;
  $("#jobStatus").textContent = hciTr("Обновление ленты и сайтов…");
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
  else if (tab === "shelf") loadShelf();
  else if (tab === "journals") loadJournals();
  else if (tab === "arxiv") loadArxiv();
  loadSummary();
}

$$("[data-enrich-all]").forEach((btn) => {
  btn.onclick = () => runEnrich(btn.dataset.enrichAll, null);
});

async function runEnrich(enricher, nodeId) {
  if (window.HCI_PAGES) {
    $("#jobStatus").textContent = hciTr("Энричеры в снимке GitHub Pages не запускаются — только просмотр.");
    return;
  }
  $("#jobStatus").textContent = `${hciTr("Запуск")} ${enricher}…`;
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
  if (window.HCI_PAGES) return;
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
$("#refreshBtn") && ($("#refreshBtn").onclick = refreshData);
$$("[data-view].view-btn").forEach((b) => {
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

renderOsintGlossary();
connectEvents();

if (window.HCI_PAGES && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register(new URL("sw.js", document.baseURI)).catch(() => {});
  });
}

(async function bootApp() {
  const st = $("#jobStatus");
  try {
    await ensureCytoscape();
    if (!cy) initCy();
  } catch (err) {
    console.warn("cytoscape", err);
    if (st) st.textContent = hciTr("Cytoscape не загрузился");
    finishBoot();
    return;
  }
  await Promise.all([loadCountries(), loadTopics()]);
  const usa = [...$("#countrySelect").options].find((o) => o.value === "США");
  if (usa) $("#countrySelect").value = "США";
  loadGraph();
  fetch("/api/stats")
    .then((r) => r.json())
    .then((s) => {
      updateDataStamp(s);
      loadSummary();
    })
    .catch(() => {});
})();
