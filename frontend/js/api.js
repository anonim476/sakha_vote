// Слой API: экраны ходят в backend только через методы API.*.
// Округа на экранах обозначаются кодом ('avtodorozhny'), в backend — числовым id;
// перевод между ними и между статусами делается здесь.
(function () {
  // Frontend на отдельном порту (локальная разработка) ходит на :8000,
  // а при раздаче самим backend — на тот же адрес.
  var separate = location.protocol === 'file:' || location.port === '8778';
  var BASE = window.API_BASE != null ? window.API_BASE : (separate ? 'http://127.0.0.1:8000' : '');
  var K_TOKEN = 'golos.token';
  var K_USER = 'golos.user';
  var STATUS = { in_progress: 'work', completed: 'done', ready_for_survey: 'ready' };

  function read(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function write(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function readUser() {
    try { return JSON.parse(read(K_USER)); } catch (e) { return null; }
  }

  var auth = { token: read(K_TOKEN), user: readUser() };

  function logout() {
    // при выходе это устройство перестаёт получать уведомления прежнего жителя
    if (auth.token && window.Push) window.Push.forget(auth.token);
    auth = { token: null, user: null };
    write(K_TOKEN, null);
    write(K_USER, null);
  }

  function errorText(data, status) {
    var detail = data && (data.detail || data.message);
    if (Array.isArray(detail)) detail = detail.map(function (item) { return item.msg || String(item); }).join('. ');
    // сервер отвечает по-английски: показываем перевод из словаря (ключи srv.*), если он есть
    if (detail && window.UI && UI.hasKey('srv.' + detail)) return UI.t('srv.' + detail);
    return detail ? String(detail) : (window.UI ? UI.t('common.error') : 'Ошибка ' + status);
  }

  // Фото уменьшается в браузере до 1600 px и пересохраняется в JPEG: файл легче, а данные о месте съёмки (EXIF) не уходят.
  function shrinkPhoto(file) {
    var MAX = 1600;
    function draw(img, w, h) {
      var k = Math.min(1, MAX / Math.max(w, h));
      var canvas = document.createElement('canvas');
      canvas.width = Math.round(w * k);
      canvas.height = Math.round(h * k);
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      return new Promise(function (resolve) { canvas.toBlob(function (b) { resolve(b || file); }, 'image/jpeg', 0.85); });
    }
    if (window.createImageBitmap) {
      return createImageBitmap(file).then(function (bmp) { return draw(bmp, bmp.width, bmp.height); }).catch(function () { return file; });
    }
    return new Promise(function (resolve) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () { URL.revokeObjectURL(url); draw(img, img.naturalWidth, img.naturalHeight).then(resolve); };
      img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }

  function call(method, path, body) {
    var headers = { Accept: 'application/json' };
    if (body) headers['Content-Type'] = 'application/json';
    if (auth.token) headers.Authorization = 'Bearer ' + auth.token;
    return fetch(BASE + path, { method: method, headers: headers, cache: 'no-store', body: body ? JSON.stringify(body) : undefined }).catch(function () {
      // сервер не ответил (нет интернета или сервер недоступен): понятный текст вместо «Failed to fetch»
      var err = new Error(window.UI ? UI.t('common.offline') : 'Нет связи с сервером');
      err.status = 0;
      throw err;
    }).then(function (r) {
      return r.text().then(function (text) {
        var data = null;
        if (text) { try { data = JSON.parse(text); } catch (e) { data = { detail: text }; } }
        if (!r.ok) {
          // просроченный токен: выходим, чтобы экраны предложили войти заново
          if (r.status === 401 && headers.Authorization) logout();
          var err = new Error(errorText(data, r.status));
          err.status = r.status;
          throw err;
        }
        return data;
      });
    });
  }

  // — округа —
  var districtsPromise = null;
  function districtList() {
    if (!districtsPromise) {
      districtsPromise = call('GET', '/api/districts').catch(function (e) { districtsPromise = null; throw e; });
    }
    return districtsPromise;
  }
  function codeOf(list, id) {
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i].code;
    return null;
  }
  function idOf(list, code) {
    for (var i = 0; i < list.length; i++) if (list[i].code === code) return list[i].id;
    return null;
  }

  function saveUser(raw) {
    return districtList().then(function (list) {
      auth.user = { id: raw.id, phone: raw.phone, role: raw.role, districtId: codeOf(list, raw.district_id), lockedUntil: raw.district_locked_until || null, displayName: raw.display_name || null };
      write(K_USER, JSON.stringify(auth.user));
      return auth.user;
    });
  }

  function ideaView(raw, list) {
    var districtId = codeOf(list, raw.district_id);
    return {
      id: raw.id,
      title: raw.title,
      description: raw.description,
      districtId: districtId,
      status: STATUS[raw.status] || raw.status,
      date: raw.created_at,
      rejectReason: raw.reject_reason,
      photoUrl: raw.photo_url,
      topic: raw.topic,
      editableUntil: raw.editable_until,
      authorId: raw.author_id,
      photos: (raw.photos || []).filter(function (p) { return p.kind === 'problem'; }).map(function (p) { return p.url; }),
      lat: raw.lat == null ? null : raw.lat,
      lon: raw.lon == null ? null : raw.lon,
      resultPhotos: (raw.photos || []).filter(function (p) { return p.kind === 'result'; }).map(function (p) { return p.url; }),
      possibleDuplicateOf: raw.possible_duplicate_of,
      deletionRequestedAt: raw.deletion_requested_at,
      resultPhoto: raw.result_photo_url,
      resultComment: raw.result_comment,
      assignee: raw.assignee,
      deadline: raw.deadline,
      surveyId: raw.survey_id,
      support: { current: raw.support_count, max: raw.support_threshold },
      supported: raw.supported,
      commentCount: raw.comment_count || 0,
      canSupport: !!(auth.user && auth.user.districtId === districtId)
    };
  }

  function surveyView(raw, list) {
    var now = Date.now();
    var started = !raw.starts_at || new Date(raw.starts_at).getTime() <= now;
    var ended = !!raw.ends_at && new Date(raw.ends_at).getTime() < now;
    var districtId = raw.scope === 'district' ? codeOf(list, raw.district_id) : null;
    return {
      id: raw.id,
      question: raw.title,
      districtId: districtId,
      endsAt: raw.ends_at,
      active: raw.status === 'active' && started && !ended,
      canVote: !districtId || !!(auth.user && auth.user.districtId === districtId),
      options: raw.options.map(function (o) { return { id: o.id, label: o.text }; }),
      votedOptionId: raw.voted_option_id,
      votesTotal: raw.votes_total || 0,
      ideaId: raw.idea_id || null,
      photo: raw.photo_url || null,
      topic: raw.topic || null
    };
  }

  // Вопрос и варианты голосования на языке интерфейса: на саха — машинный перевод с сервера (кэш там же и здесь).
  var surveyMemo = {};
  function uiLang() { return window.App ? window.App.getLang() : 'ru'; }
  function localizeSurveys(list) {
    var lang = uiLang();
    if (lang === 'ru' || !list.length) return Promise.resolve(list);
    if (!translationStatus) translationStatus = call('GET', '/api/translations/status').catch(function () { return { enabled: false }; });
    return translationStatus.then(function (st) {
      if (!st || !st.enabled) return list;
      var need = list.filter(function (s) { return !surveyMemo[lang + '|' + s.id + '|' + s.question]; });
      var chunks = [];
      for (var k = 0; k < need.length; k += 50) chunks.push(need.slice(k, k + 50));
      return Promise.all(chunks.map(function (part) {
        return call('POST', '/api/translations/surveys', { ids: part.map(function (s) { return s.id; }), lang: lang }).then(function (res) {
          (res.items || []).forEach(function (t) {
            var src = part.filter(function (s) { return s.id === t.id; })[0];
            if (src) surveyMemo[lang + '|' + src.id + '|' + src.question] = t;
          });
        }).catch(function () {});
      })).then(function () {
        list.forEach(function (s) {
          var t = surveyMemo[lang + '|' + s.id + '|' + s.question];
          if (!t || !t.translated) return;
          var opt = {};
          (t.options || []).forEach(function (o) { opt[o.id] = o.text; });
          s.questionOrig = s.question;
          s.question = t.title;
          s.translated = true;
          s.options.forEach(function (o) { if (opt[o.id]) o.label = opt[o.id]; });
        });
        return list;
      });
    });
  }

  function survey(id) {
    return Promise.all([call('GET', '/api/surveys/' + encodeURIComponent(id)), districtList()])
      .then(function (r) { return surveyView(r[0], r[1]); })
      .then(function (s) { return localizeSurveys([s]).then(function () { return s; }); });
  }

  function results(surveyId) {
    return Promise.all([call('GET', '/api/results?survey_id=' + encodeURIComponent(surveyId)), survey(surveyId)]).then(function (r) {
      return {
        surveyId: surveyId,
        final: r[0].status === 'closed',
        total: r[0].total,
        options: r[0].results.map(function (row) {
          var own = r[1].options.filter(function (o) { return o.id === row.option_id; })[0];
          return {
            id: row.option_id,
            label: own ? own.label : row.text,
            votes: row.votes,
            pct: row.percent,
            mine: r[1].votedOptionId === row.option_id
          };
        })
      };
    });
  }

  function ideas(query) {
    var q = query || {};
    return Promise.all([call('GET', '/api/ideas' + (q.mine ? '?mine=true' : '')), districtList()]).then(function (r) {
      return r[0].map(function (raw) { return ideaView(raw, r[1]); }).filter(function (i) {
        return (!q.district || q.district === 'all' || i.districtId === q.district) &&
          (!q.status || q.status === 'all' || i.status === q.status) &&
          (!q.topic || q.topic === 'all' || i.topic === q.topic);
      });
    });
  }

  function ideaBody(idea, list) {
    return {
      title: idea.title,
      description: idea.description,
      district_id: idOf(list, idea.districtId),
      photos: idea.photos || (idea.photoUrl ? [idea.photoUrl] : []),
      lat: idea.lat == null ? null : idea.lat,
      lon: idea.lon == null ? null : idea.lon,
      topic: idea.topic || 'other',
      draft: !!idea.draft
    };
  }

  function commentsOf(path) {
    return Promise.all([call('GET', path), districtList()]).then(function (r) {
      return r[0].map(function (c) { return { id: c.id, text: c.text, date: c.created_at, mine: c.mine, reported: c.reported, author: c.author, districtId: codeOf(r[1], c.district_id) }; });
    });
  }

  var translationStatus = null;
  var translationMemo = {};

  window.API = {
    topics: ['urban', 'roads_utilities', 'education', 'culture', 'sport_social', 'economy', 'other'],
    districts: function () {
      return districtList().then(function (list) {
        var groups = ['cities', 'micro', 'villages', 'nasleg'].map(function (g) {
          return {
            title: 'district.' + g,
            items: list.filter(function (d) { return d.group === g; })
              .map(function (d) { return { id: d.code, name: d.name }; })
          };
        });
        return { groups: groups };
      });
    },
    ideas: ideas,
    createIdea: function (idea) {
      return districtList().then(function (list) {
        return call('POST', '/api/ideas', ideaBody(idea, list));
      });
    },
    // автор правит идею, пока её не увидел модератор, или отправляет сразу
    updateIdea: function (ideaId, idea) {
      return districtList().then(function (list) {
        return call('PUT', '/api/ideas/' + ideaId + '/edit', ideaBody(idea, list));
      });
    },
    uploadPhoto: function (file) {
      return shrinkPhoto(file).then(function (blob) {
        var headers = { Accept: 'application/json' };
        if (auth.token) headers.Authorization = 'Bearer ' + auth.token;
        return fetch(BASE + '/api/uploads', { method: 'POST', headers: headers, body: blob });
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (data) {
          if (!r.ok) { var err = new Error(errorText(data, r.status)); err.status = r.status; throw err; }
          return data.url;
        });
      });
    },
    updateProfile: function (name) { return call('PATCH', '/api/auth/me', { display_name: name || null }).then(saveUser); },
    reportComment: function (id, reason) { return call('POST', '/api/comments/' + id + '/report', { reason: reason }); },
    // полная карточка идеи с историей
    idea: function (ideaId) {
      return Promise.all([call('GET', '/api/ideas/' + encodeURIComponent(ideaId)), districtList()]).then(function (r) {
        var view = ideaView(r[0], r[1]);
        view.authorName = r[0].author_name;
        view.events = r[0].events || [];
        return view;
      });
    },
    submitIdea: function (ideaId) { return call('POST', '/api/ideas/' + ideaId + '/submit'); },
    deleteIdea: function (ideaId) { return call('DELETE', '/api/ideas/' + ideaId); },
    requestDeletion: function (ideaId, reason) { return call('POST', '/api/ideas/' + ideaId + '/deletion-request', { reason: reason }); },
    cancelSupport: function (ideaId) { return call('DELETE', '/api/ideas/' + ideaId + '/support'); },
    cancelVote: function (surveyId) { return call('DELETE', '/api/vote/' + encodeURIComponent(surveyId)); },
    sendIdea: function (ideaId) { return call('POST', '/api/ideas/' + ideaId + '/send'); },
    resubmitIdea: function (ideaId, idea) {
      return districtList().then(function (list) {
        return call('PUT', '/api/ideas/' + ideaId + '/resubmit', ideaBody(idea, list));
      });
    },
    support: function (ideaId) {
      return call('POST', '/api/ideas/' + ideaId + '/support').then(function () {
        return ideas().then(function (items) {
          return items.filter(function (i) { return i.id === ideaId; })[0];
        });
      });
    },
    surveys: function () {
      return Promise.all([call('GET', '/api/surveys?status=all'), districtList()]).then(function (r) {
        return localizeSurveys(r[0].map(function (raw) { return surveyView(raw, r[1]); }));
      });
    },
    survey: survey,
    comments: function (surveyId) { return commentsOf('/api/surveys/' + encodeURIComponent(surveyId) + '/comments'); },
    addComment: function (surveyId, text) { return call('POST', '/api/surveys/' + encodeURIComponent(surveyId) + '/comments', { text: text }); },
    results: results,
    vote: function (surveyId, optionId) {
      return call('POST', '/api/vote', { survey_id: surveyId, option_id: optionId })
        .then(function () { return results(surveyId); });
    },
    requestCode: function (phone) { return call('POST', '/api/auth/request-code', { phone: phone }); },
    verifyCode: function (phone, code, adult, consent) {
      return call('POST', '/api/auth/verify-code', { phone: phone, code: code, adult: !!adult, consent: !!consent }).then(function (data) {
        auth.token = data.access_token;
        write(K_TOKEN, auth.token);
        if (adult) write('golos.adult', '1');
        if (consent) write('golos.consent', '1');
        return saveUser(data.user).then(function (user) { return { user: user }; });
      });
    },
    setDistrict: function (code) {
      return districtList().then(function (list) {
        return call('POST', '/api/auth/district', { district_id: idOf(list, code) }).then(saveUser);
      });
    },
    // роль и округ могли измениться на сервере
    refresh: function () {
      if (!auth.token) return Promise.resolve(null);
      return call('GET', '/api/auth/me').then(saveUser);
    },
    auth: function () { return auth; },
    adultConfirmed: function () { return read('golos.adult') === '1'; },
    consentGiven: function () { return read('golos.consent') === '1'; },
    // уведомления о моих идеях: limit=0 — только число новых
    notifications: function (limit) { return call('GET', '/api/notifications?limit=' + (limit || 0)); },
    // Машинный перевод опубликованных идей на язык интерфейса (Яндекс Переводчик на сервере).
    // Возвращает { id: {title, description, translated} }; если перевод выключен или недоступен — пустой объект.
    translateIdeas: function (ideas, lang) {
      var list = (ideas || []).filter(function (i) { return i && i.id; });
      if (!list.length) return Promise.resolve({});
      if (!translationStatus) translationStatus = call('GET', '/api/translations/status').catch(function () { return { enabled: false }; });
      return translationStatus.then(function (st) {
        if (!st || !st.enabled) return {};
        var out = {}, need = [];
        list.forEach(function (i) {
          var key = lang + '|' + i.id + '|' + i.title + '|' + (i.description || '');
          if (translationMemo[key]) out[i.id] = translationMemo[key];
          else need.push(i);
        });
        if (!need.length) return out;
        var chunks = [];
        for (var k = 0; k < need.length; k += 50) chunks.push(need.slice(k, k + 50));
        return Promise.all(chunks.map(function (part) {
          return call('POST', '/api/translations', { ids: part.map(function (i) { return i.id; }), lang: lang }).then(function (res) {
            (res.items || []).forEach(function (t) {
              var src = part.filter(function (i) { return i.id === t.id; })[0];
              if (!src) return;
              translationMemo[lang + '|' + src.id + '|' + src.title + '|' + (src.description || '')] = t;
              out[t.id] = t;
            });
          }).catch(function () {});
        })).then(function () { return out; });
      });
    },
    readNotifications: function () { return call('POST', '/api/notifications/read'); },
    // уведомления на телефон (Web Push)
    pushStatus: function () { return call('GET', '/api/notifications/push'); },
    pushSubscribe: function (sub, lang) { var j = sub.toJSON(); return call('POST', '/api/notifications/push', { endpoint: j.endpoint, keys: j.keys, lang: lang }); },
    pushUnsubscribe: function (endpoint, token) {
      var headers = { 'Content-Type': 'application/json' };
      var t = token || auth.token;
      if (t) headers.Authorization = 'Bearer ' + t;
      return fetch(BASE + '/api/notifications/push/off', { method: 'POST', headers: headers, body: JSON.stringify({ endpoint: endpoint }) });
    },
    // персональные данные: выгрузка своих данных и удаление аккаунта
    exportData: function () { return call('GET', '/api/auth/me/export'); },
    deleteAccount: function () { return call('DELETE', '/api/auth/me').then(function () { logout(); }); },
    isAuthed: function () { return !!(auth.token && auth.user); },
    isStaff: function () { return !!(auth.user && (auth.user.role === 'moderator' || auth.user.role === 'admin')); },
    logout: logout,

    // — модерация (moderation.html): ответы backend без преобразования —
    districtNames: function () {
      return districtList().then(function (list) {
        var names = {};
        list.forEach(function (d) { names[d.id] = d.name; });
        return names;
      });
    },
    allIdeas: function () { return call('GET', '/api/admin/ideas'); },
    returnForRevision: function (ideaId, reason) { return call('POST', '/api/admin/ideas/' + ideaId + '/revision', { reason: reason }); },
    decideDeletion: function (ideaId, approve, reason) { return call('POST', '/api/admin/ideas/' + ideaId + '/deletion', { approve: approve, reason: reason || null }); },
    removeIdea: function (ideaId, reason) { return call('POST', '/api/admin/ideas/' + ideaId + '/remove', { reason: reason }); },
    ideaComments: function (ideaId) { return commentsOf('/api/ideas/' + encodeURIComponent(ideaId) + '/comments'); },
    addIdeaComment: function (ideaId, text) { return call('POST', '/api/ideas/' + encodeURIComponent(ideaId) + '/comments', { text: text }); },
    ballots: function (surveyId) { return call('GET', '/api/admin/surveys/' + surveyId + '/ballots'); },
    activeSurveys: function () { return call('GET', '/api/surveys'); },
    surveyResults: function (surveyId) { return call('GET', '/api/results?survey_id=' + surveyId); },
    createSurvey: function (survey) { return call('POST', '/api/admin/surveys', survey); },
    closeSurvey: function (surveyId) { return call('POST', '/api/admin/surveys/' + surveyId + '/close'); },
    updateStatus: function (ideaId, update) { return call('PATCH', '/api/admin/ideas/' + ideaId + '/status', update); },
    moderatorQueue: function () { return call('GET', '/api/admin/moderation/queue'); },
    moderate: function (ideaId, decision, reason, topic) {
      return call('POST', '/api/admin/ideas/' + ideaId + '/moderate', { decision: decision, reason: reason || null, topic: topic || null });
    },
    actions: function () { return call('GET', '/api/admin/actions'); },
    adminComments: function () { return call('GET', '/api/admin/comments'); },
    dismissReports: function (id) { return call('POST', '/api/admin/comments/' + id + '/dismiss'); },
    hideComment: function (id, hidden) { return call('PATCH', '/api/admin/comments/' + id, { hidden: hidden }); },
    users: function (query) {
      var q = query || {};
      return call('GET', '/api/admin/users?q=' + encodeURIComponent(q.q || '') + '&role=' + encodeURIComponent(q.role || '') +
        '&limit=' + (q.limit || 20) + '&offset=' + (q.offset || 0));
    },
    setRole: function (userId, role) { return call('PATCH', '/api/admin/users/' + userId + '/role', { role: role }); }
  };
})();
