(function () {
  var KEY = 'mydelfi-vid';

  function makeId() {
    var rand = '';
    try {
      var buf = new Uint8Array(9);
      crypto.getRandomValues(buf);
      for (var i = 0; i < buf.length; i++) rand += buf[i].toString(36);
    } catch (e) {
      rand = Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
    }
    return ('v' + Date.now().toString(36) + rand).replace(/[^A-Za-z0-9_-]/g, '').slice(0, 48);
  }

  var vid = '';
  try {
    vid = localStorage.getItem(KEY) || '';
  } catch (e) {}
  if (!/^[A-Za-z0-9_-]{8,64}$/.test(vid)) {
    vid = makeId();
    try {
      localStorage.setItem(KEY, vid);
    } catch (e) {}
  }

  function beat() {
    if (document.visibilityState === 'hidden') return;
    fetch('/api/presence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ vid: vid, path: window.location.pathname })
    }).catch(function () {});
  }

  beat();
  setInterval(beat, 25000);
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) beat();
  });
})();
