(function () {
  var ui = window.LugxUI;
  var statusEl = document.getElementById('shop-status');
  var gridEl = document.getElementById('shop-grid');
  var toggleEl = document.getElementById('filter-toggle');
  var badgeEl = document.getElementById('filter-badge');
  var panelEl = document.getElementById('filter-panel');

  var STORES = [
    { key: 'steam', label: 'Steam' },
    { key: 'epic', label: 'Epic Games' },
    { key: 'gog', label: 'GOG' }
  ];
  var DISCOUNTS = [25, 50, 75, 90];

  var params = new URLSearchParams(window.location.search);

  function parseStores(raw) {
    var list = String(raw || '').toLowerCase().split(',').map(function (s) { return s.trim(); });
    return STORES.map(function (s) { return s.key; }).filter(function (k) { return list.indexOf(k) !== -1; });
  }

  function parseDiscount(raw) {
    var n = parseInt(raw || '0', 10);
    return DISCOUNTS.indexOf(n) !== -1 ? n : 0;
  }

  var state = {
    q: (params.get('q') || '').trim(),
    genre: (params.get('genre') || '').trim(),
    stores: parseStores(params.get('store')),
    discount: parseDiscount(params.get('discount'))
  };

  var baseGames = [];
  var loaded = false;
  var loadedQ = '';
  var panelOpen = false;

  function offersOf(g) {
    if (g.offers && g.offers.length) return g.offers;
    if (g.steamAppId) {
      return [{ platform: 'steam', discount: g.discount || 0, priceOld: g.priceOld, priceNew: g.priceNew, url: ui.steamUrl(g) }];
    }
    return [];
  }

  function storeOffer(g, key) {
    var offers = offersOf(g);
    for (var i = 0; i < offers.length; i++) {
      if (offers[i].platform === key && Number(offers[i].discount) > 0) return offers[i];
    }
    return null;
  }

  function meetsDiscount(g, threshold, stores) {
    var offers = offersOf(g);
    if (!stores.length) {
      return offers.some(function (o) { return Number(o.discount) >= threshold; });
    }
    return stores.every(function (k) {
      return offers.some(function (o) { return o.platform === k && Number(o.discount) >= threshold; });
    });
  }

  function matches(g, f) {
    if (f.genre && String(g.genre || '').toLowerCase() !== f.genre.toLowerCase()) return false;
    for (var i = 0; i < f.stores.length; i++) {
      if (!storeOffer(g, f.stores[i])) return false;
    }
    if (f.discount && !meetsDiscount(g, f.discount, f.stores)) return false;
    return true;
  }

  function count(f) {
    var n = 0;
    for (var i = 0; i < baseGames.length; i++) {
      if (matches(baseGames[i], f)) n++;
    }
    return n;
  }

  function withGenre(genre) {
    return { genre: genre, stores: state.stores, discount: state.discount };
  }

  function withStores(stores) {
    return { genre: state.genre, stores: stores, discount: state.discount };
  }

  function withDiscount(discount) {
    return { genre: state.genre, stores: state.stores, discount: discount };
  }

  function results() {
    return baseGames.filter(function (g) { return matches(g, state); });
  }

  function hasFilters() {
    return !!(state.genre || state.stores.length || state.discount);
  }

  function activeCount() {
    return state.stores.length + (state.discount ? 1 : 0) + (state.genre ? 1 : 0);
  }

  function toggleStore(key) {
    var next = state.stores.indexOf(key) !== -1
      ? state.stores.filter(function (k) { return k !== key; })
      : STORES.map(function (s) { return s.key; }).filter(function (k) {
          return k === key || state.stores.indexOf(k) !== -1;
        });
    state.stores = next;
  }

  function clearFilters() {
    state.genre = '';
    state.stores = [];
    state.discount = 0;
  }

  function syncUrl() {
    var p = new URLSearchParams();
    if (state.q) p.set('q', state.q);
    if (state.genre) p.set('genre', state.genre);
    if (state.stores.length) p.set('store', state.stores.join(','));
    if (state.discount) p.set('discount', String(state.discount));
    var qs = p.toString();
    window.history.replaceState(null, '', 'our-shop.html' + (qs ? '?' + qs : ''));
  }

  function genreNames() {
    var counts = {};
    baseGames.forEach(function (g) {
      var name = g.genre || '';
      if (!name) return;
      counts[name] = (counts[name] || 0) + 1;
    });
    var names = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; });
    if (state.genre) {
      var found = names.some(function (n) { return n.toLowerCase() === state.genre.toLowerCase(); });
      if (!found) names.push(state.genre);
    }
    return names;
  }

  function option(fk, label, n, active, extraClass) {
    return '<button type="button" class="filter-opt' + (active ? ' active' : '') + (n === 0 && !active ? ' zero' : '') + (extraClass ? ' ' + extraClass : '') +
      '" data-fk="' + ui.esc(fk) + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
      label + '<span class="filter-n">' + n + '</span></button>';
  }


  function renderPanel() {
    if (!loaded) {
      panelEl.innerHTML = '<p class="filter-loading">Loading filters…</p>';
      return;
    }

    var storeOpts = STORES.map(function (s) {
      var active = state.stores.indexOf(s.key) !== -1;
      var next = state.stores.indexOf(s.key) !== -1
        ? state.stores
        : STORES.map(function (x) { return x.key; }).filter(function (k) {
            return k === s.key || state.stores.indexOf(k) !== -1;
          });
      var label = '<span class="platform-dot dot-' + s.key + '"></span>' + s.label;
      return option('store:' + s.key, label, count(withStores(next)), active, 'filter-store');
    }).join('');

    var discountOpts = DISCOUNTS.map(function (d) {
      return option('discount:' + d, d + '%+ off', count(withDiscount(d)), state.discount === d);
    }).join('');

    var genreOpts = [option('genre:', 'All genres', count(withGenre('')), !state.genre)].concat(
      genreNames().map(function (name) {
        var active = String(state.genre || '').toLowerCase() === name.toLowerCase();
        return option('genre:' + name, ui.esc(name), count(withGenre(name)), active);
      })
    ).join('');

    panelEl.innerHTML =
      '<div class="filter-panel-head">' +
        '<div>' +
          '<p class="section-label">Refine</p>' +
          '<h3 class="filter-panel-title">Filter games</h3>' +
        '</div>' +
        '<div class="filter-panel-actions">' +
          '<button type="button" class="filter-clear" data-act="clear"' + (hasFilters() ? '' : ' disabled') + '>Clear filters</button>' +
          '<button type="button" class="filter-done" data-act="done">Done</button>' +
        '</div>' +
      '</div>' +
      '<div class="filter-groups">' +
        '<div class="filter-group">' +
          '<h4>Store <span class="filter-hint">Pick one or more</span></h4>' +
          '<div class="filter-options">' + storeOpts + '</div>' +
        '</div>' +
        '<div class="filter-group">' +
          '<h4>Discount per store <span class="filter-hint">Minimum off</span></h4>' +
          '<div class="filter-options">' + discountOpts + '</div>' +
          '<p class="filter-note">With stores picked, every selected store needs that discount.</p>' +
        '</div>' +
        '<div class="filter-group">' +
          '<h4>Genre <span class="filter-hint">Pick one</span></h4>' +
          '<div class="filter-options">' + genreOpts + '</div>' +
        '</div>' +
      '</div>';
  }

  function chip(attr, key, label) {
    return '<button type="button" class="shop-chip" ' + attr + '="' + ui.esc(key) + '" aria-label="Remove filter ' + ui.esc(label) + '">' +
      ui.esc(label) + '<span class="x" aria-hidden="true">×</span></button>';
  }

  function renderStatus(total) {
    if (!loaded || (!state.q && !hasFilters())) {
      statusEl.hidden = true;
      statusEl.innerHTML = '';
      gridEl.classList.remove('has-status');
      return;
    }
    var noun = total === 1 ? 'game' : 'games';
    var parts = [];
    if (state.q) {
      parts.push(
        '<span class="shop-count">Showing <strong>' + total + '</strong> ' + noun + ' for “' + ui.esc(state.q) + '”' +
        (hasFilters() ? ' <em>from ' + baseGames.length + ' results</em>' : '') + '</span>'
      );
    } else {
      parts.push('<span class="shop-count">Showing <strong>' + total + '</strong> of ' + baseGames.length + ' games</span>');
    }
    if (state.genre) parts.push(chip('data-chip', 'genre:' + state.genre, state.genre));
    state.stores.forEach(function (key) {
      var store = STORES.filter(function (s) { return s.key === key; })[0];
      parts.push(chip('data-chip', 'store:' + key, store ? store.label : key));
    });
    if (state.discount) parts.push(chip('data-chip', 'discount:' + state.discount, state.discount + '%+ off'));
    parts.push('<button type="button" class="shop-clear" data-clear="all">Clear all</button>');
    statusEl.innerHTML = parts.join('');
    statusEl.hidden = false;
    gridEl.classList.add('has-status');
  }

  function renderGrid(games) {
    gridEl.innerHTML = games.length
      ? games.map(ui.gameCard).join('')
      : '<p class="shop-empty">No games match all of these filters — try removing one.</p>';
  }

  function render() {
    if (toggleEl) toggleEl.setAttribute('aria-expanded', panelOpen ? 'true' : 'false');
    panelEl.hidden = !panelOpen;
    if (!loaded) return;
    var list = results();
    var active = activeCount();
    if (badgeEl) {
      badgeEl.hidden = active === 0;
      badgeEl.textContent = String(active);
    }
    if (toggleEl) {
      toggleEl.classList.toggle('has-active', active > 0);
    }
    renderPanel();
    renderStatus(list.length);
    renderGrid(list);
    syncUrl();
  }

  function refresh() {
    if (state.q !== loadedQ) load();
    else render();
  }

  function keepFocus(action) {
    var active = document.activeElement;
    var fk = active && active.getAttribute ? active.getAttribute('data-fk') : null;
    action();
    if (fk && panelOpen) {
      var target = panelEl.querySelector('[data-fk="' + (window.CSS && CSS.escape ? CSS.escape(fk) : fk) + '"]');
      if (target) target.focus();
    }
  }

  if (toggleEl && panelEl) {
    toggleEl.addEventListener('click', function () {
      panelOpen = !panelOpen;
      keepFocus(render);
    });
    document.addEventListener('click', function (e) {
      if (!panelOpen) return;
      if (panelEl.contains(e.target) || toggleEl.contains(e.target)) return;
      panelOpen = false;
      render();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && panelOpen) {
        panelOpen = false;
        render();
        toggleEl.focus();
      }
    });
  }


  panelEl.addEventListener('click', function (e) {
    e.stopPropagation();
    var btn = e.target.closest('button');
    if (!btn) return;
    var act = btn.getAttribute('data-act');
    if (act === 'done') {
      panelOpen = false;
      render();
      if (toggleEl) toggleEl.focus();
      return;
    }
    if (act === 'clear') {
      keepFocus(function () { clearFilters(); render(); });
      return;
    }
    var fk = btn.getAttribute('data-fk');
    if (!fk) return;
    var sep = fk.indexOf(':');
    var kind = fk.slice(0, sep);
    var value = fk.slice(sep + 1);
    keepFocus(function () {
      if (kind === 'store') {
        toggleStore(value);
      } else if (kind === 'discount') {
        var d = parseInt(value, 10);
        state.discount = state.discount === d ? 0 : d;
      } else if (kind === 'genre') {
        if (!value) state.genre = '';
        else state.genre = String(state.genre || '').toLowerCase() === value.toLowerCase() ? '' : value;
      }
      render();
    });
  });

  statusEl.addEventListener('click', function (e) {
    e.stopPropagation();
    if (e.target.closest('[data-clear]')) {
      state.q = '';
      clearFilters();
      refresh();
      return;
    }
    var el = e.target.closest('[data-chip]');
    if (!el) return;
    var fk = el.getAttribute('data-chip');
    var sep = fk.indexOf(':');
    var kind = fk.slice(0, sep);
    var value = fk.slice(sep + 1);
    if (kind === 'genre') state.genre = '';
    else if (kind === 'store') toggleStore(value);
    else if (kind === 'discount') state.discount = 0;
    render();
  });

  function load() {
    var q = state.q;
    var url = '/api/games' + (q ? '?q=' + encodeURIComponent(q) : '');
    fetch(url)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        baseGames = data.games || [];
        loadedQ = q;
        loaded = true;
        var selected = state.genre;
        if (selected && baseGames.length) {
          var match = null;
          baseGames.forEach(function (g) {
            if (!match && String(g.genre || '').toLowerCase() === selected.toLowerCase()) match = g.genre;
          });
          state.genre = match || selected;
        }
        render();
      })
      .catch(function () {
        baseGames = [];
        loadedQ = q;
        loaded = true;
        panelEl.hidden = true;
        statusEl.hidden = true;
        gridEl.classList.remove('has-status');
        gridEl.innerHTML = ui.offlineNote();
      });
  }

  render();
  load();
})();
