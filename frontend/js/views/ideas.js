// F.6 — лента инициатив: карточки с API, фильтры по округу и статусу, поддержка идеи.
(function () {
  var Views = window.Views = window.Views || {};

  var STATUSES = ['all', 'moderation', 'support', 'voting', 'work', 'done'];
  var BADGE = { moderation: 'b-gray', rejected: 'b-gray', support: 'b-info', ready: 'b-gold', voting: 'b-gold', work: 'b-work', done: 'b-ok' };
  var LABEL = {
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
    var state = { district: 'all', topic: 'all', status: 'all', ideas: [], groups: [] };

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
        (limit ? '' : '<div class="feed-filters">' +
          '<div class="fl"><label for="feed-district" ' + UI.i18n('filter.district') + '></label><select class="sel" id="feed-district"></select></div>' +
          '<div class="fl"><label for="feed-topic" ' + UI.i18n('filter.topic') + '></label><select class="sel" id="feed-topic">' +
            ['all'].concat(window.API.topics).map(function (t) {
              return '<option value="' + t + '" ' + UI.i18n(t === 'all' ? 'filter.allTopics' : 'topic.' + t) + '></option>';
            }).join('') + '</select></div></div>') +
        (limit ? '' : '<div class="tabs" role="group" ' + UI.i18nAria('filter.status') + '>' + tabsHtml() + '</div>') +
        '<div id="feed-state" class="hint" role="status" style="margin:16px 0"><span ' + UI.i18n('common.loading') + '></span></div>' +
        '<div class="grid3" id="feed-grid"></div>' +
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

    function cardHtml(idea) {
      var foot = '';
      if (idea.status === 'support') {
        var max = idea.support.max;
        var pct = Math.min(100, UI.percent(idea.support.current, max));
        var params = { n: idea.support.current, max: max };
        var action;
        if (idea.supported) {
          action = '<button class="btn blk" type="button" disabled ' + UI.i18n('support.done') + '></button>';
        } else if (idea.canSupport || !window.API.isAuthed()) {
          action = '<button class="btn s blk" type="button" data-support="' + idea.id + '" ' + UI.i18n('idea.support') + '></button>';
        } else {
          // житель другого округа: вместо неактивной кнопки — короткое пояснение
          action = '<p class="lock">' + UI.lockIcon + '<span ' + UI.i18n('idea.districtOnly', { district: UI.districtOf(idea.districtId) }) + '></span></p>';
        }
        foot = '<div class="foot"><div>' +
            '<div class="pb" role="img" ' + UI.i18nAria('idea.supportAria', params) + '><div style="width:' + pct + '%"></div></div>' +
            '<span class="mut t-sm" ' + UI.i18n('idea.supportCount', params) + '></span>' +
          '</div>' + action + '</div>';
      } else if (idea.status === 'voting' && idea.surveyId) {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.pollOpen') + '></span>' +
          '<a class="btn p blk" href="#/vote/' + idea.surveyId + '" ' + UI.i18n('vote.cta') + '></a></div>';
      } else if (idea.status === 'ready') {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.ready') + '></span></div>';
      } else if (idea.status === 'rejected') {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.rejected', { reason: idea.rejectReason || '' }) + '></span>' +
          '<a class="btn s blk" href="#/resubmit/' + idea.id + '" ' + UI.i18n('idea.resubmit') + '></a></div>';
      } else if (idea.status === 'work') {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.inWork') + '></span></div>';
      } else if (idea.status === 'done') {
        foot = '<div class="foot"><span class="fw" ' + UI.i18n('idea.done') + '></span></div>';
      } else if (idea.status === 'moderation') {
        foot = idea.editableUntil
          ? '<div class="foot"><span class="fw" ' + UI.i18n('idea.editUntil', { time: UI.formatTime(idea.editableUntil) }) + '></span>' +
            '<a class="btn s blk" href="#/edit/' + idea.id + '" ' + UI.i18n('idea.edit') + '></a>' +
            '<button class="btn p blk" type="button" data-send="' + idea.id + '" ' + UI.i18n('idea.sendNow') + '></button></div>'
          : '<div class="foot"><span class="fw" ' + UI.i18n('idea.moderating') + '></span></div>';
      }

      return '<article class="card idea" data-card="' + idea.id + '">' +
          '<img class="thumb" src="' + UI.esc(/^\/uploads\//.test(idea.photoUrl || '') ? idea.photoUrl : 'assets/topics/' + (idea.topic || 'other') + '.svg') + '" alt="" loading="lazy">' +
          '<div class="badges"><span class="badge ' + (BADGE[idea.status] || 'b-gray') + '" ' +
            UI.i18n(LABEL[idea.status] || 'status.moderation') + '></span>' +
            '<span class="topic-tag" ' + UI.i18n('topic.' + (idea.topic || 'other')) + '></span></div>' +
          '<h3 style="font-size:22px">' + UI.esc(idea.title) + '</h3>' +
          (idea.description ? '<p class="mut t-md clamp">' + UI.esc(idea.description) + '</p>' : '') +
          '<p class="mut t-sm">' + UI.esc(UI.districtName(idea.districtId)) + ' · ' + UI.esc(UI.formatDate(idea.date)) + '</p>' +
          foot +
        '</article>';
    }

    function renderGrid() {
      grid.innerHTML = (limit ? state.ideas.slice(0, limit) : state.ideas).map(cardHtml).join('');
      UI.apply(grid);
      if (state.ideas.length) {
        stateEl.hidden = true;
      } else {
        stateEl.hidden = false;
        stateEl.innerHTML = '<span ' + UI.i18n('feed.empty') + '></span>';
        UI.apply(stateEl);
      }
    }

    function replaceCard(idea) {
      if (!idea) return;
      var node = grid.querySelector('[data-card="' + idea.id + '"]');
      if (!node) return;
      var box = UI.el(cardHtml(idea));
      node.parentNode.replaceChild(box, node);
      UI.apply(box);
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
      window.API.ideas({ district: state.district, status: state.status, topic: state.topic }).then(function (list) {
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

    if (sel) sel.addEventListener('change', function () {
      state.district = sel.value;
      load();
    });

    var topicSel = view.querySelector('#feed-topic');
    if (topicSel) topicSel.addEventListener('change', function () {
      state.topic = topicSel.value;
      load();
    });

    grid.addEventListener('click', function (e) {
      var now = e.target.closest ? e.target.closest('[data-send]') : null;
      if (now) {
        now.disabled = true;
        window.API.sendIdea(Number(now.getAttribute('data-send'))).then(load).catch(function () { now.disabled = false; });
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
