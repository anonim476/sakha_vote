// Hash-роутер: #/ — главный экран из макета, экраны F.5–F.8 — в #view.
// Неизвестный маршрут ведёт на главную.
(function () {
  var ROUTES = [
    { re: /^\/?$/, name: 'home' },
    { re: /^\/ideas$/, name: 'ideas' },
    { re: /^\/login$/, name: 'login' },
    { re: /^\/votes$/, name: 'votes' },
    { re: /^\/vote\/([^/]+)$/, name: 'vote', args: ['id'] },
    { re: /^\/results$/, name: 'results' },
    { re: /^\/news$/, name: 'news' },
    { re: /^\/submit$/, name: 'submit' },
    { re: /^\/resubmit\/(\d+)$/, name: 'submit', args: ['id'] },
    { re: /^\/edit\/(\d+)$/, name: 'submit', args: ['id'] },
    { re: /^\/profile$/, name: 'login' },
    { re: /^\/before-after$/, name: 'beforeAfter' }
  ];

  var view = document.getElementById('view');
  var home = document.createElement('div');
  while (view.firstChild) home.appendChild(view.firstChild);

  var cleanup = null;
  var firstRender = true;

  function go(hash) {
    var target = String(hash || '#/');
    if (location.hash === target) render();
    else location.hash = target;
  }

  var menuBtn = document.getElementById('menu-btn');
  var nav = document.getElementById('main-nav');
  function setMenu(open) {
    if (!menuBtn || !nav) return;
    nav.classList.toggle('open', open);
    menuBtn.setAttribute('aria-expanded', String(open));
  }
  if (menuBtn) menuBtn.addEventListener('click', function () { setMenu(!nav.classList.contains('open')); });
  if (nav) nav.addEventListener('click', function (e) { if (e.target.closest('a')) setMenu(false); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && nav && nav.classList.contains('open')) { setMenu(false); menuBtn.focus(); }
  });

  // заголовок вкладки повторяет название раздела
  var TITLES = { ideas: 'nav.ideas', login: 'top.guest', votes: 'nav.votes', vote: 'nav.votes', results: 'nav.results',
    news: 'nav.news', submit: 'submit.title', beforeAfter: 'nav.beforeAfter' };
  var currentTitle = null;
  function updateTitle() {
    var site = UI.t('brand.title') + ' — Якутск';
    document.title = currentTitle ? UI.t(currentTitle) + ' — ' + site : site;
  }
  document.addEventListener('langchange', updateTitle);

  function updateNav(path) {
    var links = document.querySelectorAll('.nav a');
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute('href') || '';
      var p = href.replace(/^#/, '') || '/';
      var on = p === path;
      links[i].classList.toggle('cur', on);
      if (on) links[i].setAttribute('aria-current', 'page');
      else links[i].removeAttribute('aria-current');
    }
  }

  function render() {
    // ссылка «Перейти к содержимому» — не маршрут
    if (location.hash === '#main' && !firstRender) return;
    var raw = location.hash.replace(/^#/, '') || '/';
    var qi = raw.indexOf('?');
    var path = qi < 0 ? raw : raw.slice(0, qi);
    var params = new URLSearchParams(qi < 0 ? '' : raw.slice(qi + 1));

    var match = null;
    var args = {};
    for (var i = 0; i < ROUTES.length; i++) {
      var m = path.match(ROUTES[i].re);
      if (!m) continue;
      match = ROUTES[i];
      (ROUTES[i].args || []).forEach(function (name, idx) {
        args[name] = decodeURIComponent(m[idx + 1]);
      });
      break;
    }

    if (!match) {
      match = ROUTES[0];
      path = '/';
    }

    if (typeof cleanup === 'function') {
      try { cleanup(); } catch (e) {}
    }
    cleanup = null;

    view.innerHTML = '';
    if (match.name === 'home') {
      view.appendChild(home);
      cleanup = window.Home.mount(home);
    } else {
      var fn = window.Views && window.Views[match.name];
      if (!fn) {
        location.hash = '#/';
        return;
      }
      cleanup = fn(view, { params: params, args: args, path: path }) || null;
    }

    currentTitle = path === '/profile' ? 'nav.profile' : TITLES[match.name] || null;
    updateTitle();
    setMenu(false);

    UI.syncHeader();
    updateNav(match.name === 'home' ? '/' : path);
    window.scrollTo(0, 0);

    if (!firstRender) {
      var h = view.querySelector('h1') || document.getElementById('main');
      h.setAttribute('tabindex', '-1');
      try { h.focus({ preventScroll: true }); } catch (e) {}
    }
    firstRender = false;
  }

  window.Router = { go: go, render: render };
  window.addEventListener('hashchange', render);
  render();
  window.API.refresh().then(UI.syncHeader).catch(UI.syncHeader);
})();
