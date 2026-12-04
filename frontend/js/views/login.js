// F.5 — сквозной вход: телефон → код → выбор округа. Токен сохраняется в API (localStorage).
(function () {
  var Views = window.Views = window.Views || {};
  var STEPS = ['phone', 'code', 'district', 'name'];

  Views.login = function (view, ctx) {
    var requested = ctx.params.get('next') || '';
    var next = requested.indexOf('#/') === 0 ? requested : '#/ideas';
    var state = {
      step: 'phone',
      phone: '',
      digits: ['', '', '', ''],
      adult: window.API.adultConfirmed(),
      consent: window.API.consentGiven(),
      districtId: null,
      groups: [],
      count: 0,
      timer: null,
      error: ''
    };
    var profile = ctx.path === '/profile';
    var current = window.API.auth();
    if (current.user && current.user.phone) state.phone = current.user.phone;
    if (current.user && current.user.districtId) state.districtId = current.user.districtId;

    var onLang = function () { paint(); };
    document.addEventListener('langchange', onLang);

    function stopTimer() {
      if (state.timer) { clearInterval(state.timer); state.timer = null; }
      state.count = 0;
    }

    function finish() {
      stopTimer();
      UI.syncHeader();
      Router.go(next);
    }

    function stepsHtml() {
      var n = Math.max(0, STEPS.indexOf(state.step)) + 1;
      var dots = '';
      for (var i = 0; i < STEPS.length; i++) dots += '<i class="' + (i < n ? 'on' : '') + '"></i>';
      return '<div class="stp" role="progressbar" aria-valuemin="1" aria-valuemax="' + STEPS.length + '" aria-valuenow="' + n + '" ' +
          UI.i18nAria('login.step', { n: n }) + '>' + dots + '</div>' +
        '<p class="hint" style="margin-bottom:16px" ' + UI.i18n('login.step', { n: n }) + '></p>';
    }

    function adultHtml(id) {
      return '<label class="opt sm consent"><input type="checkbox" id="' + id + '"' + (state.adult ? ' checked' : '') + '><span ' + UI.i18n('login.adult') + '></span></label>' +
        '<p class="error-text" id="' + id + '-err" role="alert" ' + UI.i18n('login.badAdult') + ' hidden></p>' +
        '<label class="opt sm consent"><input type="checkbox" id="lg-consent"' + (state.consent ? ' checked' : '') + ' aria-describedby="lg-consent-link"><span ' + UI.i18n('login.consent') + '></span></label>' +
        '<p class="hint" id="lg-consent-link" style="margin:-8px 0 12px"><a href="#/privacy" ' + UI.i18n('login.consentLink') + '></a></p>' +
        '<p class="error-text" id="lg-consent-err" role="alert" ' + UI.i18n('login.badConsent') + ' hidden></p>';
    }

    // обе отметки обязательны и для кода, и для входа через Госуслуги
    function checksOk() {
      var adult = view.querySelector('#lg-adult');
      var consent = view.querySelector('#lg-consent');
      view.querySelector('#lg-adult-err').hidden = adult.checked;
      view.querySelector('#lg-consent-err').hidden = consent.checked;
      if (!adult.checked) { adult.focus(); return false; }
      if (!consent.checked) { consent.focus(); return false; }
      state.adult = true;
      state.consent = true;
      return true;
    }

    function phoneHtml() {
      return '<form class="card" novalidate>' +
          '<h1 style="font-size:30px" ' + UI.i18n('login.title') + '></h1>' +
          '<p class="mut" style="margin-top:12px" ' + UI.i18n('login.lead') + '></p>' +
          '<div class="fld">' +
            '<label for="lg-phone" ' + UI.i18n('login.phone') + '></label>' +
            '<input class="inp" id="lg-phone" type="tel" inputmode="tel" autocomplete="tel" ' +
              'value="' + UI.esc(UI.maskPhone(state.phone)) + '" aria-describedby="lg-phone-hint lg-phone-err">' +
            '<p class="hint" id="lg-phone-hint" ' + UI.i18n('login.phoneHint') + '></p>' +
            '<p class="error-text" id="lg-phone-err" role="alert" ' + UI.i18n('login.phoneError') +
              (state.error === 'phone' ? '' : ' hidden') + '></p>' +
          '</div>' +
          adultHtml('lg-adult') +
          '<button class="btn p main blk" type="submit" ' + UI.i18n('login.getCode') + '></button>' +
          '<p class="or" ' + UI.i18n('login.or') + '></p>' +
          '<button class="btn s main blk" type="button" id="lg-esia" ' + UI.i18n('esia.button') + '></button>' +
          '<div class="note" style="margin-top:24px"><span class="t-sm" ' + UI.i18n('login.privacy') + '></span></div>' +
          window.PD.note('login') +
        '</form>';
    }

    // Имитация входа через Госуслуги: ТЗ разрешает заглушку. Номер из «учётной записи»
    // проходит ту же проверку кода на backend, что и обычный вход.
    // Шаблон-симуляция Госуслуг: без логотипа и без паролей, только выбор тестовой записи и разрешение доступа.
    var ACCOUNTS = [
      { name: 'Иван Тестов', phone: '+79141110001', ini: 'ИТ' },
      { name: 'Мария Образцова', phone: '+79141110002', ini: 'МО' },
      { name: 'Айаал Демонстров', phone: '+79141110003', ini: 'АД' }
    ];

    function esiaHtml() {
      var allow = state.step === 'esiaAllow' && ACCOUNTS[state.esiaAccount];
      var body;
      if (allow) {
        body = '<h1 style="font-size:26px" ' + UI.i18n('esia.allowTitle') + '></h1>' +
          '<div class="gu-acc static"><span class="gu-ava" aria-hidden="true">' + UI.esc(allow.ini) + '</span><span><b>' + UI.esc(allow.name) +
            '</b><br><span class="hint">' + UI.esc(UI.formatPhone(allow.phone)) + '</span></span></div>' +
          '<p class="mut" ' + UI.i18n('esia.allowLead') + '></p>' +
          '<ul class="gu-scope"><li ' + UI.i18n('esia.scope1') + '></li><li ' + UI.i18n('esia.scope2') + '></li><li ' + UI.i18n('esia.scope3') + '></li></ul>' +
          '<div class="row" style="gap:12px">' +
            '<button class="btn p main" type="button" id="gu-allow" ' + UI.i18n('esia.allow') + '></button>' +
            '<button class="btn s main" type="button" id="gu-back" ' + UI.i18n('esia.deny') + '></button></div>';
      } else {
        body = '<h1 style="font-size:26px" ' + UI.i18n('esia.title') + '></h1>' +
          '<p class="mut" ' + UI.i18n('esia.pick') + '></p>' +
          ACCOUNTS.map(function (acc, i) {
            return '<button class="gu-acc" type="button" data-account="' + i + '"><span class="gu-ava" aria-hidden="true">' + UI.esc(acc.ini) + '</span><span><b>' +
              UI.esc(acc.name) + '</b><br><span class="hint">' + UI.esc(UI.formatPhone(acc.phone)) + ' · <span ' + UI.i18n('esia.test') + '></span></span></span></button>';
          }).join('') +
          '<button class="btn blk" type="button" id="gu-back" ' + UI.i18n('common.back') + '></button>';
      }
      return '<form class="card gu" novalidate>' +
          '<div class="gu-bar"><span>Госуслуги</span><small ' + UI.i18n('esia.demo') + '></small></div>' +
          '<div class="gu-body">' +
            '<div class="alert" style="margin:0;font-weight:500" role="note"><span ' + UI.i18n('esia.stub') + '></span></div>' +
            (state.error === 'esia' ? '<p class="error-text" role="alert" ' + UI.i18n('common.error') + '></p>' : '') +
            body +
          '</div></form>';
    }

    function afterVerify(res) {
      stopTimer();
      UI.syncHeader();
      if (res.user && res.user.districtId) { finish(); return; }
      state.step = 'district';
      state.error = '';
      paint();
    }

    function codeHtml() {
      var cells = '';
      for (var i = 0; i < 4; i++) {
        cells += '<input type="text" inputmode="numeric" pattern="[0-9]*" maxlength="1" ' +
          'autocomplete="' + (i === 0 ? 'one-time-code' : 'off') + '" ' +
          'aria-label="' + UI.esc(UI.t('code.digit', { n: i + 1 })) + '" ' +
          'data-i="' + i + '" value="' + UI.esc(state.digits[i] || '') + '">';
      }
      return '<form class="card code-form" novalidate>' +
          '<h1 style="font-size:30px" ' + UI.i18n('code.title') + '></h1>' +
          '<p class="mut" style="margin-top:12px">' + UI.esc(UI.t('code.sentTo')) +
            ' <span class="fw">' + UI.esc(UI.formatPhone(state.phone)) + '</span></p>' +
          '<div class="otp" role="group" ' + UI.i18nAria('code.title') + '>' + cells + '</div>' +
          '<p class="error-text" role="alert" ' + UI.i18n('code.wrong') + (state.error === 'code' ? '' : ' hidden') + '></p>' +
          '<div class="code-actions">' +
            '<button class="btn p code-confirm" type="submit" ' + UI.i18n('code.confirm') + '></button>' +
            '<button class="btn s code-resend" type="button" id="lg-resend"' + (state.count > 0 ? ' disabled' : '') + '>' +
              UI.esc(state.count > 0 ? UI.t('code.resend', { s: state.count }) : UI.t('code.resendNow')) + '</button>' +
            '<button class="link-btn" type="button" id="lg-change" ' + UI.i18n('code.change') + '></button>' +
          '</div>' +
          '<div class="note" style="margin-top:16px"><span class="t-sm" ' + UI.i18n('login.demo') + '></span></div>' +
        '</form>';
    }

    function districtsHtml() {
      return state.groups.map(function (g) {
        var items = (g.items || []).map(function (d) {
          return '<label class="opt sm"><input type="radio" name="lg-district" value="' + UI.esc(d.id) + '"' +
            (state.districtId === d.id ? ' checked' : '') + '><span>' + UI.esc(UI.districtName(d.id)) + '</span></label>';
        }).join('');
        return '<p class="gt">' + UI.esc(g.title ? UI.t(g.title) : '') + '</p><div class="dg">' + items + '</div>';
      }).join('');
    }

    // первый вход: после округа — имя для подписи под комментариями и идеями (можно пропустить)
    function nameHtml() {
      return '<form class="card" novalidate>' +
          '<h1 style="font-size:30px" ' + UI.i18n('name.title') + '></h1>' +
          '<p class="mut" style="margin-top:12px" ' + UI.i18n('profile.nameHint') + '></p>' +
          '<div class="fld"><label for="lg-name" ' + UI.i18n('profile.name') + '></label>' +
            '<input class="inp" id="lg-name" maxlength="40" autocomplete="given-name" aria-describedby="lg-name-err"></div>' +
          '<p class="error-text" id="lg-name-err" role="alert" ' + UI.i18n('profile.nameError') + ' hidden></p>' +
          '<button class="btn p main blk" type="submit" ' + UI.i18n('name.save') + '></button>' +
          '<button class="btn s blk" type="button" id="lg-skip" style="margin-top:12px" ' + UI.i18n('name.skip') + '></button>' +
        '</form>';
    }

    function districtHtml() {
      return '<form class="card" novalidate>' +
          '<h1 style="font-size:30px" ' + UI.i18n('district.title') + '></h1>' +
          '<p class="mut" style="margin-top:12px" ' + UI.i18n('district.lead') + '></p>' +
          '<div style="margin-top:8px">' + (state.groups.length ? districtsHtml()
            : '<p class="hint" ' + UI.i18n('common.loading') + '></p>') + '</div>' +
          '<p class="error-text" id="lg-district-err" role="alert" style="margin-top:16px" ' + UI.i18n('district.required') + ' hidden></p>' +
          '<button class="btn p main blk" type="submit" style="margin-top:16px" ' + UI.i18n('district.enter') + '></button>' +
          '<button class="btn blk" type="button" id="lg-back" style="margin-top:12px" ' + UI.i18n('common.back') + '></button>' +
        '</form>';
    }

    function authedHtml() {
      var user = window.API.auth().user || {};
      return '<div class="card profile-account">' +
          '<div class="profile-avatar" aria-hidden="true">' + (user.displayName ? UI.esc(user.displayName.slice(0, 1).toUpperCase()) :
            '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/></svg>') + '</div>' +
          '<h1 id="lg-top" style="font-size:30px" ' + UI.i18n('design.account') + '></h1>' +
          '<p class="mut" style="margin-top:12px" ' + UI.i18n('login.who', { phone: UI.formatPhone(user.phone) }) + '></p>' +
          '<p class="mut t-sm" style="margin-top:6px" ' + UI.i18n(user.districtId ? 'login.selected' : 'profile.noDistrict',
            { district: user.districtId ? UI.districtName(user.districtId) : '' }) + '></p>' +
          (user.lockedUntil ? '<p class="note" style="margin-top:12px"><span class="t-sm" ' +
            UI.i18n('profile.lockedUntil', { date: UI.formatDate(user.lockedUntil) }) + '></span></p>' : '') +
          '<form class="fld" id="lg-name-form" novalidate style="margin:20px 0 0">' +
            '<label for="lg-name" ' + UI.i18n('profile.name') + '></label>' +
            '<div class="row" style="gap:12px"><input class="inp" id="lg-name" maxlength="40" autocomplete="name" style="flex:1 1 220px" value="' + UI.esc(user.displayName || '') + '">' +
            '<button class="btn s" type="submit" ' + UI.i18n('profile.nameSave') + '></button></div>' +
            '<p class="hint" id="lg-name-hint" ' + UI.i18n('profile.nameHint') + '></p>' +
          '</form>' +
          '<div class="row" style="gap:12px;margin-top:24px">' +
            '<button class="btn p" type="button" id="lg-go" ' + UI.i18n('login.continue') + '></button>' +
            '<button class="btn s" type="button" id="lg-district" ' + UI.i18n('profile.change') + (user.lockedUntil ? ' disabled' : '') + '></button>' +
            '<button class="btn s" type="button" id="lg-out" ' + UI.i18n('login.logout') + '></button>' +
          '</div>' +
        '</div>' +
        '<section class="card my-ideas" id="my-ideas" aria-live="polite"></section>' +
        '<section class="card my-data" aria-labelledby="my-data-title">' +
          '<h2 id="my-data-title" ' + UI.i18n('profile.dataTitle') + '></h2>' +
          window.PD.note('profile') +
          '<div class="row" style="gap:12px;margin-top:16px">' +
            '<button class="btn s" type="button" id="lg-export" ' + UI.i18n('profile.export') + '></button>' +
            '<button class="btn danger" type="button" id="lg-delete" ' + UI.i18n('profile.delete') + '></button>' +
          '</div>' +
          '<p class="error-text" id="lg-data-err" role="alert" hidden></p>' +
        '</section>';
    }

    function paint() {
      // шаги выбора округа и имени идут уже после входа
      var authed = window.API.isAuthed() && state.step !== 'district' && state.step !== 'name';
      var inner = authed ? authedHtml() : stepsHtml() +
        (state.step === 'phone' ? phoneHtml() : state.step === 'esia' || state.step === 'esiaAllow' ? esiaHtml() : state.step === 'code' ? codeHtml() : state.step === 'name' ? nameHtml() : districtHtml());

      view.innerHTML = '<section style="padding:40px 0 64px"><div class="c wrap">' +
          (authed || state.step !== 'phone' || !ctx.params.get('next') ? '' :
            '<div class="alert" role="status" style="margin-bottom:20px"><span ' + UI.i18n('login.need') + '></span></div>') +
          (authed ? '<div class="profile-layout"><nav class="card profile-links" ' + UI.i18nAria('design.account') + '>' +
            '<button type="button" data-goto="lg-top" aria-current="true" ' + UI.i18n('design.account') + '></button>' +
            '<button type="button" data-goto="my-ideas" ' + UI.i18n('my.title') + '></button>' +
            '<a href="#/notifications" ' + UI.i18n('note.title') + '></a>' +
            '<button type="button" data-goto="my-data-title" ' + UI.i18n('profile.dataTitle') + '></button></nav>' + inner + '</div>' : state.step === 'phone' ? '<div class="login-layout"><div class="login-city" aria-hidden="true"></div><div>' + inner + '</div></div>' : inner) +
        '</div></section>';
      UI.apply(view);
      bind(authed);
    }

    function focusOtp(index) {
      var cells = view.querySelectorAll('.otp input');
      if (cells[index]) cells[index].focus();
    }

    function bind(authed) {
      if (authed) {
        // меню кабинета: прокрутка к разделу на этой же странице
        [].forEach.call(view.querySelectorAll('[data-goto]'), function (b) {
          b.addEventListener('click', function () {
            var target = view.querySelector('#' + b.getAttribute('data-goto'));
            [].forEach.call(view.querySelectorAll('[data-goto]'), function (x) { x.removeAttribute('aria-current'); });
            b.setAttribute('aria-current', 'true');
            if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
          });
        });
        var go = view.querySelector('#lg-go');
        if (go) go.addEventListener('click', function () { Router.go(next); });
        var change0 = view.querySelector('#lg-district');
        if (change0) change0.addEventListener('click', function () { state.step = 'district'; paint(); });
        window.Views.myIdeas(view.querySelector('#my-ideas'));
        var nameForm = view.querySelector('#lg-name-form');
        if (nameForm) nameForm.addEventListener('submit', function (e) {
          e.preventDefault();
          var hint = view.querySelector('#lg-name-hint');
          window.API.updateProfile(view.querySelector('#lg-name').value.trim()).then(function () {
            hint.setAttribute('data-i18n', 'profile.nameSaved');
            UI.apply(hint);
          }).catch(function () {
            hint.setAttribute('data-i18n', 'profile.nameError');
            UI.apply(hint);
          });
        });
        var dataErr = view.querySelector('#lg-data-err');
        function dataProblem() { dataErr.setAttribute('data-i18n', 'common.error'); dataErr.hidden = false; UI.apply(dataErr); }
        view.querySelector('#lg-export').addEventListener('click', function () {
          window.API.exportData().then(function (data) {
            var url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
            var a = document.createElement('a');
            a.href = url;
            a.download = 'golos-moi-dannye.json';
            document.body.appendChild(a);
            a.click();
            a.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
          }).catch(dataProblem);
        });
        view.querySelector('#lg-delete').addEventListener('click', function () {
          UI.modal({
            title: UI.t('profile.deleteTitle'), text: UI.t('profile.deleteText'),
            actions: [{ label: UI.t('submit.cancel') }, { label: UI.t('profile.deleteConfirm'), primary: true, onClick: function () {
              window.API.deleteAccount().then(function () {
                UI.syncHeader();
                state.step = 'phone';
                state.phone = '';
                state.districtId = null;
                Router.go('#/');
                UI.modal({ title: UI.t('profile.deleted') });
              }).catch(dataProblem);
            } }]
          });
        });
        var out = view.querySelector('#lg-out');
        if (out) out.addEventListener('click', function () {
          window.API.logout();
          UI.syncHeader();
          state.districtId = null;
          state.step = 'phone';
          paint();
        });
        return;
      }

      var form = view.querySelector('form');
      if (!form) return;

      if (state.step === 'phone') {
        var inp = view.querySelector('#lg-phone');
        var errEl = view.querySelector('#lg-phone-err');
        var submit = form.querySelector('button[type=submit]');

        UI.bindPhoneInput(inp, function () {
          inp.removeAttribute('aria-invalid');
          if (errEl) errEl.hidden = true;
        });
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          if (submit.disabled) return;
          var e164 = UI.normalizePhone(inp.value);
          if (!e164) {
            inp.setAttribute('aria-invalid', 'true');
            if (errEl) errEl.hidden = false;
            inp.focus();
            return;
          }
          if (!checksOk()) return;
          submit.disabled = true;
          window.API.requestCode(e164).then(function () {
            submit.disabled = false;
            state.phone = e164;
            state.step = 'code';
            state.digits = ['', '', '', ''];
            state.error = '';
            startCountdown(60);
            paint();
            focusOtp(0);
          }).catch(function (err) {
            submit.disabled = false;
            state.error = 'phone';
            if (errEl) {
              errEl.textContent = (err && err.message) || UI.t('login.phoneError');
              errEl.hidden = false;
            }
            inp.setAttribute('aria-invalid', 'true');
            inp.focus();
          });
        });
        var esia = view.querySelector('#lg-esia');
        if (esia) esia.addEventListener('click', function () { if (!checksOk()) return; state.step = 'esia'; state.error = ''; paint(); });
        if (inp) inp.focus();
        return;
      }

      if (state.step === 'esia' || state.step === 'esiaAllow') {
        var back = view.querySelector('#gu-back');
        if (back) back.addEventListener('click', function () { state.step = state.step === 'esiaAllow' ? 'esia' : 'phone'; state.error = ''; paint(); });
        [].forEach.call(view.querySelectorAll('[data-account]'), function (button) {
          button.addEventListener('click', function () { state.esiaAccount = Number(button.getAttribute('data-account')); state.step = 'esiaAllow'; state.error = ''; paint(); });
        });
        var allow = view.querySelector('#gu-allow');
        if (allow) allow.addEventListener('click', function () {
          var e164 = UI.normalizePhone(ACCOUNTS[state.esiaAccount].phone);
          allow.disabled = true;
          state.phone = e164;
          state.adult = true;
          window.API.requestCode(e164).then(function (res) {
            // демо-стенд возвращает код сам; у модераторов со служебным кодом его нужно ввести
            if (!res.dev_code) { state.step = 'code'; state.digits = ['', '', '', '']; paint(); focusOtp(0); return null; }
            // имя из «учётной записи Госуслуг» становится именем для комментариев, если своего ещё нет
            return window.API.verifyCode(e164, res.dev_code, true, state.consent).then(function (r) {
              if (r.user && r.user.displayName) return r;
              return window.API.updateProfile(ACCOUNTS[state.esiaAccount].name).then(function (u) { return { user: u }; }).catch(function () { return r; });
            }).then(afterVerify);
          }).catch(function () {
            allow.disabled = false;
            state.error = 'esia';
            paint();
          });
        });
        return;
      }

      if (state.step === 'code') {
        var cells = [].slice.call(view.querySelectorAll('.otp input'));
        var codeErr = view.querySelector('.error-text');

        cells.forEach(function (cell, i) {
          cell.addEventListener('input', function () {
            cell.value = cell.value.replace(/\D/g, '').slice(0, 1);
            state.digits[i] = cell.value;
            if (cell.value && i < cells.length - 1) cells[i + 1].focus();
            if (codeErr) codeErr.hidden = true;
          });
          cell.addEventListener('keydown', function (e) {
            if (e.key === 'Backspace' && !cell.value && i > 0) { cells[i - 1].focus(); }
            if (e.key === 'ArrowLeft' && i > 0) { e.preventDefault(); cells[i - 1].focus(); }
            if (e.key === 'ArrowRight' && i < cells.length - 1) { e.preventDefault(); cells[i + 1].focus(); }
          });
          cell.addEventListener('paste', function (e) {
            e.preventDefault();
            var text = (e.clipboardData || window.clipboardData).getData('text').replace(/\D/g, '').slice(0, 4);
            for (var k = 0; k < cells.length; k++) {
              cells[k].value = text.charAt(k) || '';
              state.digits[k] = cells[k].value;
            }
            var last = Math.min(text.length, cells.length) - 1;
            if (last >= 0) cells[last].focus();
          });
        });

        form.addEventListener('submit', function (e) {
          e.preventDefault();
          var code = state.digits.join('');
          if (code.length < 4) { focusOtp(code.length); return; }
          var btn = form.querySelector('button[type=submit]');
          btn.disabled = true;
          window.API.verifyCode(state.phone, code, state.adult, state.consent).then(function (res) {
            btn.disabled = false;
            afterVerify(res);
          }).catch(function () {
            btn.disabled = false;
            state.error = 'code';
            state.digits = ['', '', '', ''];
            paint();
            focusOtp(0);
          });
        });

        var resend = view.querySelector('#lg-resend');
        if (resend) resend.addEventListener('click', function () {
          if (state.count > 0) return;
          resend.disabled = true;
          window.API.requestCode(state.phone).then(function () {
            state.digits = ['', '', '', ''];
            startCountdown(60);
            paint();
            focusOtp(0);
          }).catch(function () { resend.disabled = false; });
        });

        var change = view.querySelector('#lg-change');
        if (change) change.addEventListener('click', function () {
          stopTimer();
          state.step = 'phone';
          state.error = '';
          paint();
        });
        return;
      }

      if (state.step === 'name') {
        var nameInp = view.querySelector('#lg-name');
        var nameErr = view.querySelector('#lg-name-err');
        var saveBtn = form.querySelector('button[type=submit]');
        nameInp.addEventListener('input', function () { nameErr.hidden = true; nameInp.removeAttribute('aria-invalid'); });
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          var name = nameInp.value.trim();
          if (!name) { finish(); return; }
          saveBtn.disabled = true;
          window.API.updateProfile(name).then(finish).catch(function () {
            saveBtn.disabled = false;
            nameErr.hidden = false;
            nameInp.setAttribute('aria-invalid', 'true');
            nameInp.focus();
          });
        });
        view.querySelector('#lg-skip').addEventListener('click', finish);
        return;
      }
      if (state.step === 'district') {
        var radios = [].slice.call(view.querySelectorAll('input[name=lg-district]'));
        var btn2 = form.querySelector('button[type=submit]');
        radios.forEach(function (r) {
          r.addEventListener('change', function () {
            state.districtId = r.value;
            view.querySelector('#lg-district-err').hidden = true;
          });
        });
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          if (!state.districtId) {
            view.querySelector('#lg-district-err').hidden = false;
            if (radios[0]) radios[0].focus();
            return;
          }
          btn2.disabled = true;
          window.API.setDistrict(state.districtId).then(function () {
            state.step = 'name';
            paint();
            var nameInp = view.querySelector('#lg-name');
            if (nameInp) nameInp.focus();
          }).catch(function (err) {
            btn2.disabled = false;
            var problem = view.querySelector('#lg-district-err');
            problem.setAttribute('data-i18n', err && err.status === 409 ? 'profile.locked' : 'common.error');
            problem.hidden = false;
            UI.apply(problem);
          });
        });
        var back = view.querySelector('#lg-back');
        if (back) back.addEventListener('click', function () {
          // код уже использован, поэтому назад — в профиль
          state.step = 'phone';
          state.error = '';
          paint();
        });
      }
    }

    function startCountdown(seconds) {
      stopTimer();
      state.count = seconds;
      state.timer = setInterval(function () {
        state.count--;
        if (state.count <= 0) {
          state.count = 0;
          clearInterval(state.timer);
          state.timer = null;
        }
        var btn = view.querySelector('#lg-resend');
        if (btn) {
          btn.disabled = state.count > 0;
          btn.textContent = state.count > 0 ? UI.t('code.resend', { s: state.count }) : UI.t('code.resendNow');
        }
      }, 1000);
    }

    // вошедший без округа на странице профиля сразу выбирает его
    if (profile && window.API.isAuthed() && !current.user.districtId) state.step = 'district';
    if (profile && !window.API.isAuthed()) { location.replace('#/login?next=' + encodeURIComponent('#/profile')); return; }

    paint();

    // округа нужны для шага 3; список приходит данными (B.3), а не из словаря
    window.API.districts().then(function (res) {
      state.groups = (res && res.groups) || res || [];
      UI.setDistricts(state.groups);
      if (state.step === 'district' || window.API.isAuthed()) paint();
    }).catch(function () { /* шаг округа покажет подсказку об ошибке загрузки */ });

    return function cleanup() {
      stopTimer();
      document.removeEventListener('langchange', onLang);
    };
  };
})();
