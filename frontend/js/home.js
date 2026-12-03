// Главный экран: текущий опрос и лента идей из API, новости и плитки округов.
// Router вызывает Home.mount() при каждом показе главной.
(function () {
  function districts() {
    var out = [];
    ((window.MOCK_DATA && window.MOCK_DATA.districts) || []).forEach(function (g) { out = out.concat(g.items); });
    return out;
  }

  function set(root, id, v) { var el = root.querySelector('#' + id); if (el) el.textContent = v; }

  function renderPoll(box, list) {
    var s = list.filter(function (x) { return x.active; })[0];
    box.innerHTML = s
      ? '<p class="poll-kicker" id="home-poll-title" ' + UI.i18n('home.poll') + '></p>' +
        '<h2>' + UI.esc(s.question) + '</h2>' +
        '<p class="mut t-md" style="margin:12px 0 20px">' +
          (s.endsAt ? UI.esc(UI.t('poll.until', { date: UI.formatDate(s.endsAt) })) : '') + '</p>' +
        '<a class="btn p main blk" href="#/vote/' + s.id + '" ' + UI.i18n('vote.cta') + '></a>'
      : '<p class="poll-kicker" id="home-poll-title" ' + UI.i18n('home.poll') + '></p>' +
        '<p class="mut" ' + UI.i18n('votes.empty') + '></p>' +
        '<a class="btn s blk" href="#/results" ' + UI.i18n('home.toResults') + '></a>';
    UI.apply(box);
  }

  window.Home = {
    mount: function (root) {
      var all = districts();
      var news = root.querySelector('#home-news');
      var list = window.News.all(), seen = {}, pick = [];
      // по одной новости из разных округов, чтобы лента не была однобокой
      list.forEach(function (e) {
        if (pick.length < 3 && !seen[e.districtId]) { seen[e.districtId] = 1; pick.push(e); }
      });
      // на главной — три заголовка; полные карточки новостей — в разделе «Новости»
      var showNews = function () {
        news.innerHTML = '<ul class="news-mini">' + pick.map(function (e) {
          return '<li><a href="' + UI.esc(e.n.url) + '" target="_blank" rel="noopener">' + UI.esc(window.News.local(e.n, 'title')) + '</a>' +
            '<span class="hint"><span data-i18n="dist.' + UI.esc(e.districtId) + '"></span> · ' + UI.esc(UI.formatDate(e.n.date)) + '</span></li>';
        }).join('') + '</ul>';
        UI.apply(news);
      };
      showNews();
      document.addEventListener('langchange', showNews);

      set(root, 'st-d', all.length);
      set(root, 'st-n', list.length);
      UI.apply(root);

      var poll = root.querySelector('#home-poll');
      var alive = true;
      var showPoll = function () {
        window.API.surveys().then(function (items) { if (alive) renderPoll(poll, items); }).catch(function () {
          if (!alive) return;
          poll.innerHTML = '<p class="mut" ' + UI.i18n('common.error') + '></p>';
          UI.apply(poll);
        });
      };
      showPoll();
      document.addEventListener('langchange', showPoll);

      var cleanupFeed = window.Views.ideas(root.querySelector('#home-ideas'), {
        embedded: true,
        limit: 3,
        onLoad: function (ideas) { set(root, 'st-i', ideas.length); }
      });

      return function () {
        alive = false;
        document.removeEventListener('langchange', showPoll);
        document.removeEventListener('langchange', showNews);
        cleanupFeed();
      };
    }
  };
})();
