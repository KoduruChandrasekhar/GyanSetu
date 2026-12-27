// Lab mode: after one visit, practice and challenges work without internet.
const PYTHON = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
const APP = 'truegrasp-app-1', LIBS = 'truegrasp-libs-314.0.8';
const SHELL = ['/', '/css/app.css', '/engine.py', '/icon.svg', '/manifest.webmanifest', '/js/main.js', '/js/core.js', '/js/i18n.js', '/js/viva.js', '/js/pages.js', '/js/school.js', '/js/worker.js'];
const RUNTIME = ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json'].map((f) => PYTHON + f);

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    await (await caches.open(APP)).addAll(SHELL);
    await (await caches.open(LIBS)).addAll(RUNTIME);
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) if (![APP, LIBS].includes(name)) await caches.delete(name);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const { request } = event, url = new URL(request.url);
  if (request.method !== 'GET' || url.pathname.startsWith('/api/')) return;
  const fixed = url.href.startsWith(PYTHON) || url.hostname === 'fonts.gstatic.com';
  if (fixed) event.respondWith(cacheFirst(request));
  else if (url.origin === location.origin || url.hostname === 'fonts.googleapis.com') event.respondWith(networkFirst(request));
});
async function cacheFirst(request) {
  const cache = await caches.open(LIBS), hit = await cache.match(request.url);
  if (hit) return hit;
  const response = await fetch(request);
  if (response.ok) cache.put(request.url, response.clone());
  return response;
}
async function networkFirst(request) {
  const cache = await caches.open(APP);
  try {
    const response = await fetch(request);
    if (response.ok) cache.put(request.url, response.clone());
    return response;
  } catch (error) {
    const hit = await cache.match(request.url) ?? (request.mode === 'navigate' ? await cache.match('/') : undefined);
    if (hit) return hit;
    throw error;
  }
}
