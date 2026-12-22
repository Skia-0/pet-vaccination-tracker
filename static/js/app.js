/* PetVax front-end: small, dependency-free AJAX helpers. */
(function () {
  'use strict';
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';

  function post(url, formData) {
    return fetch(url, {
      method: 'POST',
      body: formData || new FormData(),
      headers: { 'X-CSRF-Token': csrf, 'X-Requested-With': 'fetch', 'Accept': 'application/json' },
      credentials: 'same-origin'
    }).then(function (r) { return r.json().then(function (j) { j.status = r.status; return j; }); });
  }

  /* ---- Show / hide password ---- */
  document.querySelectorAll('[data-toggle-pw]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var input = document.getElementById(btn.dataset.togglePw);
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.textContent = show ? 'Hide' : 'Show';
      btn.setAttribute('aria-pressed', show);
      btn.setAttribute('aria-label', (show ? 'Hide' : 'Show') + ' password');
    });
  });

  /* ---- Register: clinic field only for vets ---- */
  var clinic = document.getElementById('clinic-field');
  if (clinic) {
    var radios = document.querySelectorAll('[data-role-radio]');
    var sync = function () {
      var vet = Array.prototype.some.call(radios, function (r) { return r.checked && r.value === 'vet'; });
      clinic.hidden = !vet;
    };
    radios.forEach(function (r) { r.addEventListener('change', sync); });
    sync();
  }

  /* ---- Notification bell: live unread count ---- */
  var bell = document.getElementById('bell-count');
  function setBell(n) {
    if (!bell) return;
    bell.textContent = n;
    bell.hidden = !n;
  }
  if (bell) {
    setInterval(function () {
      fetch('/api/notifications/count', { headers: { 'Accept': 'application/json' }, credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { if (j) setBell(j.unread); })
        .catch(function () {});
    }, 60000);
  }

  /* ---- Notifications page: mark as read without reloading ---- */
  function markRead(li) {
    li.classList.remove('bg-sheet');
    var dot = li.querySelector('[data-dot]');
    if (dot) { dot.classList.remove('bg-stamp'); dot.classList.add('bg-rule'); }
    var text = li.querySelector('[data-text]');
    if (text) text.classList.remove('font-semibold');
    var form = li.querySelector('[data-read-form]');
    if (form) form.remove();
  }
  document.querySelectorAll('[data-read-form]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      post(form.action).then(function (j) {
        if (j.ok) { markRead(form.closest('li')); setBell(j.unread); }
      });
    });
  });
  var readAll = document.getElementById('read-all');
  if (readAll) {
    readAll.addEventListener('submit', function (e) {
      e.preventDefault();
      post(readAll.action).then(function (j) {
        if (j.ok) {
          document.querySelectorAll('#note-list li').forEach(markRead);
          readAll.remove();
          setBell(0);
        }
      });
    });
  }

  /* ---- Appointment messages: send and receive without reloading ---- */
  var thread = document.getElementById('thread');
  var form = document.getElementById('msg-form');
  if (thread && form) {
    var empty = document.getElementById('no-messages');
    var lastId = function () {
      var items = thread.querySelectorAll('[data-id]');
      return items.length ? parseInt(items[items.length - 1].dataset.id, 10) : 0;
    };
    var addBubble = function (m) {
      if (thread.querySelector('[data-id="' + m.id + '"]')) return;
      var box = document.createElement('div');
      box.className = 'bubble' + (m.mine ? ' bubble-mine' : '');
      box.dataset.id = m.id;
      var meta = document.createElement('p');
      meta.className = 'mb-0.5 text-xs text-soft';
      meta.textContent = m.sender + ', ' + m.created_at;
      var body = document.createElement('p');
      body.className = 'whitespace-pre-line';
      body.textContent = m.body;          /* textContent: message text is never parsed as HTML */
      box.appendChild(meta); box.appendChild(body);
      thread.appendChild(box);
      if (empty) empty.hidden = true;
    };
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var area = form.querySelector('textarea');
      if (!area.value.trim()) return;
      post(form.action, new FormData(form)).then(function (j) {
        if (j.ok) { addBubble(j.message); area.value = ''; area.focus(); }
        else { alert(j.error || 'Could not send that message.'); }
      }).catch(function () { form.submit(); });
    });
    setInterval(function () {
      fetch(thread.dataset.url + '?after=' + lastId(), { headers: { 'Accept': 'application/json' }, credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : { messages: [] }; })
        .then(function (j) { j.messages.forEach(addBubble); })
        .catch(function () {});
    }, 10000);
  }
})();
