(function () {
  var ui = window.LugxUI;

  var gate = document.getElementById('admin-gate');
  var gateTitle = document.getElementById('gate-title');
  var gateText = document.getElementById('gate-text');
  var content = document.getElementById('admin-content');
  var usersBody = document.getElementById('users-body');
  var gamesBody = document.getElementById('games-body');
  var msgEl = document.getElementById('admin-msg');

  var state = { me: null, users: [], games: [], stats: { games: 0, users: 0, admins: 0 } };
  var msgTimer = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function showGate(title, text, showLogin) {
    gateTitle.textContent = title;
    gateText.textContent = text;
    gate.querySelector('a.btn').hidden = !showLogin;
    gate.hidden = false;
    content.hidden = true;
  }

  function showMsg(text, isError) {
    msgEl.textContent = text;
    msgEl.classList.toggle('err', !!isError);
    msgEl.hidden = !text;
    if (msgTimer) clearTimeout(msgTimer);
    if (text) msgTimer = setTimeout(function () { msgEl.hidden = true; }, 3500);
  }

  function postJson(url, payload) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok) throw new Error((data && data.error) || 'Something went wrong.');
        return data;
      });
    });
  }

  function fmtDate(s) {
    if (!s) return '';
    var parts = String(s).slice(0, 10).split('-');
    if (parts.length !== 3) return s;
    var months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    var m = months[parseInt(parts[1], 10) - 1] || parts[1];
    return parseInt(parts[2], 10) + ' ' + m + ' ' + parts[0];
  }

  function priceText(g) {
    if (g.isFree) return 'Free';
    if (g.priceOld != null && g.discount > 0) {
      return '$' + ui.money(g.priceOld) + ' \u2192 $' + ui.money(g.priceNew);
    }
    return '$' + ui.money(g.priceNew);
  }

  function renderStats() {
    state.stats.games = state.games.length;
    state.stats.users = state.users.length;
    state.stats.admins = state.users.filter(function (u) { return u.isAdmin; }).length;
    document.getElementById('stat-games').textContent = state.stats.games;
    document.getElementById('stat-users').textContent = state.stats.users;
    document.getElementById('stat-admins').textContent = state.stats.admins;
  }

  function renderUsers() {
    usersBody.innerHTML = '';
    state.users.forEach(function (u) {
      var tr = document.createElement('tr');

      tr.appendChild(el('td', 'cell-main', u.name));
      tr.appendChild(el('td', 'cell-muted', u.email));
      tr.appendChild(el('td', 'cell-muted', fmtDate(u.createdAt)));

      var roleCell = el('td');
      roleCell.appendChild(el('span', 'admin-badge' + (u.isAdmin ? ' on' : ''), u.isAdmin ? 'Admin' : 'Member'));
      tr.appendChild(roleCell);

      var actionCell = el('td', 'col-action');
      var btn = el('button', 'admin-btn' + (u.isAdmin ? '' : ''), '');
      btn.type = 'button';
      if (u.id === state.me) {
        btn.textContent = 'You';
        btn.disabled = true;
      } else if (u.isAdmin) {
        btn.textContent = 'Remove Admin';
        btn.addEventListener('click', function () { setRole(u, false, btn); });
      } else {
        btn.textContent = 'Make Admin';
        btn.addEventListener('click', function () { setRole(u, true, btn); });
      }
      actionCell.appendChild(btn);
      tr.appendChild(actionCell);

      usersBody.appendChild(tr);
    });
  }

  function setRole(user, isAdmin, btn) {
    btn.disabled = true;
    postJson('/api/admin/users/role', { id: user.id, isAdmin: isAdmin })
      .then(function (data) {
        user.isAdmin = data.user.isAdmin;
        renderUsers();
        renderStats();
        showMsg(isAdmin ? user.name + ' is now an admin.' : 'Admin access removed from ' + user.name + '.');
      })
      .catch(function (err) {
        btn.disabled = false;
        showMsg(err.message, true);
      });
  }

  function renderGames() {
    gamesBody.innerHTML = '';
    state.games.forEach(function (g, i) {
      var tr = document.createElement('tr');

      tr.appendChild(el('td', 'cell-muted', String(i + 1)));
      tr.appendChild(el('td', 'cell-main', g.title));
      tr.appendChild(el('td', 'cell-muted', g.genre));
      tr.appendChild(el('td', null, priceText(g)));

      var actionCell = el('td', 'col-action');
      var btn = el('button', 'admin-btn danger', 'Delete');
      btn.type = 'button';
      btn.addEventListener('click', function () { deleteGame(g, btn); });
      actionCell.appendChild(btn);
      tr.appendChild(actionCell);

      gamesBody.appendChild(tr);
    });
  }

  function deleteGame(game, btn) {
    if (!window.confirm('Delete "' + game.title + '" from the store?')) return;
    btn.disabled = true;
    postJson('/api/admin/games/delete', { id: game.id })
      .then(function () {
        state.games = state.games.filter(function (g) { return g.id !== game.id; });
        renderGames();
        renderStats();
        showMsg('"' + game.title + '" was deleted.');
      })
      .catch(function (err) {
        btn.disabled = false;
        showMsg(err.message, true);
      });
  }

  function renderAll() {
    renderStats();
    renderUsers();
    renderGames();
  }

  fetch('/api/admin/overview')
    .then(function (r) {
      if (r.status === 401) {
        showGate('Please sign in', 'Sign in with an admin account to open the dashboard.', true);
        return null;
      }
      if (r.status === 403) {
        showGate('Admins only', 'This account does not have admin access. Ask an admin to promote it.', false);
        return null;
      }
      if (!r.ok) throw new Error('failed');
      return r.json();
    })
    .then(function (data) {
      if (!data) return;
      state.me = data.me;
      state.users = data.users || [];
      state.games = data.games || [];
      gate.hidden = true;
      content.hidden = false;
      renderAll();
    })
    .catch(function () {
      showGate('Could not load', 'Make sure the server is running and open the site from http://localhost:3000.', false);
    });
})();
