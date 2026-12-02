// Sentinel service worker: caches the app shell only. API responses carry tenant data and
// keys, so requests to /v1/, /health and /demo-info always go to the network.
const VERSION = "__VERSION__";
const CACHE = `sentinel-shell-${VERSION}`;
const SHELL = [
  "./", "app.css", "app.js", "manifest.webmanifest",
  "fonts/manrope-variable.woff2", "fonts/space-grotesk-variable.woff2",
  "icons/logo.svg", "icons/icon-192.png", "icons/favicon-48.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("sentinel-shell-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || !url.pathname.startsWith("/app/")) {
    return; // the network handles it: API calls are never cached
  }
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match("./")));
    return;
  }
  event.respondWith(caches.match(req, { ignoreSearch: true }).then((hit) => hit || fetch(req)));
});
