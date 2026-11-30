// Слой API: экраны ходят в backend только через методы API.*.
// Округа на экранах обозначаются кодом ('avtodorozhny'), в backend — числовым id;
// перевод между ними и между статусами делается здесь.
(function () {
  // Адрес backend: при локальной разработке — порт 8000; для размещения задать window.API_BASE.
  var BASE = window.API_BASE != null ? window.API_BASE : 'http://127.0.0.1:8000';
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
    auth = { token: null, user: null };
    write(K_TOKEN, null);
    write(K_USER, null);
  }

  function errorText(data, status) {
    var detail = data && (data.detail || data.message);
    if (Array.isArray(detail)) detail = detail.map(function (item) { return item.msg || String(item); }).join('. ');
    return detail ? String(detail) : 'Ошибка ' + status;
  }

  function call(method, path, body) {
    var headers = { Accept: 'application/json' };
    if (body) headers['Content-Type'] = 'application/json';
    if (auth.token) headers.Authorization = 'Bearer ' + auth.token;
    return fetch(BASE + path, { method: method, headers: headers, body: body ? JSON.stringify(body) : undefined }).then(function (r) {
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
      auth.user = { id: raw.id, phone: raw.phone, role: raw.role, districtId: codeOf(list, raw.district_id) };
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
      photoUrl: raw.photo_url,
      surveyId: raw.survey_id,
      support: { current: raw.support_count, max: raw.support_threshold },
      supported: raw.supported,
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
      votedOptionId: raw.voted_option_id
    };
  }

  function survey(id) {
    return Promise.all([call('GET', '/api/surveys/' + encodeURIComponent(id)), districtList()])
      .then(function (r) { return surveyView(r[0], r[1]); });
  }

  function results(surveyId) {
    return Promise.all([call('GET', '/api/results?survey_id=' + encodeURIComponent(surveyId)), survey(surveyId)]).then(function (r) {
      return {
        surveyId: surveyId,
        final: r[0].status === 'closed',
        total: r[0].total,
        options: r[0].results.map(function (row) {
          return {
            id: row.option_id,
            label: row.text,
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
    return districtList().then(function (list) {
      var params = [];
      if (q.district && q.district !== 'all') params.push('district_id=' + idOf(list, q.district));
      if (q.status && q.status !== 'all') params.push('status=' + encodeURIComponent(q.status));
      return call('GET', '/api/ideas' + (params.length ? '?' + params.join('&') : '')).then(function (items) {
        return items.map(function (raw) { return ideaView(raw, list); });
      });
    });
  }

  window.API = {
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
    support: function (ideaId) {
      return call('POST', '/api/ideas/' + ideaId + '/support').then(function () {
        return ideas().then(function (items) {
          return items.filter(function (i) { return i.id === ideaId; })[0];
        });
      });
    },
    surveys: function () {
      return Promise.all([call('GET', '/api/surveys?status=all'), districtList()]).then(function (r) {
        return r[0].map(function (raw) { return surveyView(raw, r[1]); });
      });
    },
    survey: survey,
    results: results,
    vote: function (surveyId, optionId) {
      return call('POST', '/api/vote', { survey_id: surveyId, option_id: optionId })
        .then(function () { return results(surveyId); });
    },
    requestCode: function (phone) { return call('POST', '/api/auth/request-code', { phone: phone }); },
    verifyCode: function (phone, code) {
      return call('POST', '/api/auth/verify-code', { phone: phone, code: code }).then(function (data) {
        auth.token = data.access_token;
        write(K_TOKEN, auth.token);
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
    isAuthed: function () { return !!(auth.token && auth.user); },
    logout: logout
  };
})();
