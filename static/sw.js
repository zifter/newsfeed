const shellPrefix = "zifter-newsfeed-shell-";
const shellCache = shellPrefix + __SHELL_VERSION__;
const pageCache = "zifter-newsfeed-pages-v1";
const shellUrls = __SHELL_URLS__;
const maxSavedPages = 60;

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(shellCache);
    await cache.addAll(shellUrls.map((url) => new Request(url, { cache: "reload" })));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names
      .filter((name) => name.startsWith(shellPrefix) && name !== shellCache)
      .map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

async function remember(url, response) {
  const cache = await caches.open(pageCache);
  await cache.put(url, response);
  const keys = await cache.keys();
  if (keys.length > maxSavedPages) {
    await Promise.all(keys.slice(0, keys.length - maxSavedPages).map((key) => cache.delete(key)));
  }
}

async function servePage(request, url) {
  try {
    const response = await fetch(request);
    if (response.ok && !response.redirected && response.headers.get("Content-Type")?.includes("text/html")) {
      await remember(url, response.clone()).catch(() => {});
    }
    return response;
  } catch {
    const saved = await (await caches.open(pageCache)).match(url);
    const shell = await caches.open(shellCache);
    return saved || (await shell.match(url)) || (await shell.match("/offline/"));
  }
}

async function serveAsset(request) {
  const cache = await caches.open(shellCache);
  return (await cache.match(request)) || fetch(request);
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || url.search) return;

  if (request.mode === "navigate" && /^(\/|\/archive\/|\/articles\/[a-z0-9-]+\/)$/.test(url.pathname)) {
    event.respondWith(servePage(request, url.pathname));
  } else if (shellUrls.includes(url.pathname) && request.mode !== "navigate") {
    event.respondWith(serveAsset(request));
  }
});
