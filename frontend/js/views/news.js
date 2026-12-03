// Новости по округам: данные из js/news-data.js (window.NEWS_DATA), 15 округов из MOCK_DATA.
// Заголовки и тексты новостей — на русском и саха (news-data.js), подписи интерфейса — через словарь.
(function () {
  var Views = window.Views = window.Views || {};
  var News = window.News = {};

  var GROUPS = [
    { id: 'all', key: 'news.group.all' },
    { id: 'district.cities', key: 'news.group.cities', cls: 'g-cities' },
    { id: 'district.micro', key: 'news.group.micro', cls: 'g-micro' },
    { id: 'district.villages', key: 'news.group.villages', cls: 'g-villages' },
    { id: 'district.nasleg', key: 'news.group.nasleg', cls: 'g-nasleg' }
  ];

  function groups() { return (window.MOCK_DATA && window.MOCK_DATA.districts) || []; }
  News.districtIds = function () {
    var out = [];
    groups().forEach(function (g) { g.items.forEach(function (d) { out.push({ id: d.id, name: d.name, group: g.title }); }); });
    return out;
  };
  News.groupOf = function (id) {
    var i, list = News.districtIds();
    for (i = 0; i < list.length; i++) if (list[i].id === id) return list[i].group;
    return '';
  };
  function cls(group) {
    var i;
    for (i = 0; i < GROUPS.length; i++) if (GROUPS[i].id === group) return GROUPS[i].cls || '';
    return '';
  }
  function sortKey(d) { return d.length === 7 ? d + '-15' : d; }

  // Все новости одним списком, свежие сверху.
  News.all = function (districtId, group) {
    var data = window.NEWS_DATA || {}, out = [];
    News.districtIds().forEach(function (d) {
      if (districtId && districtId !== 'all' && d.id !== districtId) return;
      if (group && group !== 'all' && d.group !== group) return;
      (data[d.id] || []).forEach(function (n) { out.push({ districtId: d.id, group: d.group, n: n }); });
    });
    out.sort(function (a, b) { return sortKey(b.n.date) < sortKey(a.n.date) ? -1 : 1; });
    return out;
  };
  // заголовок и текст на языке интерфейса (перевод на саха лежит рядом: title_sah, text_sah)
  News.local = function (n, field) {
    var lang = window.App ? window.App.getLang() : 'ru';
    return (lang !== 'ru' && n[field + '_' + lang]) || n[field];
  };
  News.count = function (id) { return ((window.NEWS_DATA || {})[id] || []).length; };

  News.cardHtml = function (e) {
    var n = e.n, g = cls(e.group);
    return '<article class="ncard">' +
      '<img class="thumb" src="assets/news/' + (g.replace('g-', '') || 'cities') + '.svg" alt="" loading="lazy">' +
      '<div class="nhead ' + g + '"><span class="dn" data-i18n="dist.' + UI.esc(e.districtId) + '"></span>' +
        '<time datetime="' + UI.esc(n.date) + '">' + UI.esc(UI.formatDate(n.date)) + '</time></div>' +
      '<div class="nbody"><h3>' + UI.esc(News.local(n, 'title')) + '</h3><p>' + UI.esc(News.local(n, 'text')) + '</p>' +
        '<div class="nfoot"><span class="src"><span data-i18n="news.source"></span>: ' + UI.esc(n.source) + '</span>' +
          '<a href="' + UI.esc(n.url) + '" target="_blank" rel="noopener" data-i18n="news.read"></a></div>' +
      '</div></article>';
  };

  Views.news = function (view, ctx) {
    var state = { district: (ctx.params && ctx.params.get('district')) || 'all', group: 'all' };
    var ids = News.districtIds();
    if (!ids.some(function (d) { return d.id === state.district; })) state.district = 'all';
    if (state.district !== 'all') state.group = News.groupOf(state.district);

    var chips = GROUPS.map(function (g) {
      return '<button class="chip" type="button" data-group="' + g.id + '" aria-pressed="false" data-i18n="' + g.key + '"></button>';
    }).join('');
    var opts = '<option value="all" data-i18n="filter.allDistricts"></option>' + ids.map(function (d) {
      return '<option value="' + UI.esc(d.id) + '" data-i18n="dist.' + UI.esc(d.id) + '"></option>';
    }).join('');

    view.innerHTML = '<section class="sec"><div class="c">' +
      '<div class="sec-head"><h1 class="t" style="font-size:32px;margin:0" data-i18n="news.title"></h1>' +
        '<div class="fl"><label for="news-district" data-i18n="filter.district"></label><select class="sel" id="news-district">' + opts + '</select></div></div>' +
      '<p class="lead2" data-i18n="news.lead"></p>' +
      '<div class="gtabs" role="group" aria-label="">' + chips + '</div>' +
      '<p class="hint" id="news-count" role="status" style="margin-bottom:16px"></p>' +
      '<div class="ngrid" id="news-grid"></div>' +
      '<p class="hint note2" data-i18n="news.note"></p>' +
    '</div></section>';

    var sel = view.querySelector('#news-district');
    var grid = view.querySelector('#news-grid');
    var cnt = view.querySelector('#news-count');
    var btns = [].slice.call(view.querySelectorAll('.chip'));

    function draw() {
      var list = News.all(state.district, state.group);
      btns.forEach(function (b) {
        var on = b.getAttribute('data-group') === state.group;
        b.classList.toggle('on', on);
        b.setAttribute('aria-pressed', String(on));
      });
      sel.value = state.district;
      cnt.setAttribute('data-i18n', list.length ? 'news.count' : 'news.empty');
      cnt.setAttribute('data-i18n-params', JSON.stringify({ n: list.length }));
      grid.innerHTML = list.map(News.cardHtml).join('');
      UI.apply(view);
    }
    sel.addEventListener('change', function () {
      state.district = sel.value;
      if (state.district !== 'all') state.group = News.groupOf(state.district);
      draw();
    });
    btns.forEach(function (b) {
      b.addEventListener('click', function () {
        state.group = b.getAttribute('data-group');
        if (state.district !== 'all' && News.groupOf(state.district) !== state.group && state.group !== 'all') state.district = 'all';
        if (state.group === 'all') state.district = 'all';
        draw();
      });
    });
    draw();
  };
})();
