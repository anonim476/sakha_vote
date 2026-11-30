// Главный экран: текущий опрос и несколько свежих идей из API.
// Router вызывает Home.mount() при каждом показе главной.
(function () {
  function renderPoll(box, list) {
    var s = list.filter(function (x) { return x.active; })[0];
    box.innerHTML = '<p class="poll-kicker" id="home-poll-title" ' + UI.i18n('home.poll') + '></p>' + (s
      ? '<h2>' + UI.esc(s.question) + '</h2>' +
        '<p class="mut t-md" style="margin:12px 0 20px">' +
          (s.endsAt ? UI.esc(UI.t('poll.until', { date: UI.formatDate(s.endsAt) })) : '') + '</p>' +
        '<a class="btn p main blk" href="#/vote/' + s.id + '" ' + UI.i18n('vote.cta') + '></a>'
      : '<p class="mut" ' + UI.i18n('votes.empty') + '></p>');
    UI.apply(box);
  }

  window.Home = {
    mount: function (root) {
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

      var cleanupFeed = window.Views.ideas(root.querySelector('#home-ideas'), { embedded: true, limit: 3 });

      return function () {
        alive = false;
        document.removeEventListener('langchange', showPoll);
        cleanupFeed();
      };
    }
  };
})();
