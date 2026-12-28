// Tube service worker. Keeps the app shell available so the installed app opens instantly
// and shows itself (not a browser error) when the server is unreachable.
// Network first: a deploy is picked up on the next load. /api is never cached.
const CACHE = "tube-shell-v5";
const SHELL = ["/", "/style.css", "/app.js", "/text.js", "/manifest.json", "/icon-192.png", "/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/file/")) return;
  e.respondWith(answer(e.request));
});

// The kept copy stands in when there is no answer, or only an error of the server or the proxy before it.
async function answer(request) {
  const res = await fetch(request).catch(() => null);
  if (res?.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(request, copy)); }
  if (res && res.status < 500) return res;
  return await caches.match(request, { ignoreSearch: true }) || res || Response.error();
}
