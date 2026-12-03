// «Мои идеи» в профиле: все идеи жителя с действиями по этапу —
// править, отправить, удалить (до публикации) или запросить удаление (после); место на карте — до начала работ.
(function () {
  var Views = window.Views = window.Views || {};
  var LABEL = { draft: 'status.draft', moderation: 'status.moderation', revision: 'status.revision', rejected: 'status.rejected',
    support: 'status.support', ready: 'status.ready', voting: 'status.voting', work: 'status.work', done: 'status.done' };
  var BADGE = { draft: 'b-gray', moderation: 'b-gray', revision: 'b-late', rejected: 'b-late', support: 'b-info', ready: 'b-gold', voting: 'b-gold', work: 'b-work', done: 'b-ok' };
  var DELETABLE = ['draft', 'moderation', 'rejected', 'revision'];

  function link(href, key, kind) { return '<a class="btn ' + (kind || 's') + '" href="' + href + '" ' + UI.i18n(key) + '></a>'; }
  function button(act, id, key, kind) { return '<button class="btn ' + (kind || 's') + '" type="button" data-my="' + act + '" data-id="' + id + '" ' + UI.i18n(key) + '></button>'; }

  function actions(i) {
    var out = [];
    if (i.status === 'draft' || i.status === 'revision') {
      out.push(button('submit', i.id, i.status === 'draft' ? 'my.send' : 'submit.resend', 'p'));
      out.push(link('#/edit/' + i.id, 'my.edit'));
    } else if (i.status === 'moderation' && i.editableUntil) {
      out.push(button('now', i.id, 'idea.sendNow', 'p'));
      out.push(link('#/edit/' + i.id, 'my.edit'));
    } else if (i.status === 'moderation') {
      out.push(link('#/edit/' + i.id, 'my.place'));
    } else if (i.status === 'rejected') {
      out.push(link('#/resubmit/' + i.id, 'idea.resubmit', 'p'));
    } else if (i.status === 'support' || i.status === 'ready') {
      out.push(link('#/edit/' + i.id, 'my.edit'));
    } else if (i.status === 'voting') {
      out.push(link('#/edit/' + i.id, 'my.photosPlace'));
    } else if (i.status !== 'moderation') {
      out.push(link('#/edit/' + i.id, 'my.addPhotos'));
    }
    if (DELETABLE.indexOf(i.status) >= 0) out.push(button('delete', i.id, 'my.delete', 'danger'));
    else if (!i.deletionRequestedAt) out.push(button('ask', i.id, 'my.requestDelete'));
    return out.join('');
  }

  function rowHtml(i) {
    var notes = '';
    if (i.status === 'revision') notes += '<p class="hint" ' + UI.i18n('idea.revision', { reason: i.rejectReason || '' }) + '></p>';
    if (i.status === 'rejected') notes += '<p class="hint" ' + UI.i18n('idea.rejected', { reason: i.rejectReason || '' }) + '></p>';
    if (i.status === 'draft') notes += '<p class="hint" ' + UI.i18n('idea.draft') + '></p>';
    if (i.deletionRequestedAt) notes += '<p class="hint" ' + UI.i18n('my.requested') + '></p>';
    return '<li class="my-row" data-row="' + i.id + '">' +
        '<div class="my-head"><span class="badge ' + (BADGE[i.status] || 'b-gray') + '" ' + UI.i18n(LABEL[i.status] || 'status.moderation') + '></span>' +
          '<b>' + UI.esc(i.title) + '</b></div>' +
        '<p class="mut t-sm">' + UI.esc(UI.districtName(i.districtId) + ' · ' + UI.formatDate(i.date)) + '</p>' + notes +
        '<div class="row my-actions">' + actions(i) + '</div>' +
        '<form class="my-ask" hidden novalidate><label class="fw" for="ask-' + i.id + '" ' + UI.i18n('my.requestReason') + '></label>' +
          '<textarea class="inp ta" id="ask-' + i.id + '" maxlength="500"></textarea>' +
          '<div class="row"><button class="btn p" type="submit" ' + UI.i18n('my.requestSend') + '></button>' +
          '<button class="btn s" type="button" data-my="cancel" ' + UI.i18n('submit.cancel') + '></button></div></form>' +
        '<p class="error-text my-msg" role="alert" hidden></p>' +
      '</li>';
  }

  Views.myIdeas = function (box) {
    if (!box) return;
    function render(list) {
      box.innerHTML = '<h2 ' + UI.i18n('my.title') + '></h2>' +
        (list.length ? '<ul class="my-list">' + list.map(rowHtml).join('') + '</ul>'
          : '<p class="mut" ' + UI.i18n('my.empty') + '></p><a class="btn p" href="#/submit" ' + UI.i18n('hero.propose') + '></a>');
      UI.apply(box);
    }
    function load() {
      return window.API.districts().then(function (res) { UI.setDistricts(res.groups); return window.API.ideas({ mine: true }); })
        .then(render).catch(function () {
          box.innerHTML = '<div class="alert err" role="alert"><span ' + UI.i18n('common.error') + '></span></div>';
          UI.apply(box);
        });
    }
    function problem(row, err) {
      var msg = row.querySelector('.my-msg');
      msg.setAttribute('data-i18n', err && err.status === 429 ? 'submit.limit' : err && err.status === 409 ? 'submit.conflict' : 'common.error');
      msg.hidden = false;
      UI.apply(msg);
    }
    box.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-my]');
      if (!btn) return;
      var row = btn.closest('[data-row]');
      var id = Number(row.getAttribute('data-row'));
      var act = btn.getAttribute('data-my');
      var ask = row.querySelector('.my-ask');
      if (act === 'ask') { ask.hidden = false; ask.querySelector('textarea').focus(); return; }
      if (act === 'cancel') { ask.hidden = true; return; }
      if (act === 'delete') {
        UI.modal({
          title: UI.t('my.deleteTitle'), text: UI.t('my.deleteText'),
          actions: [{ label: UI.t('submit.cancel') }, { label: UI.t('my.delete'), primary: true, onClick: function () {
            window.API.deleteIdea(id).then(load).catch(function (err) { problem(row, err); });
          } }]
        });
        return;
      }
      btn.disabled = true;
      var request = act === 'submit' ? window.API.submitIdea(id) : window.API.sendIdea(id);
      request.then(function () { UI.sentNotice(); return load(); }).catch(function (err) { btn.disabled = false; problem(row, err); });
    });
    box.addEventListener('submit', function (e) {
      e.preventDefault();
      var row = e.target.closest('[data-row]');
      var reason = e.target.querySelector('textarea').value.trim();
      if (reason.length < 3) { e.target.querySelector('textarea').focus(); return; }
      window.API.requestDeletion(Number(row.getAttribute('data-row')), reason).then(load).catch(function (err) { problem(row, err); });
    });
    load();
  };
})();
