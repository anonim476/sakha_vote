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

  // фото идеи (обрезается под рамку) или иллюстрация её темы
  function coverSrc(s) {
    return s.photo || 'assets/topics/' + (s.topic || 'urban') + '.svg';
  }

  function surveyCard(s) {
    return '<a class="card idea survey-card idea-link" href="#/vote/' + s.id + '" data-active="' + s.active + '">' +
        '<img class="survey-art' + (s.photo ? ' is-photo' : '') + '" src="' + UI.esc(coverSrc(s)) + '" alt="" loading="lazy">' +
        '<div><span class="badge ' + (s.active ? 'b-gold' : 'b-gray') + '" ' + UI.i18n(s.active ? 'vote.badge' : 'poll.closed') + '></span></div>' +
        '<h2>' + UI.esc(s.question) + '</h2>' +
        '<p class="mut t-sm">' + untilText(s) + (s.endsAt ? ' · ' : '') + '<span ' + UI.i18n('result.total', { n: s.votesTotal }) + '></span></p>' +
      '</a>';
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

  // Комментарии к голосованию или к идее: target = { box, list(), add(text) }
  function mountComments(target) {
    var box = target.box;
    if (!box) return;
    function reload() { mountComments(target); }
    target.list().then(function (list) {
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
              window.API.reportComment(id, reason).then(reload).catch(function (err) {
                if (err.status === 401) Router.go('#/login?next=' + encodeURIComponent(location.hash));
                else reload();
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
        target.add(text).then(reload).catch(function (e2) {
          if (e2.status === 401) { Router.go('#/login?next=' + encodeURIComponent(location.hash)); return; }
          show(e2.status === 429 ? 'comments.limit' : 'common.error');
        });
      });
    }).catch(function () { box.innerHTML = ''; });
  }

  function loadComments(surveyId) {
    mountComments({ box: document.getElementById('comments'),
      list: function () { return window.API.comments(surveyId); },
      add: function (text) { return window.API.addComment(surveyId, text); } });
  }
  // для страницы идеи: комментарии на сборе поддержки, в работе и в «Было — Стало»
  window.Comments = {
    idea: function (box, ideaId) {
      mountComments({ box: box,
        list: function () { return window.API.ideaComments(ideaId); },
        add: function (text) { return window.API.addIdeaComment(ideaId, text); } });
    }
  };

  // отмена голоса: пока голосование идёт, можно снять голос и проголосовать заново
  function unvoteHtml(survey) {
    return '<button class="btn s blk" type="button" data-unvote="' + survey.id + '" style="margin-top:12px" ' + UI.i18n('vote.cancel') + '></button>';
  }

  Views.vote = function (view, ctx) {
    view.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-unvote]');
      if (!btn) return;
      UI.modal({
        title: UI.t('vote.cancelTitle'), text: UI.t('vote.cancelText'),
        actions: [{ label: UI.t('submit.cancel') }, { label: UI.t('vote.cancel'), primary: true, onClick: function () {
          window.API.cancelVote(btn.getAttribute('data-unvote')).then(function () { Router.render(); }).catch(function () { Router.render(); });
        } }]
      });
    });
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
          root.innerHTML = resultsHtml(res, 'thanks') + unvoteHtml(survey) + toIdeas();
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
              (survey.ideaId ? '<a class="poll-cover" href="#/idea/' + survey.ideaId + '">' +
                '<img class="' + (survey.photo ? 'is-photo' : '') + '" src="' + UI.esc(coverSrc(survey)) + '" alt=""></a>' : '') +
              '<div><span class="badge ' + (closed ? 'b-gray' : 'b-gold') + '" ' +
                UI.i18n(closed ? 'poll.closed' : 'vote.badge') + '></span></div>' +
              '<h1 style="font-size:28px;margin-top:16px">' + UI.esc(survey.question) + '</h1>' +
              (survey.description ? '<p class="mut t-md" style="margin-top:12px">' + UI.esc(survey.description) + '</p>' : '') +
              (survey.translated ? '<p class="hint mt-note" style="margin-top:8px" lang="sah" title="' + UI.esc(survey.questionOrig) + '" ' + UI.i18n('mt.note') + '></p>' : '') +
              '<p class="mut t-sm" style="margin-top:16px">' +
                untilText(survey) + '</p>' +
              (survey.ideaId ? '<p style="margin-top:12px"><a href="#/idea/' + survey.ideaId + '" ' + UI.i18n('poll.idea') + '></a></p>' : '') +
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
          body.innerHTML = resultsHtml(res, survey.votedOptionId ? 'voted' : '') + (closed || !survey.votedOptionId ? '' : unvoteHtml(survey)) + toIdeas();
          UI.apply(body);
        }).catch(function () {
          body.innerHTML = '<div class="alert err" role="alert"><span>' + UI.esc(UI.t('common.error')) + '</span></div>';
        });
      } else {
        // ход голосования открыт всем: житель другого округа и гость видят текущие итоги, голосуют только жители округа
        var authed = window.API.isAuthed();
        var head = authed && !survey.canVote
          ? '<p class="lock">' + UI.lockIcon + '<span ' + UI.i18n('poll.foreign', { district: UI.districtOf(survey.districtId) }) + '></span></p>'
          : !authed
            ? '<div class="note poll-login"><span ' + UI.i18n('poll.loginToVote') + '></span>' +
              '<a class="btn p" href="#/login?next=' + encodeURIComponent('#/vote/' + survey.id) + '" ' + UI.i18n('top.guest') + '></a></div>'
            : formHtml(survey);
        body.innerHTML = head + '<div class="poll-live" id="poll-live"></div>';
        UI.apply(body);
        if (authed && survey.canVote) bindForm(survey, body);
        window.API.results(survey.id).then(function (res) {
          var live = body.querySelector('#poll-live');
          if (!live) return;
          var html = resultsHtml(res, '', 'h3');
          // тот, кто может голосовать, видит ход голосования по желанию — чтобы чужие голоса не подсказывали выбор
          live.innerHTML = authed && survey.canVote
            ? '<details class="poll-progress"><summary ' + UI.i18n('poll.showProgress') + '></summary>' + html + '</details>'
            : html;
          UI.apply(live);
        }).catch(function () {});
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
            ? '<div class="tabs survey-tabs" role="group">' + ['all','true','false'].map(function(k){return '<button type="button" class="tab'+(k==='all'?' on':'')+'" aria-pressed="'+(k==='all')+'" data-survey-filter="'+k+'" '+UI.i18n(k==='all'?'tab.all':k==='true'?'vote.badge':'poll.closed')+'></button>';}).join('') + '</div><div class="grid3 survey-grid" style="margin-top:24px">' + items.map(surveyCard).join('') + '</div><p class="hint" id="survey-empty" hidden '+UI.i18n('votes.empty')+'></p>'
            : '<p class="hint" style="margin-top:24px" ' + UI.i18n('votes.empty') + '></p>') +
        '</div></section>';
      UI.apply(view);
      var tabs = view.querySelectorAll('[data-survey-filter]');
      tabs.forEach(function(b){b.addEventListener('click',function(){var k=b.dataset.surveyFilter; tabs.forEach(function(t){t.classList.toggle('on',t===b);t.setAttribute('aria-pressed',String(t===b));});var count=0;view.querySelectorAll('.survey-card').forEach(function(c){c.hidden=k!=='all'&&c.dataset.active!==k;if(!c.hidden)count++;});view.querySelector('#survey-empty').hidden=!!count;});});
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
            '<div class="result-list">' + all.map(function (x) {
              var best = (x.res.options || []).slice().sort(function (p, q) { return q.votes - p.votes; })[0];
              return '<a class="card result-card idea-link" href="#/vote/' + x.s.id + '">' +
                  '<span class="badge ' + (x.s.active ? 'b-gold' : 'b-gray') + '" ' + UI.i18n(x.s.active ? 'vote.badge' : 'poll.closed') + '></span>' +
                  '<h2>' + UI.esc(x.s.question) + '</h2>' +
                  '<p class="mut t-sm"><span ' + UI.i18n('result.total', { n: x.res.total || 0 }) + '></span>' + (untilText(x.s) ? ' · ' + untilText(x.s) : '') + '</p>' +
                  (best && x.res.total ? '<p class="fw" ' + UI.i18n(x.res.final ? 'results.winner' : 'results.leader', { option: best.label, pct: best.pct }) + '></p>' : '') +
                '</a>';
            }).join('') + '</div>' +
          '</div></section>';
        UI.apply(view);
      });
    }).catch(function () {
      view.innerHTML = errorHtml(UI.t('common.error'));
      UI.apply(view);
    });
  };
})();
