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
    if (g.isFree) {
      return '<div class="price-badge free"><span class="new">Free</span></div>';
    }
    if (g.priceOld != null && g.discount > 0) {
      return (
        '<div class="price-badge"><span class="old">$' + money(g.priceOld) +
        '</span><span class="new">$' + money(g.priceNew) + '</span></div>'
      );
    }
    return '<div class="price-badge"><span class="new">$' + money(g.priceNew) + '</span></div>';
  }

  var bagSvg =
    '<svg viewBox="0 0 24 24" fill="none">' +
    '<path d="M7.2 8h9.6l.9 11.1a1 1 0 0 1-1 1.1H7.3a1 1 0 0 1-1-1.1L7.2 8z" fill="#fff" />' +
    '<path d="M9.2 10.2V7a2.8 2.8 0 0 1 5.6 0v3.2" stroke="#fff" stroke-width="1.8" stroke-linecap="round" />' +
    '</svg>';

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
      '<button class="cart-btn" aria-label="Add to cart">' + bagSvg + '</button>' +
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
    offlineNote: offlineNote
  };
})();
