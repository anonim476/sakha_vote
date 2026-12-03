// Приложение на экране телефона (PWA), колокольчик уведомлений в шапке и уведомления на телефон (Web Push).
(function () {
  // — service worker: работает только по HTTPS или на localhost —
  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', function () { navigator.serviceWorker.register('sw.js').catch(function () {}); });
  }

  // — «Установить приложение» —
  var deferred = null;
  var standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  var ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  function syncInstall() {
    var btn = document.getElementById('install-app');
    var hint = document.getElementById('install-ios');
    if (btn) btn.hidden = standalone || !deferred;
    // в Safari на iPhone и iPad кнопки установки нет: только «Поделиться → На экран Домой»
    if (hint) hint.hidden = standalone || !ios;
  }
  window.addEventListener('beforeinstallprompt', function (e) { e.preventDefault(); deferred = e; syncInstall(); });
  window.addEventListener('appinstalled', function () { deferred = null; standalone = true; syncInstall(); });
  document.addEventListener('click', function (e) {
    if (!e.target.closest || !e.target.closest('#install-app') || !deferred) return;
    deferred.prompt();
    deferred.userChoice.then(function () { deferred = null; syncInstall(); });
  });

  // — уведомления на телефон: подписка браузера, ключ сервера, язык текста —
  var pushSupported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window && window.isSecureContext;
  function keyBytes(b64) {
    var raw = atob((b64 + '='.repeat((4 - b64.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/'));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function lang() { return window.App ? window.App.getLang() : 'ru'; }
  function current() {
    if (!pushSupported) return Promise.resolve(null);
    return navigator.serviceWorker.ready.then(function (reg) { return reg.pushManager.getSubscription(); });
  }
  window.Push = {
    supported: pushSupported,
    ios: ios, standalone: standalone,
    // 'unsupported' | 'off-server' | 'denied' | 'on' | 'off'
    state: function () {
      if (!pushSupported) return Promise.resolve('unsupported');
      return window.API.pushStatus().then(function (st) {
        if (!st.enabled) return 'off-server';
        if (Notification.permission === 'denied') return 'denied';
        return current().then(function (sub) {
          if (!sub) return 'off';
          // сервер мог забыть подписку (выход, другой житель на этом телефоне) — напоминаем ему
          return window.API.pushSubscribe(sub, lang()).then(function () { return 'on'; }, function () { return 'on'; });
        });
      }).catch(function () { return 'off-server'; });
    },
    enable: function () {
      return Notification.requestPermission().then(function (perm) {
        if (perm !== 'granted') return perm === 'denied' ? 'denied' : 'off';
        return Promise.all([window.API.pushStatus(), navigator.serviceWorker.ready]).then(function (r) {
          return r[1].pushManager.getSubscription().then(function (old) {
            return old || r[1].pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(r[0].public_key) });
          });
        }).then(function (sub) {
          // сервер не принял подписку — отменяем и в браузере, чтобы не было «включено» без доставки
          return window.API.pushSubscribe(sub, lang()).catch(function (err) { return sub.unsubscribe().then(function () { throw err; }); });
        }).then(function () { return 'on'; });
      });
    },
    disable: function () {
      return current().then(function (sub) {
        if (!sub) return 'off';
        var endpoint = sub.endpoint;
        return sub.unsubscribe().then(function () { return window.API.pushUnsubscribe(endpoint); }).then(function () { return 'off'; });
      });
    },
    // выход из аккаунта: сервер больше не шлёт уведомления прежнего жителя на это устройство
    forget: function (token) {
      current().then(function (sub) { if (sub) window.API.pushUnsubscribe(sub.endpoint, token); }).catch(function () {});
    }
  };
  // смена языка — уведомления приходят на новом языке
  document.addEventListener('langchange', function () {
    if (!pushSupported || !window.API || !window.API.isAuthed()) return;
    current().then(function (sub) { if (sub) window.API.pushSubscribe(sub, lang()).catch(function () {}); }).catch(function () {});
  });

  // — колокольчик: число новых уведомлений —
  var unread = 0;
  function paintBell() {
    var bell = document.getElementById('bell');
    if (!bell) return;
    var authed = window.API && window.API.isAuthed();
    bell.hidden = !authed;
    var badge = bell.querySelector('.bell-n');
    badge.textContent = unread > 99 ? '99+' : String(unread);
    badge.hidden = !unread;
    bell.setAttribute('aria-label', unread ? UI.t('bell.new', { n: unread }) : UI.t('bell.label'));
  }
  function refresh() {
    if (!window.API || !window.API.isAuthed() || document.hidden) { paintBell(); return; }
    window.API.notifications(0).then(function (res) { unread = res.unread; paintBell(); }).catch(paintBell);
  }
  window.Bell = { refresh: refresh, set: function (n) { unread = n; paintBell(); } };
  // после входа и выхода шапка перерисовывается — колокольчик вместе с ней
  var sync = UI.syncHeader;
  UI.syncHeader = function () { sync.apply(this, arguments); refresh(); };
  document.addEventListener('langchange', paintBell);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) refresh(); });
  window.addEventListener('hashchange', refresh);
  setInterval(refresh, 90000);
  document.addEventListener('DOMContentLoaded', function () { syncInstall(); refresh(); });
  if (document.readyState !== 'loading') { syncInstall(); refresh(); }
})();
