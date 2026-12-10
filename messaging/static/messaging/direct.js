(() => {
  const app = document.getElementById('dm-app');
  if (!app) return;
  const log = document.getElementById('dm-history');
  const form = document.getElementById('dm-compose');
  const status = document.getElementById('dm-status');
  const older = document.getElementById('dm-older');
  const newButton = document.getElementById('dm-new');
  const csrf = form?.querySelector('[name=csrfmiddlewaretoken]').value;
  const seen = new Set([...document.querySelectorAll('[data-message-id]')].map(e => Number(e.dataset.messageId)));
  let polling = false, sending = false, pending = null, readThrough = 0, readBusy = false, sendError = '', pollError = '';
  const showStatus = () => { status.textContent = sendError || pollError; };
  const atBottom = () => log && log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  const timeText = value => value ? new Date(value).toLocaleString([], {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'}) : '';
  document.querySelectorAll('#dm-app time').forEach(t => { t.textContent = timeText(t.dateTime); });
  async function request(url, options = {}) {
    const response = await fetch(url, {...options, credentials:'same-origin', signal:AbortSignal.timeout(15000),
      headers:{Accept:'application/json', ...(options.method === 'POST' ? {'X-CSRFToken':csrf} : {})}});
    if (response.redirected || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Your session changed. Reload the page to continue.');
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || (response.status === 404 ? 'This conversation is no longer available.' : 'Request failed. Please try again.'));
    return data;
  }
  function avatar(person) {
    const node = document.createElement(person.photo ? 'img' : 'span');
    node.className = 'dm-avatar' + (person.photo ? '' : ' dm-initial');
    if (person.photo) { node.dataset.photoKey = person.photo_key; node.src = person.photo; node.alt = ''; }
    else node.textContent = person.initials || person.name.trim().split(/\s+/).filter(Boolean).map(s => s[0]).filter((_,i,a) => i===0 || i===a.length-1).join('').toUpperCase();
    return node;
  }
  function updateAvatar(parent, person) {
    const current = parent.querySelector('.dm-avatar');
    if (person.photo && current?.tagName === 'IMG' && current.dataset.photoKey === person.photo_key) return;
    const next = avatar(person);
    if (!current) parent.prepend(next);
    else if (!current.isEqualNode(next)) current.replaceWith(next);
  }
  function setText(node, text) {
    if (node.textContent !== text) node.textContent = text;
  }
  function renderRows(rows) {
    const list = document.getElementById('dm-threads');
    const existing = new Map([...list.querySelectorAll('.dm-row')].map(node => [node.dataset.rowId, node]));
    if (rows.length) list.querySelector('.dm-empty')?.remove();
    rows.forEach((row, index) => {
      const id = String(row.id);
      const link = existing.get(id) || document.createElement('a');
      existing.delete(id);
      if (!link.hasChildNodes()) {
        link.className = 'dm-row';
        link.dataset.rowId = id;
        link.href = row.url;
        link.innerHTML = '<span class="dm-row-text"><strong></strong><span></span></span><span class="dm-row-meta"><time></time></span>';
        if (row.kind !== 'direct') link.querySelector('strong').after(document.createElement('small'));
      }
      link.classList.toggle('has-unread', !!row.unread);
      if (id === app.dataset.thread) {
        link.classList.add('selected');
        link.setAttribute('aria-current','page');
      }
      updateAvatar(link, row.person);
      const text = link.querySelector('.dm-row-text');
      setText(text.firstElementChild, row.person.name);
      if (text.querySelector('small')) setText(text.querySelector('small'), row.label);
      setText(text.lastElementChild, row.preview);
      const time = link.querySelector('time');
      if (time.dateTime !== row.time) time.dateTime = row.time;
      setText(time, timeText(row.time));
      let badge = link.querySelector('.dm-unread');
      if (row.unread) {
        if (!badge) {
          badge = document.createElement('span');
          badge.className = 'dm-unread';
          time.after(badge);
        }
        setText(badge,String(row.unread));
        badge.setAttribute('aria-label',row.unread + ' unread messages');
      } else badge?.remove();
      if (list.children[index] !== link) list.insertBefore(link, list.children[index] || null);
    });
    for (const stale of existing.values()) stale.remove();
    if (!rows.length && !list.querySelector('.dm-empty')) {
      const empty = document.createElement('p');
      empty.className = 'dm-empty';
      empty.textContent = 'No conversations found. Search for a student to start a chat.';
      list.append(empty);
    }
  }
  const emojis = ["👍","❤️","😂","😮","😢","🔥"];
  function reactionButton(reaction) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.react = reaction.emoji;
    button.textContent = reaction.emoji + ' ' + reaction.count;
    button.setAttribute('aria-pressed', String(reaction.mine));
    return button;
  }
  function bubble(message) {
    const article = document.createElement('article'); article.className = 'dm-bubble' + (message.mine ? ' mine' : ''); article.dataset.messageId=message.id; article.dataset.action=message.action_url;
    const body = document.createElement('p'); body.textContent=message.body;
    const time = document.createElement('time'); time.dateTime=message.created_at; time.textContent=timeText(message.created_at);
    if (message.deleted) body.className='dm-deleted';
    if (['clubs','groups'].includes(log.dataset.kind)) { const sender=document.createElement('div');sender.className='dm-sender';const name=document.createElement('strong');name.textContent=message.sender.name;sender.append(avatar(message.sender),name);article.append(sender); }
    article.append(body,time);
    const reactions=document.createElement('div');reactions.className='dm-reactions';
    reactions.append(...message.reactions.map(reactionButton));
    const actions=document.createElement('details');actions.className='dm-actions';const summary=document.createElement('summary');summary.textContent='⋯';summary.setAttribute('aria-label','Message actions');const menu=document.createElement('div');
    for(const [action,label] of [['hide','Delete for me'],...(message.mine&&!message.deleted?[['delete','Delete for everyone']]:[])]){const button=document.createElement('button');button.type='button';button.dataset.action=action;button.textContent=label;menu.append(button);}
    if(!message.deleted)for(const emoji of emojis){const button=document.createElement('button');button.type='button';button.dataset.react=emoji;button.textContent=emoji;button.setAttribute('aria-label','React '+emoji);menu.append(button);}
    actions.append(summary,menu);article.append(reactions,actions);return article;
  }
  function append(messages, force = false) {
    const bottom = atBottom(), fragment = document.createDocumentFragment(); let added = false;
    for (const message of messages) if (!seen.has(message.id)) { seen.add(message.id); fragment.append(bubble(message)); added=true; }
    if (!added) return;
    document.getElementById('dm-first')?.remove(); log.append(fragment);
    if (bottom || force) { log.scrollTop=log.scrollHeight; newButton.hidden=true; }
    else newButton.hidden=false;
  }
  async function acknowledge() {
    if (!log || readBusy || document.hidden || !document.hasFocus() || !atBottom() || !seen.size) return;
    const last = Math.max(...seen); if (last <= readThrough) return;
    readBusy=true;
    try { await request(log.dataset.read, {method:'POST',body:new URLSearchParams({message_id:last})}); readThrough=last; }
    catch (error) { pollError=error.message; showStatus(); }
    finally { readBusy=false; }
  }
  async function refresh(force = false) {
    if (polling || document.hidden) return;
    polling=true;
    try {
      if (log) {
        let more = true;
        // Bound each tick; subsequent polls continue from the last rendered message.
        for (let batch=0; more && batch<5; batch++) {
          const data=await request(log.dataset.history+'?after='+(seen.size ? Math.max(...seen) : 0)+'&loaded='+[...seen].slice(-1000).join(','));
          if(typeof data.can_send==='boolean'){document.getElementById('dm-send-fields').disabled=!data.can_send;document.getElementById('dm-connection-required').hidden=data.can_send;}
          const pinned = log.scrollHeight - log.clientHeight - log.scrollTop <= 1;
          for (const id of data.hidden || []) log.querySelector(`[data-message-id="${id}"]`)?.remove();
          for (const message of data.changed || []) {
            const article = log.querySelector(`[data-message-id="${message.id}"]`);
            if (!article) continue;
            const sender = article.querySelector('.dm-sender');
            if (sender) {
              updateAvatar(sender, message.sender);
              setText(sender.querySelector('strong'), message.sender.name);
            }
            const body = article.querySelector('p');
            setText(body, message.body);
            body.classList.toggle('dm-deleted', message.deleted);
            if (message.deleted) article.querySelectorAll('.dm-actions [data-react], .dm-actions [data-action="delete"]').forEach(button => button.remove());
            const reactions = article.querySelector('.dm-reactions');
            const current = [...reactions.children];
            const matches = current.length === message.reactions.length && message.reactions.every((r,i) =>
              current[i].dataset.react === r.emoji && current[i].textContent === r.emoji+' '+r.count && current[i].getAttribute('aria-pressed') === String(r.mine));
            if (!matches) reactions.replaceChildren(...message.reactions.map(reactionButton));
          }
          if (pinned && !atBottom()) log.scrollTop = log.scrollHeight;
          append(data.messages,force); more=data.has_more;
        }
        await acknowledge();
      }
      const data=await request(app.dataset.updates+'?q='+encodeURIComponent(app.dataset.query)+'&tab='+encodeURIComponent(app.dataset.tab));
      renderRows(data.conversations); document.dispatchEvent(new CustomEvent('dm-unread', {detail:data.unread})); pollError=''; showStatus();
    } catch(error) { pollError=error.message+' Reconnecting automatically…'; showStatus(); }
    finally { polling=false; }
  }
  if(log)log.addEventListener('click',async e=>{
    const button=e.target.closest('button[data-action],button[data-react]');if(!button)return;
    const article=button.closest('[data-message-id]');if(!article)return;
    if(button.dataset.action==='delete'&&!confirm('Delete this message for everyone?'))return;
    button.disabled=true;
    try{await request(article.dataset.action,{method:'POST',body:new URLSearchParams({action:button.dataset.react?'react':button.dataset.action,emoji:button.dataset.react||''})});article.querySelector('details')?.removeAttribute('open');button.blur();await refresh();}
    catch(error){pollError=error.message;showStatus();}finally{button.disabled=false;}
  });
  if (form) {
    const input=form.querySelector('textarea'), send=document.getElementById('dm-send');
    form.querySelector('.dm-emoji').addEventListener('click',e=>{const button=e.target.closest('[data-insert-emoji]');if(!button)return;const start=input.selectionStart,end=input.selectionEnd;input.setRangeText(button.dataset.insertEmoji,start,end,'end');button.closest('details').open=false;input.focus();});
    input.addEventListener('keydown', e => { if(e.key==='Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
    form.addEventListener('submit', async e => {
      e.preventDefault(); if (sending) return;
      const body=input.value.trim(); if (!body) { sendError='Write a message before sending.'; showStatus(); input.focus(); return; }
      if (!pending || pending.body !== body) pending={body,client_id:crypto.randomUUID()};
      sending=true; send.disabled=true; send.textContent='Sending…'; sendError=''; showStatus();
      try {
        await request(form.action,{method:'POST',body:new URLSearchParams(pending)});
        if (input.value.trim()===body) input.value=''; pending=null;
        // Fetch in order instead of jumping past messages that arrived during send.
        log.scrollTop=log.scrollHeight; await refresh(true);
      } catch(error) { sendError=error.message+' Your draft is saved here; press Send to retry.'; showStatus(); }
      finally { sending=false; send.disabled=false; send.textContent='Send'; input.focus(); }
    });
    older.addEventListener('click', async () => {
      if(!seen.size) return; older.disabled=true;
      try {
        const data=await request(log.dataset.history+'?before='+Math.min(...seen));
        const height=log.scrollHeight, top=log.scrollTop, fragment=document.createDocumentFragment();
        for(const message of data.messages) if(!seen.has(message.id)) { seen.add(message.id);fragment.append(bubble(message)); }
        older.after(fragment); older.hidden=!data.has_older; log.scrollTop=top+log.scrollHeight-height;
      } catch(error) { pollError=error.message;showStatus(); }
      finally { older.disabled=false; }
    });
    log.scrollTop=log.scrollHeight;
    log.addEventListener('scroll',()=>{if(atBottom()){newButton.hidden=true;acknowledge();}});
    newButton.addEventListener('click',()=>{log.scrollTop=log.scrollHeight;newButton.hidden=true;acknowledge();});
  }
  if (new URLSearchParams(location.search).has('new')) document.getElementById('dm-search').focus();
  window.addEventListener('focus',()=>refresh());
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  setInterval(()=>refresh(),4000); refresh();
})();
