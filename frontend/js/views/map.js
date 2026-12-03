// «Карта»: карта Якутска из конструктора 2ГИС (виджет во фрейме, без ключей и своих скриптов на сайте).
(function () {
  var Views = window.Views = window.Views || {};
  var WIDGET = 'https://platform.2gis.ru/api/map-constructor/widget?id=67ad716d-78c0-4f55-b9bf-1077c3f0214f';

  Views.map = function (view) {
    view.innerHTML = '<section style="padding:40px 0 64px"><div class="c">' +
        '<h1 style="font-size:32px" ' + UI.i18n('map.title') + '></h1>' +
        '<p class="mut" style="margin:8px 0 20px" ' + UI.i18n('map.lead') + '></p>' +
        '<div class="map-frame">' +
          '<iframe src="' + WIDGET + '" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" ' +
            'sandbox="allow-same-origin allow-scripts allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation" ' +
            UI.i18nAria('map.frame') + ' title=""></iframe>' +
        '</div>' +
        '<p class="hint" style="margin-top:12px"><span ' + UI.i18n('map.source') + '></span> ' +
          '<a href="https://2gis.ru/yakutsk" target="_blank" rel="noopener" ' + UI.i18n('map.open') + '></a></p>' +
      '</div></section>';
    UI.apply(view);
    var frame = view.querySelector('iframe');
    frame.title = UI.t('map.frame');
  };
})();
