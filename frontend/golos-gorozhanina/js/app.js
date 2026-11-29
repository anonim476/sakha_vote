// F.3 «Версия для слабовидящих» (крупный шрифт) и F.4 переключатель РУС / САХА.
// Всё меняется на месте, без перезагрузки; выбор запоминается.
//
// Разметка:  data-i18n="ключ"        — текст элемента
//            data-i18n-aria="ключ"   — aria-label
//            data-i18n-params='{"n":87,"max":150}' — подстановка {n}, {max};
//                                      значение "@ключ" берётся как перевод по ключу
(function () {
  var LANGS = ['ru', 'sah'];
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  };
  var lang = store.get('lang');
  if (LANGS.indexOf(lang) < 0) lang = 'ru';

  // t('ключ', {n: 5}) — текст на текущем языке; если не переведён (пусто), берётся русский.
  function t(key, params) {
    var d = window.I18N || {};
    var s = (d[lang] && d[lang][key]) || (d.ru && d.ru[key]);
    if (s == null) { console.warn('[i18n] нет ключа:', key); return key; }
    return s.replace(/\{(\w+)\}/g, function (m, p) {
      if (!params || !(p in params)) return m;
      var v = params[p];
      return typeof v === 'string' && v.charAt(0) === '@' ? t(v.slice(1)) : v;
    });
  }

  function paramsOf(el) {
    var raw = el.getAttribute('data-i18n-params');
    if (!raw) return null;
    try { return JSON.parse(raw); } catch (e) { return null; }
  }

  function applyLang(next) {
    lang = next;
    document.documentElement.lang = next;
    var i, el, list;
    list = document.querySelectorAll('[data-i18n]');
    for (i = 0; i < list.length; i++) { el = list[i]; el.textContent = t(el.getAttribute('data-i18n'), paramsOf(el)); }
    list = document.querySelectorAll('[data-i18n-aria]');
    for (i = 0; i < list.length; i++) { el = list[i]; el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'), paramsOf(el))); }
    list = document.querySelectorAll('[data-lang]');
    for (i = 0; i < list.length; i++) {
      el = list[i];
      var on = el.getAttribute('data-lang') === next;
      el.classList.toggle('on', on);
      el.setAttribute('aria-pressed', String(on));
    }
    store.set('lang', next);
    document.dispatchEvent(new CustomEvent('langchange', { detail: next }));
  }

  var a11yBtn = document.getElementById('btn-a11y');
  function applyLarge(on) {
    document.documentElement.classList.toggle('large-text', on);
    if (a11yBtn) a11yBtn.setAttribute('aria-pressed', String(on));
    store.set('largeText', on ? '1' : '0');
  }
  if (a11yBtn) a11yBtn.addEventListener('click', function () {
    applyLarge(!document.documentElement.classList.contains('large-text'));
  });

  var btns = document.querySelectorAll('[data-lang]');
  for (var i = 0; i < btns.length; i++) {
    btns[i].addEventListener('click', function (e) { applyLang(e.currentTarget.getAttribute('data-lang')); });
  }

  window.App = { t: t, getLang: function () { return lang; }, setLang: applyLang };
  applyLang(lang);
  applyLarge(store.get('largeText') === '1');
})();
