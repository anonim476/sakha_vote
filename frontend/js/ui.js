// Общие утилиты экранов F.5–F.8: разметка, форматирование, справочник округов,
// модальное окно ошибки (F.8) с фокус-ловушкой.
(function () {
  var UI = window.UI = {};

  UI.esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  UI.el = function (html) {
    var box = document.createElement('div');
    box.innerHTML = String(html).trim();
    return box.firstElementChild;
  };

  // Иконка замка из макета: карточка, которую нельзя поддержать из чужого округа.
  UI.lockIcon = '<svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#5F6B7A" ' +
    'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/></svg>';

  UI.t = function (key, params) { return window.App ? window.App.t(key, params) : key; };
  UI.apply = function (root) { if (window.App) window.App.apply(root); };

  // data-i18n + data-i18n-params в виде строки для шаблона.
  UI.i18n = function (key, params) {
    return 'data-i18n="' + key + '"' + (params ? " data-i18n-params='" + UI.esc(JSON.stringify(params)) + "'" : '');
  };
  UI.i18nAria = function (key, params) {
    return 'data-i18n-aria="' + key + '"' + (params ? " data-i18n-params='" + UI.esc(JSON.stringify(params)) + "'" : '');
  };

  UI.hasKey = function (key) {
    var d = window.I18N || {};
    var lang = window.App ? window.App.getLang() : 'ru';
    return !!((d[lang] && d[lang][key]) || (d.ru && d.ru[key]));
  };

  // — округа: имена приходят данными (B.3), ключ dist.<id> в словаре опционален —
  var names = {};
  UI.setDistricts = function (groups) {
    names = {};
    (groups || []).forEach(function (g) {
      (g.items || []).forEach(function (d) { names[d.id] = d.name; });
    });
  };
  UI.districtName = function (id) {
    if (UI.hasKey('dist.' + id)) return UI.t('dist.' + id);
    return names[id] || id;
  };
  // Родительный падеж для фразы «жители: …» — ключ dist.<id>.of, иначе обычное имя.
  UI.districtOf = function (id) {
    if (UI.hasKey('dist.' + id + '.of')) return UI.t('dist.' + id + '.of');
    return UI.districtName(id);
  };

  // — телефон —
  UI.phoneDigits = function (v) { return String(v || '').replace(/\D/g, ''); };
  UI.normalizePhone = function (v) {
    var d = UI.phoneDigits(v);
    if (d.length === 11 && d.charAt(0) === '8') d = '7' + d.slice(1);
    if (d.length === 10 && d.charAt(0) === '9') d = '7' + d;
    if (d.length !== 11 || d.charAt(0) !== '7') return null;
    return '+' + d;
  };
  UI.formatPhone = function (v) {
    var e164 = UI.normalizePhone(v);
    if (!e164) return String(v || '');
    var d = e164.slice(1);
    return '+7 (' + d.slice(1, 4) + ') ' + d.slice(4, 7) + '-' + d.slice(7, 9) + '-' + d.slice(9, 11);
  };
  UI.maskPhone = function (v) {
    var d = UI.phoneDigits(v);
    if (!d) return '';
    if (d.charAt(0) === '8') d = '7' + d.slice(1);
    if (d.charAt(0) !== '7') d = '7' + d;
    d = d.slice(0, 11);
    var out = '+7';
    if (d.length > 1) out += ' (' + d.slice(1, 4);
    if (d.length >= 5) out += ') ' + d.slice(4, 7);
    if (d.length > 7) out += '-' + d.slice(7, 9);
    if (d.length > 9) out += '-' + d.slice(9, 11);
    return out;
  };

  // Поле номера с маской: курсор остаётся там, где правят (а не прыгает в конец);
  // Backspace / Delete рядом со скобкой или дефисом стирают ближайшую цифру.
  UI.bindPhoneInput = function (inp, onChange) {
    function digitsIn(text) { return UI.phoneDigits(text).length; }
    function caretAfter(value, n) {
      if (n <= 0) return Math.min(value.length, value.indexOf('7') + 1 || value.length);
      var seen = 0;
      for (var i = 0; i < value.length; i++) {
        if (/\d/.test(value.charAt(i)) && ++seen === n) return i + 1;
      }
      return value.length;
    }
    function apply(raw, caretDigits) {
      var d = UI.phoneDigits(raw);
      // маска сама дописывает 7 впереди, если номер начали без кода страны
      if (d && d.charAt(0) !== '7' && d.charAt(0) !== '8') caretDigits += 1;
      var masked = UI.maskPhone(raw);
      inp.value = masked;
      var pos = caretAfter(masked, Math.min(caretDigits, digitsIn(masked)));
      try { inp.setSelectionRange(pos, pos); } catch (e) {}
      if (onChange) onChange();
    }
    inp.addEventListener('keydown', function (e) {
      if ((e.key !== 'Backspace' && e.key !== 'Delete') || inp.selectionStart !== inp.selectionEnd) return;
      var v = inp.value, pos = inp.selectionStart;
      var i = e.key === 'Backspace' ? pos - 1 : pos;
      // перешагиваем скобки, пробелы и дефисы до цифры
      while (i >= 0 && i < v.length && !/\d/.test(v.charAt(i))) i += e.key === 'Backspace' ? -1 : 1;
      if (i < 0 || i >= v.length || i < 2) return;  // «+7» не стираем по одной цифре
      e.preventDefault();
      apply(v.slice(0, i) + v.slice(i + 1), digitsIn(v.slice(0, i)));
    });
    inp.addEventListener('input', function () {
      var pos = inp.selectionStart == null ? inp.value.length : inp.selectionStart;
      apply(inp.value, digitsIn(inp.value.slice(0, pos)));
    });
  };

  // — даты: по-русски «3 декабря 2026», на саха «2026 с. ахсынньы 3 күнэ» (своя таблица: саха-локаль в браузерах не гарантирована) —
  var MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
  var MONTHS_NOM = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь'];
  var MONTHS_SAH = ['тохсунньу', 'олунньу', 'кулун тутар', 'муус устар', 'ыам ыйа', 'бэс ыйа', 'от ыйа', 'атырдьах ыйа', 'балаҕан ыйа', 'алтынньы', 'сэтинньи', 'ахсынньы'];
  function sakha() { return !!window.App && window.App.getLang() === 'sah'; }
  UI.formatDate = function (iso) {
    if (!iso) return '';
    if (/^\d{4}-\d{2}$/.test(iso)) {
      var m = parseInt(iso.slice(5), 10) - 1;
      return sakha() ? iso.slice(0, 4) + ' с. ' + MONTHS_SAH[m] : MONTHS_NOM[m] + ' ' + iso.slice(0, 4);
    }
    var d = new Date(String(iso).slice(0, 10) + 'T00:00:00');
    if (isNaN(d.getTime())) return String(iso);
    if (sakha()) return d.getFullYear() + ' с. ' + MONTHS_SAH[d.getMonth()] + ' ' + d.getDate() + ' күнэ';
    return d.getDate() + ' ' + MONTHS[d.getMonth()] + ' ' + d.getFullYear();
  };

  UI.formatTime = function (iso) {
    return new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
  };

  UI.percent = function (part, total) { return total > 0 ? Math.round(part * 100 / total) : 0; };

  // — модальное окно (F.8). actions: [{label, primary, onClick, close}] —
  UI.modal = function (opts) {
    var prev = document.activeElement;
    var ov = document.createElement('div');
    ov.className = 'ov';
    ov.innerHTML =
      '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="ui-modal-title" aria-describedby="ui-modal-text">' +
        '<h2 id="ui-modal-title" style="font-size:26px"></h2>' +
        '<p id="ui-modal-text" class="mut" style="margin:12px 0 24px"></p>' +
        '<div class="row" style="justify-content:center;gap:12px"></div>' +
      '</div>';
    var title = ov.querySelector('#ui-modal-title');
    var text = ov.querySelector('#ui-modal-text');
    var bar = ov.querySelector('.row');
    title.textContent = opts.title || '';
    text.textContent = opts.text || '';
    var behind = [].slice.call(document.body.children).filter(function (n) { return !n.inert; });
    behind.forEach(function (n) { n.inert = true; });
    document.body.appendChild(ov);

    var actions = opts.actions && opts.actions.length ? opts.actions : [{ label: UI.t('dup.close'), primary: true }];

    function close() {
      document.removeEventListener('keydown', onKey, true);
      ov.remove();
      behind.forEach(function (n) { n.inert = false; });
      if (prev && prev.focus) { try { prev.focus(); } catch (e) {} }
    }

    actions.forEach(function (a) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn ' + (a.primary ? 'p' : 's');
      b.textContent = a.label;
      b.addEventListener('click', function () {
        if (a.onClick) a.onClick(close);
        if (a.close !== false) close();
      });
      bar.appendChild(b);
    });

    function onKey(e) {
      if (e.key === 'Escape') { e.preventDefault(); close(); return; }
      if (e.key !== 'Tab') return;
      var f = [].slice.call(ov.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
        .filter(function (n) { return !n.disabled && n.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    document.addEventListener('keydown', onKey, true);
    ov.addEventListener('mousedown', function (e) { if (e.target === ov) close(); });

    var firstBtn = bar.querySelector('button');
    if (firstBtn) firstBtn.focus();
    return close;
  };

  // Идея ушла модератору: заметное подтверждение, чтобы было видно, что отправка сработала.
  UI.sentNotice = function () {
    UI.modal({ title: UI.t('submit.sentTitle'), text: UI.t('submit.sentNotice'), actions: [{ label: UI.t('submit.ok'), primary: true }] });
  };

  // Шапка: «Вход на платформу» превращается в номер вошедшего пользователя.
  UI.syncHeader = function () {
    var staff = document.getElementById('moderation-link');
    if (staff) staff.hidden = !(window.API && window.API.isStaff());
    var a = document.getElementById('auth-link');
    if (!a) return;
    var user = window.API && window.API.auth().user;
    // на узком экране вместо длинных подписей — короткие «Войти» и «Профиль»
    if (user && user.phone) {
      a.innerHTML = '<span class="full">' + UI.esc(UI.formatPhone(user.phone)) + '</span><span class="short" data-i18n="nav.profile"></span>';
      a.setAttribute('href', '#/profile');
    } else {
      a.innerHTML = '<span class="full" data-i18n="top.guest"></span><span class="short" data-i18n="top.enter"></span>';
      a.setAttribute('href', '#/login');
    }
    UI.apply(a);
  };
})();
