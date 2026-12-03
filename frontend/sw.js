// Service worker «Голоса Горожанина»: оболочка сайта открывается и без сети.
// Сначала всегда сеть (после обновления сайта видна новая версия), кэш — только запасной вариант.
// Ответы API, загруженные фото и служебные страницы не кэшируются: данные всегда свежие.
// Уведомления на телефон (Web Push): сервер присылает зашифрованное сообщение, здесь оно показывается.
var CACHE = 'golos-shell-v1';
var SHELL = ['./', 'index.html', 'css/fonts.css', 'css/styles.css', 'manifest.webmanifest',
  'assets/logo-yakutsk.png', 'assets/icons/icon-192.png'];
var SKIP = /^\/(api|uploads|docs|redoc|openapi\.json|health)(\/|$)/;

self.addEventListener('install', function (event) {
  event.waitUntil(caches.open(CACHE).then(function (cache) { return cache.addAll(SHELL); }).catch(function () {}));
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (event) {
  var req = event.request;
  var url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin || SKIP.test(url.pathname) || /moderation\.html$/.test(url.pathname)) return;
  event.respondWith(fetch(req).then(function (res) {
    if (res.ok && res.type === 'basic') {
      var copy = res.clone();
      caches.open(CACHE).then(function (cache) { cache.put(req, copy); });
    }
    return res;
  }).catch(function () {
    return caches.match(req).then(function (hit) {
      return hit || (req.mode === 'navigate' ? caches.match('index.html') : Response.error());
    });
  }));
});

// — уведомления на телефон: {title, body, url, tag} от сервера (backend/app/push.py) —
self.addEventListener('push', function (event) {
  var data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = { body: event.data ? event.data.text() : '' }; }
  event.waitUntil(self.registration.showNotification(data.title || 'Голос Горожанина', {
    body: data.body || '',
    icon: 'assets/icons/icon-192.png',
    badge: 'assets/icons/icon-192.png',
    tag: data.tag || 'golos',
    data: { url: data.url || '/' }
  }));
});

// щелчок по уведомлению: открыть страницу идеи (в уже открытой вкладке сайта, если она есть)
self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  var url = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href;
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
    for (var i = 0; i < list.length; i++) {
      if (new URL(list[i].url).origin === self.location.origin && 'focus' in list[i]) {
        return list[i].navigate ? list[i].navigate(url).then(function (c) { return c && c.focus(); }) : list[i].focus();
      }
    }
    return self.clients.openWindow(url);
  }));
});
