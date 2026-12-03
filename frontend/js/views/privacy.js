// Персональные данные (152-ФЗ): страница #/privacy и короткие пояснения рядом с формами.
(function () {
  var Views = window.Views = window.Views || {};
  var NOTES = { login: 4, profile: 3, submit: 3 };

  // «Какие данные мы собираем и зачем» — раскрывающийся блок рядом с формой входа, профиля и подачи идеи
  window.PD = {
    note: function (kind) {
      var items = '';
      for (var i = 1; i <= NOTES[kind]; i++) items += '<li ' + UI.i18n('pd.' + kind + i) + '></li>';
      return '<details class="pd-note"><summary ' + UI.i18n('pd.title') + '></summary>' +
        '<ul>' + items + '</ul><a href="#/privacy" ' + UI.i18n('pd.more') + '></a></details>';
    }
  };

  var SECTIONS = ['operator', 'data', 'why', 'who', 'keep', 'login', 'rights'];

  Views.privacy = function (view) {
    view.innerHTML = '<section class="privacy-page"><div class="c wrap">' +
        '<h1 ' + UI.i18n('privacy.title') + '></h1>' +
        '<div class="alert" role="note"><span ' + UI.i18n('privacy.demo') + '></span></div>' +
        SECTIONS.map(function (s) {
          return '<section aria-labelledby="pp-' + s + '"><h2 id="pp-' + s + '" ' + UI.i18n('privacy.' + s + '.title') + '></h2>' +
            '<p ' + UI.i18n('privacy.' + s + '.text') + '></p></section>';
        }).join('') +
        '<p class="hint" ' + UI.i18n('privacy.updated') + '></p>' +
      '</div></section>';
    UI.apply(view);
  };
})();
