// F.7 — экран голосования (варианты → прогресс-бары) и F.8 — модалка «Вы уже голосовали».
// Здесь же список голосований и экран результатов из навигации.
(function () {
  var Views = window.Views = window.Views || {};

  function loadingHtml() {
    return '<section style="padding:48px 0 64px"><div class="c">' +
      '<p class="hint" role="status" ' + UI.i18n('common.loading') + '></p></div></section>';
  }

  function errorHtml(message) {
    return '<section style="padding:48px 0 64px"><div class="c wrap">' +
        '<a class="back-link" href="#/ideas" ' + UI.i18n('poll.back') + '></a>' +
        '<div class="alert err" style="margin-top:24px" role="alert"><span>' + UI.esc(message) + '</span></div>' +
      '</div></section>';
  }

  // notice: 'thanks' — голос только что принят, 'voted' — голос с этого номера уже есть
  function resultsHtml(res, notice, heading) {
    var best = Math.max.apply(null, (res.options || []).map(function (o) { return o.votes; }).concat(0));
    var rows = (res.options || []).map(function (o) {
      var lead = res.final && best > 0 && o.votes === best;
      return '<li class="res-row">' +
          '<div class="rrow"><span>' + UI.esc(o.label) +
            (lead ? ' <span class="badge b-ok" ' + UI.i18n('result.winner') + '></span>' : '') +
            (o.mine ? ' <span class="badge b-gold" ' + UI.i18n('result.mine') + '></span>' : '') + '</span>' +
          '<span class="rpct">' + o.pct + '%</span></div>' +
          '<div class="rtr" aria-hidden="true"><div class="rbar' + (o.mine ? ' mine' : '') + '" style="width:' + o.pct + '%"></div></div>' +
          '<p class="hint" ' + UI.i18n('result.votes', { n: o.votes }) + '></p>' +
        '</li>';
    }).join('');
    var tag = heading || 'h2';

    return (notice === 'thanks' ? '<div class="alert" role="status" ' + UI.i18n('result.thanks') + '></div>' : '') +
      (notice === 'voted' ? '<div class="alert warn" role="status"><div><p class="fw" ' + UI.i18n('dup.title') + '></p>' +
        '<p ' + UI.i18n('dup.text') + '></p></div></div>' : '') +
      '<' + tag + ' class="res-title" ' + UI.i18n('result.title') + '></' + tag + '>' +
      '<p class="mut" ' + UI.i18n('result.total', { n: res.total || 0 }) + '></p>' +
      '<ul class="res">' + rows + '</ul>' +
      (res.final ? '' : '<p class="hint" ' + UI.i18n('result.note') + '></p>');
  }

  function toIdeas() {
    return '<a class="btn p main blk" href="#/ideas" style="margin-top:24px" ' + UI.i18n('result.toIdeas') + '></a>';
  }

  function untilText(s) {
    return s.endsAt ? UI.esc(UI.t('poll.until', { date: UI.formatDate(s.endsAt) })) : '';
  }

  function surveyCard(s) {
    return '<article class="card idea">' +
        '<div><span class="badge ' + (s.active ? 'b-gold' : 'b-gray') + '" ' +
          UI.i18n(s.active ? 'vote.badge' : 'poll.closed') + '></span></div>' +
        '<h2 style="font-size:22px">' + UI.esc(s.question) + '</h2>' +
        '<p class="mut t-sm">' + untilText(s) + '</p>' +
        '<div class="foot"><a class="btn ' + (s.active ? 'p' : 's') + ' blk" href="#/vote/' + s.id + '" ' +
          UI.i18n(s.active ? 'vote.cta' : 'result.title') + '></a></div>' +
      '</article>';
  }

  // Комментарии: читать могут все, писать — вошедшие жители; нарушения скрывает модератор.
  function commentsHtml(list) {
    var authed = window.API.isAuthed();
    return '<h2 id="comments-title" style="font-size:24px" ' + UI.i18n('comments.title') + '></h2>' +
      '<p class="hint" ' + UI.i18n('comments.rules') + '></p>' +
      (authed
        ? '<form class="fld" novalidate><label for="cm-text" ' + UI.i18n('comments.label') + '></label>' +
          '<textarea class="inp ta" id="cm-text" maxlength="500"></textarea>' +
          '<p class="error-text" id="cm-error" role="alert" hidden></p>' +
          '<button class="btn p" type="submit" ' + UI.i18n('comments.send') + '></button></form>'
        : '<p><a href="#/login?next=' + encodeURIComponent(location.hash) + '" ' + UI.i18n('comments.login') + '></a></p>') +
      (list.length
        ? '<ul class="comment-list">' + list.map(function (c) {
            var action = !authed || c.mine ? '' : c.reported
              ? '<p class="hint" ' + UI.i18n('comments.reported') + '></p>'
              : '<button class="link-btn" type="button" data-report="' + c.id + '" ' + UI.i18n('comments.report') + '></button>';
            return '<li><p class="cm-head"><b>' + UI.esc(c.author) + '</b>' + (c.mine ? ' <span class="hint" ' + UI.i18n('comments.you') + '></span>' : '') +
              '<span class="hint">' + UI.esc((c.districtId ? ' · ' + UI.districtName(c.districtId) : '') + ' · ' + UI.formatDate(c.date)) + '</span></p>' +
              '<p>' + UI.esc(c.text) + '</p>' + action + '</li>';
          }).join('') + '</ul>'
        : '<p class="hint" style="margin-top:16px" ' + UI.i18n('comments.empty') + '></p>');
  }

  function loadComments(surveyId) {
    var box = document.getElementById('comments');
    if (!box) return;
    window.API.comments(surveyId).then(function (list) {
      box.innerHTML = commentsHtml(list);
      UI.apply(box);
      box.querySelector('.comment-list') && box.querySelector('.comment-list').addEventListener('click', function (e) {
        var btn = e.target.closest('[data-report]');
        if (!btn) return;
        var id = Number(btn.getAttribute('data-report'));
        UI.modal({
          title: UI.t('comments.reportTitle'),
          text: UI.t('comments.reportText'),
          actions: ['insult', 'spam', 'personal', 'other'].map(function (reason) {
            return { label: UI.t('report.' + reason), onClick: function () {
              window.API.reportComment(id, reason).then(function () { loadComments(surveyId); }).catch(function (err) {
                if (err.status === 401) Router.go('#/login?next=' + encodeURIComponent(location.hash));
                else loadComments(surveyId);
              });
            } };
          }).concat([{ label: UI.t('dup.close'), primary: true }])
        });
      });
      var form = box.querySelector('form');
      if (!form) return;
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var area = box.querySelector('#cm-text');
        var err = box.querySelector('#cm-error');
        var text = area.value.trim();
        function show(key) { err.setAttribute('data-i18n', key); err.hidden = false; UI.apply(err); area.focus(); }
        err.hidden = true;
        if (text.length < 3) { show('comments.short'); return; }
        window.API.addComment(surveyId, text).then(function () { loadComments(surveyId); }).catch(function (e2) {
          if (e2.status === 401) { Router.go('#/login?next=' + encodeURIComponent(location.hash)); return; }
          show(e2.status === 429 ? 'comments.limit' : 'common.error');
        });
      });
    }).catch(function () { box.innerHTML = ''; });
  }

  Views.vote = function (view, ctx) {
    var id = ctx.args.id;
    view.innerHTML = loadingHtml();
    UI.apply(view);

    function fail(err) {
      view.innerHTML = errorHtml(err && err.status === 404 ? UI.t('poll.notFound') : UI.t('common.error'));
      UI.apply(view);
    }

    function formHtml(survey) {
      return '<h2 style="font-size:24px" ' + UI.i18n('poll.pick') + '></h2>' +
        '<form novalidate>' +
          '<div class="opts">' + (survey.options || []).map(function (o) {
            return '<label class="opt"><input type="radio" name="poll-opt" value="' + o.id + '">' +
              '<span>' + UI.esc(o.label) + '</span></label>';
          }).join('') + '</div>' +
          '<p class="error-text" role="alert" hidden></p>' +
          '<button class="btn p main blk" type="submit" ' + UI.i18n('vote.cta') + '></button>' +
          '<p class="lock" style="margin-top:12px">' + UI.lockIcon + '<span ' + UI.i18n('poll.once') + '></span></p>' +
        '</form>';
    }

    function bindForm(survey, root) {
      var form = root.querySelector('form');
      var submit = form.querySelector('button[type=submit]');
      var errEl = form.querySelector('.error-text');

      form.addEventListener('change', function () { errEl.hidden = true; });

      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var checked = form.querySelector('input:checked');
        if (!checked) {
          errEl.textContent = UI.t('poll.choose');
          errEl.hidden = false;
          form.querySelector('input').focus();
          return;
        }
        errEl.hidden = true;
        submit.disabled = true;

        window.API.vote(survey.id, Number(checked.value)).then(function (res) {
          root.innerHTML = resultsHtml(res, 'thanks') + toIdeas();
          UI.apply(root);
        }).catch(function (err) {
          submit.disabled = false;

          if (err.status === 401) {
            Router.go('#/login?next=' + encodeURIComponent('#/vote/' + survey.id));
            return;
          }
          if (err.status === 403) {
            survey.canVote = false;
            render(survey);
            return;
          }
          if (err.status === 409) {
            // F.8: повторный голос — понятная модалка вместо технической ошибки
            UI.modal({
              title: UI.t('dup.title'),
              text: UI.t('dup.text'),
              actions: [
                { label: UI.t('dup.close') },
                {
                  label: UI.t('dup.results'),
                  primary: true,
                  onClick: function () {
                    window.API.results(survey.id).then(function (res) {
                      root.innerHTML = resultsHtml(res, 'voted') + toIdeas();
                      UI.apply(root);
                    });
                  }
                }
              ]
            });
            return;
          }
          errEl.textContent = (err && err.message) || UI.t('common.error');
          errEl.hidden = false;
        });
      });
    }

    function render(survey) {
      var closed = !survey.active;
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c">' +
          '<a class="back-link" href="#/ideas" ' + UI.i18n('poll.back') + '></a>' +
          '<div class="vgrid" style="margin-top:24px">' +
            '<div class="card gold">' +
              '<div><span class="badge ' + (closed ? 'b-gray' : 'b-gold') + '" ' +
                UI.i18n(closed ? 'poll.closed' : 'vote.badge') + '></span></div>' +
              '<h1 style="font-size:28px;margin-top:16px">' + UI.esc(survey.question) + '</h1>' +
              (survey.description ? '<p class="mut t-md" style="margin-top:12px">' + UI.esc(survey.description) + '</p>' : '') +
              '<p class="mut t-sm" style="margin-top:16px">' +
                untilText(survey) + '</p>' +
              '<div class="note" style="margin-top:24px;display:grid;gap:4px">' +
                '<span class="fw" ' + UI.i18n('poll.next') + '></span>' +
                '<span class="mut t-sm" ' + UI.i18n('poll.nextText') + '></span>' +
              '</div>' +
            '</div>' +
            '<div class="card" id="poll-body"></div>' +
          '</div>' +
          '<section class="comments" id="comments" aria-labelledby="comments-title"></section>' +
        '</div></section>';
      UI.apply(view);
      loadComments(survey.id);

      var body = view.querySelector('#poll-body');

      if (survey.votedOptionId || closed) {
        window.API.results(survey.id).then(function (res) {
          body.innerHTML = resultsHtml(res, survey.votedOptionId ? 'voted' : '') + toIdeas();
          UI.apply(body);
        }).catch(function () {
          body.innerHTML = '<div class="alert err" role="alert"><span>' + UI.esc(UI.t('common.error')) + '</span></div>';
        });
      } else if (window.API.isAuthed() && !survey.canVote) {
        body.innerHTML = '<p class="lock">' + UI.lockIcon + '<span ' +
          UI.i18n('poll.foreign', { district: UI.districtOf(survey.districtId) }) + '></span></p>';
        UI.apply(body);
      } else {
        body.innerHTML = formHtml(survey);
        UI.apply(body);
        bindForm(survey, body);
      }
    }

    window.API.districts().then(function (res) {
      UI.setDistricts(res.groups);
      return window.API.survey(id);
    }).then(render).catch(fail);
  };

  Views.votes = function (view) {
    view.innerHTML = loadingHtml();
    UI.apply(view);
    window.API.surveys().then(function (list) {
      var items = list || [];
      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c">' +
          '<h1 style="font-size:32px" ' + UI.i18n('votes.title') + '></h1>' +
          '<p class="mut" style="margin-top:8px" ' + UI.i18n('votes.lead') + '></p>' +
          (items.length
            ? '<div class="grid3" style="margin-top:24px">' + items.map(surveyCard).join('') + '</div>'
            : '<p class="hint" style="margin-top:24px" ' + UI.i18n('votes.empty') + '></p>') +
        '</div></section>';
      UI.apply(view);
    }).catch(function () {
      view.innerHTML = errorHtml(UI.t('common.error'));
      UI.apply(view);
    });
  };

  // «Результаты»: итоги всех голосований, идущие — первыми
  Views.results = function (view) {
    view.innerHTML = loadingHtml();
    UI.apply(view);
    window.API.surveys().then(function (list) {
      var items = (list || []).slice().sort(function (a, b) { return (b.active ? 1 : 0) - (a.active ? 1 : 0); });
      return Promise.all(items.map(function (s) {
        return window.API.results(s.id).then(function (res) { return { s: s, res: res }; });
      })).then(function (all) {
        view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap-wide">' +
            '<h1 style="font-size:32px" ' + UI.i18n('nav.results') + '></h1>' +
            '<p class="mut" style="margin-top:8px" ' + UI.i18n('results.lead') + '></p>' +
            (all.length ? '' : '<p class="hint" style="margin-top:24px" ' + UI.i18n('votes.empty') + '></p>') +
            all.map(function (x) {
              return '<article class="card" style="margin-top:24px">' +
                  '<span class="badge ' + (x.s.active ? 'b-gold' : 'b-gray') + '" ' + UI.i18n(x.s.active ? 'vote.badge' : 'poll.closed') + '></span>' +
                  '<h2 style="font-size:24px;margin:12px 0 4px">' + UI.esc(x.s.question) + '</h2>' +
                  '<p class="mut t-sm" style="margin-bottom:20px">' + untilText(x.s) + '</p>' +
                  resultsHtml(x.res, '', 'h3') +
                  (x.s.active && !x.s.votedOptionId ? '<a class="btn p blk" style="margin-top:16px" href="#/vote/' + x.s.id + '" ' + UI.i18n('vote.cta') + '></a>' : '') +
                '</article>';
            }).join('') +
          '</div></section>';
        UI.apply(view);
      });
    }).catch(function () {
      view.innerHTML = errorHtml(UI.t('common.error'));
      UI.apply(view);
    });
  };
})();
