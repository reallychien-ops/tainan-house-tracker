// 外殼先用快取（秒開），資料檔一律先抓網路、失敗才用快取（離線也看得到上次的資料）
const CACHE = 'tainan-house-v11';
const SHELL = ['./', 'index.html', 'manifest.webmanifest', 'icons/icon-192.png',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  const isData = url.pathname.endsWith('.json');
  const isShell = url.origin === location.origin || url.hostname === 'unpkg.com';
  if (!isData && !isShell) return; // 地圖圖磚、圖層交給瀏覽器
  if (isData || e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; })
      .catch(() => caches.match(e.request, {ignoreSearch: true})));
  } else {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(r => {
      const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; })));
  }
});

// 推播（push_notify.py 送來 {title, body, url}）：點通知開 App 並帶 ?changes= 只列有變化的物件
self.addEventListener('push', e => {
  const d = e.data ? e.data.json() : {};
  e.waitUntil(self.registration.showNotification(d.title || '台南找房', {
    body: d.body || '', icon: 'icons/icon-192.png', badge: 'icons/badge-96.png', data: {url: d.url || './'}, tag: 'tainan-daily'}));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = e.notification.data.url;
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(cs => {
    const c = cs.find(x => x.url.startsWith(self.registration.scope));
    return c ? c.navigate(url).then(x => (x || c).focus()) : clients.openWindow(url);
  }));
});
