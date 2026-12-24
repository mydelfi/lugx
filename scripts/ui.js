(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function money(v) {
    v = Number(v);
    return Number.isInteger(v) ? String(v) : v.toFixed(2);
  }

  function priceBadge(g) {
    if (g.priceOld != null && g.discount > 0) {
      return (
        '<div class="price-badge"><span class="old">$' + money(g.priceOld) +
        '</span><span class="new">$' + money(g.priceNew) + '</span></div>'
      );
    }
    return '<div class="price-badge"><span class="new">$' + money(g.priceNew) + '</span></div>';
  }

  function steamUrl(g) {
    return 'https://store.steampowered.com/app/' + encodeURIComponent(g.steamAppId) + '/';
  }

  function gameHref(g) {
    return 'product-details.html?id=' + encodeURIComponent(g.slug);
  }

  function gameCard(g) {
    var href = gameHref(g);
    var title = esc(g.title);
    return (
      '<article class="game-card">' +
      '<div class="game-thumb">' +
      '<a href="' + href + '" aria-label="' + title + '"><img src="' + esc(g.cardImage) + '" alt="' + title + '" loading="lazy" /></a>' +
      priceBadge(g) +
      '</div>' +
      '<div class="game-info">' +
      '<div>' +
      '<p class="game-genre">' + esc(g.genre) + '</p>' +
      '<h3 class="game-name"><a href="' + href + '">' + title + '</a></h3>' +
      '</div>' +
      '<a class="buy-btn" href="' + steamUrl(g) + '" target="_blank" rel="noopener noreferrer" aria-label="Buy ' + title + ' on Steam">Buy Now</a>' +
      '</div>' +
      '</article>'
    );
  }

  function mostCard(g) {
    var href = gameHref(g);
    var title = esc(g.title);
    return (
      '<article class="most-card">' +
      '<a class="most-img" href="' + href + '" aria-label="' + title + '"><img src="' + esc(g.mostImage || g.cardImage) + '" alt="' + title + '" loading="lazy" /></a>' +
      '<p class="game-genre">' + esc(g.genre) + '</p>' +
      '<h3 class="game-name"><a href="' + href + '">' + title + '</a></h3>' +
      '<a href="' + href + '" class="btn btn-explore">Explore</a>' +
      '</article>'
    );
  }

  function offlineNote() {
    if (window.location.protocol === 'file:') {
      return (
        '<p class="grid-note offline-note">You opened this page straight from disk, so the store cannot load. ' +
        'Run <code>python server.py</code> inside the project folder, then open ' +
        '<a href="http://localhost:3000">http://localhost:3000</a>.</p>'
      );
    }
    return '<p class="grid-note">Could not load games right now. Is the server running?</p>';
  }

  window.LugxUI = {
    esc: esc,
    money: money,
    priceBadge: priceBadge,
    gameCard: gameCard,
    mostCard: mostCard,
    gameHref: gameHref,
    steamUrl: steamUrl,
    offlineNote: offlineNote
  };
})();
