(function () {
  var ui = window.LugxUI;
  var trendingGrid = document.getElementById('trending-grid');
  var mostGrid = document.getElementById('most-grid');
  var usersSub = document.getElementById('feature-users-sub');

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

  if (usersSub) {
    fetch('/api/stats')
      .then(function (r) { return r.json(); })
      .then(function (s) {
        var members = s.users === 1 ? '1 member' : s.users + ' members';
        usersSub.textContent = members + ' · ' + s.games + ' games';
      })
      .catch(function () {});
  }
})();
