(function () {
  var signBtn = document.getElementById('sign-btn');
  if (!signBtn) return;

  function buildLoggedIn(user) {
    var chip = document.createElement('span');
    chip.className = 'user-chip';
    chip.textContent = 'Hi, ' + user.name.split(' ')[0];

    var out = document.createElement('button');
    out.type = 'button';
    out.className = 'btn btn-logout';
    out.textContent = 'log out';
    out.addEventListener('click', function () {
      fetch('/api/auth/logout', { method: 'POST' }).finally(function () {
        window.location.href = 'index.html';
      });
    });

    if (user.isAdmin) {
      var admin = document.createElement('a');
      admin.className = 'user-chip admin-chip';
      admin.href = 'admin.html';
      admin.textContent = 'Admin';
      signBtn.replaceWith(admin, ' ', chip, ' ', out);
    } else {
      signBtn.replaceWith(chip, ' ', out);
    }
  }

  fetch('/api/auth/me')
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (data && data.user) buildLoggedIn(data.user);
    })
    .catch(function () {});
})();
