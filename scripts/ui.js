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

  function priceText(v) {
    return Number(v) === 0 ? 'FREE' : '$' + money(v);
  }

  function priceBadge(g) {
    if (g.priceOld != null && g.discount > 0) {
      return (
        '<div class="price-badge"><span class="old">$' + money(g.priceOld) +
        '</span><span class="new">' + priceText(g.priceNew) + '</span></div>'
      );
    }
    return '<div class="price-badge"><span class="new">' + priceText(g.priceNew) + '</span></div>';
  }

  function steamUrl(g) {
    return 'https://store.steampowered.com/app/' + encodeURIComponent(g.steamAppId) + '/';
  }

  function cheapestOffer(g) {
    var offers = (g && g.offers) || [];
    if (!offers.length) {
      if (g && g.steamAppId) {
        return {
          platform: 'steam',
          url: steamUrl(g),
          priceOld: g.priceOld,
          priceNew: g.priceNew,
          discount: g.discount,
          saleEnd: g.saleEnd
        };
      }
      return null;
    }
    var best = offers[0];
    offers.forEach(function (o) {
      var cheaper = Number(o.priceNew) < Number(best.priceNew);
      var tie = Number(o.priceNew) === Number(best.priceNew);
      if (cheaper || (tie && o.platform === 'steam' && best.platform !== 'steam')) best = o;
    });
    return best;
  }

  function platformName(platform) {
    if (platform === 'epic') return 'Epic Games';
    if (platform === 'steam') return 'Steam';
    if (platform === 'gog') return 'GOG';
    return 'the store';
  }

  function buyUrl(g) {
    var best = cheapestOffer(g);
    return best && best.url ? best.url : '';
  }

  function saleEndLabel(iso) {
    if (!iso) return '';
    var end = new Date(iso);
    if (isNaN(end.getTime())) return '';
    var ms = end.getTime() - Date.now();
    if (ms <= 0) return '';
    var hours = ms / 3600000;
    if (hours <= 24) return 'Ends in ' + Math.max(1, Math.round(hours)) + 'h';
    var days = Math.ceil(hours / 24);
    if (days <= 2) return 'Ends in ' + days + ' days';
    return 'Ends ' + end.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  }

  function gameHref(g) {
    return 'product-details.html?id=' + encodeURIComponent(g.slug);
  }

  function gameCard(g) {
    var href = gameHref(g);
    var title = esc(g.title);
    var best = cheapestOffer(g);
    var endLabel = saleEndLabel(g.saleEnd);
    var buy = '';
    if (best && best.url) {
      buy =
        '<a class="buy-btn" href="' + esc(best.url) + '" target="_blank" rel="noopener noreferrer" aria-label="Buy ' +
        title + ' on ' + esc(platformName(best.platform)) + '">Buy Now</a>';
    }
    return (
      '<article class="game-card">' +
      '<div class="game-thumb">' +
      '<a href="' + href + '" aria-label="' + title + '"><img src="' + esc(g.cardImage) + '" alt="' + title + '" loading="lazy" /></a>' +
      priceBadge(g) +
      (endLabel ? '<span class="deal-end">' + esc(endLabel) + '</span>' : '') +
      '</div>' +
      '<div class="game-info">' +
      '<div>' +
      '<p class="game-genre">' + esc(g.genre) + '</p>' +
      '<h3 class="game-name"><a href="' + href + '">' + title + '</a></h3>' +
      '</div>' +
      buy +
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
        '<a href="http://localhost:3001">http://localhost:3001</a>.</p>'
      );
    }
    return '<p class="grid-note">Could not load games right now. Is the server running?</p>';
  }

  window.LugxUI = {
    esc: esc,
    money: money,
    priceText: priceText,
    priceBadge: priceBadge,
    gameCard: gameCard,
    mostCard: mostCard,
    gameHref: gameHref,
    steamUrl: steamUrl,
    cheapestOffer: cheapestOffer,
    buyUrl: buyUrl,
    platformName: platformName,
    saleEndLabel: saleEndLabel,
    offlineNote: offlineNote
  };
})();
