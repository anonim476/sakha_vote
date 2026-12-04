// Панель модератора: обзор, очередь, голосования, ход работ, журнал и роли. Все права проверяет backend.
(function () {
  // Якутск живёт по UTC+9: даты из формы относятся к этому поясу
  var TZ = '+09:00';
  var TOPICS = {
    urban: 'Благоустройство и городская среда', roads_utilities: 'Дороги, транспорт и ЖКХ', education: 'Образование, наука и ИТ',
    culture: 'Культура, родные языки и туризм', sport_social: 'Спорт, здоровье и соцподдержка',
    economy: 'Экономика, безопасность и сельское хозяйство', other: 'Другое'
  };
  var VIEWS = {
    overview: { title: 'Обзор', lead: 'Сколько идей на каждом этапе и что требует вашего решения.' },
    queue: { title: 'Идеи на проверке', lead: 'Идеи появляются здесь, когда автор отправил их сам или прошло время на правку (по умолчанию 30 минут). Сначала самые давние.', empty: 'Все идеи проверены.', filter: true },
    support: { title: 'Сбор поддержки', lead: 'Идеи прошли проверку и собирают подписи соседей. Сначала те, кому осталось меньше всего.', empty: 'Сейчас никто не собирает поддержку.', filter: true },
    ready: { title: 'Готовы к голосованию', lead: 'Идеи набрали поддержку соседей. Запустите голосование или возьмите идею в работу.', empty: 'Пока нет идей, набравших поддержку.', filter: true },
    polls: { title: 'Идут голосования', lead: 'Текущие результаты. После завершения идея переходит в работу при любом результате.', empty: 'Активных голосований нет.' },
    work: { title: 'В работе', lead: 'Назначьте ответственного и срок, а по завершении приложите фото результата.', empty: 'Нет идей в работе.', filter: true },
    done: { title: 'Реализовано', lead: 'Эти идеи видны жителям в разделе «Было — Стало».', empty: 'Пока ничего не реализовано.', filter: true },
    all: { title: 'Все идеи', lead: 'Все поданные идеи, кроме черновиков и удалённых. Любую можно вернуть автору на доработку.', empty: 'Идей пока нет.', filter: true },
    deletion: { title: 'Запросы удаления', lead: 'Авторы просят удалить уже опубликованные идеи. Удалить или отказать с причиной — её увидит автор.', empty: 'Запросов нет.', filter: true },
    comments: { title: 'Комментарии', lead: 'Сначала комментарии с жалобами жителей. Нарушение можно скрыть, необоснованные жалобы — отклонить.', empty: 'Комментариев пока нет.' },
    journal: { title: 'Журнал действий', lead: 'Последние решения модераторов: кто, что и когда сделал.', empty: 'Действий пока не было.' },
    users: { title: 'Пользователи и роли', lead: 'Назначать роли может только администратор.' }
  };
  var STATUS = {
    moderation: ['На проверке', 'b-gray'], revision: ['На доработке', 'b-late'], rejected: ['Отклонена', 'b-late'], support: ['Сбор поддержки', 'b-info'],
    ready_for_survey: ['Готова к голосованию', 'b-gold'], voting: ['Голосование', 'b-gold'], in_progress: ['В работе', 'b-work'], completed: ['Реализована', 'b-ok']
  };
  var REVISABLE = ['moderation', 'support', 'ready_for_survey', 'voting', 'in_progress', 'completed'];
  var REASONS = ['Не указан точный адрес', 'Такая идея уже подана', 'Вопрос не относится к ведению города', 'Недостаточно описания проблемы'];
  var ACTIONS = {
    approve: 'Идея принята', reject: 'Идея отклонена', start_survey: 'Запущено голосование', close: 'Голосование завершено',
    in_progress: 'Ход работ обновлён', completed: 'Идея реализована', revision: 'Возвращена на доработку', cancel: 'Голосование отменено',
    remove: 'Идея удалена модератором', delete_approved: 'Идея удалена по запросу автора', delete_declined: 'В удалении отказано', view_ballots: 'Просмотр голосов по аккаунтам', hide_comment: 'Комментарий скрыт', restore_comment: 'Комментарий возвращён', dismiss_reports: 'Жалобы отклонены'
  };
  var DONE = {
    removeidea: 'Идея удалена, автор увидит причину.',
    approve: 'Идея принята и собирает поддержку.', reject: 'Идея отклонена, автор увидит причину.', start: 'Голосование запущено.',
    revision: 'Идея возвращена автору на доработку.', duplicate: 'Идея отклонена как дубль.', remove: 'Идея удалена.', keep: 'В удалении отказано, автор увидит причину.',
    close: 'Голосование завершено.', work: 'Идея переведена в работу.', hide: 'Комментарий скрыт.', restore: 'Комментарий возвращён.', dismiss: 'Жалобы отклонены, комментарий остаётся.', save: 'Ход работ сохранён.', complete: 'Идея отмечена реализованной.'
  };
  var SHOW = 5;

  var statusEl = document.getElementById('status');
  var viewEl = document.getElementById('view');
  var districts = {};
  var data = null;
  var current = 'overview';
  var shown = SHOW;
  var filter = { q: '', district: '', topic: '', status: '' };

  if (!API.isAuthed()) { location.href = 'index.html#/login'; return; }

  function box(id) { return document.getElementById(id); }
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  // Сообщение внизу экрана: об успехе исчезает само, об ошибке — остаётся до закрытия.
  var toastTimer = null;
  function say(text, isError) {
    clearTimeout(toastTimer);
    if (!text) { statusEl.innerHTML = ''; return; }
    statusEl.innerHTML = '<div class="toast' + (isError ? ' err' : '') + '"><span>' + esc(text) + '</span>' +
      '<button type="button" class="toast-close" aria-label="Закрыть сообщение">×</button></div>';
    if (!isError) toastTimer = setTimeout(function () { statusEl.innerHTML = ''; }, 5000);
  }
  statusEl.addEventListener('click', function (e) { if (e.target.closest('.toast-close')) say(''); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') say(''); });

  // — даты и склонения —
  function localDay(date) { return new Date(date.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 10); }
  function dateText(iso) {
    return iso ? new Date(iso).toLocaleDateString('ru-RU', { timeZone: 'Asia/Yakutsk', day: 'numeric', month: 'long', year: 'numeric' }) : '';
  }
  function timeText(iso) {
    return new Date(iso).toLocaleString('ru-RU', { timeZone: 'Asia/Yakutsk', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
  }
  function plural(n, one, few, many) {
    var form = new Intl.PluralRules('ru').select(n);
    return n + ' ' + (form === 'one' ? one : form === 'few' ? few : many);
  }
  function daysFrom(iso) { return Math.floor((Date.now() - new Date(iso).getTime()) / 86400000); }

  // — разметка —
  function isUrl(url) { return !!url && /^(https?:\/\/|\/uploads\/)/i.test(url); }
  function field(label, control, wide) {
    return '<label class="fld' + (wide ? ' wide' : '') + '"><span class="fw">' + label + '</span>' + control + '</label>';
  }
  function button(action, text, kind) {
    return '<button class="btn ' + (kind || 's') + '" type="button" data-action="' + action + '">' + text + '</button>';
  }
  function toggle(panel, text, kind) {
    return '<button class="btn ' + (kind || 's') + '" type="button" data-toggle="' + panel + '" aria-expanded="false">' + text + '</button>';
  }
  function topicOptions(selected) {
    return Object.keys(TOPICS).map(function (key) {
      return '<option value="' + key + '"' + (key === selected ? ' selected' : '') + '>' + TOPICS[key] + '</option>';
    }).join('');
  }
  function card(item) {
    return '<article class="mod-card" data-id="' + item.id + '"' + (item.idea ? ' data-idea="' + item.idea + '"' : '') + '>' +
        '<div class="mod-card-body">' +
          '<div class="mod-tags">' + item.tags + '</div>' +
          '<h3>' + esc(item.title) + '</h3>' +
          (item.text ? '<p class="mod-text">' + esc(item.text) + '</p>' : '') +
          (item.facts ? '<dl class="facts">' + item.facts.map(function (f) {
            return '<div><dt>' + f[0] + '</dt><dd>' + f[1] + '</dd></div>';
          }).join('') + '</dl>' : '') +
          (item.extra || '') +
        '</div>' +
        (item.actions ? '<div class="mod-actions">' + item.actions + '</div>' : '') +
      '</article>';
  }
  function photosHtml(idea) {
    var urls = (idea.photos || []).filter(function (p) { return p.kind === 'problem' && isUrl(p.url); });
    return urls.length ? '<div class="mod-thumbs">' + urls.map(function (p, i) {
      return '<a href="' + esc(p.url) + '" target="_blank" rel="noopener"><img src="' + esc(p.url) + '" alt="Фото ' + (i + 1) + ' к идее" loading="lazy"></a>';
    }).join('') + '</div>' : '';
  }
  function ideaLink(id, text) { return '<a href="index.html#/idea/' + id + '" target="_blank" rel="noopener">' + text + '</a>'; }
  function revisionHtml(idea) {
    if (REVISABLE.indexOf(idea.status) < 0) return '';
    return '<div class="mod-panel" data-panel="revision" hidden>' +
      (idea.status === 'voting' ? '<p><b>Идёт голосование.</b> Оно будет отменено: голоса сохранятся для проверки, но итогов не будет.</p>' : '') +
      (idea.support_count ? '<p>Собранные подписи (' + idea.support_count + ') обнулятся: после правки идея пройдёт проверку заново.</p>' : '') +
      field('Что исправить — это увидит автор', '<textarea class="inp ta" name="revision" maxlength="2000"></textarea>') +
      '<div class="mod-buttons">' + button('revision', 'Вернуть на доработку', 'danger') + '</div></div>';
  }
  function ideaCard(idea, extra) {
    var facts = [['Округ', esc(districts[idea.district_id] || '')], ['Подана', esc(dateText(idea.created_at))]].concat(extra.facts || []);
    facts.push(['Автор', esc(idea.author_phone || '') + (idea.author_today > 1 ? ' <span class="badge ' + (idea.author_today >= 5 ? 'b-late' : 'b-gray') + '">за сутки идей: ' + idea.author_today + '</span>' : '')]);
    var dup = idea.possible_duplicate_of && idea.status === 'moderation'
      ? '<p class="mod-dup"><b>Возможный дубль</b> идеи ' + ideaLink(idea.possible_duplicate_of, '№' + idea.possible_duplicate_of + (idea.duplicate_title ? ' «' + esc(idea.duplicate_title) + '»' : '')) + '</p>' : '';
    var revision = extra.noRevision ? '' : revisionHtml(idea);
    return card({
      id: idea.id, title: idea.title, text: idea.description,
      tags: '<span class="badge b-info">' + esc(TOPICS[idea.topic] || TOPICS.other) + '</span>' + (extra.tags || '') +
        (idea.deletion_requested_at && current !== 'deletion' ? '<span class="badge b-late">Автор просит удалить</span>' : ''),
      facts: facts, extra: dup + photosHtml(idea) + (extra.extra || '') + '<p class="hint">' + ideaLink(idea.id, 'Открыть карточку идеи и историю') + '</p>',
      actions: (extra.actions || '') + (revision ? '<div class="mod-buttons">' + toggle('revision', 'Вернуть на доработку') + '</div>' + revision : '')
    });
  }

  var RENDER = {
    queue: function (idea) {
      var days = daysFrom(idea.created_at);
      return ideaCard(idea, {
        tags: days >= 3 ? '<span class="badge b-late">Ждёт ' + plural(days, 'день', 'дня', 'дней') + '</span>' : '',
        actions:
          '<div class="mod-row">' +
            field('Тема', '<select class="sel" name="topic">' + topicOptions(idea.topic) + '</select>') +
            '<div class="mod-buttons">' + button('approve', 'Принять', 'p') + toggle('reject', 'Отклонить') +
              (idea.possible_duplicate_of ? button('duplicate', 'Отклонить как дубль') : '') + '</div>' +
          '</div>' +
          '<div class="mod-panel" data-panel="reject" hidden>' +
            '<p class="fw">Частые причины</p>' +
            '<div class="mod-chips">' + REASONS.map(function (r) { return '<button class="chip" type="button" data-reason="' + esc(r) + '">' + esc(r) + '</button>'; }).join('') + '</div>' +
            field('Причина отказа — её увидит автор', '<textarea class="inp ta" name="reason" maxlength="2000"></textarea>') +
            '<div class="mod-buttons">' + button('reject', 'Подтвердить отклонение', 'danger') + '</div>' +
          '</div>'
      });
    },
    support: function (idea) {
      var pct = Math.min(100, Math.round(idea.support_count * 100 / Math.max(1, idea.support_threshold)));
      return ideaCard(idea, {
        facts: [['Поддержали', idea.support_count + ' из ' + idea.support_threshold]],
        extra: '<div class="pb" role="img" aria-label="Собрано ' + pct + '% подписей"><div style="width:' + pct + '%"></div></div>',
        actions: removePanel()
      });
    },
    all: function (idea) {
      var s = STATUS[idea.status] || [idea.status, 'b-gray'];
      return ideaCard(idea, {
        tags: '<span class="badge ' + s[1] + '">' + esc(s[0]) + '</span>',
        facts: idea.status === 'support' ? [['Поддержали', idea.support_count + ' из ' + idea.support_threshold]] : [],
        extra: idea.reject_reason && (idea.status === 'revision' || idea.status === 'rejected') ? '<p class="mod-result"><b>Причина.</b> ' + esc(idea.reject_reason) + '</p>' : ''
      });
    },
    deletion: function (idea) {
      var s = STATUS[idea.status] || [idea.status, 'b-gray'];
      return ideaCard(idea, {
        noRevision: true,
        tags: '<span class="badge ' + s[1] + '">' + esc(s[0]) + '</span>',
        facts: [['Запрошено', esc(timeText(idea.deletion_requested_at))]],
        extra: '<p class="mod-result"><b>Причина автора.</b> ' + esc(idea.deletion_reason || '') + '</p>',
        actions: '<div class="mod-buttons">' + toggle('remove', 'Удалить идею', 'danger') + toggle('keep', 'Отказать') + '</div>' +
          '<div class="mod-panel" data-panel="remove" hidden><p><b>Удалить идею?</b> Она исчезнет с сайта' + (idea.status === 'voting' ? ', идущее голосование отменится' : '') +
            '. Данные останутся в базе для проверки.</p><div class="mod-buttons">' + button('remove', 'Да, удалить', 'danger') + '</div></div>' +
          '<div class="mod-panel" data-panel="keep" hidden>' + field('Почему идея остаётся — это увидит автор', '<textarea class="inp ta" name="keep" maxlength="2000"></textarea>') +
            '<div class="mod-buttons">' + button('keep', 'Отказать в удалении', 'p') + '</div></div>'
      });
    },
    ready: function (idea) {
      var until = localDay(new Date(Date.now() + 14 * 86400000));
      return ideaCard(idea, {
        facts: [['Поддержали', plural(idea.support_count, 'житель', 'жителя', 'жителей')]],
        actions:
          '<div class="mod-buttons">' + toggle('poll', 'Настроить голосование', 'p') + button('work', 'В работу без голосования') + '</div>' +
          '<div class="mod-panel" data-panel="poll" hidden><div class="mod-form">' +
            field('Вопрос голосования', '<input class="inp" name="question" maxlength="200" value="' + esc(('Поддерживаете ли вы идею «' + idea.title + '»?').slice(0, 200)) + '">', true) +
            field('Варианты ответа, по одному в строке (от 2 до 10)', '<textarea class="inp ta" name="options">Да, поддерживаю\nНет, не поддерживаю\nЗатрудняюсь ответить</textarea>', true) +
            field('Последний день голосования', '<input class="inp" type="date" name="until" min="' + localDay(new Date()) + '" value="' + until + '">') +
          '</div><p class="hint">Голосовать смогут жители округа идеи: один номер — один голос.</p>' +
          '<div class="mod-buttons">' + button('start', 'Запустить голосование', 'p') + '</div></div>'
      });
    },
    polls: function (poll) {
      var s = poll.survey;
      var best = Math.max.apply(null, poll.results.results.map(function (r) { return r.votes; }).concat(1));
      var left = s.ends_at ? Math.ceil((new Date(s.ends_at).getTime() - Date.now()) / 86400000) : null;
      var tag = left === null ? '<span class="badge b-gray">Без даты окончания</span>'
        : left > 0 ? '<span class="badge b-info">Осталось ' + plural(left, 'день', 'дня', 'дней') + '</span>'
        : '<span class="badge b-late">Срок истёк — подведите итоги</span>';
      return card({
        id: s.id, idea: s.idea_id, title: s.title, tags: tag,
        facts: [['Округ', esc(s.district_id ? districts[s.district_id] : 'Весь город')],
          ['Проголосовало', plural(poll.results.total, 'житель', 'жителя', 'жителей')]].concat(s.ends_at ? [['До', esc(dateText(s.ends_at))]] : []),
        extra: '<ul class="res">' + poll.results.results.map(function (r) {
          return '<li class="res-row"><div class="rrow"><span>' + esc(r.text) + '</span><span class="rpct">' + r.percent + '%</span></div>' +
            '<div class="rtr" aria-hidden="true"><div class="rbar' + (r.votes === best ? ' mine' : '') + '" style="width:' + r.percent + '%"></div></div>' +
            '<p class="hint">' + plural(r.votes, 'голос', 'голоса', 'голосов') + '</p></li>';
        }).join('') + '</ul>',
        actions: '<div class="mod-buttons">' + toggle('ballots', 'Голоса по аккаунтам') + toggle('close', 'Завершить голосование') +
            (s.idea_id ? toggle('revision', 'Вернуть идею на доработку') : '') + '</div>' +
          '<div class="mod-panel" data-panel="ballots" hidden><div data-ballots><p class="hint">Загрузка…</p></div></div>' +
          (s.idea_id ? revisionHtml({ status: 'voting', support_count: 0 }) : '') +
          '<div class="mod-panel" data-panel="close" hidden><p><b>Завершить голосование?</b> Приём голосов прекратится, открыть его снова нельзя.' +
          (s.idea_id ? ' Идея перейдёт в работу.' : '') + '</p><div class="mod-buttons">' + button('close', 'Да, завершить', 'danger') + '</div></div>'
      });
    },
    work: function (idea) {
      var late = idea.deadline && new Date(idea.deadline).getTime() < Date.now();
      var tags = late ? '<span class="badge b-late">Срок прошёл</span>' : !idea.assignee ? '<span class="badge b-gray">Нет ответственного</span>' : '';
      return ideaCard(idea, {
        tags: tags,
        facts: [['Ответственный', esc(idea.assignee || 'не назначен')], ['Срок', idea.deadline ? esc(dateText(idea.deadline)) : 'не задан']],
        actions: '<div class="mod-form">' +
            field('Ответственный', '<input class="inp" name="assignee" maxlength="200" placeholder="например, управа округа" value="' + esc(idea.assignee) + '">') +
            field('Срок', '<input class="inp" type="date" name="deadline" value="' + (idea.deadline ? localDay(new Date(idea.deadline)) : '') + '">') +
            field('Фото результата с устройства (нужно для завершения)', '<input class="file-inp" type="file" name="photo-file" accept="image/jpeg,image/png,image/webp">' +
              (isUrl(idea.result_photo_url) ? '<span class="hint">Уже приложено: <a href="' + esc(idea.result_photo_url) + '" target="_blank" rel="noopener">открыть фото</a>. Новый файл заменит его.</span>' : ''), true) +
            field('Комментарий о результате', '<textarea class="inp ta" name="comment" maxlength="2000">' + esc(idea.result_comment) + '</textarea>', true) +
          '</div><div class="mod-buttons">' + button('save', 'Сохранить', 'p') + button('complete', 'Отметить реализованной') + '</div>'
      });
    },
    comments: function (c) {
      var REASON = { insult: 'оскорбление', spam: 'спам или реклама', personal: 'личные данные', other: 'другое' };
      var reasons = Object.keys(c.reasons || {}).map(function (k) { return (REASON[k] || k) + ' — ' + c.reasons[k]; }).join(', ');
      return card({
        id: c.id, title: c.survey_title, text: c.text,
        tags: (c.hidden ? '<span class="badge b-late">Скрыт</span>' : '<span class="badge b-ok">Виден жителям</span>') +
          (c.reports ? '<span class="badge b-late">Жалоб: ' + c.reports + '</span>' : ''),
        facts: [['Автор', esc((c.author_name ? c.author_name + ', ' : '') + c.author_phone)], ['Когда', esc(timeText(c.created_at))]]
          .concat(reasons ? [['Жалобы', esc(reasons)]] : []),
        actions: '<div class="mod-buttons">' + (c.hidden ? button('restore', 'Вернуть', 'p') : button('hide', 'Скрыть', c.reports ? 'danger' : 's')) +
          (c.reports && !c.hidden ? button('dismiss', 'Жалобы необоснованны') : '') + '</div>'
      });
    },
    done: function (idea) {
      return ideaCard(idea, {
        tags: '<span class="badge b-ok">Реализовано</span>',
        facts: idea.assignee ? [['Ответственный', esc(idea.assignee)]] : [],
        extra: (idea.result_comment ? '<p class="mod-result"><b>Результат.</b> ' + esc(idea.result_comment) + '</p>' : '') +
          (isUrl(idea.result_photo_url) ? '<img class="mod-photo" src="' + esc(idea.result_photo_url) + '" alt="Фото результата" loading="lazy">' : '<p class="hint">Фото результата не приложено.</p>')
      });
    }
  };

  function ballotsHtml(b) {
    function table(rows, caption) {
      return '<div class="table-wrap"><table class="ballots"><caption>' + caption + '</caption>' +
        '<thead><tr><th scope="col">Житель</th><th scope="col">Округ</th><th scope="col">Вариант</th><th scope="col">Время</th></tr></thead><tbody>' +
        rows.map(function (r) {
          return '<tr><td>' + esc(r.voter) + '</td><td>' + esc(r.district || '—') + '</td><td>' + esc(r.option || '—') + '</td><td>' + esc(timeText(r.created_at)) + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    return (b.active.length ? table(b.active, 'Действующие голоса: ' + b.active.length) : '<p class="hint">Голосов пока нет.</p>') +
      (b.cancelled.length ? table(b.cancelled, 'Отменённые голоса: ' + b.cancelled.length) : '') +
      '<p class="hint">Номера скрыты. Просмотр записан в журнал действий.</p>';
  }

  function journalHtml(entries) {
    return '<ol class="journal">' + entries.map(function (e) {
      var bad = ['reject', 'revision', 'cancel', 'delete_approved'].indexOf(e.action) >= 0;
      return '<li><time>' + esc(timeText(e.created_at)) + '</time><div>' +
        '<p><span class="badge ' + (bad ? 'b-late' : e.action === 'completed' ? 'b-ok' : 'b-info') + '">' + esc(ACTIONS[e.action] || e.action) + '</span></p>' +
        '<p class="fw">' + esc(e.title) + '</p>' +
        (e.comment ? '<p class="mut">' + esc(e.comment) + '</p>' : '') +
        '<p class="hint">' + esc(e.moderator_phone) + '</p></div></li>';
    }).join('') + '</ol>';
  }

  function overviewHtml() {
    var steps = [['queue', 'На проверке'], ['support', 'Сбор поддержки'], ['ready', 'Готовы к голосованию'], ['polls', 'Голосования'], ['work', 'В работе'], ['done', 'Реализовано']];
    var late = data.work.filter(function (i) { return i.deadline && new Date(i.deadline).getTime() < Date.now(); }).length;
    var flagged = data.comments.filter(function (c) { return c.reports && !c.hidden; }).length;
    var overdue = data.polls.filter(function (p) { return p.survey.ends_at && new Date(p.survey.ends_at).getTime() < Date.now(); }).length;
    var tasks = [
      [data.queue.length, 'queue', plural(data.queue.length, 'идея ждёт проверки', 'идеи ждут проверки', 'идей ждут проверки'), 'Проверить'],
      [data.ready.length, 'ready', plural(data.ready.length, 'идея набрала поддержку', 'идеи набрали поддержку', 'идей набрали поддержку'), 'Запустить голосование'],
      [data.deletion.length, 'deletion', plural(data.deletion.length, 'запрос удаления', 'запроса удаления', 'запросов удаления'), 'Решить'],
      [overdue, 'polls', plural(overdue, 'голосование пора завершить', 'голосования пора завершить', 'голосований пора завершить'), 'Подвести итоги'],
      [late, 'work', plural(late, 'работа просрочена', 'работы просрочены', 'работ просрочено'), 'Посмотреть'],
      [flagged, 'comments', plural(flagged, 'комментарий с жалобой', 'комментария с жалобами', 'комментариев с жалобами'), 'Проверить']
    ].filter(function (t) { return t[0]; });
    return '<ul class="stats">' + steps.map(function (s) {
        return '<li><a href="#' + s[0] + '"><b>' + data[s[0]].length + '</b><span>' + s[1] + '</span></a></li>';
      }).join('') + '</ul>' +
      '<h3 class="mod-sub">Требует решения</h3>' +
      (tasks.length ? '<ul class="tasks">' + tasks.map(function (t) {
        return '<li><span>' + t[2] + '</span><a class="btn s" href="#' + t[1] + '">' + t[3] + '</a></li>';
      }).join('') + '</ul>' : '<p class="mod-empty">Срочных задач нет.</p>') +
      '<h3 class="mod-sub">Последние действия</h3>' +
      (data.journal.length ? journalHtml(data.journal.slice(0, 5)) : '<p class="mod-empty">' + VIEWS.journal.empty + '</p>');
  }

  function matches(idea) {
    var q = filter.q.toLowerCase();
    return (!q || (idea.title + ' ' + idea.description).toLowerCase().indexOf(q) >= 0) &&
      (!filter.district || String(idea.district_id) === filter.district) &&
      (!filter.topic || idea.topic === filter.topic) &&
      (current !== 'all' || !filter.status || idea.status === filter.status);
  }

  function render() {
    var meta = VIEWS[current];
    box('view-title').textContent = meta.title;
    box('view-lead').textContent = meta.lead;
    box('idea-filter').hidden = !meta.filter;
    box('f-status-box').hidden = current !== 'all';
    box('users-box').hidden = current !== 'users';
    viewEl.hidden = current === 'users';
    [].forEach.call(document.querySelectorAll('[data-view]'), function (a) {
      var on = a.getAttribute('data-view') === current;
      if (on) {
        a.setAttribute('aria-current', 'page');
        // на телефоне меню разделов прокручивается по горизонтали
        var list = a.closest('ul');
        if (list.scrollWidth > list.clientWidth) list.scrollLeft = a.offsetLeft - 16;
      } else a.removeAttribute('aria-current');
    });
    if (!data || current === 'users') return;
    [].forEach.call(document.querySelectorAll('[data-count]'), function (el) {
      var list = data[el.getAttribute('data-count')];
      var n = el.getAttribute('data-count') === 'comments' ? list.filter(function (c) { return c.reports && !c.hidden; }).length : list.length;
      el.textContent = n;
      el.classList.toggle('zero', !n);
    });
    viewEl.removeAttribute('aria-busy');
    if (current === 'overview') { viewEl.innerHTML = overviewHtml(); return; }
    if (current === 'journal') { viewEl.innerHTML = data.journal.length ? journalHtml(data.journal) : '<p class="mod-empty">' + meta.empty + '</p>'; return; }
    var all = data[current];
    var items = meta.filter ? all.filter(matches) : all;
    if (!items.length) {
      viewEl.innerHTML = '<p class="mod-empty">' + (all.length ? 'По выбранным условиям ничего не найдено.' : meta.empty) + '</p>';
      return;
    }
    viewEl.innerHTML = (meta.filter && items.length !== all.length ? '<p class="hint">Найдено: ' + items.length + ' из ' + all.length + '</p>' : '') +
      '<div class="mod-list">' + items.slice(0, shown).map(RENDER[current]).join('') + '</div>' +
      (items.length > shown ? '<button class="btn s more" type="button" data-more>Показать ещё (' + (items.length - shown) + ')</button>' : '');
  }

  function load() {
    return Promise.all([API.moderatorQueue(), API.allIdeas(), API.activeSurveys(), API.actions(), API.adminComments()]).then(function (r) {
      var ideas = r[1];
      function only(status) { return ideas.filter(function (i) { return i.status === status; }); }
      return Promise.all(r[2].map(function (s) {
        return API.surveyResults(s.id).then(function (results) { return { survey: s, results: results }; });
      })).then(function (polls) {
        var support = only('support').sort(function (a, b) { return (b.support_count / b.support_threshold) - (a.support_count / a.support_threshold); });
        data = { queue: r[0], support: support, ready: only('ready_for_survey'), polls: polls, work: only('in_progress'), done: only('completed'),
          all: ideas, deletion: ideas.filter(function (i) { return i.deletion_requested_at; }), journal: r[3], comments: r[4] };
        render();
      });
    });
  }

  function route(focus) {
    var name = location.hash.slice(1);
    if (name === 'main') return;
    current = VIEWS[name] ? name : 'overview';
    shown = SHOW;
    render();
    if (focus) { box('view-title').focus({ preventScroll: true }); box('view-title').scrollIntoView({ block: 'nearest' }); }
    if (current === 'users') loadUsers().catch(function (err) { say(err.message, true); });
  }

  // удалить идею на сборе поддержки: нарушение правил, дубль, не относится к городу — причину увидит автор
  function removePanel() {
    return '<div class="mod-buttons">' + toggle('removeidea', 'Удалить идею', 'danger') + '</div>' +
      '<div class="mod-panel" data-panel="removeidea" hidden><p><b>Удалить идею?</b> Она исчезнет с сайта, собранная поддержка не засчитается. Данные останутся в базе для проверки.</p>' +
      field('Причина — её увидит автор', '<textarea class="inp ta" name="removereason" maxlength="2000"></textarea>') +
      '<div class="mod-buttons">' + button('removeidea', 'Да, удалить', 'danger') + '</div></div>';
  }

  // — действия —
  // Возвращает запрос или текст ошибки заполнения.
  function run(action, id, value) {
    if (action === 'approve') return API.moderate(id, 'approve', null, value('topic'));
    if (action === 'reject') {
      return value('reason') ? API.moderate(id, 'reject', value('reason'), value('topic')) : 'Напишите причину отказа.';
    }
    if (action === 'start') {
      var options = value('options').split('\n').map(function (o) { return o.trim(); }).filter(Boolean);
      if (value('question').length < 3) return 'Вопрос — от 3 символов.';
      if (options.length < 2 || options.length > 10) return 'Нужно от 2 до 10 вариантов ответа.';
      if (!value('until') || value('until') < localDay(new Date())) return 'Выберите дату окончания не раньше сегодняшней.';
      return API.createSurvey({
        idea_id: id, title: value('question'), ends_at: value('until') + 'T23:59:59' + TZ,
        options: options.map(function (text) { return { text: text }; })
      });
    }
    if (action === 'close') return API.closeSurvey(id);
    if (action === 'revision') {
      return value('revision').length >= 3 ? API.returnForRevision(id, value('revision')) : 'Напишите, что исправить (от 3 символов).';
    }
    if (action === 'duplicate') {
      var idea0 = data.queue.filter(function (i) { return i.id === id; })[0];
      return API.moderate(id, 'reject', 'Такая идея уже подана: №' + idea0.possible_duplicate_of + (idea0.duplicate_title ? ' «' + idea0.duplicate_title + '»' : '') + '. Поддержите её.', value('topic'));
    }
    if (action === 'remove') return API.decideDeletion(id, true, null);
    if (action === 'removeidea') return value('removereason').length >= 3 ? API.removeIdea(id, value('removereason')) : 'Напишите причину удаления (от 3 символов).';
    if (action === 'keep') return value('keep').length >= 3 ? API.decideDeletion(id, false, value('keep')) : 'Напишите причину отказа.';
    if (action === 'hide' || action === 'restore') return API.hideComment(id, action === 'hide');
    if (action === 'dismiss') return API.dismissReports(id);
    if (action === 'work') return API.updateStatus(id, { status: 'in_progress' });

    var idea = (data.work || []).filter(function (i) { return i.id === id; })[0] || {};
    var picker = document.querySelector('[data-id="' + id + '"] [name="photo-file"]');
    var file = picker && picker.files && picker.files[0];
    var existing = isUrl(idea.result_photo_url) ? idea.result_photo_url : null;
    if (file && !/^image\/(jpeg|png|webp)$/.test(file.type)) return 'Подойдёт фото в формате JPG, PNG или WebP.';
    if (action === 'complete' && !file && !existing) return 'Для завершения приложите фото результата.';
    return (file ? API.uploadPhoto(file) : Promise.resolve(existing)).then(function (photo) {
      return API.updateStatus(id, {
        status: action === 'complete' ? 'completed' : 'in_progress',
        assignee: value('assignee') || null,
        deadline: value('deadline') ? value('deadline') + 'T23:59:59' + TZ : null,
        result_photo_url: photo || null,
        result_comment: value('comment') || null
      });
    });
  }

  viewEl.addEventListener('click', function (event) {
    if (event.target.closest('[data-more]')) { shown += SHOW; render(); return; }
    var item = event.target.closest('[data-id]');
    if (!item) return;
    var opener = event.target.closest('[data-toggle]');
    if (opener) {
      var panel = item.querySelector('[data-panel="' + opener.dataset.toggle + '"]');
      panel.hidden = !panel.hidden;
      opener.setAttribute('aria-expanded', String(!panel.hidden));
      if (!panel.hidden) { var first = panel.querySelector('input,textarea,button'); if (first) first.focus(); }
      var place = panel.querySelector('[data-ballots]');
      if (place && !panel.hidden) {
        API.ballots(Number(item.dataset.id)).then(function (b) { place.innerHTML = ballotsHtml(b); })
          .catch(function (err) { place.innerHTML = '<p class="error-text">' + esc(err.message || 'Не удалось загрузить голоса.') + '</p>'; });
      }
      return;
    }
    var reason = event.target.closest('[data-reason]');
    if (reason) {
      var area = item.querySelector('[name="reason"]');
      area.value = reason.dataset.reason;
      area.focus();
      return;
    }
    var btn = event.target.closest('[data-action]');
    if (!btn) return;
    function value(name) {
      var el = item.querySelector('[name="' + name + '"]');
      return el ? el.value.trim() : '';
    }
    var action = btn.dataset.action;
    // в карточке голосования действие «вернуть на доработку» относится к идее, а не к голосованию
    var target = action === 'revision' && item.dataset.idea ? Number(item.dataset.idea) : Number(item.dataset.id);
    var request = run(action, target, value);
    if (typeof request === 'string') { say(request, true); return; }
    btn.disabled = true;
    request.then(function () {
      return load().then(function () { say(DONE[action]); box('view-title').focus({ preventScroll: true }); });
    }).catch(function (err) {
      btn.disabled = false;
      say(err.message || 'Не удалось выполнить действие.', true);
    });
  });

  var filterForm = box('idea-filter');
  function applyFilter() {
    filter = { q: box('f-q').value.trim(), district: box('f-district').value, topic: box('f-topic').value, status: box('f-status').value };
    shown = SHOW;
    render();
  }
  filterForm.addEventListener('input', applyFilter);
  filterForm.addEventListener('change', applyFilter);
  filterForm.addEventListener('submit', function (e) { e.preventDefault(); applyFilter(); });
  box('f-topic').insertAdjacentHTML('beforeend', topicOptions(null));
  box('f-status').insertAdjacentHTML('beforeend', Object.keys(STATUS).map(function (k) { return '<option value="' + k + '">' + STATUS[k][0] + '</option>'; }).join(''));

  // — пользователи —
  var ROLES = [['user', 'Житель'], ['moderator', 'Модератор'], ['admin', 'Администратор']];
  var userQuery = { q: '', role: 'staff', offset: 0, limit: 20 };

  function loadUsers() {
    return API.users(userQuery).then(function (page) {
      var admin = API.auth().user.role === 'admin';
      box('users').innerHTML = page.items.length ? '<ul class="user-list">' + page.items.map(function (u) {
        var options = ROLES.map(function (r) {
          return '<option value="' + r[0] + '"' + (u.role === r[0] ? ' selected' : '') + '>' + r[1] + '</option>';
        }).join('');
        return '<li><span class="phone">' + esc(u.phone) + '</span><span class="mut">' + esc(districts[u.district_id] || 'округ не выбран') + '</span>' +
          '<select class="sel role" aria-label="Роль ' + esc(u.phone) + '" data-user="' + u.id + '"' + (admin ? '' : ' disabled') + '>' + options + '</select></li>';
      }).join('') + '</ul>' : '<p class="mod-empty">Никого не найдено.</p>';
      var from = page.total ? userQuery.offset + 1 : 0;
      var to = userQuery.offset + page.items.length;
      box('user-pager').innerHTML = page.total > userQuery.limit
        ? '<button class="btn s" type="button" data-page="-1"' + (userQuery.offset ? '' : ' disabled') + '>Назад</button>' +
          '<span>' + from + '–' + to + ' из ' + page.total + '</span>' +
          '<button class="btn s" type="button" data-page="1"' + (to < page.total ? '' : ' disabled') + '>Далее</button>'
        : (page.total ? '<span>Найдено: ' + page.total + '</span>' : '');
    });
  }

  box('user-filter').addEventListener('submit', function (e) {
    e.preventDefault();
    userQuery.q = box('user-q').value.trim();
    userQuery.role = box('user-role').value;
    userQuery.offset = 0;
    loadUsers().catch(function (err) { say(err.message, true); });
  });
  box('user-role').addEventListener('change', function () { box('user-filter').requestSubmit(); });
  box('user-pager').addEventListener('click', function (e) {
    var b = e.target.closest('[data-page]');
    if (!b) return;
    userQuery.offset = Math.max(0, userQuery.offset + Number(b.dataset.page) * userQuery.limit);
    loadUsers().then(function () { box('view-title').scrollIntoView(); }).catch(function (err) { say(err.message, true); });
  });
  box('users').addEventListener('change', function (event) {
    var select = event.target.closest('.role');
    if (!select) return;
    API.setRole(select.dataset.user, select.value).then(function () { say('Роль сохранена.'); }).catch(function (err) {
      say(err.message, true);
      loadUsers();
    });
  });

  box('who').textContent = API.auth().user.phone;
  window.addEventListener('hashchange', function () { route(true); });

  API.districtNames().then(function (names) {
    districts = names;
    box('f-district').insertAdjacentHTML('beforeend', Object.keys(names).map(function (id) {
      return '<option value="' + id + '">' + esc(names[id]) + '</option>';
    }).join(''));
    return load().then(function () { route(false); });
  }).catch(function (err) {
    if (!API.isAuthed()) { location.href = 'index.html#/login'; return; }
    box('panel').hidden = true;
    var denied = err.status === 403;
    box('denied').hidden = false;
    box('denied').innerHTML = '<div class="mod-empty"><p class="fw">' +
      (denied ? 'Эта страница доступна только модераторам и администраторам.' : 'Не удалось загрузить данные.') + '</p>' +
      '<p class="mut">' + (denied ? 'Войдите с номером модератора или попросите администратора назначить вам роль.' : esc(err.message)) + '</p>' +
      '<p><a class="btn p" href="index.html#/login">' + (denied ? 'Сменить учётную запись' : 'Вернуться на платформу') + '</a></p></div>';
  });
})();
