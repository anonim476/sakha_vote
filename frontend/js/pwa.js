// Приложение на экране телефона (PWA) и колокольчик уведомлений в шапке.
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
