// Hash-роутер: #/ — главный экран из макета, экраны F.5–F.8 — в #view.
// Неизвестный маршрут ведёт на главную.
(function () {
  var ROUTES = [
    { re: /^\/?$/, name: 'home' },
    { re: /^\/ideas$/, name: 'ideas' },
    { re: /^\/idea\/(\d+)$/, name: 'idea', args: ['id'] },
    { re: /^\/login$/, name: 'login' },
    { re: /^\/votes$/, name: 'votes' },
    { re: /^\/vote\/([^/]+)$/, name: 'vote', args: ['id'] },
    { re: /^\/results$/, name: 'results' },
    { re: /^\/news$/, name: 'news' },
    { re: /^\/map$/, name: 'map' },
    { re: /^\/submit$/, name: 'submit' },
    { re: /^\/resubmit\/(\d+)$/, name: 'submit', args: ['id'] },
    { re: /^\/edit\/(\d+)$/, name: 'submit', args: ['id'] },
    { re: /^\/profile$/, name: 'login' },
    { re: /^\/before-after$/, name: 'beforeAfter' },
    { re: /^\/privacy$/, name: 'privacy' },
    { re: /^\/notifications$/, name: 'notifications' }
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
  var shade = document.getElementById('menu-shade');
  var closeBtn = document.getElementById('menu-close');
  var mobile = window.matchMedia('(max-width:800px)');
  var blocked = [];
  function setMenu(open, restore) {
    if (!menuBtn || !nav) return;
    open = !!open && mobile.matches;
    var wasOpen = nav.classList.contains('open');
    nav.classList.toggle('open', open);
    menuBtn.setAttribute('aria-expanded', String(open));
    if (shade) shade.hidden = !open;
    document.body.classList.toggle('drawer-open', open);
    if (open && !wasOpen) {
      blocked = Array.from(document.querySelectorAll('body > header, body > main, body > footer, body > .skip, #a11y-panel, #menu-btn')).filter(function(el){return !el.inert;});
      blocked.forEach(function(el){el.inert=true;});
      nav.setAttribute('role','dialog'); nav.setAttribute('aria-modal','true');
      if(closeBtn) closeBtn.focus();
    } else if (!open) {
      blocked.forEach(function(el){el.inert=false;}); blocked=[];
      nav.removeAttribute('role'); nav.removeAttribute('aria-modal');
      if(wasOpen && restore && mobile.matches) menuBtn.focus();
    }
  }
  if (menuBtn) menuBtn.addEventListener('click', function () { setMenu(!nav.classList.contains('open'),true); });
  if (closeBtn) closeBtn.addEventListener('click',function(){setMenu(false,true);});
  if (shade) shade.addEventListener('click',function(){setMenu(false,true);});
  if (nav) nav.addEventListener('click', function (e) { if (e.target.closest('a')) setMenu(false,true); });
  mobile.addEventListener('change',function(){setMenu(false);});
  document.addEventListener('keydown', function (e) {
    if (!nav || !nav.classList.contains('open')) return;
    if(e.key==='Escape'){e.preventDefault();setMenu(false,true);}
    if(e.key==='Tab'){
      var items=Array.from(nav.querySelectorAll('button,a[href]')).filter(function(el){return el.getClientRects().length;});
      if(!items.length)return;
      if(e.shiftKey && document.activeElement===items[0]){e.preventDefault();items[items.length-1].focus();}
      else if(!e.shiftKey && document.activeElement===items[items.length-1]){e.preventDefault();items[0].focus();}
    }
  });
  var start=null;
  document.addEventListener('touchstart',function(e){
    if(!mobile.matches || e.touches.length!==1){start=null;return;}
    var t=e.touches[0], opened=nav.classList.contains('open');
    start=(opened || t.clientX>=window.innerWidth-28) ? {x:t.clientX,y:t.clientY,opened:opened}:null;
  },{passive:true});
  document.addEventListener('touchcancel',function(){start=null;},{passive:true});
  document.addEventListener('touchend',function(e){
    if(!start)return;var t=e.changedTouches[0],dx=t.clientX-start.x,dy=t.clientY-start.y;
    if(Math.abs(dx)>70 && Math.abs(dx)>Math.abs(dy)*1.6){if(!start.opened && dx<0)setMenu(true);else if(start.opened && dx>0)setMenu(false,true);}
    start=null;
  },{passive:true});

  // заголовок вкладки повторяет название раздела
  var TITLES = { idea: 'nav.ideas', ideas: 'nav.ideas', login: 'top.guest', votes: 'nav.votes', vote: 'nav.votes', results: 'nav.results',
    news: 'nav.news', map: 'nav.map', submit: 'submit.title', beforeAfter: 'nav.beforeAfter', privacy: 'privacy.title', notifications: 'note.title' };
  var currentTitle = null;
  function updateTitle() {
    var site = UI.t('brand.title') + ' — ' + UI.t('brand.city');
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

  // экраны без своего обработчика смены языка перерисовываются целиком: даты и подписи из JS тоже переводятся
  var RELANG = { map: 1, news: 1, votes: 1, vote: 1, results: 1, beforeAfter: 1, privacy: 1, notifications: 1 };
  var currentName = null;
  document.addEventListener('langchange', function () {
    if (!RELANG[currentName]) return;
    var y = window.scrollY;
    render(true);
    window.scrollTo(0, y);
  });

  function render(soft) {
    soft = soft === true;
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

    // новый контейнер на каждый экран: обработчики прошлого экрана (view.addEventListener) не копятся,
    // иначе один щелчок «Поддержать» уходил двумя запросами и второй отвечал «вы уже поддержали»
    var fresh = view.cloneNode(false);
    view.parentNode.replaceChild(fresh, view);
    view = fresh;
    view.dataset.page = path === '/profile' ? 'profile' : match.name;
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

    currentName = match.name;
    currentTitle = path === '/profile' ? 'nav.profile' : TITLES[match.name] || null;
    updateTitle();
    setMenu(false);

    UI.syncHeader();
    updateNav(match.name === 'home' ? '/' : path);
    if (!soft) window.scrollTo(0, 0);

    if (!firstRender && !soft) {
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
