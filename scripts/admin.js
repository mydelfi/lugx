(function () {
  var ui = window.LugxUI;

  var gate = document.getElementById('admin-gate');
  var gateMsg = document.getElementById('gate-msg');
  var keyForm = document.getElementById('admin-key-form');
  var keyInput = document.getElementById('admin-key-input');
  var content = document.getElementById('admin-content');
  var gamesBody = document.getElementById('games-body');
  var msgEl = document.getElementById('admin-msg');
  var addForm = document.getElementById('add-game-form');
  var addMsg = document.getElementById('add-game-msg');
  var imageInput = document.getElementById('game-image-input');
  var imagePreview = document.getElementById('game-image-preview');
  var logoutBtn = document.getElementById('admin-logout');

  var state = {
    games: [],
    imageData: null,
    stats: { games: 0, visits: 0, visitors: 0, visitsToday: 0, visitorsToday: 0, activeNow: 0 }
  };
  var pollTimer = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function val(id) {
    var node = document.getElementById(id);
    return node ? String(node.value || '').trim() : '';
  }

  function showMsg(node, text, isError) {
    if (!node) return;
    node.textContent = text;
    node.classList.toggle('err', !!isError);
    node.hidden = !text;
    if (node._timer) clearTimeout(node._timer);
    if (text) {
      node._timer = setTimeout(function () { node.hidden = true; }, 4500);
    }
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

  function fmtDay(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });
  }

  function priceText(g) {
    if (g.isFree) return 'Free';
    if (g.priceOld != null && g.discount > 0) {
      return '$' + ui.money(g.priceOld) + ' \u2192 $' + ui.money(g.priceNew) + ' (-' + g.discount + '%)';
    }
    return '$' + ui.money(g.priceNew);
  }

  function showGate(message) {
    gate.hidden = false;
    content.hidden = true;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    if (message) {
      gateMsg.textContent = message;
      gateMsg.hidden = false;
    } else {
      gateMsg.hidden = true;
    }
  }

  function showContent() {
    gate.hidden = true;
    content.hidden = false;
    if (!pollTimer) pollTimer = setInterval(loadOverview, 10000);
  }

  function renderStats() {
    var s = state.stats;
    document.getElementById('stat-games').textContent = state.games.length;
    document.getElementById('stat-visitors').textContent = s.visitors || 0;
    document.getElementById('stat-visitors-today').textContent = s.visitorsToday || 0;
    document.getElementById('stat-active').textContent = s.activeNow || 0;
    var sub = document.getElementById('stat-visits-sub');
    if (sub) {
      sub.textContent = (s.visits || 0) + ' page views \u00b7 ' + (s.visitsToday || 0) + ' today';
    }
  }

  function renderGames() {
    gamesBody.innerHTML = '';
    state.games.forEach(function (g, i) {
      var tr = document.createElement('tr');

      tr.appendChild(el('td', 'cell-muted', String(i + 1)));

      var titleCell = el('td', 'cell-main');
      titleCell.appendChild(document.createTextNode(g.title + ' '));
      if (g.custom) titleCell.appendChild(el('span', 'admin-badge on', 'Custom'));
      tr.appendChild(titleCell);

      tr.appendChild(el('td', 'cell-muted', g.genre));
      tr.appendChild(el('td', null, priceText(g)));
      tr.appendChild(el('td', 'cell-muted', fmtDay(g.saleEnd) || '\u2014'));

      var actionCell = el('td', 'col-action');
      var btn = el('button', 'admin-btn danger', 'Delete');
      btn.type = 'button';
      btn.addEventListener('click', function () { deleteGame(g, btn); });
      actionCell.appendChild(btn);
      tr.appendChild(actionCell);

      gamesBody.appendChild(tr);
    });
  }

  function loadOverview() {
    return fetch('/api/admin/overview', { cache: 'no-store' })
      .then(function (r) {
        if (r.status === 401) {
          showGate('');
          return null;
        }
        if (!r.ok) throw new Error('failed');
        return r.json();
      })
      .then(function (data) {
        if (!data) return;
        state.games = data.games || [];
        state.stats = data.stats || state.stats;
        showContent();
        renderStats();
        renderGames();
      })
      .catch(function () {
        if (!content.hidden) showMsg(msgEl, 'Could not refresh the dashboard.', true);
        else showGate('Could not reach the server. Is it running?');
      });
  }

  function deleteGame(game, btn) {
    if (!window.confirm('Delete "' + game.title + '" from the store?')) return;
    btn.disabled = true;
    postJson('/api/admin/games/delete', { id: game.id })
      .then(function () {
        state.games = state.games.filter(function (g) { return g.id !== game.id; });
        renderStats();
        renderGames();
        showMsg(msgEl, '"' + game.title + '" was deleted.');
      })
      .catch(function (err) {
        btn.disabled = false;
        showMsg(msgEl, err.message, true);
      });
  }

  keyForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var key = keyInput.value.trim();
    if (!key) return;
    gateMsg.hidden = true;
    postJson('/api/admin/login', { key: key })
      .then(function () {
        keyInput.value = '';
        return loadOverview();
      })
      .catch(function (err) {
        gateMsg.textContent = err.message;
        gateMsg.hidden = false;
        keyInput.select();
      });
  });

  logoutBtn.addEventListener('click', function () {
    postJson('/api/admin/logout', {}).then(
      function () { showGate(''); },
      function () { showGate(''); }
    );
  });

  imageInput.addEventListener('change', function () {
    var file = imageInput.files && imageInput.files[0];
    state.imageData = null;
    if (!file) {
      imagePreview.hidden = true;
      imagePreview.removeAttribute('src');
      return;
    }
    if (!/^image\/(jpeg|jpg|png|webp)$/i.test(file.type)) {
      showMsg(addMsg, 'Cover must be a JPG, PNG or WebP image.', true);
      imageInput.value = '';
      imagePreview.hidden = true;
      return;
    }
    if (file.size > 4 * 1024 * 1024) {
      showMsg(addMsg, 'Cover image must be under 4 MB.', true);
      imageInput.value = '';
      imagePreview.hidden = true;
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      state.imageData = String(reader.result);
      imagePreview.src = state.imageData;
      imagePreview.hidden = false;
    };
    reader.readAsDataURL(file);
  });

  addForm.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!state.imageData) {
      showMsg(addMsg, 'Please choose a cover image.', true);
      return;
    }
    var payload = {
      title: val('game-title'),
      genre: val('game-genre'),
      priceOld: val('game-price-old'),
      priceNew: val('game-price-new'),
      saleEnd: val('game-sale-end'),
      storeUrl: val('game-store-url'),
      platform: val('game-platform'),
      developer: val('game-developer'),
      publisher: val('game-publisher'),
      releaseDate: val('game-release-date'),
      platforms: val('game-platforms'),
      rating: val('game-rating'),
      tags: val('game-tags'),
      description: val('game-description'),
      image: state.imageData
    };
    var btn = addForm.querySelector('button[type="submit"]');
    btn.disabled = true;
    postJson('/api/admin/games/add', payload)
      .then(function (data) {
        addForm.reset();
        document.getElementById('game-platforms').value = 'Windows';
        state.imageData = null;
        imagePreview.hidden = true;
        imagePreview.removeAttribute('src');
        showMsg(addMsg, '"' + data.game.title + '" was added to the store.');
        return loadOverview();
      })
      .catch(function (err) {
        showMsg(addMsg, err.message, true);
      })
      .then(function () {
        btn.disabled = false;
      });
  });

  loadOverview();
})();
