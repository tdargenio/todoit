// One task in a small window of its own: a work card to keep on screen while doing it.
// Everything saves by itself, and the main window and other pop-outs are told (popout.py).
(function () {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const Q = new URLSearchParams(location.search), id = Q.get('id'), occ = Q.get('occ') || null;
  const call = API.call, root = $('#pop');
  const STATUS = { not_started: ['Not started', '#9FB4FF', 'ti-circle-dashed'], in_progress: ['In progress', '#00E5FF', 'ti-progress'], waiting: ['Waiting', '#F5B86B', 'ti-hourglass'], done: ['Done', '#3DDC97', 'ti-circle-check'] };
  const date = s => { if (!s) return 'No date'; const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }); };
  const time = t => { const [h, m] = t.split(':').map(Number); return new Date(2000, 0, 1, h, m).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); };
  const rem = d => d === 0 ? 'day of' : d === 1 ? '1 day' : d % 7 === 0 ? `${d / 7} week${d === 7 ? '' : 's'}` : d + ' days';
  const when = s => { if (!s) return 'No date'; const [y, m, d] = s.split('-').map(Number), a = new Date(y, m - 1, d), t = new Date(); const n = Math.round((a - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 864e5);
    return n === 0 ? 'Due today' : n === 1 ? 'Due tomorrow' : n < 0 ? `${-n} day${n === -1 ? '' : 's'} late` : `Due in ${n} days`; };
  let o = null, meet = null, coms = [], docs = [], hist = [], sent = '', timer, saving = Promise.resolve(), pinned = false;
  let slim = localStorage.getItem('todoit.popSlim.' + id) === '1';

  const say = t => { const b = $('#pSaved'); if (b) b.textContent = t; };
  // the note: saved half a second after the last key, when the window loses focus, and on close
  window.flushNow = () => { clearTimeout(timer); const ta = $('#pNote'); if (!ta || ta.value === sent) return saving;
    const v = sent = ta.value; saving = call('task.update', { id, fields: { notes: v } }).then(() => { if (sent === v) { o.notes = v; say('Saved'); } }, () => { sent = null; say('Not saved yet'); }); return saving; };

  function draw() {
    const done = o.done || o.status === 'done', st = done ? 'done' : STATUS[o.status] ? o.status : 'not_started', steps = o.steps || [];
    document.body.classList.toggle('slim', slim);
    call('pop.title', { title: o.title }).catch(() => { });
    const next = steps.find(x => !x.done), n = steps.filter(x => x.done).length, ontime = hist.filter(h => h.on_time).length;
    const fact = (ic, l, v, cls = '') => v ? `<div class="pf ${cls}"><i class="ti ${ic}"></i><div><small>${l}</small>${v}</div></div>` : '';
    const facts = fact('ti-calendar-due', 'Due', `${esc(date(o.date))}${o.time ? ' · ' + esc(time(o.time)) : ''}`, o.overdue && !done ? 'late' : '')
      + fact('ti-calendar-event', 'Next meeting', meet ? `${esc(meet.subject)}<br>${esc(date(meet.date))}${meet.start ? ' · ' + esc(time(meet.start)) : ''}${meet.online ? ` · <button class="pjoin" data-join="${esc(meet.online)}">Join</button>` : ''}` : '', 'wide')
      + fact('ti-hammer', 'Start work', o.start_work && o.start_work !== o.date ? esc(date(o.start_work)) : '')
      + fact('ti-repeat', 'Repeats', o.recurring ? esc(o.rule_text) : '')
      + fact(o.kind === 'firm' ? 'ti-lock' : 'ti-arrow-forward-up', 'Deadline', o.kind === 'firm' ? 'Firm' : 'Flexible')
      + fact(o.area === 'work' ? 'ti-briefcase' : 'ti-home', o.area === 'work' ? 'Work' : 'Personal', esc(o.category))
      + fact('ti-bell', 'Reminders', (o.reminders || []).map(rem).join(', '))
      + fact('ti-history', 'On time', hist.length ? `${ontime} of ${hist.length}` : '')
      + (o.people || []).map(p => fact('ti-user', esc(p.role || 'Person'), esc(p.name))).join('')
      + fact('ti-tag', 'Tags', esc((o.tags || []).join(', ')), 'wide');
    const files = [...docs.map(d => `<div class="pdoc ${d.status === 'needed' ? 'need' : ''}" data-doc="${esc(d.id)}" role="button" tabindex="0"><i class="ti ${{ email: 'ti-mail', folder: 'ti-folder', link: 'ti-world', placeholder: 'ti-file-dots' }[d.kind] || 'ti-file'}"></i><span>${esc(d.name)}</span>${d.status === 'needed' ? '<small>Waiting on</small>' : ''}</div>`),
      ...(o.links || []).map(l => `<div class="pdoc" data-link="${esc(l.target)}" role="button" tabindex="0"><i class="ti ti-link"></i><span>${esc(l.label)}</span></div>`)];
    root.innerHTML = `<div class="ph"><span class="eyebrow ${o.overdue && !done ? 'late' : ''}">${o.priority ? '<i class="ti ti-star-filled"></i> ' : ''}${done ? 'Done' : esc(when(o.date))}</span>
        <button class="pb ${pinned ? 'on' : ''}" id="pPin" title="Keep on top of other windows"><i class="ti ti-pin${pinned ? '-filled' : ''}"></i></button>
        <button class="pb ${slim ? 'on' : ''}" id="pSlim" title="${slim ? 'Show the whole card' : 'Just the note'}"><i class="ti ti-note"></i></button>
        <button class="pb" id="pMain" title="Edit in ToDo It"><i class="ti ti-external-link"></i></button></div>
      <h1 class="${done ? 'dn' : ''}" title="${esc(o.title)}">${esc(o.title)}</h1>
      <div class="strow">${Object.entries(STATUS).map(([k, [l, c, i]]) => `<span class="sopt ${k === st ? 'on' : ''}" role="button" tabindex="0" data-s="${k}"><span class="stp" style="--c:${c}"><i class="ti ${i}"></i>${l}</span></span>`).join('')}</div>
      <div class="pfacts">${facts}</div>
      ${steps.length ? `<div class="pblk"><div class="psec">Steps<span>${n} of ${steps.length}</span></div><div class="pbar"><div style="width:${Math.round(100 * n / steps.length)}%"></div></div>${steps.map(x => `<label class="pst ${x.done ? 'dn' : ''} ${x === next ? 'nx' : ''}"><input type="checkbox" data-step="${esc(x.id)}" ${x.done ? 'checked' : ''}><span>${esc(x.text)}</span>${x.plan && !x.done ? `<small>${esc(date(x.plan))}</small>` : ''}</label>`).join('')}</div>` : ''}
      <div class="sticky-note"><div class="snh"><i class="ti ti-note"></i>Sticky note<b id="pSaved">${o.recurring ? 'Shared by every repeat' : 'Saves as you type'}</b></div>
        <textarea id="pNote" aria-label="Sticky note" spellcheck="true" placeholder="How it's done, who to ask, where things live…">${esc(o.notes || '')}</textarea></div>
      ${files.length ? `<div class="pblk"><div class="psec">Files<span>${files.length}</span></div>${files.join('')}</div>` : ''}
      <div class="pblk"><div class="psec">Comments${coms.length ? `<span>${coms.length}</span>` : ''}</div><div id="pComs">${coms.slice(-20).reverse().map(c => `<div class="pcm">${esc(c.text)}<small>${esc(new Date(c.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }))}</small></div>`).join('')}</div>
        <input class="inp" id="pCom" placeholder="Write a comment and press Enter"></div>`;
    sent = o.notes || '';
    const ta = $('#pNote');
    ta.oninput = () => { say('Saving…'); clearTimeout(timer); timer = setTimeout(flushNow, 500); };
    $$('[data-join]').forEach(b => b.onclick = () => call('app.open_path', { target: b.dataset.join }).catch(() => { }));
    $('#pPin').onclick = async () => { pinned = !pinned; await call('pop.pin', { on: pinned }); await reload(true); };
    $('#pSlim').onclick = async () => { slim = !slim; localStorage.setItem('todoit.popSlim.' + id, slim ? '1' : '0'); await reload(true); };
    $('#pMain').onclick = async () => { flushNow(); await saving; call('pop.main'); };
    $$('.sopt').forEach(s => { s.onclick = async () => { await call('tracker.set_status', { id, occ: occ || o.occ || null, status: s.dataset.s }); reload(true); }; s.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); s.click(); } }; });
    $$('[data-step]').forEach(c => c.onchange = async () => { await call('task.step', { id, occ: occ || o.occ || null, step_id: c.dataset.step, done: c.checked }); reload(true); });
    $$('.pdoc').forEach(x => { x.onclick = async () => { const d = docs.find(k => k.id === x.dataset.doc); const p = d ? await call('attachments.path', { att_id: d.id }).catch(() => null) : x.dataset.link; if (!p) return $('#pMain').click();
      const ok = await call('app.open_path', { target: p }).catch(() => false); if (!ok) x.classList.add('need'); }; x.onkeydown = e => { if (e.key === 'Enter') x.click(); }; });
    $('#pCom').onkeydown = async e => { const v = e.target.value.trim(); if (e.key !== 'Enter' || !v) return; e.target.value = ''; await call('comments.add', { id, occ: occ || o.occ || null, text: v }); await reload(true); $('#pCom').focus(); };
  }

  // redraw with what is saved, keeping the caret, the scroll and anything half typed
  async function reload(mine) {
    if (mine) { flushNow(); await saving; }
    let n, cs, ds, hs, mt; try { n = await call('task.get', { id, occ }); [cs, ds, hs, mt] = await Promise.all([call('comments.list', { id }), call('attachments.list', { id, occ: occ || n.occ || null }), call('tracker.history', { id }), call('meeting.next.get', { id, occ: occ || n.occ || null }).catch(() => null)]); } catch (e) {
      root.innerHTML = '<div class="pgone">This task isn’t there any more.<br>You can close this window.</div>'; return; }
    const ta = $('#pNote'), com = $('#pCom')?.value || '', typing = ta && ta.value !== sent, val = ta?.value, foc = document.activeElement?.id, a = ta?.selectionStart, b = ta?.selectionEnd, top = root.scrollTop, tt = ta?.scrollTop;
    o = n; coms = cs; docs = ds; hist = hs; meet = mt; draw(); const t2 = $('#pNote');
    if (typing) { t2.value = val; timer = setTimeout(flushNow, 500); }
    $('#pCom').value = com; root.scrollTop = top; if (tt) t2.scrollTop = tt;
    if (foc === 'pNote') { t2.focus(); t2.setSelectionRange(a, b); } else if (foc === 'pCom') $('#pCom').focus();
  }

  const look = async () => { const [th, rm] = await Promise.all(['theme', 'reduce_motion'].map(key => call('settings.get', { key }).catch(() => null))); applyTheme(th || 'Ambiance'); document.body.classList.toggle('reduce', !!rm); };
  API.on(ev => { if (ev.type === 'edited') { clearTimeout(reload.t); reload.t = setTimeout(reload, 120); } if (ev.type === 'theme') setTimeout(look, 300); });
  ['dragover', 'drop'].forEach(k => addEventListener(k, e => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault(); }));
  addEventListener('blur', flushNow);
  addEventListener('keydown', e => { if (e.key === 'Escape' || (e.key.toLowerCase() === 'w' && (e.ctrlKey || e.metaKey))) { flushNow(); saving.then(() => call('pop.close')); } });
  (async () => { await look(); await reload(); if (slim) $('#pNote')?.focus(); })();
})();
