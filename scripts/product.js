(function () {
  var ui = window.LugxUI;

  var bannerTitle = document.getElementById('game-banner-title');
  var crumbTitle = document.getElementById('crumb-title');
  var img = document.getElementById('game-image');
  var nameEl = document.getElementById('game-name');
  var priceEl = document.getElementById('game-price');
  var descEl = document.getElementById('game-desc');
  var metaEl = document.getElementById('game-meta');
  var actionsEl = document.getElementById('game-actions');
  var buyEl = document.getElementById('buy-now');

  var slug = new URLSearchParams(window.location.search).get('id');

  function showNotFound() {
    document.title = 'game not found - mydelfi store';
    bannerTitle.textContent = 'GAME NOT FOUND';
    crumbTitle.textContent = 'Not found';
    if (img) img.style.display = 'none';
    nameEl.textContent = 'Game not found';
    priceEl.innerHTML = '';
    descEl.textContent = 'The game you are looking for does not exist or was removed from the store.';
    if (metaEl) metaEl.innerHTML = '';
    if (actionsEl) actionsEl.style.display = 'none';
  }

  function showOffline() {
    document.title = 'store offline - mydelfi store';
    bannerTitle.textContent = 'STORE OFFLINE';
    crumbTitle.textContent = 'Offline';
    if (img) img.style.display = 'none';
    nameEl.textContent = 'Start the server first';
    priceEl.innerHTML = '';
    descEl.textContent = 'Run "python server.py" in the project folder, then open http://localhost:3000 instead of opening the HTML file directly.';
    if (metaEl) metaEl.innerHTML = '';
    if (actionsEl) actionsEl.style.display = 'none';
  }

  function priceNode(g) {
    priceEl.innerHTML = '';
    if (g.priceOld != null && g.discount > 0) {
      var old = document.createElement('span');
      old.className = 'old';
      old.textContent = '$' + ui.money(g.priceOld);
      priceEl.appendChild(old);
    }
    var cur = document.createElement('span');
    cur.className = 'new';
    cur.textContent = '$' + ui.money(g.priceNew);
    priceEl.appendChild(cur);
    if (g.discount > 0) {
      var off = document.createElement('span');
      off.className = 'off';
      off.textContent = '-' + g.discount + '%';
      priceEl.appendChild(off);
    }
  }

  function renderMeta(g) {
    metaEl.innerHTML = '';
    var rows = [
      ['Game ID:', 'STEAM ' + g.steamAppId],
      ['Genre:', g.genre],
      ['Developer:', g.developer],
      ['Publisher:', g.publisher],
      ['Release Date:', g.releaseDate],
      ['Platforms:', g.platforms],
      ['Rating:', g.rating ? g.rating + ' / 100 (Metacritic)' : ''],
      ['Multi-tags:', (g.tags || []).join(', ')]
    ];
    rows.forEach(function (row) {
      if (!row[1]) return;
      var dt = document.createElement('dt');
      dt.textContent = row[0];
      var dd = document.createElement('dd');
      dd.textContent = row[1];
      metaEl.appendChild(dt);
      metaEl.appendChild(dd);
    });
  }

  if (!slug) {
    if (window.location.protocol === 'file:') showOffline();
    else showNotFound();
    return;
  }

  fetch('/api/games/' + encodeURIComponent(slug))
    .then(function (r) {
      if (!r.ok) throw new Error('not found');
      return r.json();
    })
    .then(function (data) {
      var g = data.game;
      document.title = g.title + ' - mydelfi store';
      bannerTitle.textContent = (g.bannerTitle || g.title).toUpperCase();
      crumbTitle.textContent = g.title;
      img.src = g.productImage || g.cardImage;
      img.alt = g.title;
      nameEl.textContent = g.title;
      priceNode(g);
      descEl.textContent = g.description;
      if (buyEl && g.steamAppId) buyEl.href = ui.steamUrl(g);
      renderMeta(g);
    })
    .catch(function () {
      if (window.location.protocol === 'file:') showOffline();
      else showNotFound();
    });
})();
