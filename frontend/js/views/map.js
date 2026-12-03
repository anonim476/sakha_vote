// «Карта»: границы 15 территорий Якутска и идеи жителей, у которых автор указал место.
// #/map?idea=<id> — открыть карту на месте идеи; #/map?district=<код> — показать территорию.
(function () {
  var Views = window.Views = window.Views || {};
  var STAGES = ['moderation', 'support', 'voting', 'work', 'done'];
  var LABEL = { moderation: 'status.moderation', support: 'status.support', ready: 'status.ready', voting: 'status.voting', work: 'status.work', done: 'status.done' };

  Views.map = function (view, ctx) {
    var focusIdea = Number(ctx.params && ctx.params.get('idea')) || null;
    var focusDistrict = (ctx.params && ctx.params.get('district')) || null;
    var alive = true;
    var state = { status: 'all' };

    view.innerHTML = '<section class="map-page" style="padding:40px 0 64px"><div class="c">' +
        '<div class="sec-head"><div><h1 style="font-size:32px;margin:0" ' + UI.i18n('map.title') + '></h1>' +
          '<p class="mut" style="margin:8px 0 0" ' + UI.i18n('map.lead') + '></p></div>' +
          '<a class="btn p" href="#/submit" ' + UI.i18n('hero.propose') + '></a></div>' +
        '<div class="tabs map-filter" role="group" ' + UI.i18nAria('filter.status') + '>' +
          ['all'].concat(STAGES).map(function (s) {
            return '<button class="tab' + (s === 'all' ? ' on' : '') + '" type="button" aria-pressed="' + (s === 'all') + '" data-st="' + s + '">' +
              (s === 'all' ? '' : '<i class="map-dot" style="background:' + Geo.STATUS_COLOR[s] + '"></i>') +
              '<span ' + UI.i18n(s === 'all' ? 'tab.all' : LABEL[s]) + '></span></button>';
          }).join('') + '</div>' +
        '<p class="hint" id="map-count" role="status"></p>' +
        '<div class="map-frame"><div id="map-box" class="map-box" role="region" ' + UI.i18nAria('map.frame') + '></div></div>' +
        '<div class="map-legend">' +
          '<span><i class="lg-line"></i><span ' + UI.i18n('map.legendBorder') + '></span></span>' +
          '<span><i class="lg-line dashed"></i><span ' + UI.i18n('map.legendApprox') + '></span></span>' +
        '</div>' +
        '<p class="hint" ' + UI.i18n('map.sourceNote') + '></p>' +
        '<p class="hint"><a href="https://2gis.ru/yakutsk" target="_blank" rel="noopener" ' + UI.i18n('map.open') + '></a></p>' +
      '</div></section>';
    UI.apply(view);

    var box = view.querySelector('#map-box');
    var count = view.querySelector('#map-count');
    var ctxMap = null, markers = [], ideas = [];

    function popupHtml(i, title) {
      return '<div class="map-pop"><span class="badge" style="background:' + Geo.STATUS_COLOR[i.status] + ';color:#fff">' + UI.esc(UI.t(LABEL[i.status] || 'status.moderation')) + '</span>' +
        '<b>' + UI.esc(title || i.title) + '</b>' +
        '<span class="hint">' + UI.esc(UI.districtName(i.districtId)) + '</span>' +
        '<a href="#/idea/' + i.id + '">' + UI.esc(UI.t('map.openIdea')) + '</a></div>';
    }

    function draw() {
      if (!ctxMap) return;
      var L = ctxMap.L;
      markers.forEach(function (m) { m.remove(); });
      markers = [];
      var placed = ideas.filter(function (i) { return i.lat != null && i.lon != null; });
      var shown = placed.filter(function (i) {
        var st = i.status === 'ready' ? 'voting' : i.status;
        return state.status === 'all' || st === state.status;
      });
      shown.forEach(function (i) {
        var m = L.circleMarker([i.lat, i.lon], { radius: 9, color: '#fff', weight: 2, fillColor: Geo.STATUS_COLOR[i.status] || '#6B7280', fillOpacity: 0.95 })
          .bindPopup(function () { return popupHtml(i, i.titleTr); })
          .bindTooltip(function () { return UI.esc(i.titleTr || i.title); }, { direction: 'top', offset: [0, -8] })
          .addTo(ctxMap.map);
        m._ideaId = i.id;
        markers.push(m);
      });
      count.setAttribute('data-i18n', 'map.count');
      count.setAttribute('data-i18n-params', JSON.stringify({ n: shown.length, total: ideas.length }));
      UI.apply(count);
      return shown;
    }

    view.querySelector('.map-filter').addEventListener('click', function (e) {
      var b = e.target.closest('[data-st]');
      if (!b) return;
      state.status = b.getAttribute('data-st');
      [].forEach.call(view.querySelectorAll('[data-st]'), function (t) { var on = t === b; t.classList.toggle('on', on); t.setAttribute('aria-pressed', String(on)); });
      draw();
    });

    Promise.all([
      Geo.map(box, { interactiveBorders: true, zoom: 11, onBorderClick: function (code, e) {
        var n = ideas.filter(function (i) { return i.districtId === code; }).length;
        ctxMap.L.popup().setLatLng(e.latlng).setContent('<div class="map-pop"><b>' + UI.esc(UI.districtName(code)) + '</b>' +
          '<span class="hint">' + UI.esc(UI.t('map.ideasIn', { n: n })) + '</span>' +
          '<a href="#/ideas?district=' + encodeURIComponent(code) + '">' + UI.esc(UI.t('map.toIdeas')) + '</a></div>').openOn(ctxMap.map);
      } }),
      window.API.districts().then(function (res) { UI.setDistricts(res.groups); return window.API.ideas({}); })
    ]).then(function (r) {
      if (!alive) { r[0].map.remove(); return; }
      ctxMap = r[0];
      ideas = r[1] || [];
      draw();
      // на саха — машинный перевод названий во всплывающих подсказках
      var lang = window.App ? window.App.getLang() : 'ru';
      if (lang !== 'ru') window.API.translateIdeas(ideas, lang).then(function (map) {
        ideas.forEach(function (i) { var t = map[i.id]; if (t && t.translated) i.titleTr = t.title; });
      });
      var target = focusIdea && ideas.filter(function (i) { return i.id === focusIdea && i.lat != null; })[0];
      if (target) {
        ctxMap.map.setView([target.lat, target.lon], 15);
        markers.forEach(function (m) { if (m._ideaId === target.id) m.openPopup(); });
      } else if (focusDistrict && ctxMap.borders) {
        ctxMap.borders.eachLayer(function (l) { if (l.feature.properties.id === focusDistrict) ctxMap.map.fitBounds(l.getBounds(), { padding: [20, 20] }); });
      } else if (ctxMap.borders) {
        // по умолчанию — восемь городских округов крупно, пригороды видны при отдалении
        var city = null;
        ctxMap.borders.eachLayer(function (l) {
          if (['markha', 'kangalassy'].indexOf(l.feature.properties.id) < 0 && !l.feature.properties.approx) city = city ? city.extend(l.getBounds()) : l.getBounds();
        });
        if (city) ctxMap.map.fitBounds(city, { padding: [10, 10] });
      }
    }).catch(function () {
      if (!alive) return;
      box.innerHTML = '<div class="alert err" role="alert" style="margin:16px"><span ' + UI.i18n('common.error') + '></span></div>';
      UI.apply(box);
    });

    return function () {
      alive = false;
      if (ctxMap) ctxMap.map.remove();
    };
  };
})();
