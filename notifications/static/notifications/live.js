(() => {
  const token = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
  const list = document.getElementById('notification-list');
  let busy = false;

  async function mark(url, open = false) {
    const response = await fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: {'X-CSRFToken': token},
      body: new URLSearchParams(open ? {open: '1'} : {})
    });
    if (!response.ok) throw Error('Unable to update notifications.');
    if (open && response.redirected) location.href = response.url;
    else { document.activeElement?.blur(); refresh(); }
  }

  function render(items) {
    const fragment = document.createDocumentFragment();
    for (const item of items) {
      const row = document.createElement('article');
      row.className = 'notification-row' + (item.read ? '' : ' is-unread');
      const tile = document.createElement('span');
      tile.className = 'notification-type tile-' + ({invitation: 'clubs', report: 'notifications', message: 'messages', rsvp: 'events', connection: 'connections', club: 'clubs', lostfound: 'lostfound'}[item.kind] || 'messages');
      tile.setAttribute('aria-hidden', 'true');
      const symbol = document.getElementById('notification-icon-' + item.kind)
        || document.getElementById('notification-icon-message');
      if (symbol) tile.append(symbol.content.cloneNode(true));
      row.append(tile);
      const copy = document.createElement('div');
      copy.className = 'notification-copy';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'notification-open';
      button.textContent = item.text;
      button.setAttribute('aria-label', (item.read ? '' : 'Unread: ') + item.text);
      button.onclick = () => mark('/notifications/' + item.id + '/read/', true)
        .catch(() => alert('Unable to open notification.'));
      const time = document.createElement('time');
      time.className = 'notification-time';
      time.dateTime = item.time;
      const date = new Date(item.time);
      time.textContent = date.toLocaleDateString(undefined, {
        month: 'short', day: 'numeric', year: 'numeric'
      }) + ' · ' + date.toLocaleTimeString(undefined, {
        hour: 'numeric', minute: '2-digit'
      });
      copy.append(button, time);
      row.append(copy);
      if (!item.read) {
        const read = document.createElement('button');
        read.type = 'button';
        read.className = 'btn btn-outline-maroon notification-read';
        read.title = 'Mark as read';
        read.setAttribute('aria-label', 'Mark as read: ' + item.text);
        read.textContent = 'Mark as read';
        read.onclick = () => mark('/notifications/' + item.id + '/read/')
          .catch(() => alert('Unable to update notification.'));
        row.append(read);
      }
      fragment.append(row);
    }
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'notification-empty';
      empty.textContent = 'No notifications yet.';
      fragment.append(empty);
    }
    list.replaceChildren(fragment);
  }

  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const response = await fetch('/notifications/updates/', {
        credentials: 'same-origin', signal: AbortSignal.timeout(10000)
      });
      if (!response.ok || response.redirected) return;
      const data = await response.json();
      const badge = document.getElementById('notification-count');
      if (badge) { badge.textContent = data.unread; badge.hidden = !data.unread; }
      const all = document.querySelector('#notification-all button');
      if (all) all.disabled = !data.unread;
      if (list && !list.contains(document.activeElement)) render(data.items);
    } catch (_) {
      // Keep the last successful list visible during temporary network failures.
    } finally { busy = false; }
  }

  document.getElementById('notification-all')?.addEventListener('submit', event => {
    event.preventDefault();
    mark(event.target.action).catch(() => alert('Unable to update notifications.'));
  });
  setInterval(refresh, 5000);
  window.addEventListener('focus', refresh);
  refresh();
})();
