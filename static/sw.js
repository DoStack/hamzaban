const CACHE = "hamzaban-static-v6";
const FILES = [
  "/static/css/fonts.css",
  "/static/favicon.svg",
  "/static/unfold/fonts/material-symbols/styles.css",
  "/static/unfold/fonts/material-symbols/Material-Symbols-Outlined.woff2",
];

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FILES)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

async function fresh(request) {
  const response = await fetch(request, { cache: "no-store" });
  if (!response.redirected) return response;
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: response.headers,
  });
}

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") {
    return;
  }
  const path = new URL(event.request.url).pathname;
  const design = path.startsWith("/static/css/") || path.startsWith("/static/js/") || path.startsWith("/static/build/");
  event.respondWith(
    fresh(event.request).catch((error) => {
      if (design) throw error;
      return caches.match(event.request);
    })
  );
});
