(function () {
  var ui = window.LugxUI;

  var bannerTitle = document.getElementById('game-banner-title');
  var crumbTitle = document.getElementById('crumb-title');
  var img = document.getElementById('game-image');
  var nameEl = document.getElementById('game-name');
  var priceEl = document.getElementById('game-price');
  var saleEndEl = document.getElementById('game-sale-end');
  var descEl = document.getElementById('game-desc');
  var metaEl = document.getElementById('game-meta');
  var actionsEl = document.getElementById('game-actions');
  var offersEl = document.getElementById('platform-offers');
  var buyEl = document.getElementById('buy-now');
  var buyLabel = document.getElementById('buy-now-label');

  var slug = new URLSearchParams(window.location.search).get('id');

  function hideExtras() {
    if (actionsEl) actionsEl.style.display = 'none';
    if (offersEl) offersEl.hidden = true;
    if (saleEndEl) saleEndEl.hidden = true;
  }

  function showNotFound() {
    document.title = 'game not found - mydelfi store';
    bannerTitle.textContent = 'GAME NOT FOUND';
    crumbTitle.textContent = 'Not found';
    if (img) img.style.display = 'none';
    nameEl.textContent = 'Game not found';
    priceEl.innerHTML = '';
    descEl.textContent = 'The game you are looking for does not exist or was removed from the store.';
    if (metaEl) metaEl.innerHTML = '';
    hideExtras();
  }

  function showOffline() {
    document.title = 'store offline - mydelfi store';
    bannerTitle.textContent = 'STORE OFFLINE';
    crumbTitle.textContent = 'Offline';
    if (img) img.style.display = 'none';
    nameEl.textContent = 'Start the server first';
    priceEl.innerHTML = '';
    descEl.textContent = 'Run "python server.py" in the project folder, then open http://localhost:3001 instead of opening the HTML file directly.';
    if (metaEl) metaEl.innerHTML = '';
    hideExtras();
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
    cur.textContent = ui.priceText(g.priceNew);
    priceEl.appendChild(cur);
    if (g.discount > 0) {
      var off = document.createElement('span');
      off.className = 'off';
      off.textContent = '-' + g.discount + '%';
      priceEl.appendChild(off);
    }
  }

  function renderSaleEnd(g) {
    if (!saleEndEl) return;
    saleEndEl.innerHTML = '';
    if (!g.saleEnd) {
      if (g.discount > 0) {
        saleEndEl.hidden = false;
        saleEndEl.innerHTML = '<span class="sale-end-text">Limited time offer</span>';
      } else {
        saleEndEl.hidden = true;
      }
      return;
    }
    var end = new Date(g.saleEnd);
    if (isNaN(end.getTime())) {
      saleEndEl.hidden = true;
      return;
    }
    var text = end.toLocaleString('en-US', {
      timeZone: 'UTC',
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit'
    });
    saleEndEl.hidden = false;
    saleEndEl.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="12" cy="12" r="9" /><path d="M12 7.5V12l3 2" /></svg>' +
      '<span>Offer ends <strong>' + ui.esc(text) + ' UTC</strong></span>';
  }

  function platformLabel(platform) {
    if (platform === 'epic') return 'Epic Games';
    if (platform === 'steam') return 'Steam';
    if (platform === 'gog') return 'GOG';
    return 'Store';
  }

  function offerEndDate(iso) {
    if (!iso) return '';
    var end = new Date(iso);
    if (isNaN(end.getTime())) return '';
    return end.toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });
  }

  function renderActions(g) {
    var best = ui.cheapestOffer(g);
    if (!best || !best.url) {
      actionsEl.style.display = 'none';
      return;
    }
    actionsEl.style.display = '';
    buyEl.href = best.url;
    if (buyLabel) buyLabel.textContent = 'Buy Now on ' + ui.platformName(best.platform);
  }

  function renderOffers(g) {
    var offers = (g.offers || []).filter(function (o) { return o && o.url; });
    if (!offers.length) {
      offersEl.hidden = true;
      return;
    }
    offers.sort(function (a, b) {
      var diff = Number(a.priceNew) - Number(b.priceNew);
      if (diff !== 0) return diff;
      return a.platform === 'steam' ? -1 : b.platform === 'steam' ? 1 : 0;
    });
    var best = ui.cheapestOffer(g);
    var html = '<p class="offers-label">Available on</p><div class="offers-grid">';
    offers.forEach(function (o) {
      var isBest = !!(best && o.url === best.url);
      var name = platformLabel(o.platform);
      var prices = '';
      if (o.priceOld != null && o.discount > 0) {
        prices += '<span class="old">$' + ui.money(o.priceOld) + '</span>';
      }
      prices += '<span class="new">' + ui.priceText(o.priceNew) + '</span>';
      if (o.discount > 0) {
        prices += '<span class="off">-' + o.discount + '%</span>';
      }
      var endDate = offerEndDate(o.saleEnd);
      html +=
        '<div class="offer-card' + (isBest ? ' best' : '') + '" data-platform="' + ui.esc(o.platform) + '">' +
        '<div class="offer-head">' +
        '<span class="platform-chip ' + ui.esc(o.platform) + '"><span class="platform-dot"></span>' + ui.esc(name) + '</span>' +
        (isBest ? '<span class="offer-best">Best price</span>' : '') +
        '</div>' +
        '<div class="offer-prices">' + prices + '</div>' +
        (endDate ? '<p class="offer-end">Offer ends ' + ui.esc(endDate) + '</p>' : '') +
        '<a class="offer-link" href="' + ui.esc(o.url) + '" target="_blank" rel="noopener noreferrer" aria-label="Open ' + ui.esc(g.title) + ' on ' + ui.esc(name) + '">' +
        'Open on ' + ui.esc(name) +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8" /></svg>' +
        '</a>' +
        '</div>';
    });
    html += '</div>';
    offersEl.innerHTML = html;
    offersEl.hidden = false;
  }

  function renderMeta(g) {
    metaEl.innerHTML = '';
    var rows = [
      ['Game ID:', g.steamAppId ? 'STEAM ' + g.steamAppId : ''],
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
      renderSaleEnd(g);
      descEl.textContent = g.description;
      renderActions(g);
      renderOffers(g);
      renderMeta(g);
    })
    .catch(function () {
      if (window.location.protocol === 'file:') showOffline();
      else showNotFound();
    });
})();
