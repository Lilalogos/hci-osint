/* Graph busy indicator and portrait warm-up. Loaded before app.js.
 *
 * Cytoscape draws node pictures through `new Image()`. Counting those loads
 * tells when the graph is really painted, without touching app.js:
 *  - the start-up screen stays until the first pictures have loaded;
 *  - a small "loading photos" pill shows while portraits load on zoom;
 *  - portraits of the nodes in the graph are fetched in the background, so
 *    they are already in the browser cache when a node comes into view.
 */
(function () {
  "use strict";
  var NativeImage = window.Image;
  if (!NativeImage || window.__hciGraphLoader) return;
  window.__hciGraphLoader = true;

  var IMAGE_TIMEOUT = 12000; // a picture that never answers stops counting
  var BOOT_QUIET = 250; // ms with nothing pending before the screen lifts
  var BOOT_MAX = 8000; // never hold the start-up screen longer than this
  var PILL_DELAY = 200; // do not flash the pill for instant loads
  var WARM_LIMIT = 400;
  var WARM_PARALLEL = 4;

  var pending = 0;
  var watchers = [];

  function notify() {
    for (var i = 0; i < watchers.length; i++) {
      try {
        watchers[i](pending);
      } catch (err) {
        /* an indicator must never break the page */
      }
    }
  }

  function track(img) {
    var counted = false;
    var settled = false;
    var timer = null;
    function finish() {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (counted) {
        pending = Math.max(0, pending - 1);
        notify();
      }
    }
    img.addEventListener("load", finish);
    img.addEventListener("error", finish);
    img.addEventListener("abort", finish);
    // `src` is assigned right after construction, so look one task later.
    setTimeout(function () {
      if (settled) return;
      if (!img.src || img.complete) {
        settled = true;
        return;
      }
      counted = true;
      pending += 1;
      notify();
      timer = setTimeout(finish, IMAGE_TIMEOUT);
    }, 0);
  }

  function TrackedImage(width, height) {
    var img =
      arguments.length === 0
        ? new NativeImage()
        : arguments.length === 1
          ? new NativeImage(width)
          : new NativeImage(width, height);
    try {
      track(img);
    } catch (err) {
      /* fall back to an untracked image */
    }
    return img;
  }
  TrackedImage.prototype = NativeImage.prototype;
  window.Image = TrackedImage;

  // ---- start-up screen: hold until the first pictures are in ----
  function holdBoot() {
    var boot = document.getElementById("boot");
    if (!boot || typeof MutationObserver === "undefined") return;
    var state = "waiting"; // waiting -> holding -> released
    var quietTimer = null;
    var maxTimer = null;

    function release() {
      if (state === "released") return;
      state = "released";
      if (quietTimer) clearTimeout(quietTimer);
      if (maxTimer) clearTimeout(maxTimer);
      boot.classList.add("boot-done");
      boot.setAttribute("aria-busy", "false");
    }

    function settle() {
      if (state !== "holding") return;
      if (quietTimer) clearTimeout(quietTimer);
      quietTimer = null;
      if (pending === 0) quietTimer = setTimeout(release, BOOT_QUIET);
    }

    watchers.push(settle);
    new MutationObserver(function () {
      if (state !== "waiting" || !boot.classList.contains("boot-done")) return;
      // app.js says the data is ready; the canvas has not painted pictures yet.
      state = "holding";
      boot.classList.remove("boot-done");
      maxTimer = setTimeout(release, BOOT_MAX);
      settle();
    }).observe(boot, { attributes: true, attributeFilter: ["class"] });
  }

  // ---- pill over the graph while portraits load ----
  function photoPill() {
    var host = document.getElementById("graphView");
    if (!host) return;
    var style = document.createElement("style");
    style.textContent =
      ".photo-wait{position:absolute;top:12px;left:50%;transform:translateX(-50%);z-index:30;" +
      "display:flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;" +
      "background:rgba(15,20,25,.88);color:#e8eef7;font-size:12px;pointer-events:none;" +
      "box-shadow:0 2px 10px rgba(0,0,0,.35)}" +
      ".photo-wait[hidden]{display:none}" +
      ".photo-wait i{width:12px;height:12px;border-radius:50%;border:2px solid rgba(232,238,247,.3);" +
      "border-top-color:#a78bfa;animation:photo-wait-spin .8s linear infinite}" +
      "@keyframes photo-wait-spin{to{transform:rotate(360deg)}}" +
      "@media (prefers-reduced-motion:reduce){.photo-wait i{animation:none}}";
    document.head.appendChild(style);
    if (window.getComputedStyle && getComputedStyle(host).position === "static") {
      host.style.position = "relative";
    }
    var pill = document.createElement("div");
    pill.className = "photo-wait";
    pill.setAttribute("role", "status");
    pill.setAttribute("aria-live", "polite");
    pill.hidden = true;
    var spinner = document.createElement("i");
    spinner.setAttribute("aria-hidden", "true");
    var text = document.createElement("span");
    pill.appendChild(spinner);
    pill.appendChild(text);
    host.appendChild(pill);

    var showTimer = null;
    watchers.push(function (count) {
      if (count > 0) {
        text.textContent = hciTr("Загружаем изображения… ") + count;
        if (pill.hidden && !showTimer) {
          showTimer = setTimeout(function () {
            showTimer = null;
            if (pending > 0) pill.hidden = false;
          }, PILL_DELAY);
        }
      } else {
        if (showTimer) clearTimeout(showTimer);
        showTimer = null;
        pill.hidden = true;
      }
    });
  }

  // ---- fetch portraits ahead of the zoom ----
  function warmPortraits() {
    var conn = navigator.connection;
    if (conn && (conn.saveData || /2g/.test(conn.effectiveType || ""))) return;
    var seen = Object.create(null);
    var queue = [];
    var active = 0;
    var total = 0;
    var keep = [];

    function next() {
      while (active < WARM_PARALLEL && queue.length) {
        var img = new NativeImage(); // not counted by the indicator
        var done = (function (el) {
          return function () {
            active -= 1;
            var at = keep.indexOf(el);
            if (at >= 0) keep.splice(at, 1);
            next();
          };
        })(img);
        active += 1;
        keep.push(img);
        img.crossOrigin = "anonymous"; // same request mode as the graph uses
        img.decoding = "async";
        img.onload = done;
        img.onerror = done;
        img.src = queue.shift();
      }
    }

    function collect() {
      var graph, photos;
      try {
        // top-level `let` bindings of app.js
        graph = typeof cy !== "undefined" ? cy : null;
        photos = typeof photoById !== "undefined" ? photoById : null;
      } catch (err) {
        return false;
      }
      if (!graph || !photos || typeof graph.nodes !== "function") return false;
      var nodes = graph.nodes();
      if (!nodes || !nodes.length) return false;
      nodes.forEach(function (node) {
        if (total >= WARM_LIMIT) return;
        var url = photos[node.id()];
        if (typeof url !== "string" || !url || seen[url]) return;
        if (/^(data:|https?:\/\/)/i.test(url) && url.indexOf(location.origin + "/") !== 0) return;
        seen[url] = true;
        total += 1;
        queue.push(url);
      });
      next();
      return total > 0;
    }

    var tries = 0;
    var poll = setInterval(function () {
      tries += 1;
      var ready = false;
      try {
        ready = collect();
      } catch (err) {
        ready = false;
      }
      if (ready || tries > 120) clearInterval(poll);
      if (ready) {
        try {
          var again = null;
          cy.on("add", function () {
            if (again) clearTimeout(again);
            again = setTimeout(function () {
              try {
                collect();
              } catch (err) {
                /* ignore */
              }
            }, 1000);
          });
        } catch (err) {
          /* ignore */
        }
      }
    }, 500);
  }

  function start() {
    try {
      holdBoot();
    } catch (err) {
      /* ignore */
    }
    try {
      photoPill();
    } catch (err) {
      /* ignore */
    }
    try {
      warmPortraits();
    } catch (err) {
      /* ignore */
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
