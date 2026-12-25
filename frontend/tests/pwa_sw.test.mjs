import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";

import {
  CACHE_PREFIX,
  EXCLUDED_ROUTE_PREFIXES,
  computeCacheVersion,
  discoverBuildAssets,
  generatePrecachedServiceWorker,
  renderServiceWorker
} from "../scripts/swPrecache.js";

const FRONTEND_DIR = path.resolve(import.meta.dirname, "..");
const DIST_DIR = path.join(FRONTEND_DIR, "dist");
const SW_TEMPLATE_PATH = path.join(FRONTEND_DIR, "public", "sw.js");
const ORIGIN = "http://localhost:5173";

function createMockCacheStorage() {
  const store = new Map();

  function makeCache(name) {
    if (!store.has(name)) {
      store.set(name, new Map());
    }
    const entries = store.get(name);
    return {
      async match(key) {
        const k = typeof key === "string" ? key : new URL(key.url).pathname;
        return entries.get(k) || undefined;
      },
      async put(key, response) {
        const k = typeof key === "string" ? key : new URL(key.url).pathname;
        entries.set(k, response);
      },
      _entries: entries
    };
  }

  return {
    store,
    async open(name) {
      return makeCache(name);
    },
    async keys() {
      return Array.from(store.keys());
    },
    async delete(name) {
      return store.delete(name);
    }
  };
}

function makeResponse(body, { status = 200, contentType = "text/plain", type = "basic" } = {}) {
  const headers = new Headers({ "content-type": contentType });
  return {
    ok: status >= 200 && status < 300,
    status,
    type,
    headers,
    body,
    clone() {
      return makeResponse(body, { status, contentType, type });
    },
    async text() {
      return body;
    }
  };
}

function loadServiceWorkerRuntime(swSource, { caches, fetchImpl }) {
  const listeners = new Map();
  let skipWaitingCalled = false;
  let clientsClaimCalled = false;

  const selfObj = {
    location: { origin: ORIGIN },
    addEventListener(type, fn) {
      listeners.set(type, fn);
    },
    async skipWaiting() {
      skipWaitingCalled = true;
    },
    clients: {
      async claim() {
        clientsClaimCalled = true;
      }
    }
  };

  class MockRequest {
    constructor(input, init = {}) {
      if (typeof input === "string") {
        this.url = input.startsWith("http") ? input : `${ORIGIN}${input}`;
      } else {
        this.url = input.url;
      }
      this.method = init.method || "GET";
      this.mode = init.mode || "cors";
      this.cache = init.cache || "default";
      this.headers = new Headers(init.headers || {});
    }
  }

  const context = {
    self: selfObj,
    caches,
    fetch: fetchImpl,
    Request: MockRequest,
    Response: class MockResponse {
      constructor(body, init = {}) {
        return makeResponse(body, {
          status: init.status || 200,
          contentType: init.headers?.["Content-Type"] || "text/plain"
        });
      }
    },
    URL,
    Headers,
    console
  };

  vm.runInNewContext(swSource, context);
  const cacheName = vm.runInNewContext("CACHE_NAME", context);
  const precacheAssets = vm.runInNewContext("PRECACHE_ASSETS", context);

  async function dispatchLifecycle(type) {
    const fn = listeners.get(type);
    assert.ok(fn, `Missing ${type} listener`);
    let pending = null;
    fn({
      waitUntil(promise) {
        pending = promise;
      }
    });
    if (pending) await pending;
  }

  async function dispatchFetch(request) {
    const fn = listeners.get("fetch");
    assert.ok(fn, "Missing fetch listener");
    let intercepted = false;
    let resultPromise = null;
    fn({
      request,
      respondWith(promise) {
        intercepted = true;
        resultPromise = promise;
      }
    });
    return {
      intercepted,
      response: intercepted ? await resultPromise : undefined
    };
  }

  return {
    dispatchLifecycle,
    dispatchFetch,
    getMeta: () => ({
      skipWaitingCalled,
      clientsClaimCalled,
      cacheName,
      precacheAssets
    })
  };
}

