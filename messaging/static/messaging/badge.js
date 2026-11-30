(() => {
  const url = document.currentScript.dataset.url;
  const link = document.querySelector('.dock .tile-messages');
  if (!link) return;
  function update(count) {
    let badge = link.querySelector('.unread-badge');
    if (count && !badge) { badge = document.createElement('span'); badge.className='unread-badge'; link.append(badge); }
    if (badge) { badge.textContent=String(count); badge.hidden=!count; }
    link.setAttribute('aria-label', count ? `Messages, ${count} unread` : 'Messages');
  }
  document.addEventListener('dm-unread', e => update(e.detail));
  let busy=false;
  async function poll() {
    if (busy || document.hidden || document.getElementById('dm-app')) return;
    busy=true;
    try { const response=await fetch(url,{credentials:'same-origin',headers:{Accept:'application/json'},signal:AbortSignal.timeout(10000)});
      if (response.ok && !response.redirected && response.headers.get('content-type')?.includes('application/json')) update((await response.json()).unread);
    } catch (_) { /* Keep the last known count while offline. */ }
    finally { busy=false; }
  }
  setInterval(poll,10000); window.addEventListener('focus',poll); poll();
})();
