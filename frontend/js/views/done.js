// «Было — Стало»: реализованные идеи с фото и комментарием результата.
(function () {
  var Views = window.Views = window.Views || {};

  function photo(url, key) {
    return url && /^(https?:\/\/|\/uploads\/)/i.test(url)
      ? '<img src="' + UI.esc(url) + '" alt="" style="width:100%;border-radius:12px">'
      : '<p class="mut no-photo" ' + UI.i18n(key) + '></p>';
  }

  Views.beforeAfter = function (view) {
    function page(body) {
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c">' +
          '<h1 style="font-size:32px;margin-bottom:24px" ' + UI.i18n('nav.beforeAfter') + '></h1>' + body +
        '</div></section>';
      UI.apply(view);
    }
    page('<p class="hint" role="status" ' + UI.i18n('common.loading') + '></p>');

    var lang = window.App ? window.App.getLang() : 'ru';
    window.API.ideas({ status: 'done' }).then(function (list) {
      // на саха — машинный перевод названия, описания и комментария о результате
      return window.API.translateIdeas(list, lang).then(function (map) {
        var any = false;
        list.forEach(function (idea) {
          var t = map[idea.id];
          if (!t || !t.translated) return;
          any = true;
          idea.title = t.title;
          idea.description = t.description;
          if (t.result_comment) idea.resultComment = t.result_comment;
        });
        list.translated = any;
        return list;
      });
    }).then(function (list) {
      if (!list.length) { page('<p class="hint" ' + UI.i18n('ba.empty') + '></p>'); return; }
      page('<div style="display:grid;gap:24px">' + list.map(function (idea) {
        return '<article class="card" style="display:grid;gap:12px">' +
            '<h2 style="font-size:22px"><a href="#/idea/' + idea.id + '">' + UI.esc(idea.title) + '</a></h2>' +
            '<p class="mut t-sm" ' + UI.i18n('dist.' + idea.districtId) + '></p>' +
            '<div class="ba">' +
              '<div><p class="fw" ' + UI.i18n('ba.before') + '></p>' + photo((idea.photos || [])[0], 'ba.noPhoto') + '<p class="mut t-md clamp">' + UI.esc(idea.description) + '</p></div>' +
              '<div><p class="fw" ' + UI.i18n('ba.after') + '></p>' + photo((idea.resultPhotos || [])[0] || idea.resultPhoto, 'ba.noPhoto') +
                (idea.resultComment ? '<p class="mut t-md">' + UI.esc(idea.resultComment) + '</p>' : '') + '</div>' +
            '</div>' +
            '<p><a class="btn s" href="#/idea/' + idea.id + '?c=1" ' + UI.i18n(idea.commentCount ? 'ba.discussN' : 'ba.discuss', { n: idea.commentCount }) + '></a></p>' +
          '</article>';
      }).join('') + '</div>' + (list.translated ? '<p class="hint mt-note" style="margin-top:16px" ' + UI.i18n('mt.note') + '></p>' : ''));
    }).catch(function () {
      page('<div class="alert err" role="alert"><span ' + UI.i18n('common.error') + '></span></div>');
    });
  };
})();
