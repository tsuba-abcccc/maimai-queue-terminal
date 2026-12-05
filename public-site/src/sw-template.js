// The website's service worker (1.2.0, docs/plans/web-redesign-2026-12.md), written into sw.js at
// build time (vite.config.js) with the files of the build. It keeps the pages and their files so
// that the website opens without a network (the page then says 无法连接服务端 and refreshes when
// the connection is back); a new build waits until the page offers 网页端已更新 › 重新载入; and it
// shows the push notifications that the server sends (cloud-server/webpush.py).
const VERSION = '__VERSION__'
const PRECACHE = __PRECACHE__
const CACHE = `maimai-q-site-${VERSION}`
const SITE_CACHE_PREFIX = 'maimai-q-site-'

// Fetched past the browser's HTTP cache, so that the kept index.html is this build's.
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => (
    cache.addAll(PRECACHE.map((path) => new Request(path, { cache: 'reload' })))
  )))
})

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys()
    await Promise.all(keys
      .filter((key) => key.startsWith(SITE_CACHE_PREFIX) && key !== CACHE)
      .map((key) => caches.delete(key)))
    await self.clients.claim()
  })())
})

// 重新载入 of the page: the new version takes over, and the page loads again. A page asks which
// files this version keeps, to tell whether it already shows this version (pwa.js).
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting()
  if (event.data && event.data.type === 'PRECACHE' && event.ports[0]) event.ports[0].postMessage(PRECACHE)
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  // The data always comes from the server; so do the update packages.
  if (/^\/(api|terminal-updates|mobile-updates)\//.test(url.pathname)) return
  if (request.mode === 'navigate') {
    // The newest page when there is a network; the kept one when there is none.
    event.respondWith(fetch(request).catch(async () => (
      (await caches.match('/', { cacheName: CACHE })) || Response.error()
    )))
    return
  }
  if (PRECACHE.includes(url.pathname)) {
    event.respondWith(caches.match(url.pathname, { cacheName: CACHE }).then((hit) => hit || fetch(request)))
  }
})

// A notice of the player's registration (the payload of webpush.py): one notification per
// registration and kind, replaced by the next of the same kind; quiet ones without a sound.
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  const tag = data.registration_id && data.topic ? `${data.registration_id}:${data.topic}` : (data.notice_id || undefined)
  event.waitUntil(self.registration.showNotification(data.title || 'maimai Q', {
    body: data.body || '',
    tag,
    renotify: Boolean(tag) && data.quiet !== true,
    silent: data.quiet === true,
    icon: '/icons/icon-192.png',
    timestamp: Number(data.sent_at) || Date.now(),
    data: { url: data.url || '/' }
  }))
})

// A tap opens 我的排队, in the window of this site that is already open if there is one.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  let target
  try {
    target = new URL(event.notification.data?.url || '/', self.location.origin)
  } catch {
    target = new URL('/', self.location.origin)
  }
  if (target.origin !== self.location.origin) target = new URL('/', self.location.origin)
  target.hash = '#/mine'
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    for (const client of windows) {
      if (new URL(client.url).origin !== target.origin) continue
      await client.focus()
      if ('navigate' in client) await client.navigate(target.href)
      return
    }
    await self.clients.openWindow(target.href)
  })())
})
