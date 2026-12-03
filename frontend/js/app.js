// F.3 «Версия для слабовидящих» (крупный шрифт) и F.4 переключатель РУС / САХА.
// Всё меняется на месте, без перезагрузки; выбор запоминается.
//
// Разметка:  data-i18n="ключ"        — текст элемента
//            data-i18n-aria="ключ"   — aria-label
//            data-i18n-alt="ключ"    — alt картинки
//            data-i18n-params='{"n":87,"max":150}' — подстановка {n}, {max};
//                                      значение "@ключ" берётся как перевод по ключу
// Экраны, отрисованные из JS, вызывают App.apply(корень) после вставки разметки.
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
    var s;
    // склонения: ключи «ключ.one / .few / .many» выбираются по числу n
    if (params && typeof params.n === 'number' && d.ru && d.ru[key + '.many'] && window.Intl && Intl.PluralRules) {
      var form = new Intl.PluralRules('ru').select(params.n);
      var full = key + '.' + (form === 'one' || form === 'few' ? form : 'many');
      s = (d[lang] && d[lang][full]) || d.ru[full];
    }
    if (!s) s = (d[lang] && d[lang][key]) || (d.ru && d.ru[key]);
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

  // Перевод всех размеченных элементов внутри root (root сам может быть размеченным).
  function apply(root) {
    root = root || document;
    var i, el, list;
    if (root.nodeType === 1 && root.getAttribute('data-i18n')) {
      root.textContent = t(root.getAttribute('data-i18n'), paramsOf(root));
    }
    if (root.nodeType === 1 && root.getAttribute('data-i18n-aria')) {
      root.setAttribute('aria-label', t(root.getAttribute('data-i18n-aria'), paramsOf(root)));
    }
    if (!root.querySelectorAll) return;
    list = root.querySelectorAll('[data-i18n]');
    for (i = 0; i < list.length; i++) { el = list[i]; el.textContent = t(el.getAttribute('data-i18n'), paramsOf(el)); }
    list = root.querySelectorAll('[data-i18n-aria]');
    for (i = 0; i < list.length; i++) { el = list[i]; el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'), paramsOf(el))); }
    list = root.querySelectorAll('[data-i18n-alt]');
    for (i = 0; i < list.length; i++) { el = list[i]; el.setAttribute('alt', t(el.getAttribute('data-i18n-alt'))); }
  }

  function applyLang(next) {
    lang = next;
    document.documentElement.lang = next;
    apply(document);
    var i, el, list = document.querySelectorAll('[data-lang]');
    for (i = 0; i < list.length; i++) {
      el = list[i];
      var on = el.getAttribute('data-lang') === next;
      el.classList.toggle('on', on);
      el.setAttribute('aria-pressed', String(on));
    }
    store.set('lang', next);
    document.dispatchEvent(new CustomEvent('langchange', { detail: next }));
  }

  // Версия для слабовидящих: размер шрифта (100/125/150%) и цветовая схема, выбор запоминается.
  var a11yBtn = document.getElementById('btn-a11y');
  var a11yPanel = document.getElementById('a11y-panel');
  var root = document.documentElement;
  var view = { fs: store.get('fontScale') || (store.get('largeText') === '1' ? '125' : '100'), theme: store.get('theme') || '' };

  function applyView() {
    root.classList.remove('fs-125', 'fs-150', 'theme-bw', 'theme-wb');
    if (view.fs !== '100') root.classList.add('fs-' + view.fs);
    if (view.theme) root.classList.add('theme-' + view.theme);
    var opts = document.querySelectorAll('[data-fs],[data-theme]');
    for (var k = 0; k < opts.length; k++) {
      var o = opts[k];
      var on = o.hasAttribute('data-fs') ? o.getAttribute('data-fs') === view.fs : o.getAttribute('data-theme') === view.theme;
      o.setAttribute('aria-pressed', String(on));
    }
    if (a11yBtn) a11yBtn.setAttribute('aria-pressed', String(view.fs !== '100' || !!view.theme));
    store.set('fontScale', view.fs);
    store.set('theme', view.theme);
  }

  // панель — модальное окно по центру экрана: затемнение, крестик, Esc, фокус не уходит из окна
  var a11yOv = document.getElementById('a11y-ov');
  if (a11yOv) document.body.appendChild(a11yOv);
  var a11yBehind = [];

  function togglePanel(open) {
    if (!a11yOv || !a11yBtn) return;
    if (open === !a11yOv.hidden) return;
    a11yOv.hidden = !open;
    root.classList.toggle('a11y-active', open);
    a11yBtn.setAttribute('aria-expanded', String(open));
    if (open) {
      a11yBehind = [].slice.call(document.body.children).filter(function (n) { return n !== a11yOv && !n.inert; });
      a11yBehind.forEach(function (n) { n.inert = true; });
      var first = a11yPanel.querySelector('[aria-pressed=true]') || a11yPanel.querySelector('button');
      if (first) first.focus();
    } else {
      a11yBehind.forEach(function (n) { n.inert = false; });
      a11yBehind = [];
      a11yBtn.focus();
    }
  }

  if (a11yBtn) a11yBtn.addEventListener('click', function () { togglePanel(a11yOv.hidden); });
  document.addEventListener('keydown', function (e) {
    if (!a11yOv || a11yOv.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); togglePanel(false); return; }
    if (e.key !== 'Tab') return;
    var f = [].slice.call(a11yPanel.querySelectorAll('button')).filter(function (n) { return n.offsetParent !== null; });
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
  if (a11yOv) a11yOv.addEventListener('mousedown', function (e) { if (e.target === a11yOv) togglePanel(false); });
  if (a11yPanel) a11yPanel.addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    if (b.id === 'a11y-close' || b.id === 'a11y-done') { togglePanel(false); return; }
    if (b.hasAttribute('data-fs')) view.fs = b.getAttribute('data-fs');
    else if (b.hasAttribute('data-theme')) view.theme = b.getAttribute('data-theme');
    else if (b.classList.contains('a11y-reset')) { view = { fs: '100', theme: '' }; applyView(); togglePanel(false); return; }
    applyView();
  });

  var btns = document.querySelectorAll('[data-lang]');
  for (var i = 0; i < btns.length; i++) {
    btns[i].addEventListener('click', function (e) { applyLang(e.currentTarget.getAttribute('data-lang')); });
  }

  window.App = {
    t: t,
    getLang: function () { return lang; },
    setLang: applyLang,
    apply: apply
  };
  // страница модератора берёт отсюда только настройки отображения (словаря там нет)
  if (window.I18N) applyLang(lang);
  applyView();
})();
