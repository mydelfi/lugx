(function () {
  var ui = window.LugxUI;
  var filtersEl = document.getElementById('shop-filters');
  var statusEl = document.getElementById('shop-status');
  var gridEl = document.getElementById('shop-grid');
  var lastGenres = [];

  var params = new URLSearchParams(window.location.search);
  var state = {
    q: (params.get('q') || '').trim(),
    genre: (params.get('genre') || '').trim()
  };

  function hasFilter() {
    return !!(state.q || state.genre);
  }

  function syncUrl() {
    var p = new URLSearchParams();
    if (state.q) p.set('q', state.q);
    if (state.genre) p.set('genre', state.genre);
    var qs = p.toString();
    window.history.replaceState(null, '', 'our-shop.html' + (qs ? '?' + qs : ''));
  }

  function renderPills() {
    filtersEl.innerHTML = '';
    var pills = [{ key: 'all', label: 'Show All' }];
    lastGenres.forEach(function (g) {
      pills.push({ key: 'genre:' + g.name, label: g.name });
    });

    pills.forEach(function (p) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'filter-btn';
      btn.textContent = p.label;

      var active = false;
      if (p.key === 'all') active = !state.genre;
      else active = state.genre.toLowerCase() === p.key.slice(6).toLowerCase();
      if (active) btn.classList.add('active');

      btn.addEventListener('click', function () {
        if (p.key === 'all') { state.genre = ''; state.q = ''; }
        else { state.genre = p.key.slice(6); state.q = ''; }
        syncUrl();
        load();
      });
      filtersEl.appendChild(btn);
    });
  }

  function renderStatus(total) {
    statusEl.innerHTML = '';
    if (!hasFilter()) {
      statusEl.hidden = true;
      gridEl.classList.remove('has-status');
      return;
    }
    statusEl.hidden = false;
    gridEl.classList.add('has-status');

    var noun = total === 1 ? 'game' : 'games';
    var text = '';
    if (state.q) {
      text = total
        ? 'Showing ' + total + ' ' + noun + ' for \u201C' + state.q + '\u201D'
        : 'No ' + noun + ' found for \u201C' + state.q + '\u201D';
    } else {
      text = total
        ? 'Showing ' + total + ' ' + state.genre + ' ' + noun
        : 'No ' + state.genre + ' games found';
    }
    statusEl.appendChild(document.createTextNode(text + '  '));

    var clear = document.createElement('a');
    clear.href = 'our-shop.html';
    clear.textContent = 'Clear';
    clear.addEventListener('click', function (e) {
      e.preventDefault();
      state = { q: '', genre: '' };
      syncUrl();
      load();
    });
    statusEl.appendChild(clear);
  }

  function renderGrid(games) {
    if (!games.length) {
      gridEl.innerHTML = '<p class="shop-empty">Nothing here yet — try another search or pick a different filter.</p>';
      return;
    }
    gridEl.innerHTML = games.map(ui.gameCard).join('');
  }

  function load() {
    var qs = new URLSearchParams();
    if (state.q) qs.set('q', state.q);
    if (state.genre) qs.set('genre', state.genre);
    var url = '/api/games' + (qs.toString() ? '?' + qs.toString() : '');

    fetch(url)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        lastGenres = data.genres || [];
        renderPills();
        renderStatus(data.total);
        renderGrid(data.games || []);
      })
      .catch(function () {
        statusEl.hidden = true;
        gridEl.innerHTML = ui.offlineNote();
      });
  }

  load();
})();
