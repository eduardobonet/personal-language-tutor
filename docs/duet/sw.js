const CACHE = "language-duet-v12";
const ASSETS = [
  "./",
  "./index.html",
  "./practice.js",
  "./tracker.js",
  "./manifest.json",
  "./sample.duet.json",
  "./sample_worksheet.md",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/icon-512-maskable.png"
];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;

  const isNav = e.request.mode === "navigate" || (e.request.headers.get("accept") || "").includes("text/html");
  const isCode = /\.(html|js|json|md)$/i.test(url.pathname) && !url.pathname.endsWith(".duet.json");

  // Network-first for HTML & app JS/JSON/MD so updates appear immediately on refresh,
  // while falling back to cache offline.
  if (isNav || isCode) {
    e.respondWith(
      fetch(new Request(e.request, { cache: "no-cache" }))
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            const cacheKey = isNav ? "./index.html" : e.request;
            caches.open(CACHE).then((c) => c.put(cacheKey, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() => caches.match(isNav ? "./index.html" : e.request, { ignoreSearch: true }))
    );
    return;
  }

  // Cache-first for static binaries (icons, sample audio bundle)
  e.respondWith(
    caches.match(e.request, { ignoreSearch: true }).then((cached) => cached || fetch(e.request))
  );
});
