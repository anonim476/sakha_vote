// Подача идеи, черновик, правка (#/edit/<id>) и повторная отправка отклонённой (#/resubmit/<id>).
// Что можно менять, зависит от этапа: черновик и доработка — всё; на сборе поддержки — всё, но текст,
// округ и тема возвращают идею на проверку; после начала голосования — только фото. До 5 фото с устройства.
(function () {
  var Views = window.Views = window.Views || {};
  var MAX_PHOTOS = 5;
  // Незаконченная форма: житель может уйти почитать «Обработку персональных данных» или другой раздел и вернуться.
  // Текст хранится в sessionStorage (переживает и перезагрузку), выбранные фото — в памяти, пока открыта вкладка.
  var PHOTO_MEMO = {};
  function memo(key) {
    try { return JSON.parse(sessionStorage.getItem(key) || 'null'); } catch (e) { return null; }
  }
  function remember(key, value) {
    try { sessionStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* приватный режим — просто не сохраняем */ }
  }
  function forget(key) {
    try { sessionStorage.removeItem(key); } catch (e) {}
    delete PHOTO_MEMO[key];
  }

  function field(id, key, control, hintKey) {
    return '<div class="fld"><label for="' + id + '" ' + UI.i18n(key) + '></label>' + control +
      (hintKey ? '<p class="hint" ' + UI.i18n(hintKey) + '></p>' : '') + '</div>';
  }

  // режим формы по этапу идеи
  function modeOf(idea, resubmit) {
    if (!idea) return 'new';
    if (resubmit) return idea.status === 'rejected' ? 'resubmit' : null;
    if (idea.status === 'draft') return 'draft';
    if (idea.status === 'revision') return 'revision';
    if (idea.status === 'moderation' && idea.editableUntil) return 'window';
    // идея уже у модератора: можно поправить только место на карте
    if (idea.status === 'moderation') return 'place';
    if (idea.status === 'support' || idea.status === 'ready') return 'published';
    if (idea.status === 'voting' || idea.status === 'work' || idea.status === 'done') return 'photos';
    return null;
  }

  var TITLE = { 'new': 'submit.title', draft: 'edit.titleDraft', revision: 'edit.titleRevision', window: 'edit.title',
    published: 'edit.title', photos: 'edit.titlePhotos', place: 'edit.titlePlace', resubmit: 'resubmit.title' };
  // [действие, ключ подписи, основная ли кнопка]
  var BUTTONS = {
    'new': [['send', 'submit.send', true], ['draft', 'submit.saveDraft']],
    draft: [['send', 'submit.send', true], ['draft', 'submit.saveDraft']],
    revision: [['send', 'submit.resend', true], ['save', 'submit.save']],
    window: [['save', 'submit.save', true]],
    published: [['save', 'submit.save', true]],
    photos: [['save', 'submit.savePhotos', true]],
    place: [['save', 'submit.savePlace', true]],
    resubmit: [['send', 'submit.send', true]]
  };

  Views.submit = function (view, ctx) {
    var id = ctx.args.id ? Number(ctx.args.id) : null;
    var resubmit = ctx.path.indexOf('/resubmit/') === 0;
    var here = '#' + ctx.path;
    var toLogin = '#/login?next=' + encodeURIComponent(here);
    if (!window.API.isAuthed()) { location.replace(toLogin); return; }
    var user = window.API.auth().user;
    if (!user.districtId) { location.replace('#/profile?next=' + encodeURIComponent(here)); return; }

    function message(key) {
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
          '<p class="hint" role="status" style="margin-bottom:20px" ' + UI.i18n(key) + '></p>' +
          '<a class="btn s blk" href="#/profile" ' + UI.i18n('my.title') + '></a>' +
        '</div></section>';
      UI.apply(view);
    }

    if (!id) { renderForm(view, user, null, 'new', toLogin); return; }

    var alive = true;
    message('common.loading');
    window.API.idea(id).then(function (idea) {
      if (!alive) return;
      var mode = idea.authorId === user.id ? modeOf(idea, resubmit) : null;
      if (mode) renderForm(view, user, idea, mode, toLogin);
      else message(resubmit ? 'resubmit.notFound' : 'edit.notAllowed');
    }).catch(function () { if (alive) message(resubmit ? 'resubmit.notFound' : 'edit.notAllowed'); });
    return function cleanup() { alive = false; };
  };

  function renderForm(view, user, existing, mode, toLogin) {
    var locked = mode === 'photos' || mode === 'place';
    // место на карте можно менять до начала работ; округ подставляется по метке (на сборе поддержки смена округа — с подтверждением повторной проверки)
    var placeLocked = !!existing && (existing.status === 'work' || existing.status === 'done');
    var autoDistrict = ['new', 'draft', 'revision', 'window', 'published', 'resubmit'].indexOf(mode) >= 0;
    var note = mode === 'revision' ? '<div class="alert warn" style="margin:20px 0 0"><span ' + UI.i18n('idea.revision', { reason: existing.rejectReason || '' }) + '></span></div>'
      : mode === 'resubmit' ? '<div class="alert err" style="margin:20px 0 0"><span ' + UI.i18n('idea.rejected', { reason: existing.rejectReason || '' }) + '></span></div>'
      : mode === 'published' ? '<p class="note" style="margin-top:20px"><span class="t-sm" ' + UI.i18n('submit.remoderate') + '></span></p>'
      : mode === 'place' ? '<p class="note" style="margin-top:20px"><span class="t-sm" ' + UI.i18n('submit.onlyPlace') + '></span></p>'
      : locked ? '<p class="note" style="margin-top:20px"><span class="t-sm" ' + UI.i18n(placeLocked ? 'submit.onlyPhotos' : 'submit.photosPlace') + '></span></p>' : '';
    var dis = locked ? ' disabled' : '';

    view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap"><form class="card" novalidate>' +
        '<h1 style="font-size:30px" ' + UI.i18n(TITLE[mode]) + '></h1>' +
        (mode === 'new' ? '<p class="mut" style="margin-top:12px" ' + UI.i18n('submit.lead') + '></p>' : '') + note +
        '<fieldset class="topics"' + dis + '><legend ' + UI.i18n('submit.topic') + '></legend><div class="topic-grid">' +
          window.API.topics.map(function (t) {
            return '<label class="opt sm topic-opt"><input type="radio" name="sb-topic" value="' + t + '"><span><b ' + UI.i18n('topic.' + t) + '></b>' +
              '<small class="hint" ' + UI.i18n('topic.' + t + '.hint') + '></small></span></label>';
          }).join('') +
        '</div></fieldset>' +
        field('sb-title', 'submit.name', '<input class="inp" id="sb-title" maxlength="200"' + dis + '>') +
        field('sb-desc', 'submit.desc', '<textarea class="inp ta" id="sb-desc" maxlength="2000"' + dis + '></textarea>', 'submit.descHint') +
        field('sb-district', 'submit.district', '<select class="sel" id="sb-district" style="width:100%"' + dis + '></select>', 'submit.districtHint') +
        '<div class="fld place-fld"><span class="fw" id="sb-place-label" ' + UI.i18n('place.label') + '></span>' +
          '<p class="hint" id="sb-place-hint" ' + UI.i18n(placeLocked ? 'place.locked' : 'place.hint') + '></p>' +
          '<div class="place-map" id="sb-map" role="application" aria-labelledby="sb-place-label" aria-describedby="sb-place-hint"></div>' +
          '<div class="place-row"><p class="hint" id="sb-place-text" role="status"></p>' +
            (placeLocked ? '' : '<button class="btn s" type="button" id="sb-place-clear" hidden ' + UI.i18n('place.clear') + '></button>') + '</div>' +
        '</div>' +
        '<div class="fld"' + (mode === 'place' ? ' hidden' : '') + '><label for="sb-photo" ' + UI.i18n('submit.photos') + '></label>' +
          '<input class="file-inp" id="sb-photo" type="file" multiple accept="image/jpeg,image/png,image/webp" aria-describedby="sb-photo-hint">' +
          '<p class="hint" id="sb-photo-hint" ' + UI.i18n('submit.photoHint') + '></p>' +
          '<ul class="photo-list" id="sb-photos"></ul>' +
        '</div>' +
        '<label class="opt sm consent"><input type="checkbox" id="sb-consent"' + (existing ? ' checked' : '') + '><span ' + UI.i18n('submit.consent') + '></span></label>' +
        window.PD.note('submit') +
        '<p class="error-text" id="sb-error" role="alert" style="margin-bottom:16px" hidden></p>' +
        '<div class="form-actions">' + BUTTONS[mode].map(function (b) {
          return '<button class="btn ' + (b[2] ? 'p main' : 's main') + '" type="' + (b[2] ? 'submit' : 'button') + '" data-act="' + b[0] + '" ' + UI.i18n(b[1]) + '></button>';
        }).join('') + '</div>' +
      '</form>' +
      (mode === 'new' ? '<aside class="card submit-guide"><h2 ' + UI.i18n('design.guide') + '></h2><ol><li ' + UI.i18n('design.guide1') + '></li><li ' + UI.i18n('design.guide2') + '></li><li ' + UI.i18n('design.guide3') + '></li></ol></aside>' : '') +
      '</div></section>';
    UI.apply(view);

    var form = view.querySelector('form');
    var error = view.querySelector('#sb-error');
    var buttons = [].slice.call(form.querySelectorAll('[data-act]'));
    var districtSel = view.querySelector('#sb-district');
    var draftKey = 'golos.form.' + user.id + '.' + mode + '.' + (existing ? existing.id : 'new');
    var saved = memo(draftKey);
    var start = saved || (existing ? { title: existing.title, description: existing.description, topic: existing.topic } : null);

    if (start) {
      view.querySelector('#sb-title').value = start.title || '';
      view.querySelector('#sb-desc').value = start.description || '';
      var chosen = start.topic && view.querySelector('input[name=sb-topic][value="' + start.topic + '"]');
      if (chosen) chosen.checked = true;
      if (saved && saved.consent) view.querySelector('#sb-consent').checked = true;
    }

    // округ идеи можно выбрать любой; по умолчанию — округ жителя
    window.API.districts().then(function (res) {
      UI.setDistricts(res.groups);
      districtSel.innerHTML = res.groups.map(function (g) {
        return '<optgroup label="' + UI.esc(UI.t(g.title)) + '">' + g.items.map(function (d) {
          return '<option value="' + UI.esc(d.id) + '">' + UI.esc(UI.districtName(d.id)) + '</option>';
        }).join('') + '</optgroup>';
      }).join('');
      districtSel.value = saved && saved.districtId ? saved.districtId : existing ? existing.districtId : user.districtId;
      if (placeReady) placeReady();
    }).catch(function () {});

    // — место на карте: щелчок ставит метку, метку можно перетащить; «Убрать метку» — без места —
    var place = saved && saved.place !== undefined ? saved.place
      : existing && existing.lat != null ? { lat: existing.lat, lon: existing.lon } : null;
    var placeText = view.querySelector('#sb-place-text');
    var placeClear = view.querySelector('#sb-place-clear');
    var placeMap = null, placeMarker = null, placeReady = null;
    function placeSay(key, params, warn) {
      placeText.setAttribute('data-i18n', key);
      placeText.setAttribute('data-i18n-params', JSON.stringify(params || {}));
      placeText.classList.toggle('error-text', !!warn);
      UI.apply(placeText);
    }
    function describePlace(fromUser) {
      if (placeClear) placeClear.hidden = !place;
      if (!place) { placeSay(placeLocked ? 'place.none' : 'place.empty'); return; }
      var code = placeMap && placeMap.geojson ? Geo.districtAt(placeMap.geojson, place.lat, place.lon) : null;
      if (!code) { placeSay('place.inside', { district: '' }); return; }
      if (code !== districtSel.value && autoDistrict && fromUser) {
        districtSel.value = code;
        keep();
        placeSay('place.autoDistrict', { district: UI.districtName(code) });
      } else if (code !== districtSel.value && districtSel.value) {
        placeSay('place.otherDistrict', { district: UI.districtName(code) }, true);
      } else {
        placeSay('place.inside', { district: UI.districtName(code) });
      }
    }
    function setPlace(latlng, fromUser) {
      var code = placeMap.geojson ? Geo.districtAt(placeMap.geojson, latlng.lat, latlng.lng) : 'any';
      if (!code) {
        // вне городского округа метку не ставим
        placeSay('place.outside', null, true);
        if (placeMarker && place) placeMarker.setLatLng([place.lat, place.lon]);
        return;
      }
      place = { lat: Math.round(latlng.lat * 1e6) / 1e6, lon: Math.round(latlng.lng * 1e6) / 1e6 };
      if (!placeMarker) {
        placeMarker = placeMap.L.marker([place.lat, place.lon], { icon: Geo.pin(placeMap.L), draggable: !placeLocked, keyboard: false }).addTo(placeMap.map);
        placeMarker.on('dragend', function () { setPlace(placeMarker.getLatLng(), true); });
      } else {
        placeMarker.setLatLng([place.lat, place.lon]);
      }
      describePlace(fromUser);
      keep();
    }
    if (placeClear) placeClear.addEventListener('click', function () {
      place = null;
      if (placeMarker) { placeMarker.remove(); placeMarker = null; }
      describePlace();
      keep();
    });
    districtSel.addEventListener('change', function () { describePlace(false); });
    Geo.map(view.querySelector('#sb-map'), { zoom: 12, scrollWheelZoom: false }).then(function (m) {
      if (!view.isConnected) { m.map.remove(); return; }
      placeMap = m;
      if (!placeLocked) m.map.on('click', function (e) { setPlace(e.latlng, true); });
      placeReady = function () {
        if (place) return;
        // без метки — карта на округе идеи
        m.borders && m.borders.eachLayer(function (l) { if (l.feature.properties.id === districtSel.value) m.map.fitBounds(l.getBounds(), { padding: [10, 10] }); });
      };
      if (place) { setPlace({ lat: place.lat, lng: place.lon }, false); m.map.setView([place.lat, place.lon], 15); }
      else { describePlace(); if (districtSel.value) placeReady(); }
    }).catch(function () { placeSay('place.mapError', null, true); });

    // — фото: уже загруженные (url) и новые файлы с устройства (file) —
    var photos = PHOTO_MEMO[draftKey] || (existing ? existing.photos : []).map(function (url) { return { url: url, preview: url }; });
    PHOTO_MEMO[draftKey] = photos;
    var picker = view.querySelector('#sb-photo');
    var list = view.querySelector('#sb-photos');
    function paintPhotos() {
      list.innerHTML = photos.map(function (p, i) {
        return '<li><img src="' + UI.esc(p.preview) + '" alt=""><button class="btn s" type="button" data-remove="' + i + '" ' +
          UI.i18nAria('submit.photoRemoveN', { n: i + 1 }) + ' ' + UI.i18n('submit.photoRemove') + '></button></li>';
      }).join('');
      UI.apply(list);
      picker.disabled = photos.length >= MAX_PHOTOS;
    }
    paintPhotos();
    picker.addEventListener('change', function () {
      error.hidden = true;
      var files = [].slice.call(picker.files || []);
      picker.value = '';
      for (var i = 0; i < files.length; i++) {
        var file = files[i];
        if (photos.length >= MAX_PHOTOS) { fail('submit.photoLimit'); break; }
        if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size > 20 * 1024 * 1024) { fail('submit.photoError'); continue; }
        photos.push({ file: file, preview: URL.createObjectURL(file) });
      }
      paintPhotos();
    });
    list.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-remove]');
      if (!btn) return;
      photos.splice(Number(btn.getAttribute('data-remove')), 1);
      paintPhotos();
      picker.focus();
    });
    function uploadPhotos() {
      // по одному: каждый файл уменьшается в браузере и загружается отдельно
      return photos.reduce(function (chain, p) {
        return chain.then(function () {
          if (p.url) return null;
          return window.API.uploadPhoto(p.file).then(function (url) { p.url = url; p.file = null; });
        });
      }, Promise.resolve()).catch(function (err) { err.photo = true; throw err; }).then(function () {
        return photos.map(function (p) { return p.url; });
      });
    }

    // каждое изменение формы сразу запоминается
    function keep() {
      var topic = form.querySelector('input[name=sb-topic]:checked');
      remember(draftKey, {
        topic: topic && topic.value,
        title: view.querySelector('#sb-title').value,
        description: view.querySelector('#sb-desc').value,
        districtId: districtSel.value || null,
        place: place,
        consent: view.querySelector('#sb-consent').checked
      });
    }
    form.addEventListener('input', keep);
    form.addEventListener('change', keep);

    function busy(on) { buttons.forEach(function (b) { b.disabled = on; }); }
    function fail(key, selector) {
      error.setAttribute('data-i18n', key);
      error.hidden = false;
      UI.apply(error);
      busy(false);
      var el = selector && view.querySelector(selector);
      if (el) { el.setAttribute('aria-invalid', 'true'); el.setAttribute('aria-describedby', 'sb-error'); el.focus(); }
    }

    function collect() {
      var topic = form.querySelector('input[name=sb-topic]:checked');
      return {
        topic: topic && topic.value,
        title: view.querySelector('#sb-title').value.trim(),
        description: view.querySelector('#sb-desc').value.trim(),
        districtId: districtSel.value || user.districtId,
        lat: place ? place.lat : null,
        lon: place ? place.lon : null
      };
    }
    function valid(idea) {
      error.hidden = true;
      [].forEach.call(form.querySelectorAll('[aria-invalid]'), function (n) { n.removeAttribute('aria-invalid'); n.removeAttribute('aria-describedby'); });
      if (!idea.topic) { fail('submit.badTopic'); view.querySelector('input[name=sb-topic]').focus(); return false; }
      if (idea.title.length < 3) { fail('submit.badTitle', '#sb-title'); return false; }
      if (idea.description.length < 10) { fail('submit.badDesc', '#sb-desc'); return false; }
      if (!view.querySelector('#sb-consent').checked) { fail('submit.badConsent', '#sb-consent'); return false; }
      return true;
    }
    function confirm(titleKey, textKey, params, go) {
      UI.modal({
        title: UI.t(titleKey),
        text: UI.t(textKey, params),
        actions: [{ label: UI.t('submit.confirmBack') }, { label: UI.t('submit.confirmSend'), primary: true, onClick: go }]
      });
    }
    function changedText(idea) {
      return !existing || idea.title !== existing.title || idea.description !== existing.description ||
        idea.topic !== existing.topic || idea.districtId !== existing.districtId;
    }

    function act(action) {
      var idea = collect();
      if (!valid(idea)) return;
      var params = { topic: UI.t('topic.' + idea.topic), district: UI.districtName(idea.districtId) };
      if (action === 'draft') { run(function () { return save(idea, true); }, 'draft'); return; }
      if (action === 'send') {
        confirm('submit.confirmTitle', 'submit.confirmText', params, function () {
          run(function () {
            if (mode === 'new') return save(idea, false);
            if (mode === 'resubmit') return window.API.resubmitIdea(existing.id, idea);
            return save(idea, false).then(function () { return window.API.submitIdea(existing.id); });
          }, 'sent');
        });
        return;
      }
      if (mode === 'published' && changedText(idea)) {
        confirm('submit.remoderateTitle', 'submit.remoderate', params, function () { run(function () { return save(idea, false); }, 'saved'); });
        return;
      }
      run(function () { return save(idea, false); }, 'saved');
    }
    // создать (в том числе черновик) или сохранить правку
    function save(idea, draft) {
      return uploadPhotos().then(function (urls) {
        idea.photos = urls;
        if (mode === 'new') { idea.draft = draft; return window.API.createIdea(idea); }
        return window.API.updateIdea(existing.id, idea);
      });
    }

    function run(request, kind) {
      busy(true);
      request().then(function (res) { done(kind, res); }).catch(function (err) {
        if (err.status === 401) { Router.go(toLogin); return; }
        fail(err.photo ? 'submit.photoError' : err.status === 429 ? 'submit.limit' : err.status === 409 ? 'submit.conflict' : 'common.error');
      });
    }

    function done(kind, res) {
      forget(draftKey);
      var id = (res && res.id) || (existing && existing.id);
      var until = res && res.editable_until;
      var key = kind === 'draft' ? 'submit.draftSaved'
        : kind === 'sent' ? (until ? 'submit.sentWindow' : 'submit.sent')
        : mode === 'published' && res && res.status === 'moderation' ? 'submit.remoderated'
        : mode === 'window' ? 'submit.saved' : 'submit.savedGeneric';
      var title = kind === 'draft' ? 'submit.draftTitle' : kind === 'sent' ? (until ? 'submit.sentWindowTitle' : 'submit.sentTitle')
        : key === 'submit.remoderated' ? 'submit.sentTitle' : 'submit.savedTitle';
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
          '<div class="card done-card" role="status">' +
            '<span class="done-ico" aria-hidden="true"><svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>' +
            '<h1 id="sb-done-title" ' + UI.i18n(title) + '></h1>' +
            '<p class="mut t-md" id="sb-done-text" ' + UI.i18n(key, until ? { time: UI.formatTime(until) } : null) + '></p>' +
            (kind === 'sent' || key === 'submit.remoderated' ? '<p class="hint" ' + UI.i18n('submit.whatNext') + '></p>' : '') +
            (kind !== 'draft' && window.Push && window.Push.supported ? '<p><a href="#/notifications" ' + UI.i18n('push.cta') + '></a></p>' : '') +
            '<div class="row done-actions">' +
              (until ? '<button class="btn p" type="button" id="sb-now" ' + UI.i18n('idea.sendNow') + '></button>' +
                '<a class="btn s" href="#/edit/' + id + '" ' + UI.i18n('idea.edit') + '></a>' : '') +
              '<a class="btn s" href="#/profile" ' + UI.i18n('my.title') + '></a>' +
              '<a class="btn s" href="#/ideas" ' + UI.i18n('result.toIdeas') + '></a>' +
            '</div>' +
          '</div>' +
        '</div></section>';
      UI.apply(view);
      window.scrollTo(0, 0);
      var head = view.querySelector('#sb-done-title');
      head.setAttribute('tabindex', '-1');
      try { head.focus({ preventScroll: true }); } catch (e) {}
      var now = view.querySelector('#sb-now');
      if (now) now.addEventListener('click', function () {
        now.disabled = true;
        window.API.sendIdea(id).then(function () {
          head.setAttribute('data-i18n', 'submit.sentTitle');
          view.querySelector('#sb-done-text').setAttribute('data-i18n', 'submit.sentNow');
          var edit = view.querySelector('a[href^="#/edit/"]');
          if (edit) edit.remove();
          now.remove();
          UI.apply(view);
          UI.sentNotice();
        }).catch(function () { now.disabled = false; });
      });
      if (kind === 'sent' && !until) UI.sentNotice();
    }

    form.addEventListener('submit', function (e) { e.preventDefault(); act(buttons[0].getAttribute('data-act')); });
    buttons.slice(1).forEach(function (b) { b.addEventListener('click', function () { act(b.getAttribute('data-act')); }); });
  }
})();
