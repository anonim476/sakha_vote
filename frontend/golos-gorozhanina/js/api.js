(function () {
  var base = window.API_BASE || 'http://127.0.0.1:8000';
  var tokenKey = 'golos.token';
  var userKey = 'golos.user';
  function read(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }
  function request(path, options) {
    options = options || {};
    var headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    var token = read(tokenKey);
    if (token) headers.Authorization = 'Bearer ' + token;
    return fetch(base + path, Object.assign({}, options, { headers: headers })).then(function (res) {
      return res.text().then(function (body) {
        var data = null;
        if (body) { try { data = JSON.parse(body); } catch (e) { data = { detail: body }; } }
        if (!res.ok) {
          var detail = data && (data.detail || data.message);
          if (Array.isArray(detail)) detail = detail.map(function (item) { return item.msg || item.message || String(item); }).join('. ');
          if (detail && typeof detail === 'object') detail = detail.message || JSON.stringify(detail);
          var err = new Error(detail || ('Ошибка ' + res.status));
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }
  var api = {
    base: base,
    requestCode: function (phone) { return request('/api/auth/request-code', { method: 'POST', body: JSON.stringify({ phone: phone }) }); },
    verifyCode: function (phone, code, districtId) {
      return request('/api/auth/verify-code', { method: 'POST', body: JSON.stringify({ phone: phone, code: code, district_id: districtId || null }) }).then(function (data) {
        write(tokenKey, data.access_token);
        write(userKey, JSON.stringify(data.user || {}));
        return data;
      });
    },
    me: function () { return request('/api/auth/me'); },
    setDistrict: function (districtId) { return request('/api/auth/district', { method: 'POST', body: JSON.stringify({ district_id: districtId }) }); },
    moderatorQueue: function () { return request('/api/admin/moderation/queue'); },
    users: function () { return request('/api/admin/users'); },
    setRole: function (userId, role) { return request('/api/admin/users/' + userId + '/role', { method: 'PATCH', body: JSON.stringify({ role: role }) }); },
    moderate: function (ideaId, decision, reason) { return request('/api/admin/ideas/' + ideaId + '/moderate', { method: 'POST', body: JSON.stringify({ decision: decision, reason: reason || null }) }); },
    ideas: function () { return request('/api/ideas'); },
    surveys: function () { return request('/api/surveys'); },
    support: function (ideaId) { return request('/api/ideas/' + ideaId + '/support', { method: 'POST' }); },
    vote: function (surveyId, optionId) { return request('/api/vote', { method: 'POST', body: JSON.stringify({ survey_id: surveyId, option_id: optionId }) }); },
    createIdea: function (payload) { return request('/api/ideas', { method: 'POST', body: JSON.stringify(payload) }); },
    logout: function () { try { localStorage.removeItem(tokenKey); localStorage.removeItem(userKey); } catch (e) {} },
    token: function () { return read(tokenKey); },
    user: function () { var raw = read(userKey); try { return raw ? JSON.parse(raw) : null; } catch (e) { return null; } }
  };
  window.GolosApi = api;
  window.GolosSession = { token: tokenKey, user: userKey };
})();
