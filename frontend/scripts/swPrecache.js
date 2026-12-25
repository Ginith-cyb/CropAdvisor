import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";

export const CACHE_PREFIX = "cropadvisor-shell-";

export const EXCLUDED_ROUTE_PREFIXES = Object.freeze([
  "/auth",
  "/chats",
  "/reports",
  "/locations",
  "/weather",
  "/knowledge",
  "/health",
  "/transcribe",
  "/synthesize"
]);

const SW_FILENAME = "sw.js";
const PRECACHE_MARKER = "/* __PRECACHE_CONFIG__ */";

function walkFiles(dir, rootDir, results = []) {
  for (const entry of readdirSync(dir)) {
    const fullPath = path.join(dir, entry);
    const info = statSync(fullPath);
    if (info.isDirectory()) {
      walkFiles(fullPath, rootDir, results);
    } else if (info.isFile()) {
      const rel = path.relative(rootDir, fullPath).split(path.sep).join("/");
      results.push({ rel, fullPath });
    }
  }
  return results;
}

export function isExcludedRoute(pathname) {
  return EXCLUDED_ROUTE_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

/**
 * Discover all local production build assets to precache (excluding sw.js, sourcemaps, and API prefixes).
 */
export function discoverBuildAssets(outDir) {
  const files = walkFiles(outDir, outDir);
  const assets = new Set(["/"]);

  for (const { rel } of files) {
    if (rel === SW_FILENAME || rel.endsWith(".map")) {
      continue;
    }
    const urlPath = `/${rel}`;
    if (isExcludedRoute(urlPath)) {
      continue;
    }
    assets.add(urlPath);
  }

  return Array.from(assets).sort();
}

/**
 * Compute a deterministic build-specific cache version hash from the precached asset paths and file contents.
 */
export function computeCacheVersion(outDir, assetUrls, workerSource = "") {
  const hash = createHash("sha256");

  hash.update(workerSource);
  hash.update("\0");

  for (const assetUrl of assetUrls) {
    hash.update(assetUrl);
    hash.update("\0");
    if (assetUrl === "/") {
      continue;
    }
    const fullPath = path.join(outDir, assetUrl.slice(1));
    hash.update(readFileSync(fullPath));
    hash.update("\0");
  }

  return hash.digest("hex").slice(0, 12);
}

/**
 * Render the service worker source by replacing the precache config block with generated build metadata.
 */
export function renderServiceWorker({
  template,
  cacheName,
  cachePrefix = CACHE_PREFIX,
  precacheAssets,
  excludedPrefixes = EXCLUDED_ROUTE_PREFIXES
}) {
  if (!template.includes(PRECACHE_MARKER)) {
    throw new Error(`Service worker template is missing marker: ${PRECACHE_MARKER}`);
  }

  const configBlock = [
    `const CACHE_PREFIX = ${JSON.stringify(cachePrefix)};`,
    `const CACHE_NAME = ${JSON.stringify(cacheName)};`,
    `const PRECACHE_ASSETS = ${JSON.stringify(precacheAssets, null, 2)};`,
    `const NEVER_CACHE_PREFIXES = ${JSON.stringify(excludedPrefixes, null, 2)};`
  ].join("\n");

  return template.replace(PRECACHE_MARKER, configBlock);
}

/**
 * Generate and write the versioned dist/sw.js with all discovered production build assets.
 */
export function generatePrecachedServiceWorker(outDir, templatePath) {
  const precacheAssets = discoverBuildAssets(outDir);
  const template = readFileSync(templatePath, "utf8");

  // Include worker code and configuration in the cache identity.
  const versionInput = renderServiceWorker({
    template,
    cacheName: `${CACHE_PREFIX}__BUILD_VERSION__`,
    precacheAssets
  });

  const version = computeCacheVersion(
    outDir,
    precacheAssets,
    versionInput
  );
  const cacheName = `${CACHE_PREFIX}${version}`;
  const rendered = renderServiceWorker({
    template,
    cacheName,
    cachePrefix: CACHE_PREFIX,
    precacheAssets,
    excludedPrefixes: EXCLUDED_ROUTE_PREFIXES
  });

  const outputPath = path.join(outDir, SW_FILENAME);
  writeFileSync(outputPath, rendered, "utf8");

  return {
    cacheName,
    version,
    precacheAssets,
    outputPath
  };
}

/**
 * Vite build-only plugin that stamps dist/sw.js with the actual generated asset manifest and cache hash.
 */
export function cropAdvisorSwPrecachePlugin(rootDir) {
  let outDir = path.resolve(rootDir, "dist");

  return {
    name: "cropadvisor-sw-precache",
    apply: "build",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const templatePath = path.resolve(rootDir, "public", SW_FILENAME);
      generatePrecachedServiceWorker(outDir, templatePath);
    }
  };
}
