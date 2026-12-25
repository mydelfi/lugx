(function () {
  var ui = window.LugxUI;
  var trendingGrid = document.getElementById('trending-grid');
  var mostGrid = document.getElementById('most-grid');

  if (trendingGrid) {
    fetch('/api/games?featured=1')
      .then(function (r) { return r.json(); })
      .then(function (data) {
        trendingGrid.innerHTML = data.games.map(ui.gameCard).join('');
      })
      .catch(function () {
        trendingGrid.innerHTML = ui.offlineNote();
      });
  }

  if (mostGrid) {
    fetch('/api/games?top=1')
      .then(function (r) { return r.json(); })
      .then(function (data) {
        mostGrid.innerHTML = data.games.map(ui.mostCard).join('');
      })
      .catch(function () {
        mostGrid.innerHTML = ui.offlineNote();
      });
  }

  var dealsTrack = document.getElementById('deals-track');
  var dealsPrev = document.getElementById('deals-prev');
  var dealsNext = document.getElementById('deals-next');

  function setupDeals() {
    if (!dealsTrack || !dealsPrev || !dealsNext) return;

    function metrics() {
      var slide = dealsTrack.querySelector('.deals-slide');
      var styles = window.getComputedStyle(dealsTrack);
      var gap = parseFloat(styles.columnGap || styles.gap) || 0;
      var width = slide ? slide.getBoundingClientRect().width : 300;
      return {
        step: width + gap,
        per: Math.max(1, Math.floor((dealsTrack.clientWidth + gap) / (width + gap)))
      };
    }

    function update() {
      var max = dealsTrack.scrollWidth - dealsTrack.clientWidth;
      dealsPrev.disabled = dealsTrack.scrollLeft <= 1;
      dealsNext.disabled = dealsTrack.scrollLeft >= max - 1;
    }

    function move(dir) {
      var m = metrics();
      var jump = Math.max(1, m.per - 1) * m.step * dir;
      var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      dealsTrack.scrollBy({ left: jump, behavior: reduce ? 'auto' : 'smooth' });
    }

    dealsPrev.addEventListener('click', function () { move(-1); });
    dealsNext.addEventListener('click', function () { move(1); });
    dealsTrack.addEventListener('scroll', update, { passive: true });
    dealsTrack.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowRight') { e.preventDefault(); move(1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); move(-1); }
    });
    window.addEventListener('resize', update);
    update();
  }

  if (dealsTrack && dealsPrev && dealsNext) {
    fetch('/api/games')
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var picks = (data.games || [])
          .filter(function (g) { return Number(g.discount) > 0; })
          .sort(function (a, b) {
            var diff = Number(b.discount || 0) - Number(a.discount || 0);
            if (diff !== 0) return diff;
            return Number(a.priceNew || 0) - Number(b.priceNew || 0);
          })
          .slice(0, 16);
        if (!picks.length) {
          dealsTrack.innerHTML = ui.offlineNote();
          return;
        }
        dealsTrack.innerHTML = picks.map(function (g) {
          return '<div class="deals-slide">' + ui.gameCard(g) + '</div>';
        }).join('');
        setupDeals();
      })
      .catch(function () {
        dealsTrack.innerHTML = ui.offlineNote();
      });
  }

  var form = document.querySelector('.search-bar');
  var input = form ? form.querySelector('input[name="q"]') : null;
  var panel = document.getElementById('search-results');

  if (form && input && panel) {
    var timer = null;
    var seq = 0;
    var items = [];
    var active = -1;
    var shownFor = '';
    var MAX = 6;

    function tokensOf(q) {
      return q.toLowerCase().match(/[a-z0-9]+/g) || [];
    }

    function highlight(text, tokens) {
      var raw = String(text || '');
      var re = /[A-Za-z0-9]+/g;
      var out = '';
      var last = 0;
      var m;
      while ((m = re.exec(raw))) {
        var word = m[0];
        var lower = word.toLowerCase();
        var hit = 0;
        tokens.forEach(function (t) {
          if (lower.indexOf(t) === 0 && t.length > hit) hit = t.length;
        });
        out += ui.esc(raw.slice(last, m.index));
        if (hit) {
          out += '<mark class="search-hl">' + ui.esc(word.slice(0, hit)) + '</mark>' + ui.esc(word.slice(hit));
        } else {
          out += ui.esc(word);
        }
        last = m.index + word.length;
      }
      return out + ui.esc(raw.slice(last));
    }

    function price(g) {
      if (g.priceOld != null && g.discount > 0) {
        return '<span class="search-price"><s>$' + ui.money(g.priceOld) + '</s>' + ui.priceText(g.priceNew) + '</span>';
      }
      return '<span class="search-price">' + ui.priceText(g.priceNew) + '</span>';
    }

    function setActive() {
      var links = panel.querySelectorAll('.search-item');
      for (var i = 0; i < links.length; i++) {
        var on = i === active;
        links[i].classList.toggle('active', on);
        links[i].setAttribute('aria-selected', on ? 'true' : 'false');
        if (on && links[i].scrollIntoView) links[i].scrollIntoView({ block: 'nearest' });
      }
    }

    function openPanel() {
      panel.hidden = false;
      input.setAttribute('aria-expanded', 'true');
    }

    function closePanel() {
      panel.hidden = true;
      active = -1;
      input.setAttribute('aria-expanded', 'false');
    }

    function render(q, data) {
      var total = data.total || 0;
      var tokens = tokensOf(q);
      items = total ? (data.games || []).slice(0, MAX) : [];
      active = -1;
      var html = '';
      if (!total) {
        html = '<p class="search-note">No games found for &ldquo;' + ui.esc(q) + '&rdquo;</p>';
      } else {
        html = items.map(function (g) {
          return (
            '<a class="search-item" role="option" aria-selected="false" href="' + ui.gameHref(g) + '">' +
            '<img src="' + ui.esc(g.cardImage) + '" alt="" loading="lazy" />' +
            '<span class="search-info"><span class="search-title">' + highlight(g.title, tokens) + '</span>' +
            '<span class="search-genre">' + ui.esc(g.genre) + '</span></span>' +
            price(g) + '</a>'
          );
        }).join('');
        html +=
          '<a class="search-all" href="our-shop.html?q=' + encodeURIComponent(q) + '">' +
          'View ' + (total === 1 ? 'the result' : 'all ' + total + ' results') +
          ' for &ldquo;' + ui.esc(q) + '&rdquo;</a>';
      }
      panel.innerHTML = html;
      shownFor = q;
      openPanel();
    }

    function run(q) {
      var mySeq = ++seq;
      fetch('/api/games?q=' + encodeURIComponent(q))
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (mySeq !== seq || input.value.trim() !== q) return;
          render(q, data);
        })
        .catch(function () {
          if (mySeq !== seq) return;
          panel.innerHTML = '<p class="search-note">Could not search right now.</p>';
          shownFor = q;
          openPanel();
        });
    }

    input.addEventListener('input', function () {
      var q = input.value.trim();
      clearTimeout(timer);
      if (!q) {
        seq++;
        items = [];
        shownFor = '';
        closePanel();
        return;
      }
      timer = setTimeout(function () { run(q); }, 140);
    });

    function reopenIfReady() {
      var q = input.value.trim();
      if (q && q === shownFor) openPanel();
    }

    input.addEventListener('focus', reopenIfReady);
    input.addEventListener('click', reopenIfReady);

    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        closePanel();
        return;
      }
      if (panel.hidden || !items.length) return;
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        active = (active + 1) % items.length;
        setActive();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        active = active <= 0 ? items.length - 1 : active - 1;
        setActive();
      } else if (e.key === 'Enter' && active >= 0) {
        e.preventDefault();
        window.location.href = ui.gameHref(items[active]);
      }
    });

    document.addEventListener('click', function (e) {
      if (!form.contains(e.target)) closePanel();
    });
  }
})();
