// Уведомления (#/notifications): что модератор и соседи сделали с идеями жителя.
(function () {
  var Views = window.Views = window.Views || {};
  // у каких событий показываем пояснение модератора
  var WITH_COMMENT = { rejected: 'event.reason', revision: 'event.reason', deletion_declined: 'event.reason', removed: 'event.reason', voting_closed: 'event.winner', completed: 'event.result', progress_updated: 'event.result' };

  function itemHtml(n) {
    var link = n.kind === 'deleted' || n.kind === 'removed' ? '<b>' + UI.esc(n.idea_title) + '</b>' : '<a href="#/idea/' + n.idea_id + '">' + UI.esc(n.idea_title) + '</a>';
    var note = WITH_COMMENT[n.kind] && n.comment ? '<p class="hint" ' + UI.i18n(WITH_COMMENT[n.kind], { text: n.comment }) + '></p>' : '';
    return '<li class="note-item' + (n.unread ? ' unread' : '') + '">' +
      '<time datetime="' + UI.esc(n.created_at) + '">' + UI.esc(UI.formatDate(n.created_at) + ', ' + UI.formatTime(n.created_at)) + '</time>' +
      (n.unread ? '<span class="badge b-info" ' + UI.i18n('note.new') + '></span>' : '') +
      '<p><span ' + UI.i18n(UI.hasKey('note.' + n.kind) ? 'note.' + n.kind : 'note.other') + '></span> ' + link + '</p>' + note + '</li>';
  }

  // карточка «Уведомления на телефон»: включить, выключить или подсказка, почему нельзя
  function pushCard(box) {
    function paint(state, error) {
      if (!box.isConnected) return;
      if (state === 'off-server') { box.hidden = true; return; }
      var text = state === 'on' ? 'push.on' : state === 'denied' ? 'push.denied'
        : state === 'unsupported' ? (window.Push.ios && !window.Push.standalone ? 'push.ios' : 'push.unsupported') : 'push.lead';
      box.hidden = false;
      box.innerHTML = '<h2 id="push-title" ' + UI.i18n('push.title') + '></h2>' +
        '<p class="mut" role="status" ' + UI.i18n(text) + '></p>' +
        (error ? '<p class="error-text" role="alert" ' + UI.i18n('push.error') + '></p>' : '') +
        (state === 'on' ? '<button class="btn s" type="button" data-push="off" ' + UI.i18n('push.disable') + '></button>'
          : state === 'off' ? '<button class="btn p" type="button" data-push="on" ' + UI.i18n('push.enable') + '></button>' : '');
      UI.apply(box);
    }
    box.addEventListener('click', function (e) {
      var b = e.target.closest('[data-push]');
      if (!b) return;
      b.disabled = true;
      var go = b.getAttribute('data-push') === 'on' ? window.Push.enable() : window.Push.disable();
      go.then(function (st) { paint(st); }).catch(function () { window.Push.state().then(function (st) { paint(st, true); }); });
    });
    window.Push.state().then(function (st) { paint(st); });
  }

  Views.notifications = function (view) {
    if (!window.API.isAuthed()) { location.replace('#/login?next=' + encodeURIComponent('#/notifications')); return; }
    var alive = true;
    view.innerHTML = '<section class="notes-page"><div class="c wrap"><h1 ' + UI.i18n('note.title') + '></h1>' +
      '<div id="notes" aria-live="polite"><p class="hint" ' + UI.i18n('common.loading') + '></p></div>' +
      '<section class="card push-card" id="push-box" aria-labelledby="push-title" hidden></section></div></section>';
    UI.apply(view);
    pushCard(view.querySelector('#push-box'));
    window.API.notifications(50).then(function (res) {
      if (!alive) return;
      var box = view.querySelector('#notes');
      box.innerHTML = res.items.length ? '<ol class="notes">' + res.items.map(itemHtml).join('') + '</ol>'
        : '<p class="mut" ' + UI.i18n('note.empty') + '></p>';
      UI.apply(box);
      if (res.unread) return window.API.readNotifications().then(function () { window.Bell.set(0); });
    }).catch(function () {
      if (!alive) return;
      var box = view.querySelector('#notes');
      box.innerHTML = '<div class="alert err" role="alert"><span ' + UI.i18n('common.error') + '></span></div>';
      UI.apply(box);
    });
    return function () { alive = false; };
  };
})();
