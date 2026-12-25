(function () {
  var btn = document.getElementById('theme-toggle');
  if (!btn) return;

  function apply(dark) {
    if (dark) document.documentElement.setAttribute('data-theme', 'dark');
    else document.documentElement.removeAttribute('data-theme');
    btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
    btn.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    btn.setAttribute('title', dark ? 'Switch to light mode' : 'Switch to dark mode');
  }

  apply(document.documentElement.getAttribute('data-theme') === 'dark');

  btn.addEventListener('click', function () {
    var dark = document.documentElement.getAttribute('data-theme') !== 'dark';
    apply(dark);
    try {
      localStorage.setItem('mydelfi-theme', dark ? 'dark' : 'light');
    } catch (e) {}
  });
})();
