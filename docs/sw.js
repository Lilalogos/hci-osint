/**
 * Cache hashed snapshot files. index.html and manifest.json stay fresh.
 * Scope is the site root because this file is served from docs/sw.js.
 */
const CACHE = "hci-pages-v1";

function hashed(url) {
  const path = url.pathname;
  if (/\/data\/.+\.[a-f0-9]{8}\.json$/.test(path)) return true;
  if (/\/static\/vendor\//.test(path)) return true;
  if (/[?&]v=/.test(url.search) && /\/static\//.test(path)) return true;
  return false;
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (hashed(url)) {
    event.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const hit = await cache.match(request);
        if (hit) return hit;
        const response = await fetch(request);
        if (response.ok) cache.put(request, response.clone());
        return response;
      })
    );
    return;
  }
  const fresh = url.pathname.endsWith("/manifest.json") || url.pathname.endsWith("/index.html") || url.pathname.endsWith("/");
  if (!fresh) return;
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      })
      .catch(() => caches.match(request))
  );
});
