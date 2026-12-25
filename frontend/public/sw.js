// Build-time precache configuration is injected into dist/sw.js by frontend/scripts/swPrecache.js.
/* __PRECACHE_CONFIG__ */

function isExcludedPath(pathname) {
  return NEVER_CACHE_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

function isValidAssetResponse(pathname, response) {
  if (!response || !response.ok) return false;
  if (
    response.type !== "basic" &&
    response.type !== "cors" &&
    response.type !== "default"
  ) {
    return false;
  }

  const contentType = (response.headers.get("content-type") || "").toLowerCase();

  if (pathname.endsWith(".css")) {
    return contentType.includes("text/css");
  }
  if (pathname.endsWith(".js") || pathname.endsWith(".mjs")) {
    return contentType.includes("javascript") || contentType.includes("ecmascript");
  }
  if (pathname.endsWith(".html") || pathname === "/") {
    return contentType.includes("text/html");
  }
  if (pathname.endsWith(".webmanifest")) {
    return (
      contentType.includes("manifest+json") ||
      contentType.includes("application/json") ||
      contentType.includes("application/octet-stream")
    );
  }
  if (pathname.endsWith(".json")) {
    return contentType.includes("application/json");
  }
  if (pathname.endsWith(".svg")) {
    return contentType.includes("image/svg+xml");
  }
  if (pathname.endsWith(".png")) {
    return contentType.includes("image/png");
  }
  if (pathname.endsWith(".jpg") || pathname.endsWith(".jpeg")) {
    return contentType.includes("image/jpeg");
  }
  if (pathname.endsWith(".webp")) {
    return contentType.includes("image/webp");
  }
  if (pathname.endsWith(".woff2")) {
    return contentType.includes("font/woff2") || contentType.includes("application/octet-stream");
  }

  // Never cache unexpected HTML fallback responses as static assets.
  return !contentType.includes("text/html");
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      if (typeof CACHE_NAME === "undefined" || !Array.isArray(PRECACHE_ASSETS)) {
        throw new Error("Service worker precache configuration is missing.");
      }

      const cache = await caches.open(CACHE_NAME);
      try {
        for (const assetUrl of PRECACHE_ASSETS) {
          const request = new Request(assetUrl, { cache: "reload" });
          const response = await fetch(request);
          if (!isValidAssetResponse(assetUrl, response)) {
            throw new Error(`Invalid precache response for ${assetUrl}`);
          }
          await cache.put(assetUrl, response);
        }
      } catch (err) {
        // Delete any incomplete replacement cache so the previous complete cache stays active.
        await caches.delete(CACHE_NAME);
        throw err;
      }

      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      );
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  if (request.headers.has("authorization")) return;

  const url = new URL(request.url);

  // Never cache cross-origin APIs (backend, voice, Google GSI) or authenticated/dynamic routes.
  if (url.origin !== self.location.origin) return;
  if (url.pathname === "/sw.js") return;
  if (isExcludedPath(url.pathname)) return;

  // Navigation requests: network-first without mutating the immutable build cache.
  if (request.mode === "navigate") {
    event.respondWith(
      (async () => {
        try {
          return await fetch(request);
        } catch {
          const cache = await caches.open(CACHE_NAME);
          return (
            (await cache.match("/index.html")) ||
            (await cache.match("/")) ||
            new Response("Offline", {
              status: 503,
              headers: { "Content-Type": "text/plain; charset=utf-8" }
            })
          );
        }
      })()
    );
    return;
  }

  // Static app assets: cache-first strictly from this build's cache, validating MIME types.
  const cacheKey = url.search ? request : url.pathname;
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(cacheKey);
      if (cached && isValidAssetResponse(url.pathname, cached)) {
        return cached;
      }

      const networkResponse = await fetch(request);
      if (isValidAssetResponse(url.pathname, networkResponse)) {
        const copy = networkResponse.clone();
        await cache.put(cacheKey, copy);
      }
      return networkResponse;
    })()
  );
});
