const SHELL = "madar-shell-v3";
const DATA = "madar-data-v3";
self.addEventListener("install", e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(["./", "index.html", "manifest.json", "icon-192.png"])).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL && k !== DATA).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  const u = new URL(e.request.url);
  const isRaw = u.origin === "https://raw.githubusercontent.com";
  if (u.origin !== location.origin && !isRaw) return;
  const isData = isRaw || u.pathname.includes("/data/") || u.pathname.endsWith("ads.json");
  const store = isData ? DATA : SHELL;
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok) { const cp = r.clone(); caches.open(store).then(c => c.put(u.pathname, cp)); }
      return r;
    }).catch(() => caches.match(u.pathname).then(m => m || caches.match("index.html")))
  );
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    for (const c of list) { if ("focus" in c) return c.focus(); }
    return self.clients.openWindow("./");
  }));
});