function contentTypeForAsset(assetPath) {
  if (assetPath === "/" || assetPath.endsWith(".html")) return "text/html; charset=utf-8";
  if (assetPath.endsWith(".css")) return "text/css; charset=utf-8";
  if (assetPath.endsWith(".js") || assetPath.endsWith(".mjs")) return "text/javascript; charset=utf-8";
  if (assetPath.endsWith(".svg")) return "image/svg+xml";
  if (assetPath.endsWith(".webmanifest")) return "application/manifest+json";
  return "application/octet-stream";
}

test("build precache discovers production CSS/JS and excludes sw.js, maps, and API prefixes", () => {
  const assets = discoverBuildAssets(DIST_DIR);
  assert.ok(assets.includes("/"));
  assert.ok(assets.includes("/index.html"));
  assert.ok(assets.includes("/manifest.webmanifest"));
  assert.ok(assets.includes("/crop-icon.svg"));
  assert.ok(assets.some((a) => /^\/assets\/.+\.css$/.test(a)), "Missing built CSS in precache");
  assert.ok(assets.some((a) => /^\/assets\/.+\.js$/.test(a)), "Missing built JS in precache");
  assert.ok(!assets.includes("/sw.js"), "sw.js must not precache itself");
  assert.ok(!assets.some((a) => a.endsWith(".map")), "Sourcemaps must not be precached");
  for (const prefix of EXCLUDED_ROUTE_PREFIXES) {
    assert.ok(!assets.some((a) => a.startsWith(prefix)));
  }

  const distSw = readFileSync(path.join(DIST_DIR, "sw.js"), "utf8");
  assert.ok(distSw.includes(CACHE_PREFIX));
  assert.ok(!distSw.includes("/* __PRECACHE_CONFIG__ */"), "Marker must be replaced in dist/sw.js");
  for (const asset of assets) {
    assert.ok(distSw.includes(JSON.stringify(asset)), `Missing ${asset} in dist/sw.js`);
  }
});

