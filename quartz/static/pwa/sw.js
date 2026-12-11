// ED Teaching service worker.
// Pages: network first, so residents always get the latest version when online,
// with the last copy they opened as the offline fallback.
// Static files (CSS, JS, images, fonts): served from cache, refreshed in the background.
const CACHE = "ed-teaching-__VERSION__";
const PRECACHE = ["./", "static/pwa/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

const STATIC_RE = /\.(css|js|png|jpe?g|gif|svg|webp|avif|woff2?|ttf|ico|json)$/i;

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  const scope = new URL(self.registration.scope);

  // Same-site pages and assets only. Fonts from Google are cached too, so the site looks right offline.
  const sameScope = url.origin === scope.origin && url.pathname.startsWith(scope.pathname);
  const fonts = url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com";
  if (!sameScope && !fonts) return;

  if (fonts || (STATIC_RE.test(url.pathname) && !url.pathname.endsWith("contentIndex.json"))) {
    e.respondWith(
      caches.open(CACHE).then(async (c) => {
        const hit = await c.match(req);
        const net = fetch(req).then((res) => {
          if (res && (res.ok || res.type === "opaque")) c.put(req, res.clone());
          return res;
        }).catch(() => hit);
        return hit || net;
      })
    );
    return;
  }

  e.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok) caches.open(CACHE).then((c) => c.put(req, res.clone()));
        return res;
      })
      .catch(async () => (await caches.match(req)) || (await caches.match("./")))
  );
});
