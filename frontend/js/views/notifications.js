// Уведомления (#/notifications): что модератор и соседи сделали с идеями жителя.
(function () {
  var Views = window.Views = window.Views || {};
  // у каких событий показываем пояснение модератора
  var WITH_COMMENT = { rejected: 'event.reason', revision: 'event.reason', deletion_declined: 'event.reason', voting_closed: 'event.winner', completed: 'event.result', progress_updated: 'event.result' };

  function itemHtml(n) {
    var link = n.kind === 'deleted' ? '<b>' + UI.esc(n.idea_title) + '</b>' : '<a href="#/idea/' + n.idea_id + '">' + UI.esc(n.idea_title) + '</a>';
    var note = WITH_COMMENT[n.kind] && n.comment ? '<p class="hint" ' + UI.i18n(WITH_COMMENT[n.kind], { text: n.comment }) + '></p>' : '';
    return '<li class="note-item' + (n.unread ? ' unread' : '') + '">' +
      '<time datetime="' + UI.esc(n.created_at) + '">' + UI.esc(UI.formatDate(n.created_at) + ', ' + UI.formatTime(n.created_at)) + '</time>' +
      (n.unread ? '<span class="badge b-info" ' + UI.i18n('note.new') + '></span>' : '') +
      '<p><span ' + UI.i18n(UI.hasKey('note.' + n.kind) ? 'note.' + n.kind : 'note.other') + '></span> ' + link + '</p>' + note + '</li>';
  }

  Views.notifications = function (view) {
    if (!window.API.isAuthed()) { location.replace('#/login?next=' + encodeURIComponent('#/notifications')); return; }
    var alive = true;
    view.innerHTML = '<section class="notes-page"><div class="c wrap"><h1 ' + UI.i18n('note.title') + '></h1>' +
      '<div id="notes" aria-live="polite"><p class="hint" ' + UI.i18n('common.loading') + '></p></div>' +
      '<p class="hint" style="margin-top:24px" ' + UI.i18n('note.push') + '></p></div></section>';
    UI.apply(view);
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
