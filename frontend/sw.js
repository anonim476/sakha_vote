// Service worker «Голоса Горожанина»: оболочка сайта открывается и без сети.
// Сначала всегда сеть (после обновления сайта видна новая версия), кэш — только запасной вариант.
// Ответы API, загруженные фото и служебные страницы не кэшируются: данные всегда свежие.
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
