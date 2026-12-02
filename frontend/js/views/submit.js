// Подача идеи, правка в окне автора (#/edit/<id>) и повторная отправка отклонённой (#/resubmit/<id>).
(function () {
  var Views = window.Views = window.Views || {};

  function field(id, key, control, hintKey) {
    return '<div class="fld"><label for="' + id + '" ' + UI.i18n(key) + '></label>' + control +
      (hintKey ? '<p class="hint" ' + UI.i18n(hintKey) + '></p>' : '') + '</div>';
  }

  Views.submit = function (view, ctx) {
    var id = ctx.args.id ? Number(ctx.args.id) : null;
    var editing = ctx.path.indexOf('/edit/') === 0;
    var here = id ? (editing ? '#/edit/' : '#/resubmit/') + id : '#/submit';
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

    if (!id) { renderForm(view, user, null, false, toLogin); return; }

    var alive = true;
    message('common.loading');
    window.API.ideas({ status: editing ? 'moderation' : 'rejected' }).then(function (list) {
      if (!alive) return;
      var idea = list.filter(function (i) { return i.id === id && (!editing || i.editableUntil); })[0];
      if (idea) renderForm(view, user, idea, editing, toLogin);
      else message('resubmit.notFound');
    }).catch(function () { if (alive) message('common.error'); });
    return function cleanup() { alive = false; };
  };

  function renderForm(view, user, existing, editing, toLogin) {
    var rejected = editing ? null : existing;
    view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap"><form class="card" novalidate>' +
        '<h1 style="font-size:30px" ' + UI.i18n(editing ? 'edit.title' : rejected ? 'resubmit.title' : 'submit.title') + '></h1>' +
        '<p class="mut" style="margin-top:12px" ' + UI.i18n('submit.lead') + '></p>' +
        (rejected ? '<div class="alert err" style="margin:20px 0 0"><span ' +
          UI.i18n('idea.rejected', { reason: rejected.rejectReason || '' }) + '></span></div>' : '') +
'<fieldset class="topics"><legend ' + UI.i18n('submit.topic') + '></legend><div class="topic-grid">' +
          window.API.topics.map(function (t) {
            return '<label class="opt sm topic-opt"><input type="radio" name="sb-topic" value="' + t + '"><span><b ' + UI.i18n('topic.' + t) + '></b>' +
              '<small class="hint" ' + UI.i18n('topic.' + t + '.hint') + '></small></span></label>';
          }).join('') +
        '</div></fieldset>' +
        field('sb-title', 'submit.name', '<input class="inp" id="sb-title" maxlength="200">') +
        field('sb-desc', 'submit.desc', '<textarea class="inp ta" id="sb-desc" maxlength="2000"></textarea>', 'submit.descHint') +
        field('sb-district', 'submit.district', '<select class="sel" id="sb-district" style="width:100%"></select>', 'submit.districtHint') +
        '<div class="fld"><label for="sb-photo" ' + UI.i18n('submit.photo') + '></label>' +
          '<input class="file-inp" id="sb-photo" type="file" accept="image/jpeg,image/png,image/webp" aria-describedby="sb-photo-hint">' +
          '<p class="hint" id="sb-photo-hint" ' + UI.i18n('submit.photoHint') + '></p>' +
          '<div class="photo-preview" id="sb-preview" hidden><img alt=""><button class="btn s" type="button" id="sb-photo-remove" ' + UI.i18n('submit.photoRemove') + '></button></div>' +
        '</div>' +
        '<label class="opt sm consent"><input type="checkbox" id="sb-consent"><span ' + UI.i18n('submit.consent') + '></span></label>' +
        '<p class="error-text" id="sb-error" role="alert" style="margin-bottom:16px" hidden></p>' +
        '<button class="btn p main blk" type="submit" ' + UI.i18n('submit.send') + '></button>' +
      '</form></div></section>';
    UI.apply(view);

    if (existing) {
      view.querySelector('#sb-title').value = existing.title;
      view.querySelector('#sb-desc').value = existing.description;
      var chosen = view.querySelector('input[name=sb-topic][value="' + existing.topic + '"]');
      if (chosen) chosen.checked = true;
      if (editing) view.querySelector('#sb-consent').checked = true;
    }

    // округ идеи можно выбрать любой; по умолчанию — округ жителя
    var districtSel = view.querySelector('#sb-district');
    window.API.districts().then(function (res) {
      UI.setDistricts(res.groups);
      districtSel.innerHTML = res.groups.map(function (g) {
        return '<optgroup label="' + UI.esc(UI.t(g.title)) + '">' + g.items.map(function (d) {
          return '<option value="' + UI.esc(d.id) + '">' + UI.esc(UI.districtName(d.id)) + '</option>';
        }).join('') + '</optgroup>';
      }).join('');
      districtSel.value = existing ? existing.districtId : user.districtId;
    }).catch(function () {});

    var form = view.querySelector('form');
    var error = view.querySelector('.error-text');
    var button = form.querySelector('button[type=submit]');

    var inputs = [].slice.call(form.querySelectorAll('.inp'));

    // фото: уже приложенное (при правке) или новый файл с устройства
    var photo = { url: existing && /^\/uploads\//.test(existing.photoUrl || '') ? existing.photoUrl : null, file: null };
    var picker = view.querySelector('#sb-photo');
    var preview = view.querySelector('#sb-preview');
    function showPreview(src) {
      preview.hidden = !src;
      if (src) preview.querySelector('img').src = src;
    }
    showPreview(photo.url);
    picker.addEventListener('change', function () {
      var file = picker.files && picker.files[0];
      error.hidden = true;
      if (!file) return;
      if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size > 20 * 1024 * 1024) { picker.value = ''; fail('submit.photoError', '#sb-photo'); return; }
      photo.file = file;
      showPreview(URL.createObjectURL(file));
    });
    view.querySelector('#sb-photo-remove').addEventListener('click', function () {
      photo = { url: null, file: null };
      picker.value = '';
      showPreview(null);
      picker.focus();
    });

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
        photoUrl: photo.url,
        districtId: districtSel.value || user.districtId
      };
      error.hidden = true;
      inputs.forEach(function (n) { n.removeAttribute('aria-invalid'); n.removeAttribute('aria-describedby'); });
      if (!idea.topic) { fail('submit.badTopic'); view.querySelector('input[name=sb-topic]').focus(); return; }
      if (idea.title.length < 3) { fail('submit.badTitle', '#sb-title'); return; }
      if (idea.description.length < 10) { fail('submit.badDesc', '#sb-desc'); return; }
      if (!view.querySelector('#sb-consent').checked) { fail('submit.badConsent', '#sb-consent'); return; }
      // подтверждение, чтобы не отправить модератору неполную идею случайно
      UI.modal({
        title: UI.t('submit.confirmTitle'),
        text: UI.t('submit.confirmText', { topic: UI.t('topic.' + idea.topic), district: UI.districtName(idea.districtId) }),
        actions: [
          { label: UI.t('submit.confirmBack') },
          { label: UI.t('submit.confirmSend'), primary: true, onClick: function () { send(idea); } }
        ]
      });
    });

    function send(idea) {
      button.disabled = true;
      var upload = photo.file ? window.API.uploadPhoto(photo.file).then(function (url) { photo = { url: url, file: null }; idea.photoUrl = url; })
        .catch(function (err) { err.photo = true; throw err; }) : Promise.resolve();
      var request = upload.then(function () {
        return editing ? window.API.updateIdea(existing.id, idea) : rejected ? window.API.resubmitIdea(rejected.id, idea) : window.API.createIdea(idea);
      });
      request.then(function (res) {
        var until = res && res.editable_until;
        var id = res && res.id;
        view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
            '<div class="alert" role="status" ' + (editing ? UI.i18n('submit.saved') : until ? UI.i18n('submit.sentWindow', { time: UI.formatTime(until) }) : UI.i18n('submit.sent')) + '></div>' +
            (until ? '<div class="row" style="gap:12px;margin-bottom:12px">' +
              '<a class="btn s" href="#/edit/' + id + '" ' + UI.i18n('idea.edit') + '></a>' +
              '<button class="btn s" type="button" id="sb-now" ' + UI.i18n('idea.sendNow') + '></button></div>' : '') +
            '<a class="btn p main blk" href="#/ideas" ' + UI.i18n('result.toIdeas') + '></a>' +
          '</div></section>';
        UI.apply(view);
        var now = view.querySelector('#sb-now');
        if (now) now.addEventListener('click', function () {
          now.disabled = true;
          window.API.sendIdea(id).then(function () {
            view.querySelector('.alert').setAttribute('data-i18n', 'submit.sentNow');
            UI.apply(view);
            now.remove();
          }).catch(function () { now.disabled = false; });
        });
      }).catch(function (err) {
        if (err.status === 401) { Router.go(toLogin); return; }
        fail(err.photo ? 'submit.photoError' : 'common.error');
      });
    }
  }
})();
