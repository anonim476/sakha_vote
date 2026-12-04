// Полная карточка идеи (#/idea/<id>): фото, описание, автор, поддержка, голосование, результат и история по датам.
// В списках — только главное, всё остальное открывается здесь.
(function () {
  var Views = window.Views = window.Views || {};
  var LABEL = { draft: 'status.draft', moderation: 'status.moderation', revision: 'status.revision', rejected: 'status.rejected',
    support: 'status.support', ready: 'status.ready', voting: 'status.voting', work: 'status.work', done: 'status.done' };
  var BADGE = { draft: 'b-gray', moderation: 'b-gray', revision: 'b-late', rejected: 'b-late', support: 'b-info', ready: 'b-gold', voting: 'b-gold', work: 'b-work', done: 'b-ok' };
  // в истории показываем пояснение только у этих событий
  var WITH_COMMENT = { voting_closed: 'event.winner', removed: 'event.reason', rejected: 'event.reason', revision: 'event.reason', deletion_requested: 'event.reason', completed: 'event.result', progress_updated: 'event.result' };

  function gallery(urls, fallback, label) {
    if (!urls.length) return fallback ? '<img class="idea-cover" src="' + UI.esc(fallback) + '" alt="">' : '';
    return '<figure class="gallery" aria-label="' + UI.esc(label) + '">' +
        '<img class="idea-cover" src="' + UI.esc(urls[0]) + '" alt="" data-main>' +
        (urls.length > 1 ? '<div class="thumbs">' + urls.map(function (u, i) {
          return '<button type="button" data-photo="' + UI.esc(u) + '"' + (i ? '' : ' aria-current="true"') + ' ' +
            UI.i18nAria('idea.photoN', { n: i + 1 }) + '><img src="' + UI.esc(u) + '" alt=""></button>';
        }).join('') + '</div>' : '') +
      '</figure>';
  }

  function sideHtml(idea, own) {
    var params = { n: idea.support.current, max: idea.support.max };
    var pct = Math.min(100, UI.percent(idea.support.current, idea.support.max));
    var out = '';
    if (idea.status === 'support') {
      out += '<div class="pb" role="img" ' + UI.i18nAria('idea.supportAria', params) + '><div style="width:' + pct + '%"></div></div>' +
        '<p class="mut t-sm" ' + UI.i18n('idea.supportCount', params) + '></p>';
      if (!window.API.isAuthed()) out += '<a class="btn p blk" href="#/login?next=' + encodeURIComponent('#/idea/' + idea.id) + '" ' + UI.i18n('idea.support') + '></a>';
      else if (idea.supported) out += '<p class="hint" ' + UI.i18n('support.done') + '></p><button class="btn s blk" type="button" data-act="unsupport" ' + UI.i18n('idea.unsupport') + '></button>';
      else if (idea.canSupport) out += '<button class="btn p blk" type="button" data-act="support" ' + UI.i18n('idea.support') + '></button>';
      else out += '<p class="lock">' + UI.lockIcon + '<span ' + UI.i18n('idea.districtOnly', { district: UI.districtOf(idea.districtId) }) + '></span></p>';
    } else if (idea.status === 'voting' && idea.surveyId) {
      out += '<p class="fw" ' + UI.i18n('idea.pollOpen') + '></p><a class="btn p blk" href="#/vote/' + idea.surveyId + '" ' + UI.i18n('vote.cta') + '></a>';
    } else if ((idea.status === 'work' || idea.status === 'done') && idea.surveyId) {
      out += '<p class="fw" ' + UI.i18n(idea.status === 'done' ? 'idea.done' : 'idea.inWork') + '></p>' +
        '<a class="btn s blk" href="#/vote/' + idea.surveyId + '" ' + UI.i18n('result.title') + '></a>';
    } else if (idea.status === 'ready') {
      out += '<p class="fw" ' + UI.i18n('idea.ready') + '></p>';
    } else if (idea.status === 'revision') {
      out += '<p ' + UI.i18n('idea.revision', { reason: idea.rejectReason || '' }) + '></p>';
    } else if (idea.status === 'rejected') {
      out += '<p ' + UI.i18n('idea.rejected', { reason: idea.rejectReason || '' }) + '></p>';
    } else if (idea.status === 'draft') {
      out += '<p ' + UI.i18n('idea.draft') + '></p>';
    } else if (idea.status === 'moderation') {
      out += '<p ' + UI.i18n(idea.editableUntil ? 'idea.editUntil' : 'idea.moderating', idea.editableUntil ? { time: UI.formatTime(idea.editableUntil) } : null) + '></p>';
    } else {
      out += '<p class="fw" ' + UI.i18n(idea.status === 'done' ? 'idea.done' : 'idea.inWork') + '></p>';
    }
    if (own) {
      var editable = idea.status !== 'moderation' || idea.editableUntil;
      out += '<div class="idea-own">' +
        (idea.status === 'rejected' ? '<a class="btn s blk" href="#/resubmit/' + idea.id + '" ' + UI.i18n('idea.resubmit') + '></a>'
          : editable ? '<a class="btn s blk" href="#/edit/' + idea.id + '" ' + UI.i18n(['voting', 'work', 'done'].indexOf(idea.status) >= 0 ? 'my.addPhotos' : 'my.edit') + '></a>' : '') +
        '<a class="btn s blk" href="#/profile" ' + UI.i18n('my.title') + '></a></div>';
    }
    return out;
  }

  function historyHtml(events) {
    if (!events.length) return '';
    return '<h2 class="idea-sub" ' + UI.i18n('idea.history') + '></h2><ol class="timeline">' + events.map(function (e) {
      var note = WITH_COMMENT[e.kind] && e.comment ? '<span class="hint" ' + UI.i18n(WITH_COMMENT[e.kind], { text: e.comment }) + '></span>' : '';
      return '<li><time datetime="' + UI.esc(e.created_at) + '">' + UI.esc(UI.formatDate(e.created_at)) + '</time>' +
        '<span class="fw" ' + UI.i18n(UI.hasKey('event.' + e.kind) ? 'event.' + e.kind : 'event.other') + '></span>' + note + '</li>';
    }).join('') + '</ol>';
  }

  function resultHtml(idea) {
    if (idea.status !== 'work' && idea.status !== 'done') return '';
    var facts = (idea.assignee ? '<div><dt ' + UI.i18n('idea.assignee') + '></dt><dd>' + UI.esc(idea.assignee) + '</dd></div>' : '') +
      (idea.deadline ? '<div><dt ' + UI.i18n('idea.deadline') + '></dt><dd>' + UI.esc(UI.formatDate(idea.deadline)) + '</dd></div>' : '');
    return '<section class="idea-result"><h2 class="idea-sub" ' + UI.i18n('ba.after') + '></h2>' +
      (facts ? '<dl class="facts">' + facts + '</dl>' : '') +
      (idea.resultComment ? '<p id="idea-result">' + UI.esc(idea.resultComment) + '</p>' : '') +
      gallery(idea.resultPhotos, null, UI.t('ba.after')) + '</section>';
  }

  // место на карте: мини-карта, ссылка на общую карту; автору — «Изменить место», пока не начались работы
  // где на странице идеи есть комментарии (у голосования — свои, на странице голосования)
  var COMMENTABLE = ['support', 'ready', 'work', 'done'];
  var PLACE_EDITABLE = ['draft', 'revision', 'moderation', 'support', 'ready', 'voting'];
  function placeHtml(idea, own) {
    var canMove = own && PLACE_EDITABLE.indexOf(idea.status) >= 0;
    if (idea.lat == null) {
      return canMove ? '<p class="idea-place-empty"><a href="#/edit/' + idea.id + '" ' + UI.i18n('place.add') + '></a></p>' : '';
    }
    return '<section class="idea-place" aria-labelledby="idea-place-h"><h2 id="idea-place-h" ' + UI.i18n('place.title') + '></h2>' +
      '<div class="place-map small" id="idea-map" role="img" ' + UI.i18nAria('place.title') + '></div>' +
      '<p class="row" style="gap:16px;margin-top:8px"><a href="#/map?idea=' + idea.id + '" ' + UI.i18n('place.onMap') + '></a>' +
        (canMove ? '<a href="#/edit/' + idea.id + '" ' + UI.i18n('place.change') + '></a>' : '') + '</p></section>';
  }

  Views.idea = function (view, ctx) {
    var id = Number(ctx.args.id);
    var alive = true;
    function message(key) {
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap"><a class="back-link" href="#/ideas" ' + UI.i18n('poll.back') + '></a>' +
        '<p class="hint" role="status" style="margin-top:20px" ' + UI.i18n(key) + '></p></div></section>';
      UI.apply(view);
    }
    function render(idea) {
      var user = window.API.auth().user;
      var own = !!(user && user.id === idea.authorId);
      view.innerHTML = '<section class="idea-page"><div class="c">' +
          '<a class="back-link" href="#/ideas" ' + UI.i18n('poll.back') + '></a>' +
          '<div class="idea-layout">' +
            '<article class="idea-main">' +
              gallery(idea.photos, 'assets/topics/' + (idea.topic || 'other') + '.svg', idea.title) +
              '<div class="badges"><span class="badge ' + (BADGE[idea.status] || 'b-gray') + '" ' + UI.i18n(LABEL[idea.status] || 'status.moderation') + '></span>' +
                '<span class="topic-tag" ' + UI.i18n('topic.' + (idea.topic || 'other')) + '></span></div>' +
              '<h1 id="idea-title">' + UI.esc(idea.title) + '</h1>' +
              '<p class="mt-note" id="idea-mt" hidden><span ' + UI.i18n('mt.note') + '></span> ' +
                '<button type="button" class="link-btn" data-mt ' + UI.i18n('mt.original') + '></button></p>' +
              '<p class="mut t-sm">' + UI.esc(UI.districtName(idea.districtId) + ' · ' + UI.formatDate(idea.date)) + ' · <span ' + UI.i18n('idea.author', { name: idea.authorName || '' }) + '></span></p>' +
              '<p class="idea-text" id="idea-text">' + UI.esc(idea.description) + '</p>' +
              placeHtml(idea, own) +
              resultHtml(idea) +
              (COMMENTABLE.indexOf(idea.status) >= 0 ? '<section class="comments idea-comments" id="idea-comments" aria-labelledby="comments-title"></section>' : '') +
            '</article>' +
            '<aside class="idea-side">' +
              '<div class="card">' + sideHtml(idea, own) + '<p class="error-text" id="idea-msg" role="alert" hidden></p></div>' +
              '<div class="card">' + historyHtml(idea.events) + '</div>' +
            '</aside>' +
          '</div>' +
        '</div></section>';
      UI.apply(view);
      translate(idea);
      showPlace(idea);
      var cbox = view.querySelector('#idea-comments');
      if (cbox && window.Comments) {
        window.Comments.idea(cbox, idea.id);
        // переход из «Было — Стало» по ссылке «Обсудить»: сразу к комментариям
        if (ctx.params && ctx.params.get('c')) setTimeout(function () { cbox.scrollIntoView({ block: 'start' }); }, 300);
      }
    }
    // мини-карта с местом идеи
    var placeMap = null;
    function showPlace(idea) {
      if (placeMap) { placeMap.remove(); placeMap = null; }
      var el = view.querySelector('#idea-map');
      if (!el || idea.lat == null) return;
      Geo.map(el, { zoom: 15, center: [idea.lat, idea.lon], scrollWheelZoom: false }).then(function (m) {
        if (!alive || !el.isConnected) { m.map.remove(); return; }
        placeMap = m.map;
        m.L.marker([idea.lat, idea.lon], { icon: Geo.pin(m.L, Geo.STATUS_COLOR[idea.status]), keyboard: false }).addTo(m.map);
      }).catch(function () { el.hidden = true; });
    }
    // перевод названия и описания на язык интерфейса; «Показать оригинал» переключает обратно
    var current = null;
    function translate(idea) {
      current = idea;
      var lang = window.App ? window.App.getLang() : 'ru';
      window.API.translateIdeas([idea], lang).then(function (map) {
        var t = map[idea.id];
        if (!alive || current !== idea || !t || !t.translated) return;
        var note = view.querySelector('#idea-mt');
        if (!note) return;
        var parts = { orig: [idea.title, idea.description, idea.resultComment], tr: [t.title, t.description, t.result_comment || idea.resultComment] };
        var showing = 'tr';
        function show(which) {
          showing = which;
          var h = view.querySelector('#idea-title'), d = view.querySelector('#idea-text');
          h.textContent = parts[which][0];
          d.textContent = parts[which][1];
          var r = view.querySelector('#idea-result');
          if (r && parts[which][2]) r.textContent = parts[which][2];
          // язык текста — для экранного диктора
          if (which === 'tr') { h.lang = lang; d.lang = lang; } else { h.removeAttribute('lang'); d.removeAttribute('lang'); }
          var btn = note.querySelector('[data-mt]');
          btn.setAttribute('data-i18n', which === 'tr' ? 'mt.original' : 'mt.translated');
          UI.apply(note);
        }
        note.hidden = false;
        note.querySelector('[data-mt]').onclick = function () { show(showing === 'tr' ? 'orig' : 'tr'); };
        show('tr');
      });
    }
    var onLang = function () { if (current && alive) render(current); };
    document.addEventListener('langchange', onLang);
    function load() {
      return window.API.districts().then(function (res) { UI.setDistricts(res.groups); return window.API.idea(id); })
        .then(function (idea) { if (alive) render(idea); })
        .catch(function (err) { if (alive) message(err && err.status === 404 ? 'idea.notFound' : 'common.error'); });
    }
    view.addEventListener('click', function (e) {
      var thumb = e.target.closest('[data-photo]');
      if (thumb) {
        var fig = thumb.closest('.gallery');
        fig.querySelector('[data-main]').src = thumb.getAttribute('data-photo');
        [].forEach.call(fig.querySelectorAll('[data-photo]'), function (b) { b.removeAttribute('aria-current'); });
        thumb.setAttribute('aria-current', 'true');
        return;
      }
      var btn = e.target.closest('[data-act]');
      if (!btn) return;
      btn.disabled = true;
      var request = btn.getAttribute('data-act') === 'support' ? window.API.support(id) : window.API.cancelSupport(id);
      request.then(load).catch(function (err) {
        btn.disabled = false;
        if (err.status === 401) { Router.go('#/login?next=' + encodeURIComponent('#/idea/' + id)); return; }
        var msg = view.querySelector('#idea-msg');
        msg.setAttribute('data-i18n', err.status === 409 ? 'support.dup.title' : 'common.error');
        msg.hidden = false;
        UI.apply(msg);
      });
    });
    message('common.loading');
    load();
    return function () { alive = false; document.removeEventListener('langchange', onLang); if (placeMap) placeMap.remove(); };
  };
})();
