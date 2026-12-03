// F.6 — лента инициатив: карточки с API, фильтры по округу и статусу, поддержка идеи.
(function () {
  var Views = window.Views = window.Views || {};

  var STATUSES = ['all', 'moderation', 'support', 'voting', 'work', 'done'];
  var BADGE = { draft: 'b-gray', revision: 'b-late', moderation: 'b-gray', rejected: 'b-gray', support: 'b-info', ready: 'b-gold', voting: 'b-gold', work: 'b-work', done: 'b-ok' };
  var LABEL = {
    draft: 'status.draft',
    revision: 'status.revision',
    moderation: 'status.moderation',
    support: 'status.support',
    voting: 'status.voting',
    ready: 'status.ready',
    rejected: 'status.rejected',
    work: 'status.work',
    done: 'status.done'
  };

  // options.embedded — лента внутри главной (заголовок h2); options.onLoad(список)
  Views.ideas = function (view, options) {
    var embedded = !!(options && options.embedded);
    // на главной — несколько свежих идей без фильтров и ссылка на весь список
    var limit = (options && options.limit) || 0;
    var title = embedded ? 'h2' : 'h1';
    var state = { district: 'all', topic: 'all', status: 'all', ideas: [], groups: [], mode: 'list' };
    try { if (!limit && sessionStorage.getItem('golos.ideas.view') === 'map') state.mode = 'map'; } catch (e) {}

    function tabsHtml() {
      return STATUSES.map(function (s) {
        var on = s === 'all';
        return '<button class="tab' + (on ? ' on' : '') + '" type="button" aria-pressed="' + on + '" ' +
          'data-filter="' + s + '" ' + UI.i18n(s === 'all' ? 'tab.all' : LABEL[s]) + '></button>';
      }).join('');
    }

    view.innerHTML = '<section class="feed' + (limit ? ' sec' : '') + '"><div class="c">' +
        '<div class="feed-head">' +
          '<' + title + ' style="font-size:32px" ' + UI.i18n('ideas.title') + '></' + title + '>' +
          '<div class="row">' + (limit ? '<a class="btn s" href="#/ideas" id="feed-all" ' + UI.i18n('ideas.all') + '></a>' : '') +
            '<a class="btn p" href="#/submit" ' + UI.i18n('hero.propose') + '></a></div>' +
        '</div>' +
        (limit ? '' : '<div class="feed-filters"><div class="fl"><label for="feed-search" ' + UI.i18n('design.search') + '></label><input type="search" class="inp" id="feed-search"></div>' +
          '<div class="fl"><label for="feed-district" ' + UI.i18n('filter.district') + '></label><select class="sel" id="feed-district"></select></div>' +
          '<div class="fl"><label for="feed-topic" ' + UI.i18n('filter.topic') + '></label><select class="sel" id="feed-topic">' +
            ['all'].concat(window.API.topics).map(function (t) {
              return '<option value="' + t + '" ' + UI.i18n(t === 'all' ? 'filter.allTopics' : 'topic.' + t) + '></option>';
            }).join('') + '</select></div></div>') +
        (limit ? '' : '<div class="tabs" role="group" ' + UI.i18nAria('filter.status') + '>' + tabsHtml() + '</div>') +
        (limit ? '' : '<div class="view-switch" role="group" ' + UI.i18nAria('map.view') + '>' +
          '<button type="button" data-mode="list" ' + UI.i18n('map.list') + '></button>' +
          '<button type="button" data-mode="map" ' + UI.i18n('map.scheme') + '></button></div>') +
        '<div id="feed-state" class="hint" role="status" style="margin:16px 0"><span ' + UI.i18n('common.loading') + '></span></div>' +
        '<p class="mt-note" id="feed-mt" hidden><span ' + UI.i18n('mt.feed') + '></span></p>' +
        '<div class="grid3" id="feed-grid"></div>' +
        '<div class="dmap" id="feed-map" hidden></div>' +
      '</div></section>';
    UI.apply(view);

    var grid = view.querySelector('#feed-grid');
    var stateEl = view.querySelector('#feed-state');
    var sel = view.querySelector('#feed-district');
    var tabs = [].slice.call(view.querySelectorAll('.tab'));

    function byId(id) {
      var i;
      for (i = 0; i < state.ideas.length; i++) if (state.ideas[i].id === id) return state.ideas[i];
      return null;
    }

    // в списке — только главное; подробности, поддержка и история — в полной карточке (#/idea/<id>)
    function cardHtml(idea) {
      var foot = '';
      if (idea.status === 'support') {
        var params = { n: idea.support.current, max: idea.support.max };
        var pct = Math.min(100, UI.percent(idea.support.current, idea.support.max));
        foot = '<div class="foot"><div class="pb" role="img" ' + UI.i18nAria('idea.supportAria', params) + '><div style="width:' + pct + '%"></div></div>' +
          '<span class="mut t-sm" ' + UI.i18n(idea.supported ? 'support.done' : 'idea.supportCount', params) + '></span></div>';
      } else if (idea.status === 'voting') {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.pollOpen') + '></span></div>';
      }
      var cover = idea.photos && idea.photos.length ? idea.photos[0] : 'assets/topics/' + (idea.topic || 'other') + '.svg';
      return '<a class="card idea idea-link" href="#/idea/' + idea.id + '" data-card="' + idea.id + '">' +
          '<img class="thumb" src="' + UI.esc(cover) + '" alt="" loading="lazy">' +
          '<div class="badges"><span class="badge ' + (BADGE[idea.status] || 'b-gray') + '" ' +
            UI.i18n(LABEL[idea.status] || 'status.moderation') + '></span></div>' +
          '<h3 data-title>' + UI.esc(idea.title) + '</h3>' +
          '<p class="mut t-sm">' + UI.esc(UI.districtName(idea.districtId)) + ' · ' + UI.esc(UI.formatDate(idea.date)) + '</p>' +
          foot +
        '</a>';
    }

    // Схема округов: плитки по группам (город, микрорайоны, сёла, наслеги) с числом идей и разбивкой по этапам.
    // Без внешних карт и выдуманных координат — это схема, а не карта в масштабе.
    var MAP_STAGES = ['support', 'voting', 'work', 'done'];
    function mapHtml(visible) {
      var per = {};
      visible.forEach(function (i) {
        var d = per[i.districtId] || (per[i.districtId] = { total: 0 });
        d.total++;
        d[i.status] = (d[i.status] || 0) + 1;
      });
      var max = 0;
      Object.keys(per).forEach(function (k) { max = Math.max(max, per[k].total); });
      return '<p class="hint" ' + UI.i18n('map.note') + '></p>' + state.groups.filter(function (g) { return g.items && g.items.length; }).map(function (g) {
        return '<section class="dmap-group"><h2 class="dmap-title" ' + UI.i18n(g.title) + '></h2><div class="dmap-grid">' + g.items.map(function (d) {
          var c = per[d.id] || { total: 0 };
          var heat = c.total ? Math.max(1, Math.ceil(c.total * 4 / max)) : 0;
          var stages = MAP_STAGES.filter(function (st) { return c[st]; }).map(function (st) {
            return '<span class="dmap-st"><i class="dot ' + BADGE[st] + '"></i>' + UI.esc(UI.t(LABEL[st])) + ': ' + c[st] + '</span>';
          }).join('');
          return '<button type="button" class="dmap-tile h' + heat + '" data-district="' + UI.esc(d.id) + '">' +
            '<b>' + UI.esc(UI.districtName(d.id)) + '</b>' +
            '<span class="dmap-n" ' + UI.i18n('map.count', { n: c.total }) + '></span>' +
            (stages ? '<span class="dmap-sts">' + stages + '</span>' : '') + '</button>';
        }).join('') + '</div></section>';
      }).join('');
    }

    function renderGrid() {
      var search = view.querySelector('#feed-search');
      var q = search ? search.value.trim().toLocaleLowerCase() : '';
      var visible = state.ideas.filter(function(i){return !q || (i.title + ' ' + (i.description || '')).toLocaleLowerCase().includes(q);});
      var mapBox = view.querySelector('#feed-map');
      if (state.mode === 'map') {
        grid.innerHTML = '';
        stateEl.hidden = true;
        mapBox.hidden = false;
        mapBox.innerHTML = mapHtml(visible);
        UI.apply(mapBox);
        return;
      }
      if (mapBox) mapBox.hidden = true;
      var shown = limit ? visible.slice(0, limit) : visible;
      grid.innerHTML = shown.map(cardHtml).join('');
      translateTitles(shown);
      UI.apply(grid);
      if (visible.length) {
        stateEl.hidden = true;
      } else {
        stateEl.hidden = false;
        stateEl.innerHTML = '<span ' + UI.i18n('feed.empty') + '></span>';
        UI.apply(stateEl);
      }
    }

    // названия карточек на языке интерфейса (машинный перевод, если включён на сервере)
    var mtNote = view.querySelector('#feed-mt');
    var mtRun = 0;
    function translateTitles(list, single) {
      var run = single ? mtRun : ++mtRun;
      if (mtNote && !single) mtNote.hidden = true;
      var lang = window.App ? window.App.getLang() : 'ru';
      window.API.translateIdeas(list, lang).then(function (map) {
        if (run !== mtRun) return;
        var any = false;
        list.forEach(function (idea) {
          var t = map[idea.id];
          if (!t || !t.translated) return;
          var h = grid.querySelector('[data-card="' + idea.id + '"] [data-title]');
          if (h) { h.textContent = t.title; h.lang = lang; any = true; }
        });
        if (mtNote && any) mtNote.hidden = false;
      });
    }

    function replaceCard(idea) {
      if (!idea) return;
      var node = grid.querySelector('[data-card="' + idea.id + '"]');
      if (!node) return;
      var box = UI.el(cardHtml(idea));
      node.parentNode.replaceChild(box, node);
      UI.apply(box);
      translateTitles([idea], true);
    }

    function renderError() {
      stateEl.hidden = false;
      stateEl.innerHTML = '<div class="alert err" role="alert" style="flex-wrap:wrap">' +
          '<span>' + UI.esc(UI.t('common.error')) + '</span>' +
          '<button class="btn s" type="button" id="feed-retry" ' + UI.i18n('common.retry') + '></button>' +
        '</div>';
      UI.apply(stateEl);
      var retry = stateEl.querySelector('#feed-retry');
      if (retry) retry.addEventListener('click', load);
    }

    function load() {
      stateEl.hidden = false;
      stateEl.innerHTML = '<span ' + UI.i18n('common.loading') + '></span>';
      UI.apply(stateEl);
      grid.innerHTML = '';
      var mapBox = view.querySelector('#feed-map');
      if (mapBox) mapBox.hidden = true;
      if (mtNote) mtNote.hidden = true;
      // на схеме — все округа сразу, фильтр по округу не применяется
      window.API.ideas({ district: state.mode === 'map' ? 'all' : state.district, status: state.status, topic: state.topic }).then(function (list) {
        state.ideas = list || [];
        if (options && options.onLoad && state.status === 'all' && state.district === 'all' && state.topic === 'all') options.onLoad(state.ideas);
        renderGrid();
      }).catch(function () {
        renderError();
      });
    }

    function support(btn) {
      var id = Number(btn.getAttribute('data-support'));
      if (!window.API.isAuthed()) {
        Router.go('#/login?next=' + encodeURIComponent('#/ideas'));
        return;
      }
      btn.disabled = true;
      window.API.support(id).then(function (res) {
        var idea = byId(id);
        // сервер мог перевести идею в следующий статус — берём свежую карточку целиком
        if (idea && res) { state.ideas[state.ideas.indexOf(idea)] = res; replaceCard(res); }
      }).catch(function (err) {
        btn.disabled = false;
        if (err.status === 401) {
          window.API.logout();
          UI.syncHeader();
          Router.go('#/login?next=' + encodeURIComponent('#/ideas'));
          return;
        }
        if (err.status === 403) {
          var foreign = byId(id);
          if (foreign) { foreign.canSupport = false; replaceCard(foreign); }
          return;
        }
        if (err.status === 409) {
          UI.modal({
            title: UI.t('support.dup.title'),
            text: UI.t('support.dup.text'),
            actions: [{ label: UI.t('dup.close'), primary: true }]
          });
          return;
        }
        UI.modal({
          title: UI.t('common.error'),
          text: (err && err.message) || '',
          actions: [{ label: UI.t('dup.close'), primary: true }]
        });
      });
    }

    tabs.forEach(function (tab) {
      tab.addEventListener('click', function () {
        state.status = tab.getAttribute('data-filter');
        tabs.forEach(function (t) {
          var on = t === tab;
          t.classList.toggle('on', on);
          t.setAttribute('aria-pressed', String(on));
        });
        load();
      });
    });

    function setMode(mode) {
      state.mode = mode;
      try { sessionStorage.setItem('golos.ideas.view', mode); } catch (e) {}
      [].forEach.call(view.querySelectorAll('[data-mode]'), function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-mode') === mode)); });
      // на схеме выбор округа не нужен: округ выбирается щелчком по плитке
      if (sel) sel.closest('.fl').hidden = mode === 'map';
    }
    setMode(state.mode);
    [].forEach.call(view.querySelectorAll('[data-mode]'), function (b) {
      b.addEventListener('click', function () {
        if (b.getAttribute('data-mode') === state.mode) return;
        setMode(b.getAttribute('data-mode'));
        load();
      });
    });
    var mapEl = view.querySelector('#feed-map');
    if (mapEl) mapEl.addEventListener('click', function (e) {
      var tile = e.target.closest('[data-district]');
      if (!tile) return;
      state.district = tile.getAttribute('data-district');
      if (sel) sel.value = state.district;
      setMode('list');
      load();
      grid.scrollIntoView({ block: 'start' });
    });

    if (sel) sel.addEventListener('change', function () {
      state.district = sel.value;
      load();
    });

    var search = view.querySelector('#feed-search');
    if (search) search.addEventListener('input', renderGrid);
    var topicSel = view.querySelector('#feed-topic');
    if (topicSel) topicSel.addEventListener('change', function () {
      state.topic = topicSel.value;
      load();
    });

    grid.addEventListener('click', function (e) {
      var undo = e.target.closest ? e.target.closest('[data-unsupport]') : null;
      if (undo) {
        undo.disabled = true;
        window.API.cancelSupport(Number(undo.getAttribute('data-unsupport'))).then(load).catch(function () { undo.disabled = false; });
        return;
      }
      var now = e.target.closest ? e.target.closest('[data-send]') : null;
      if (now) {
        now.disabled = true;
        window.API.sendIdea(Number(now.getAttribute('data-send'))).then(function () { UI.sentNotice(); load(); }).catch(function () { now.disabled = false; });
        return;
      }
      var btn = e.target.closest ? e.target.closest('[data-support]') : null;
      if (btn) support(btn);
    });

    function fillDistricts() {
      if (!sel) return;
      var html = '<option value="all" ' + UI.i18n('filter.allDistricts') + '></option>';
      state.groups.forEach(function (g) {
        html += '<optgroup label="' + UI.esc(g.title ? UI.t(g.title) : '') + '">' +
          (g.items || []).map(function (d) {
            return '<option value="' + UI.esc(d.id) + '">' + UI.esc(UI.districtName(d.id)) + '</option>';
          }).join('') + '</optgroup>';
      });
      sel.innerHTML = html;
      sel.value = state.district;
      UI.apply(sel);
    }

    var onLang = function () {
      fillDistricts();
      if (state.ideas.length) renderGrid();
    };
    document.addEventListener('langchange', onLang);

    load();
    window.API.districts().then(function (res) {
      state.groups = (res && res.groups) || res || [];
      UI.setDistricts(state.groups);
      fillDistricts();
      if (state.ideas.length) renderGrid();
    }).catch(function () {});

    return function cleanup() {
      document.removeEventListener('langchange', onLang);
    };
  };
})();