test("cache version changes deterministically with assets and worker code", () => {
  const tmp = mkdtempSync(path.join(os.tmpdir(), "cropadvisor-sw-ver-"));

  try {
    const dist = path.join(tmp, "dist");
    mkdirSync(path.join(dist, "assets"), { recursive: true });

    writeFileSync(path.join(dist, "index.html"), "<html>v1</html>", "utf8");
    writeFileSync(path.join(dist, "assets", "app-aaa.css"), "body{color:green}", "utf8");
    writeFileSync(path.join(dist, "assets", "app-aaa.js"), "console.log(1)", "utf8");

    const template = readFileSync(SW_TEMPLATE_PATH, "utf8");

    const versionInput = (assets, worker = template) =>
      renderServiceWorker({
        template: worker,
        cacheName: `${CACHE_PREFIX}__BUILD_VERSION__`,
        precacheAssets: assets
      });

    const assetsV1 = discoverBuildAssets(dist);
    const v1a = computeCacheVersion(dist, assetsV1, versionInput(assetsV1));
    const v1b = computeCacheVersion(dist, assetsV1, versionInput(assetsV1));

    assert.equal(v1a, v1b, "Version hash must be deterministic");

    writeFileSync(path.join(dist, "assets", "app-aaa.css"), "body{color:darkgreen}", "utf8");

    const assetsV2 = discoverBuildAssets(dist);
    const v2 = computeCacheVersion(dist, assetsV2, versionInput(assetsV2));

    assert.notEqual(v1a, v2, "Version hash must change when CSS content changes");

    const generated = generatePrecachedServiceWorker(dist, SW_TEMPLATE_PATH);
    assert.equal(generated.cacheName, `${CACHE_PREFIX}${v2}`);

    const repeated = generatePrecachedServiceWorker(dist, SW_TEMPLATE_PATH);
    assert.equal(repeated.cacheName, generated.cacheName);

    const changedTemplate = template + "\\n// Worker-only regression test change\\n";
    const changedTemplatePath = path.join(tmp, "worker-template.js");

    writeFileSync(changedTemplatePath, changedTemplate, "utf8");

    const changed = generatePrecachedServiceWorker(dist, changedTemplatePath);

    assert.notEqual(
      changed.cacheName,
      generated.cacheName,
      "Changing only the worker must change the cache identity"
    );

    const expectedChanged = computeCacheVersion(
      dist,
      assetsV2,
      versionInput(assetsV2, changedTemplate)
    );

    assert.equal(changed.cacheName, `${CACHE_PREFIX}${expectedChanged}`);

    const rendered = readFileSync(changed.outputPath, "utf8");

    assert.ok(rendered.includes(
      `const CACHE_NAME = ${JSON.stringify(changed.cacheName)};`
    ));

  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test("SW install precaches all assets atomically, activates cleanly, and serves CSS/JS offline", async () => {
  const distSw = readFileSync(path.join(DIST_DIR, "sw.js"), "utf8");
  const caches = createMockCacheStorage();
  // Seed one obsolete app cache and one unrelated cache
  const oldAppCache = `${CACHE_PREFIX}old000000000`;
  const unrelatedCache = "unrelated-other-cache-v1";
  await caches.open(oldAppCache);
  await caches.open(unrelatedCache);

  let online = true;
  const runtime = loadServiceWorkerRuntime(distSw, {
    caches,
    fetchImpl: async (req) => {
      if (!online) throw new TypeError("Failed to fetch");
      const pathname = new URL(req.url).pathname;
      if (pathname === "/assets/new-build.html" || req.mode === "navigate") {
        return makeResponse("<html>NEW BUILD</html>", { contentType: "text/html; charset=utf-8" });
      }
      return makeResponse(`content:${pathname}`, { contentType: contentTypeForAsset(pathname) });
    }
  });

  const meta = runtime.getMeta();
  await runtime.dispatchLifecycle("install");
  assert.equal(runtime.getMeta().skipWaitingCalled, true);

  const installedEntries = caches.store.get(meta.cacheName);
  assert.ok(installedEntries, "Build cache must exist");
  for (const asset of meta.precacheAssets) {
    assert.ok(installedEntries.has(asset), `Asset not precached: ${asset}`);
  }

  await runtime.dispatchLifecycle("activate");
  assert.equal(runtime.getMeta().clientsClaimCalled, true);
  assert.equal(caches.store.has(oldAppCache), false, "Obsolete app cache must be deleted");
  assert.equal(caches.store.has(unrelatedCache), true, "Unrelated cache must be preserved");

  // Online navigation returns fresh HTML WITHOUT mutating cached /index.html
  const cachedIndexBefore = (await installedEntries.get("/index.html").text());
  const navOnline = await runtime.dispatchFetch({
    url: `${ORIGIN}/`,
    method: "GET",
    mode: "navigate",
    headers: new Headers()
  });
  assert.equal(navOnline.intercepted, true);
  assert.equal(await navOnline.response.text(), "<html>NEW BUILD</html>");
  assert.equal(await installedEntries.get("/index.html").text(), cachedIndexBefore);

  // Offline navigation and CSS/JS requests succeed from the same build cache
  online = false;
  const navOffline = await runtime.dispatchFetch({
    url: `${ORIGIN}/some-route`,
    method: "GET",
    mode: "navigate",
    headers: new Headers()
  });
  assert.equal(navOffline.intercepted, true);
  assert.equal(await navOffline.response.text(), cachedIndexBefore);

  const cssAsset = meta.precacheAssets.find((a) => a.endsWith(".css"));
  const jsAsset = meta.precacheAssets.find((a) => a.endsWith(".js"));

  const cssOffline = await runtime.dispatchFetch({
    url: `${ORIGIN}${cssAsset}`,
    method: "GET",
    mode: "cors",
    headers: new Headers()
  });
  assert.equal(cssOffline.intercepted, true);
  assert.match(cssOffline.response.headers.get("content-type"), /text\/css/i);

  const jsOffline = await runtime.dispatchFetch({
    url: `${ORIGIN}${jsAsset}`,
    method: "GET",
    mode: "cors",
    headers: new Headers()
  });
  assert.equal(jsOffline.intercepted, true);
  assert.match(jsOffline.response.headers.get("content-type"), /javascript/i);
});

test("SW install rolls back incomplete cache when CSS fails or returns HTML fallback", async () => {
  const distSw = readFileSync(path.join(DIST_DIR, "sw.js"), "utf8");
  const caches = createMockCacheStorage();
  const previousCache = `${CACHE_PREFIX}prev12345678`;
  (await caches.open(previousCache)).put("/index.html", makeResponse("<html>PREV</html>", { contentType: "text/html" }));

  const runtime = loadServiceWorkerRuntime(distSw, {
    caches,
    fetchImpl: async (req) => {
      const pathname = new URL(req.url).pathname;
      if (pathname.endsWith(".css")) {
        // Simulate SPA HTML fallback masquerading as CSS
        return makeResponse("<html>not css</html>", { contentType: "text/html; charset=utf-8" });
      }
      return makeResponse(`content:${pathname}`, { contentType: contentTypeForAsset(pathname) });
    }
  });

  await assert.rejects(() => runtime.dispatchLifecycle("install"), /Invalid precache response/);
  assert.equal(runtime.getMeta().skipWaitingCalled, false, "Must not skipWaiting on failed install");
  assert.equal(caches.store.has(runtime.getMeta().cacheName), false, "Incomplete cache must be deleted");
  assert.equal(caches.store.has(previousCache), true, "Previous complete cache must remain intact");
});

test("SW excludes API, auth, voice, report, non-GET, authorized, and cross-origin requests", async () => {
  const distSw = readFileSync(path.join(DIST_DIR, "sw.js"), "utf8");
  const caches = createMockCacheStorage();
  const runtime = loadServiceWorkerRuntime(distSw, {
    caches,
    fetchImpl: async () => makeResponse("ok", { contentType: "application/json" })
  });

  const excludedRequests = [
    { url: `${ORIGIN}/auth/me`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/chats/123/history`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/reports/99/pdf`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/locations/search?q=chennai`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/weather`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/knowledge`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/health`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/transcribe`, method: "POST", headers: new Headers() },
    { url: `${ORIGIN}/synthesize`, method: "POST", headers: new Headers() },
    { url: `${ORIGIN}/sw.js`, method: "GET", headers: new Headers() },
    { url: `${ORIGIN}/assets/secret.json`, method: "GET", headers: new Headers({ Authorization: "Bearer tok" }) },
    { url: "http://127.0.0.1:8001/synthesize", method: "GET", headers: new Headers() },
    { url: "https://accounts.google.com/gsi/client", method: "GET", headers: new Headers() }
  ];

  for (const req of excludedRequests) {
    const res = await runtime.dispatchFetch(req);
    assert.equal(res.intercepted, false, `Must not intercept ${req.method} ${req.url}`);
  }
});

test("SW refuses to cache HTML fallback responses for non-precached CSS requests", async () => {
  const distSw = readFileSync(path.join(DIST_DIR, "sw.js"), "utf8");
  const caches = createMockCacheStorage();
  const runtime = loadServiceWorkerRuntime(distSw, {
    caches,
    fetchImpl: async () => makeResponse("<html>fallback</html>", { contentType: "text/html; charset=utf-8" })
  });

  await runtime.dispatchFetch({
    url: `${ORIGIN}/assets/missing-style.css`,
    method: "GET",
    mode: "cors",
    headers: new Headers()
  });

  const cache = await caches.open(runtime.getMeta().cacheName);
  assert.equal(await cache.match("/assets/missing-style.css"), undefined);
});
