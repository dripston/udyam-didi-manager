// Udyam Didi offline support.
// The page itself (index.html): network first, so a new build is picked up at once.
// Built files (/app/assets/*, hashed names) and pictures: cache first.
// Data (GET /api): network first, the last good answer when offline, so she can still see today's work.
// Actions (POST) are never cached or queued: a button that needs the server says so when offline.
const VERSION = 'didi-v3'
const SHELL = ['/app/', '/app/index.html', '/app/manifest.webmanifest', '/app/favicon.png']

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()))
})
self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== location.origin) return
  if (url.pathname.endsWith('.apk')) return            // the app download always comes from the network
  if (url.pathname.startsWith('/api/')) {
    if (url.pathname.endsWith('/tts')) return
    e.respondWith(fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(req, copy)) }
      return r
    }).catch(() => caches.match(req).then((r) => r || new Response('{"detail":"offline"}', { status: 503, headers: { 'Content-Type': 'application/json' } }))))
    return
  }
  const isPage = req.mode === 'navigate' || url.pathname === '/app/' || url.pathname.endsWith('.html')
    || url.pathname.endsWith('.webmanifest') || url.pathname.endsWith('/sw.js')
  if (isPage && url.pathname.startsWith('/app/')) {
    e.respondWith(fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(req, copy)) }
      return r
    }).catch(() => caches.match(req).then((r) => r || caches.match('/app/index.html'))))
    return
  }
  if (url.pathname.startsWith('/app/')) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(req, copy)) }
      return r
    }).catch(() => (req.mode === 'navigate' ? caches.match('/app/index.html') : undefined))))
  }
})
