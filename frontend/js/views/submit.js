// Подача идеи и повторная отправка отклонённой (#/resubmit/<id>):
// округ берётся из профиля, идея уходит на модерацию.
(function () {
  var Views = window.Views = window.Views || {};

  function field(id, key, control, hintKey) {
    return '<div class="fld"><label for="' + id + '" ' + UI.i18n(key) + '></label>' + control +
      (hintKey ? '<p class="hint" ' + UI.i18n(hintKey) + '></p>' : '') + '</div>';
  }

  Views.submit = function (view, ctx) {
    var id = ctx.args.id ? Number(ctx.args.id) : null;
    var here = id ? '#/resubmit/' + id : '#/submit';
    var toLogin = '#/login?next=' + encodeURIComponent(here);
    if (!window.API.isAuthed()) { location.replace(toLogin); return; }
    var user = window.API.auth().user;
    if (!user.districtId) { location.replace('#/profile?next=' + encodeURIComponent(here)); return; }

    function message(key) {
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
          '<p class="hint" role="status" style="margin-bottom:20px" ' + UI.i18n(key) + '></p>' +
          '<a class="btn s blk" href="#/ideas" ' + UI.i18n('result.toIdeas') + '></a>' +
        '</div></section>';
      UI.apply(view);
    }

    if (!id) { renderForm(view, user, null, toLogin); return; }

    var alive = true;
    message('common.loading');
    window.API.ideas({ status: 'rejected' }).then(function (list) {
      if (!alive) return;
      var idea = list.filter(function (i) { return i.id === id; })[0];
      if (idea) renderForm(view, user, idea, toLogin);
      else message('resubmit.notFound');
    }).catch(function () { if (alive) message('common.error'); });
    return function cleanup() { alive = false; };
  };

  function renderForm(view, user, rejected, toLogin) {
    view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap"><form class="card" novalidate>' +
        '<h1 style="font-size:30px" ' + UI.i18n(rejected ? 'resubmit.title' : 'submit.title') + '></h1>' +
        '<p class="mut" style="margin-top:12px" ' + UI.i18n('submit.lead') + '></p>' +
        (rejected ? '<div class="alert err" style="margin:20px 0 0"><span ' +
          UI.i18n('idea.rejected', { reason: rejected.rejectReason || '' }) + '></span></div>' : '') +
'<fieldset class="topics"><legend ' + UI.i18n('submit.topic') + '></legend><div class="topic-grid">' +
          window.API.topics.map(function (t) {
            return '<label class="opt sm"><input type="radio" name="sb-topic" value="' + t + '"><span ' + UI.i18n('topic.' + t) + '></span></label>';
          }).join('') +
        '</div></fieldset>' +
        field('sb-title', 'submit.name', '<input class="inp" id="sb-title" maxlength="200">') +
        field('sb-desc', 'submit.desc', '<textarea class="inp ta" id="sb-desc" maxlength="2000"></textarea>', 'submit.descHint') +
        '<p class="note" style="margin-bottom:24px"><span class="t-sm" ' +
          UI.i18n('login.selected', { district: '@dist.' + user.districtId }) + '></span></p>' +
        field('sb-photo', 'submit.photoUrl', '<input class="inp" id="sb-photo" type="url" placeholder="https://">') +
        '<p class="error-text" id="sb-error" role="alert" style="margin-bottom:16px" hidden></p>' +
        '<button class="btn p main blk" type="submit" ' + UI.i18n('submit.send') + '></button>' +
      '</form></div></section>';
    UI.apply(view);

    if (rejected) {
      view.querySelector('#sb-title').value = rejected.title;
      view.querySelector('#sb-desc').value = rejected.description;
      view.querySelector('#sb-photo').value = rejected.photoUrl || '';
      var chosen = view.querySelector('input[name=sb-topic][value="' + rejected.topic + '"]');
      if (chosen) chosen.checked = true;
    }

    var form = view.querySelector('form');
    var error = view.querySelector('.error-text');
    var button = form.querySelector('button[type=submit]');

    var inputs = [].slice.call(form.querySelectorAll('.inp'));

    function fail(key, selector) {
      error.setAttribute('data-i18n', key);
      error.hidden = false;
      UI.apply(error);
      button.disabled = false;
      var field = selector && view.querySelector(selector);
      if (field) {
        field.setAttribute('aria-invalid', 'true');
        field.setAttribute('aria-describedby', 'sb-error');
        field.focus();
      }
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var topic = form.querySelector('input[name=sb-topic]:checked');
      var idea = {
        topic: topic && topic.value,
        title: view.querySelector('#sb-title').value.trim(),
        description: view.querySelector('#sb-desc').value.trim(),
        photoUrl: view.querySelector('#sb-photo').value.trim(),
        districtId: user.districtId
      };
      error.hidden = true;
      inputs.forEach(function (n) { n.removeAttribute('aria-invalid'); n.removeAttribute('aria-describedby'); });
      if (!idea.topic) { fail('submit.badTopic'); view.querySelector('input[name=sb-topic]').focus(); return; }
      if (idea.title.length < 3) { fail('submit.badTitle', '#sb-title'); return; }
      if (idea.description.length < 10) { fail('submit.badDesc', '#sb-desc'); return; }
      if (idea.photoUrl && !/^https?:\/\//i.test(idea.photoUrl)) { fail('submit.badPhoto', '#sb-photo'); return; }
      button.disabled = true;
      var send = rejected ? window.API.resubmitIdea(rejected.id, idea) : window.API.createIdea(idea);
      send.then(function () {
        view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
            '<div class="alert" role="status" ' + UI.i18n('submit.sent') + '></div>' +
            '<a class="btn p main blk" href="#/ideas" ' + UI.i18n('result.toIdeas') + '></a>' +
          '</div></section>';
        UI.apply(view);
      }).catch(function (err) {
        if (err.status === 401) { Router.go(toLogin); return; }
        fail('common.error');
      });
    });
  }
})();
