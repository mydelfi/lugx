(function () {
  var tabs = document.querySelectorAll('.auth-tab');
  var panelLogin = document.getElementById('panel-login');
  var panelSignup = document.getElementById('panel-signup');
  var panelSigned = document.getElementById('panel-signed');
  var tabsEl = document.querySelector('.auth-tabs');

  var loginForm = document.getElementById('login-form');
  var signupForm = document.getElementById('signup-form');
  var loginMsg = document.getElementById('login-msg');
  var signupMsg = document.getElementById('signup-msg');

  var EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

  function showTab(tab) {
    tabs.forEach(function (t) {
      t.classList.toggle('active', t.dataset.tab === tab);
    });
    panelLogin.hidden = tab !== 'login';
    panelSignup.hidden = tab !== 'signup';
    panelSigned.hidden = true;
    tabsEl.hidden = false;
  }

  function showSigned(user) {
    tabsEl.hidden = true;
    panelLogin.hidden = true;
    panelSignup.hidden = true;
    panelSigned.hidden = false;
    document.getElementById('signed-name').textContent = 'Hi, ' + user.name + '!';
    var actions = document.querySelector('.auth-signed-actions');
    if (user.isAdmin && !document.getElementById('signed-admin')) {
      var adminBtn = document.createElement('a');
      adminBtn.className = 'btn';
      adminBtn.id = 'signed-admin';
      adminBtn.href = 'admin.html';
      adminBtn.textContent = 'Admin Panel';
      actions.insertBefore(adminBtn, actions.firstChild);
    }
  }

  tabs.forEach(function (t) {
    t.addEventListener('click', function () {
      showTab(t.dataset.tab);
      var url = t.dataset.tab === 'signup' ? '?tab=signup' : '?tab=login';
      window.history.replaceState(null, '', 'login.html' + url);
    });
  });

  function setMsg(el, text, ok) {
    el.textContent = text || '';
    el.classList.toggle('ok', !!ok);
  }

  function submitForm(url, payload, msgEl, btn) {
    btn.disabled = true;
    setMsg(msgEl, 'Please wait...', true);
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(function (r) {
        return r.json().then(function (data) {
          return { ok: r.ok, data: data };
        });
      })
      .then(function (res) {
        if (res.ok) {
          setMsg(msgEl, 'Success! Redirecting...', true);
          window.location.href = 'index.html';
        } else {
          setMsg(msgEl, (res.data && res.data.error) || 'Something went wrong. Try again.');
          btn.disabled = false;
        }
      })
      .catch(function () {
        setMsg(msgEl, 'Could not reach the server. Is it running?');
        btn.disabled = false;
      });
  }

  loginForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var email = loginForm.email.value.trim().toLowerCase();
    var password = loginForm.password.value;
    if (!EMAIL_RE.test(email)) return setMsg(loginMsg, 'Please enter a valid email address.');
    if (!password) return setMsg(loginMsg, 'Please enter your password.');
    submitForm('/api/auth/login', { email: email, password: password }, loginMsg, loginForm.querySelector('button[type="submit"]'));
  });

  signupForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var name = signupForm.name.value.trim();
    var email = signupForm.email.value.trim().toLowerCase();
    var password = signupForm.password.value;
    if (name.length < 2) return setMsg(signupMsg, 'Please enter your name (2-60 characters).');
    if (!EMAIL_RE.test(email)) return setMsg(signupMsg, 'Please enter a valid email address.');
    if (password.length < 6) return setMsg(signupMsg, 'Password must be at least 6 characters.');
    submitForm('/api/auth/signup', { name: name, email: email, password: password }, signupMsg, signupForm.querySelector('button[type="submit"]'));
  });

  document.getElementById('signed-logout').addEventListener('click', function () {
    fetch('/api/auth/logout', { method: 'POST' }).finally(function () {
      window.location.reload();
    });
  });

  var initialTab = new URLSearchParams(window.location.search).get('tab') === 'signup' ? 'signup' : 'login';
  showTab(initialTab);

  fetch('/api/auth/me')
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (data && data.user) showSigned(data.user);
    })
    .catch(function () {});
})();
