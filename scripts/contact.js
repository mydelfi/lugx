(function () {
  var form = document.getElementById('contact-form');
  if (!form) return;
  var status = document.getElementById('contact-status');

  function val(name) {
    var el = form.elements[name];
    return el ? String(el.value || '').trim() : '';
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var first = val('first');
    var last = val('last');
    var email = val('email');
    var subject = val('subject');
    var message = val('message');
    if (!first && !last) {
      status.textContent = 'Please write your name first.';
      form.elements.first.focus();
      return;
    }
    if (!message) {
      status.textContent = 'Please write a message first.';
      form.elements.message.focus();
      return;
    }
    var text = 'Hello Rami,\n\n' + (subject ? 'Subject: ' + subject + '\n\n' : '') + message;
    text += '\n\n— ' + (first + ' ' + last).trim();
    if (email) text += ' (' + email + ')';
    window.open('https://wa.me/201287098760?text=' + encodeURIComponent(text), '_blank', 'noopener');
    status.textContent = 'Opening WhatsApp with your message...';
  });
})();
