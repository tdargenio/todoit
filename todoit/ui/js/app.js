/* ToDo It v24 — UI. All data comes from the Python core through API.call(). */
(function () {
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const CAT = { Focus: '#00E5FF', Health: '#3DDC97', Home: '#F5B86B', Money: '#D9B77A', People: '#FF8FA3', Errand: '#9FB4FF' };
const catColor = c => CAT[c] || 'var(--ac)';
const DOW = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];  // indexed Monday=0 (dt.getDay()+6)%7
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

// ---------- dates ----------
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parseIso = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const mondayOf = d => addDays(d, -d.getDay());  // weeks run Sunday to Saturday (name kept: it's the week's first day)
const todayIso = () => iso(new Date());
function fmtTime(t) { if (!t) return ''; let [h, m] = t.split(':').map(Number); const ap = h >= 12 ? 'PM' : 'AM'; h = h % 12 || 12; return `${h}:${String(m).padStart(2, '0')} ${ap}`; }
function niceDate(s) { if (!s) return 'Pending'; const d = parseIso(s), t = new Date(); const diff = Math.round((d - parseIso(iso(t))) / 864e5);
  if (diff === 0) return 'Today'; if (diff === 1) return 'Tomorrow'; if (diff === -1) return 'Yesterday';
  return d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }); }

// ---------- state ----------
const S = { view: 'today', theme: 'Ambiance', weekStart: iso(mondayOf(new Date())), calY: new Date().getFullYear(), calM: new Date().getMonth() + 1,
  calSel: todayIso(), nb: null, page: 0, pages: [], reduce: false, area: 'all' };

// ---------- toasts ----------
// sticky: stays until you act on it or close it. Toasts with a button stay 20 s, and never go while the mouse is on them.
function toast(icon, text, undo, open, openLabel = 'Open', sticky = false) {
  const t = document.createElement('div'); t.className = 'toast glass' + (sticky ? ' tkeep' : '');
  t.innerHTML = `<i class="ti ${icon}"></i><span>${esc(text)}</span>${undo ? '<span class="u" data-undo>Undo</span>' : ''}${open ? `<span class="u" data-open>${esc(openLabel)}</span>` : ''}${undo || open ? '<i class="ti ti-x tx" title="Dismiss"></i>' : ''}`;
  $('#toasts').appendChild(t);
  const bye = () => { t.style.transition = 'all .4s'; t.style.opacity = 0; t.style.transform = 'translateY(10px)'; setTimeout(() => t.remove(), 400); };
  if (open) $('[data-open]', t).onclick = () => { t.remove(); open(); };
  if (undo) $('[data-undo]', t).onclick = async () => { t.remove(); await undo(); refresh(); };
  if ($('.tx', t)) $('.tx', t).onclick = bye;
  if (sticky) return t;
  let left = undo || open ? 20000 : 3800, tm, since;
  const run = () => { since = Date.now(); tm = setTimeout(bye, left); };
  t.onmouseenter = () => { clearTimeout(tm); left -= Date.now() - since; }; t.onmouseleave = () => { left = Math.max(left, 2500); run(); };
  run(); return t;
}
const AREA_LIST = new Set(['today', 'week', 'month', 'day', 'tracker.list', 'search', 'insights', 'recap.daily', 'export.excel']);
function withArea(m, p) { p = p || {}; if (S.area && S.area !== 'all') { if (AREA_LIST.has(m) && p.area === undefined) p = { ...p, area: S.area }; if (m === 'task.create' && p.area === undefined) p = { ...p, area: S.area }; } return p; }
async function call(m, p) { if (S.lic?.state === 'expired' && PAYWALLED.has(m)) { paywall(); throw new Error('Trial ended'); } try { const r = await API.call(m, withArea(m, p)); phoneSoon(m); return r; } catch (e) { toast('ti-alert-triangle', e.message); throw e; } }
// phone sync: a few seconds after a change here, send the new day to the phone (reads don't count)
const READS = /(^|\.)(list|get|status|search|parse|today|week|month|day|history|pages|insights|suggestions|info|agenda|all)$/;
function phoneSoon(m) { if (!S.phone?.on || READS.test(m)) return; clearTimeout(phoneSoon.t); phoneSoon.t = setTimeout(() => API.call('phone.sync', {}).catch(() => { }), 4000); }

// ---------- stars ----------
function stars() { const c = $('#stars'); c.width = innerWidth; c.height = innerHeight; const x = c.getContext('2d'); let r = 7; const R = () => (r = (r * 9301 + 49297) % 233280) / 233280;
  for (let i = 0; i < Math.round(innerWidth * innerHeight / 5000); i++) { x.fillStyle = `rgba(255,255,255,${R() * 0.55 + 0.08})`; x.beginPath(); x.arc(R() * c.width, R() * c.height, R() * 1.1 + 0.2, 0, 7); x.fill(); } }
addEventListener('resize', () => { clearTimeout(stars.t); stars.t = setTimeout(stars, 200); });

// ---------- theme ----------
async function setTheme(name, save = true) {
  const t = applyTheme(name); S.theme = t[0];
  API.call('window.titlebar', { color: t[2], dark: !LIGHT_THEMES.has(t[0]) }).catch(() => { });
  if (save) await call('settings.set', { key: 'theme', value: t[0] });
}

// ---------- shared bits ----------
function taskRow(o, mt) {
  const meta = [];
  if (mt) meta.push(`<i class="ti ti-calendar-event" style="color:var(--gold)"></i>Meeting, ${mSpan(mt)}`);
  if (o.recurring && o.rule_text) meta.push(`<i class="ti ti-repeat"></i>${esc(o.rule_text)}`);
  if (o.steps && o.steps.length) meta.push(`<i class="ti ti-list-check"></i>${o.steps_done} of ${o.steps.length} steps`);
  if (o.overdue) meta.push(`<span style="color:#ff9a8a">Carried over</span>`);
  if (o.notes) meta.push(`<i class="ti ti-note"></i>${esc(o.notes.slice(0, 40))}`);
  return `<div class="task ${o.done ? 'done' : ''} ${o.overdue ? 'over' : ''}" data-id="${o.id}" data-occ="${o.occ || ''}">
    <div class="cb" title="Complete"><i class="ti ti-check"></i></div><span class="tm">${o.time ? fmtTime(o.time) : '—'}</span>
    <div style="min-width:0"><div class="nm">${esc(o.title)}</div>${meta.length ? `<div class="meta">${meta.join('<span>·</span>')}</div>` : ''}</div>
    ${mt ? mJoin(mt) : ''}<span class="tag"><b style="background:${catColor(o.category)}"></b>${esc(o.category)}</span></div>`;
}
const lockTag = k => k === 'firm' ? '<i class="ti ti-lock lkk" title="Firm deadline: stays on its date"></i>' : '';
const stepAgendaRow = x => `<div class="srow ${x.late && x.firm ? 'late' : ''}" data-id="${x.id}" data-occ="${x.occ || ''}" data-sid="${esc(x.step_id)}"><div class="cb" title="Step done"><i class="ti ti-check"></i></div>
  <span class="tm">Step ${x.n}/${x.of}</span><div style="min-width:0"><div class="nm">${esc(x.text)}</div><div class="meta"><i class="ti ti-list-check"></i>${esc(x.title)}<span>·</span>due ${esc(niceDate(x.due))}${x._more ? `<span>·</span>+${x._more} more after this` : ''}${x.late ? `<span>·</span><span style="color:${x.firm ? '#ff9a8a' : '#F5B86B'}">${x.firm ? 'missed its firm date' : 'rolled over from'} ${esc(niceDate(x.plan))}</span>` : ''}</div></div>
  <span class="tag"><b style="background:${catColor(x.category)}"></b>${esc(x.category)}</span></div>`;
// Planned work (separate from due dates) on Today
const workRow = (c, mode) => `<div class="srow wrow ${mode === 'late' ? 'late' : ''} ${c.done || c.worked ? 'done' : ''}" data-wid="${c.id}" data-occ="${c.occ || ''}">
  <div class="cb" data-fin title="Finished"><i class="ti ti-check"></i></div>
  <span class="tm">${mode === 'late' ? 'Past due' : mode === 'rolled' ? 'Rolled over' : 'Work on'}</span>
  <div style="min-width:0"><div class="nm">${lockTag(c.kind)}${esc(c.title)}</div><div class="meta">${c.due ? `due ${esc(niceDate(c.due))}` : 'no due date'}${c.steps_total ? `<span>·</span><i class="ti ti-list-check"></i>${c.steps_done}/${c.steps_total}${c.next_step ? ' · next: ' + esc(c.next_step) : ''}` : ''}${c.rolled_from ? `<span>·</span><span style="color:#F5B86B">was planned ${esc(niceDate(c.rolled_from))}</span>` : ''}</div></div>
  ${mode === 'plan' && !c.done ? `<span class="btn sm ${c.worked ? 'on' : ''}" data-worked="${c.worked ? 1 : ''}">${c.worked ? '<i class="ti ti-check"></i>Worked on' : 'Worked on it'}</span>` : mode === 'rolled' ? '<span class="btn sm" data-dotoday>Do today</span>' : ''}</div>`;
function bindWork(root = document) {
  $$('.wrow[data-wid]', root).forEach(r => {
    const id = r.dataset.wid, occ = r.dataset.occ || null;
    $('[data-fin]', r).onclick = async e => { e.stopPropagation(); r.classList.add('done'); burst(r); await call('task.complete', { id, occ, done: true });
      toast('ti-circle-check', 'Finished', async () => { await call('task.complete', { id, occ, done: false }); refresh(); }); setTimeout(refresh, 450); };
    const w = $('[data-worked]', r); if (w) w.onclick = async e => { e.stopPropagation(); const on = !w.dataset.worked; await call('plan.worked', { id, occ, worked: on }); if (on) toast('ti-check', 'Logged. It won’t roll over.'); refresh(); };
    const t = $('[data-dotoday]', r); if (t) t.onclick = async e => { e.stopPropagation(); await call('plan.set', { id, occ, day: todayIso() }); toast('ti-calendar-event', 'Planned for today'); refresh(); };
    r.onclick = () => openTask(id, occ);
  });
}
function bindSteps(root = document) {
  $$('.srow[data-sid], .wst[data-sid]', root).forEach(t => {
    const ck = $('.cb, .ck', t); ck.onclick = async e => { e.stopPropagation(); t.classList.add('done'); if (t.classList.contains('srow')) burst(t);
      await call('task.step', { id: t.dataset.id, occ: t.dataset.occ || null, step_id: t.dataset.sid, done: true });
      toast('ti-list-check', 'Step done', async () => { await call('task.step', { id: t.dataset.id, occ: t.dataset.occ || null, step_id: t.dataset.sid, done: false }); refresh(); }); setTimeout(refresh, 450); };
    t.onclick = () => openTask(t.dataset.id, t.dataset.occ || null);
  });
}
function bindTasks(root = document) {
  bindSteps(root);
  $$('.task[data-id]', root).forEach(t => {
    $('.cb', t).onclick = async e => { e.stopPropagation(); const done = !t.classList.contains('done'); t.classList.toggle('done', done); if (done) burst(t);
      await call('task.complete', { id: t.dataset.id, occ: t.dataset.occ || null, done }); setTimeout(refresh, done ? 450 : 0); };
    t.onclick = () => openTask(t.dataset.id, t.dataset.occ || null);
  });
}
function burst(t) { const cb = $('.cb', t).getBoundingClientRect(), tb = t.getBoundingClientRect(); if (S.reduce) return;
  for (let i = 0; i < 10; i++) { const b = document.createElement('span'); b.className = 'burst'; b.style.left = (cb.left - tb.left + 8) + 'px'; b.style.background = i % 2 ? 'var(--gold)' : 'var(--ac)'; t.appendChild(b);
    const a = i / 10 * 6.28; b.animate([{ transform: 'translate(0,-50%) scale(1)', opacity: 1 }, { transform: `translate(${Math.cos(a) * 30}px,${Math.sin(a) * 30 - 3}px) scale(.2)`, opacity: 0 }], { duration: 600, easing: 'cubic-bezier(.2,.8,.2,1)' }).onfinish = () => b.remove(); } }
function dial(p) { const R = 38, C = 2 * Math.PI * R; return `<svg width="96" height="96" viewBox="0 0 96 96"><defs><linearGradient id="dg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--ac2)"/><stop offset="1" stop-color="var(--ac)"/></linearGradient></defs>
<circle cx="48" cy="48" r="${R}" fill="none" stroke="var(--line2)" stroke-width="7"/>
<circle cx="48" cy="48" r="${R}" fill="none" stroke="url(#dg)" stroke-width="7" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - p / 100)}" transform="rotate(-90 48 48)" style="transition:stroke-dashoffset .8s cubic-bezier(.3,1.3,.5,1);filter:drop-shadow(0 0 6px var(--acglow))"/>
${Array.from({ length: 24 }, (_, i) => { const a = i / 24 * 2 * Math.PI - Math.PI / 2; return `<line x1="${48 + 28 * Math.cos(a)}" y1="${48 + 28 * Math.sin(a)}" x2="${48 + (i % 6 ? 30 : 25) * Math.cos(a)}" y2="${48 + (i % 6 ? 30 : 25) * Math.sin(a)}" stroke="var(--dim)" stroke-width="1"/>`; }).join('')}
<circle cx="48" cy="48" r="4" fill="var(--gold)"/></svg>`; }
const empty = (icon, title, body) => `<div class="empty"><i class="ti ${icon}"></i><div class="serif">${title}</div><div>${body}</div></div>`;

// ---------- Outlook meetings (read-only; shown between the tasks) ----------
const mSpan = m => m.minutes >= 60 ? `${Math.floor(m.minutes / 60)} h${m.minutes % 60 ? ` ${m.minutes % 60} m` : ''}` : `${m.minutes} m`;
const mOver = m => { if (m.all_day) return m.end_date < todayIso(); const [h, x] = m.start.split(':').map(Number), e = parseIso(m.date); e.setHours(h, x + m.minutes); return e <= new Date(); };
const mJoin = m => m.online && !mOver(m) ? `<span class="btn sm mjoin" data-mjoin="${esc(m.online)}"><i class="ti ti-video"></i>Join</span>` : '';
// a meeting that became a task on this same day shows as that task, not twice
const mShown = (ms, day) => (ms || []).filter(m => !(m.link?.kind === 'task' && m.link.date === day));
const mSteps = ms => new Set((ms || []).filter(m => m.link?.kind === 'step').map(m => m.link.step_id));
const mOfTask = (ms, id) => (ms || []).find(m => m.link?.kind === 'task' && m.link.id === id);
function meetingRow(m) {
  const l = m.link, meta = [mSpan(m), m.location && esc(m.location), m.organizer && esc(m.organizer), m.tentative && 'not accepted yet'].filter(Boolean);
  return `<div class="mrow ${mOver(m) && (!l || l.done) ? 'past' : ''} ${l?.done ? 'done' : ''}" data-m="${esc(m.id)}">
    ${l ? `<div class="cb" data-mdone title="Done"><i class="ti ti-check"></i></div>` : '<i class="ti ti-calendar-event mic"></i>'}<span class="tm">${fmtTime(m.start)}</span>
    <div class="mb"><div class="nm">${esc(m.subject)}</div><div class="meta">${meta.join('<span>·</span>')}${l ? `<span>·</span><span class="mlk"><i class="ti ti-list-check"></i>${l.kind === 'step' ? 'Step of ' : ''}${esc(l.title)}</span>` : ''}</div>
      ${m.suggest ? `<div class="msug"><i class="ti ti-sparkles"></i><span>Part of <b>${esc(m.suggest.title)}</b>?</span><span class="btn sm" data-myes="${m.suggest.id}">Add as step</span><span class="btn g sm" data-mno>No</span></div>` : ''}</div>${mJoin(m)}</div>`;
}
const meetingCard = m => `<div class="mtc ${mOver(m) ? 'past' : ''} ${m.link?.done ? 'done' : ''}" data-m="${esc(m.id)}" title="${esc(m.subject)}"><span class="t">${m.all_day ? 'All day' : fmtTime(m.start)}</span><span class="n">${esc(m.subject)}</span>${m.link ? '<i class="ti ti-list-check" title="On your tracker"></i>' : m.suggest ? '<i class="ti ti-sparkles" title="Looks related to one of your tasks"></i>' : ''}</div>`;
const allDayChips = ms => ms.length ? `<div class="anytime">${ms.map(m => `<span class="tag mchip" data-m="${esc(m.id)}"><i class="ti ti-calendar-event"></i>${esc(m.subject)}</span>`).join('')}</div>` : '';
function meetingLine(d) {
  if (!d) return ''; const f = d.free;
  return `<div class="mline"><i class="ti ti-calendar-event"></i>${d.count} meeting${d.count === 1 ? '' : 's'}${d.minutes ? ` · ${mSpan(d)}` : ''}${f ? ` · <b>free ${fmtTime(f.start)} to ${fmtTime(f.end)}</b>` : ''}</div>`;
}
async function meetingStep(id, to, always) {
  const m = await call('meeting.link', { id, to, always: !!always });
  toast('ti-list-check', `Added to “${m.link.title}” as a step${always ? ', and each time it repeats' : ''}`, () => call('meeting.unlink', { id }), () => openTask(m.link.id, m.link.occ)); refresh();
}
function bindMeetings(root = document) {
  $$('[data-mjoin]', root).forEach(b => b.onclick = e => { e.stopPropagation(); API.call('app.open_path', { target: b.dataset.mjoin }).catch(() => { }); });
  $$('[data-m]', root).forEach(r => { const id = r.dataset.m; r.onclick = () => meetingModal(id);
    const y = $('[data-myes]', r); if (y) y.onclick = e => { e.stopPropagation(); meetingStep(id, y.dataset.myes); };
    const n = $('[data-mno]', r); if (n) n.onclick = async e => { e.stopPropagation(); await call('meeting.nosuggest', { id }); refresh(); };
    const c = $('[data-mdone]', r); if (c) c.onclick = async e => { e.stopPropagation(); const done = !r.classList.contains('done'); r.classList.toggle('done', done); if (done) burst(r);
      const l = (await call('meeting.get', { id })).link; if (l) await (l.kind === 'step' ? call('task.step', { id: l.id, occ: l.occ, step_id: l.step_id, done }) : call('task.complete', { id: l.id, done })); setTimeout(refresh, done ? 450 : 0); }; });
}
async function meetingModal(id) {
  let m; try { m = await call('meeting.get', { id }); } catch (e) { return refresh(); }
  const l = m.link, day = `${niceDate(m.date)}${m.end_date !== m.date ? ' to ' + niceDate(m.end_date) : ''}`;
  const fact = (ic, t) => t ? `<div class="mf"><i class="ti ${ic}"></i><span>${t}</span></div>` : '';
  layer(`<div class="eyebrow">Outlook meeting</div><div class="serif" style="font-size:30px;line-height:1.12;margin:8px 0 12px;overflow-wrap:anywhere">${esc(m.subject)}</div>
    ${fact('ti-clock', `${esc(day)}${m.all_day ? ' · all day' : ` · ${fmtTime(m.start)} to ${fmtTime(m.end)}`}`)}${fact('ti-map-pin', esc(m.location || ''))}${fact('ti-user', esc(m.organizer || ''))}${m.repeats ? fact('ti-repeat', 'Repeats') : ''}
    <div style="display:flex;gap:8px;margin:14px 0 4px;flex-wrap:wrap">${mJoin(m)}${m.web ? '<span class="btn sm" id="mWeb"><i class="ti ti-external-link"></i>Open in Outlook</span>' : ''}</div>
    ${l ? `<div class="mlinked"><i class="ti ti-list-check"></i><div><small>${l.kind === 'step' ? 'A step of' : 'On your tracker as'}</small><b>${esc(l.title)}</b></div><span class="btn sm" id="mGo">Open</span><span class="btn g sm" id="mUn">Remove</span></div>${m.always === 'step' || m.always === 'task' ? '<div class="hint">Every repeat in the next two weeks is added for you. Removing this one stops that.</div>' : ''}`
      : `${m.repeats ? '<label class="alk" style="margin:12px 0 0"><input type="checkbox" id="mAll"><span>Do this every time the meeting repeats</span></label>' : ''}
      <div class="dchoices"><div class="mpickt"><i class="ti ti-list-check"></i><div><b>Make it a step of a task</b><select class="inp" id="mTo"><option value="">Pick a task…</option>${m.candidates.map(c => `<option value="${c.id}" ${m.suggest?.id === c.id ? 'selected' : ''}>${esc(c.title)}</option>`).join('')}</select></div><button class="btn p" id="mStep" ${m.suggest ? '' : 'disabled'}>Add</button></div>
        <span id="mTask" role="button" tabindex="0"><i class="ti ti-circle-plus"></i><b>Make it its own task</b><small>${esc(niceDate(m.date))}${m.start ? ' at ' + fmtTime(m.start) : ''}. It moves if the meeting moves.</small></span>
        <span id="mHide" role="button" tabindex="0"><i class="ti ti-eye-off"></i><b>Hide it here</b><small>It stays in Outlook. Bring it back in Settings.</small></span></div>`}
    <div style="display:flex;justify-content:flex-end;margin-top:16px"><span class="btn g" id="mNo">Close</span></div>`, 'modal');
  const root = $('#layer .modal'), all = () => !!$('#mAll')?.checked, on = (s, f) => { const x = $(s, root); if (x) { x.onclick = f; x.onkeydown = e => { if (e.key === 'Enter') f(); }; } };
  bindMeetings(root); on('#mNo', closeLayer); on('#mWeb', () => API.call('app.open_path', { target: m.web }).catch(() => { }));
  if ($('#mTo')) $('#mTo').onchange = e => { $('#mStep').disabled = !e.target.value; };
  on('#mStep', async () => { const to = $('#mTo').value; if (!to) return; const a = all(); closeLayer(); await meetingStep(id, to, a); });
  on('#mTask', async () => { const a = all(); closeLayer(); const r = await call('meeting.task', { id, always: a }); toast('ti-circle-check', `“${m.subject}” is on your tracker${a ? ', and each time it repeats' : ''}`, () => call('meeting.unlink', { id }), () => openTask(r.link.id)); refresh(); });
  on('#mHide', async () => { const a = all(); closeLayer(); await call('meeting.hide', { id, always: a }); toast('ti-eye-off', 'Hidden here. It’s still in Outlook.', () => call('meeting.hide', { id, always: a, hidden: false })); refresh(); });
  on('#mGo', () => { closeLayer(); openTask(l.id, l.occ); });
  on('#mUn', async () => { closeLayer(); await call('meeting.unlink', { id }); toast('ti-calendar-event', 'Removed from your tracker. The meeting itself is unchanged.'); refresh(); });
}
// side-by-side columns for things that overlap on the day timeline: [{at, len}] in hours -> adds col and of
function lanes(bs) {
  bs.sort((a, b) => a.at - b.at || b.len - a.len); let group = [], end = -1;
  const close = () => { const of = Math.max(0, ...group.map(b => b.col)) + 1; group.forEach(b => { b.of = of; }); group = []; };
  for (const b of bs) { if (b.at >= end) { close(); end = -1; } const used = new Set(group.filter(x => x.at + x.len > b.at).map(x => x.col)); b.col = 0; while (used.has(b.col)) b.col++; group.push(b); end = Math.max(end, b.at + b.len); }
  close(); return bs;
}

// ---------- capture (shared by Today + Brain) ----------
function captureBox(id, placeholder) {
  return `<div id="${id}Wrap"><div class="capture glass"><i class="ti ti-sparkles sp"></i><input id="${id}" placeholder="${esc(placeholder)}" autocomplete="off" spellcheck="false"><span class="kbd">Enter</span></div>
  <div class="parse" id="${id}Parse"><span class="hint">Type naturally. Dates, times, repeats and categories are understood instantly, right on your PC.</span></div></div>`;
}
function bindCapture(id, onSubmit, opts = {}) {
  // opts.split: Brain inbox mode. A list ("a, b, c" or pasted lines) previews as separate items,
  // with a one-click switch between "split" and "keep as one". The choice goes to onSubmit(v, split).
  const inp = $('#' + id); if (!inp) return; let tm, seq = 0, choice = null, pasted = false;
  const box = () => $('#' + id + 'Parse');
  const hintIdle = '<span class="hint">Type naturally. Dates, times, repeats and categories are understood instantly, right on your PC.</span>';
  const render = async () => { const my = ++seq; const v = inp.value.trim();
    if (!v) { choice = null; pasted = false; box().innerHTML = opts.split ? '<span class="hint">Dump several at once: separate them with commas, or paste a list.</span>' : hintIdle; return; }
    if (opts.split) {
      const sp = await API.call('inbox.split', { text: v }).catch(() => null); if (my !== seq) return;
      if (sp && sp.pieces.length > 1) {
        const on = choice ?? (pasted || sp.split);
        box().innerHTML = on
          ? sp.pieces.map(t => `<span class="pc"><i class="ti ti-point-filled"></i>${esc(t)}</span>`).join('') + `<span class="hint">Enter adds ${sp.pieces.length} separate items</span><span class="splt" data-sp="0"><i class="ti ti-arrows-join"></i>Keep as one</span>`
          : `<span class="pc"><i class="ti ti-point-filled"></i>${esc(v.length > 70 ? v.slice(0, 70) + '…' : v)}</span><span class="hint">Enter adds 1 item</span><span class="splt" data-sp="1"><i class="ti ti-arrows-split"></i>Split into ${sp.pieces.length}</span>`;
        $('.splt', box()).onmousedown = e => { e.preventDefault(); choice = e.currentTarget.dataset.sp === '1'; render(); };
        return;
      }
    }
    const p = await API.call('parse', { text: v }).catch(() => null); if (!p || my !== seq) return;
    box().innerHTML = (p.chips || []).map(c => `<span class="pc ${c.kind === 'category' || c.kind === 'remind' ? 'g' : ''}"><i class="ti ${c.icon}"></i>${esc(c.label)}</span>`).join('') + `<span class="hint">Enter to add “${esc(p.title)}”</span>`; };
  inp.oninput = () => { clearTimeout(tm); tm = setTimeout(render, 120); };
  if (opts.split) inp.onpaste = e => { const t = e.clipboardData?.getData('text') || '';
    if (/\n/.test(t.trim())) { e.preventDefault(); const lines = t.split(/\r?\n/).map(x => x.replace(/^[\s\-•*·–]+/, '').trim()).filter(Boolean);
      inp.setRangeText(lines.join('; '), inp.selectionStart, inp.selectionEnd, 'end'); pasted = true; inp.oninput(); } };
  inp.onkeydown = async e => { if (e.key === 'Enter' && inp.value.trim()) { const v = inp.value.trim(); const sp = choice ?? (pasted ? true : null);
      inp.value = ''; choice = null; pasted = false; inp.oninput(); await onSubmit(v, sp); }
    if (e.key === 'Escape') { inp.value = ''; choice = null; pasted = false; inp.oninput(); inp.blur(); } };
}

// =====================================================================
// VIEWS
// =====================================================================
const V = {};

V.today = async () => {
  const [d, sug, habits, recap, inbox] = await Promise.all([call('today', {}), call('suggestions', {}).catch(() => []), call('habits.list', {}).catch(() => []), recapCard(), call('inbox.list', {}).catch(() => [])]);
  $('#cToday').textContent = d.left || ''; S._sug = sug;
  const groups = [['Morning', o => o.time && o.time < '12:00'], ['Afternoon', o => o.time && o.time >= '12:00' && o.time < '17:00'], ['Evening', o => o.time && o.time >= '17:00'], ['Anytime', o => !o.time]];
  let list = '';
  const meets = mShown(d.meetings, d.date), allDay = meets.filter(m => m.all_day), inMeet = mSteps(meets);
  const rows = [...d.items.map(o => ({ time: o.time, html: taskRow(o, mOfTask(d.meetings, o.id)) })), ...meets.filter(m => !m.all_day).map(m => ({ time: m.start, html: meetingRow(m) }))].sort((a, b) => (a.time || '99').localeCompare(b.time || '99'));
  for (const [g, f] of groups) { const its = rows.filter(f); if (its.length) list += `<div class="grp">${g}</div>` + its.map(r => r.html).join(''); }
  list = allDayChips(allDay) + list;
  // flexible steps: only the next one per task (the rest are "anytime before due"); firm-dated ones always show
  const nextOnly = [], seenT = {}; for (const x of d.steps || []) { if (inMeet.has(x.step_id)) continue; const k = x.id + '|' + (x.occ || ''); if (x.firm) { nextOnly.push(x); continue; } if (seenT[k]) { seenT[k]._more = (seenT[k]._more || 0) + 1; continue; } seenT[k] = x; nextOnly.push(x); }
  if (nextOnly.length) list = `<div class="grp">Next steps</div>` + nextOnly.map(stepAgendaRow).join('') + list;
  if (d.spans?.length) list = `<div class="grp">Working on this week</div>` + d.spans.map(spanCard).join('') + list;
  if (d.work?.length) list = `<div class="grp">Planned work for today</div>` + d.work.map(c => workRow(c, 'plan')).join('') + list;
  if (d.rolled?.length) list = `<div class="grp" style="color:#F5B86B">Rolled over · pick it back up</div>` + d.rolled.map(c => workRow(c, 'rolled')).join('') + list;
  if (d.past_due?.length) list = `<div class="grp" style="color:#ff9a8a">Past due · firm deadlines</div>` + d.past_due.map(c => workRow(c, 'late')).join('') + list;
  if (!d.items.length && !d.steps?.length && !d.work?.length && !d.rolled?.length && !d.past_due?.length && !d.spans?.length && !meets.length) list = empty('ti-sun-high', 'A clear day.', 'Capture something above, or pull a card in from the Week board.');
  const dt = parseIso(d.date);
  const sugHtml = sug.length ? sug.map((s, i) => `<div class="glass card ins" ${i ? '' : 'id="insight"'}>
      <div class="ct" style="color:var(--gold)"><i class="ti ti-brain" style="color:var(--gold)"></i>Learned from you</div>
      <div class="serif" style="font-size:23px;line-height:1.2">${esc(s.title)}</div>
      <div style="font-size:12.5px;color:var(--mut);margin:8px 0 14px">${esc(s.body)}${s.basis ? ' ' + esc(s.basis) + '.' : ''} Stays on this PC.</div>
      ${s.action ? `<div style="display:flex;gap:8px"><span class="btn p" data-sug="${i}"><i class="ti ti-wand"></i>Do it</span><span class="btn g" data-dis="${i}">Not now</span></div>` : ''}</div>`).join('')
    : `<div class="glass card ins" id="insight"><div class="ct" style="color:var(--gold)"><i class="ti ti-brain" style="color:var(--gold)"></i>Learned from you</div>
      <div class="serif" style="font-size:22px;line-height:1.25">Your second brain is learning.</div>
      <div style="font-size:12.5px;color:var(--mut);margin-top:8px;line-height:1.5">As you finish things, ToDo It learns your best hours and days and starts suggesting better times. It only uses your own history, and it never leaves this PC.</div></div>`;
  const todayIdx = (new Date().getDay() + 6) % 7;
  const habHtml = habits.length ? habits.slice(0, 4).map(h => `<div class="habit" data-h="${h.id}"><span style="font-size:13.5px">${esc(h.name)}</span><div class="hd">${h.week.map((v, i) => `<span class="${v ? 'on' : ''} ${i === todayIdx ? 'td' : ''}" ${i === todayIdx ? 'data-tog="1" title="Mark today"' : ''}></span>`).join('')}</div><span style="font-family:'JetBrains Mono';font-size:11.5px;color:var(--gold);width:30px;text-align:right">${h.streak}d</span></div>`).join('')
    : `<div style="font-size:12.5px;color:var(--mut)">No habits yet. <span style="color:var(--ac);cursor:pointer" data-go="habits">Start one</span></div>`;
  return `
<div style="display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:26px;align-items:end">
  <div><div class="eyebrow">${DOW[(dt.getDay() + 6) % 7]} · ${MONTHS[dt.getMonth()]} ${dt.getDate()}</div>
    <div class="h1" style="margin-top:10px">${esc(d.greeting)}.<br>${d.items.length ? (d.left ? `<em>${d.left} ${d.left === 1 ? 'thing' : 'things'}</em> left today.` : `<em>All done</em> for today.`) : `<em>Nothing</em> planned yet.`}</div>
    <div class="sub">${esc(d.pace_text || '')}</div>${meetingLine(d.meeting_day)}</div>
  <div class="glass card" style="display:flex;align-items:center;gap:18px" id="dial">${dial(d.pct)}
    <div><div class="eyebrow" style="color:var(--mut)">Today</div><div class="serif" style="font-size:34px">${d.pct}%</div><div style="font-size:12px;color:var(--mut)">${d.done} of ${d.items.length} complete</div></div></div>
</div>
<div style="margin-top:22px">${captureBox('cap', 'Capture anything…  “call Sam tomorrow 3pm”  “renew passport”  “compliance rpt: get sign-off”')}</div>
<label class="alk"><input type="checkbox" id="autoLink" ${S.autolink === false ? '' : 'checked'}><span>When something clearly belongs to a task on your tracker, add it there as a step</span></label>
${inbox.length ? `<div class="glass card inbc" id="inbox"><div class="ct"><i class="ti ti-inbox"></i>Not planned yet<span class="cnt2">${inbox.length}</span><span class="r" style="color:var(--dim);cursor:default">No day given · pick one or accept the suggestion</span></div>${inboxRows(inbox)}</div>` : ''}
<div style="display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:22px;margin-top:6px;align-items:start">
  <div class="glass card" style="padding-top:8px" id="focus">${list}</div>
  <div style="display:flex;flex-direction:column;gap:16px">${recap}${sugHtml}
    <div class="glass card" id="habitsCard"><div class="ct"><i class="ti ti-flame"></i>Habits<span class="r" data-go="habits">All habits</span></div>${habHtml}</div></div>
</div>`;
};
V.today.wire = (root) => {
  bindTasks(root); bindWork(root); bindMeetings(root);
  bindCapture('cap', async (v, split) => { const r = await call('capture', split == null ? { text: v } : { text: v, split }); refresh();
    r.linked.forEach(linkedToast);
    for (const o of r.tasks) { const m = o.match;
      if (m) toast('ti-git-merge', `Added “${o.title}” for ${niceDate(o.date)}. Is it a step of “${m.title}”?`, () => call('task.delete', { id: o.id }),
        async () => { const x = await call('task.make_step', { id: o.id, to: m.id, text: m.step }); linkedToast(x); refresh(); }, 'Add as step', true);
      else toast('ti-circle-check', `Added “${o.title}” · ${o.date === todayIso() ? 'today' : niceDate(o.date)}${o.time ? ' ' + fmtTime(o.time) : ''}`, () => call('task.delete', { id: o.id })); }
    if (r.inbox.length) toast('ti-inbox', r.inbox.length === 1 ? `“${r.inbox[0].title}” is waiting under Not planned yet` : `${r.inbox.length} things are waiting under Not planned yet`); }, { split: true });
  wireInbox(root);
  $$('[data-sug]').forEach(b => b.onclick = async () => { const s = S._sug[+b.dataset.sug]; await call(s.action.method, s.action.payload); toast('ti-wand', 'Done. I’ll learn from how it goes.'); refresh(); });
  $$('[data-dis]').forEach(b => b.onclick = () => b.closest('.card').remove());
  $$('[data-tog]').forEach(s => s.onclick = async () => { await call('habits.toggle', { id: s.closest('[data-h]').dataset.h }); refresh(); });
};

V.week = async () => {
  const w = await call('week', { start: S.weekStart }); S._wk = w;
  const s = parseIso(w.start), e = addDays(s, 6), tIso = todayIso(), sun = iso(e);
  const dueCard = o => `<div class="wc ${o.done ? 'done' : ''}" draggable="true" data-id="${o.id}" data-occ="${o.occ || ''}" data-kind="${o.kind}" data-win="${o.lead_days != null ? 1 : ''}"><span class="l" style="background:${catColor(o.category)}"></span><div class="n">${lockTag(o.kind)}${esc(o.title)}</div><div class="s"><b class="due">Due</b>${o.recurring ? '<i class="ti ti-repeat"></i>' : ''}${o.time ? fmtTime(o.time) + ' · ' : ''}${esc(o.category)}${o.done ? ' · done' : ''}</div></div>`;
  const workCard = c => `<div class="wc work ${c.done ? 'done' : ''} ${c.worked ? 'worked' : ''}" draggable="true" data-plan="1" data-id="${c.id}" data-occ="${c.occ || ''}"><span class="l" style="background:${catColor(c.category)}"></span>
    <div class="n">${lockTag(c.kind)}${esc(c.title)}</div><div class="s"><i class="ti ti-hammer"></i>${c.done ? 'Finished' : c.worked ? 'Worked on' : 'Work on'}${c.due ? ' · due ' + esc(shortDate(c.due)) : ''}${c.steps_total ? ` · ${c.steps_done}/${c.steps_total}` : ''}</div>
    ${c.done ? '' : `<span class="wk-ck ${c.worked ? 'on' : ''}" data-worked="${c.worked ? 1 : ''}" title="${c.worked ? 'Worked on (click to undo)' : 'Mark as worked on, so it won’t roll over'}"><i class="ti ti-check"></i></span>`}</div>`;
  const nextSteps = list => { const out = [], seen = {}; for (const x of list || []) { const k = x.id + '|' + (x.occ || ''); if (x.firm) { out.push(x); continue; } if (seen[k]) { seen[k]._more = (seen[k]._more || 0) + 1; continue; } seen[k] = x; out.push(x); } return out; };
  const stepCard = x => `<div class="wst ${x.late && x.firm ? 'late' : ''}" draggable="true" data-id="${x.id}" data-occ="${x.occ || ''}" data-sid="${esc(x.step_id)}"><span class="ck" title="Step done"><i class="ti ti-check"></i></span><div style="min-width:0"><div class="n">${x.firm ? '<i class="ti ti-lock lkk"></i>' : ''}${esc(x.text)}</div><div class="s">${esc(x.title)} · ${x.n}/${x.of}${x._more ? ` · +${x._more} more` : ''}</div></div></div>`;
  const dayOpts = c => w.days.map(d => { const past = d.date < tIso; const after = c.due && d.date > c.due;
    return `<option value="${d.date}" ${past ? 'disabled' : ''}>${d.label[0] + d.label.slice(1).toLowerCase()} ${d.num}${d.date === tIso ? ' (today)' : ''}${after && !past ? ' · after due' : ''}</option>`; }).join('') + `<option value="next">Next week</option>`;
  const upCard = c => `<div class="uc ${c.overdue ? 'od' : ''} ${c.rolled_from ? 'rl' : ''}" draggable="true" data-plan="1" data-id="${c.id}" data-occ="${c.occ || ''}">
    <div class="ut"><span class="dot" style="background:${catColor(c.category)}"></span><b>${esc(c.title)}</b>${lockTag(c.kind)}</div>
    <div class="um">${c.due ? `${c.overdue ? '<span class="red">Past due</span>' : 'Due'} ${esc(shortDate(c.due))}${c.days_left > 0 ? ` · ${c.days_left}d left` : c.days_left === 0 ? ' · today' : ''}` : 'No due date'}${c.recurring ? ' · <i class="ti ti-repeat"></i>' : ''}</div>
    ${c.rolled_from ? `<div class="um amb2"><i class="ti ti-arrow-forward-up"></i>Rolled over from ${esc(shortDate(c.rolled_from))}${c.rolled > 0 ? ` · ${c.rolled + 1}× now` : ''}</div>` : ''}
    ${c.steps_total ? `<div class="um"><i class="ti ti-list-check"></i>${c.steps_done}/${c.steps_total}${c.next_step ? ' · next: ' + esc(c.next_step) : ''}</div>` : ''}
    <select class="inp daysel" data-pick title="Pick the day to work on it"><option value="">Work on…</option>${dayOpts(c)}</select></div>`;
  const groups = [['Needs attention', c => c.overdue || c.rolled_from], ['Due this week', c => c.due && c.due <= sun], ['Coming up', c => c.due], ['No due date', () => true]];
  let left = [...w.ready], tray = '';
  for (const [g, f] of groups) { const its = left.filter(f); left = left.filter(c => !its.includes(c)); if (its.length) tray += `<div class="ug"><div class="ugh">${g} <span>${its.length}</span></div><div class="ugc">${its.map(upCard).join('')}</div></div>`; }
  const range = s.getMonth() === e.getMonth() ? `${MONTHS[s.getMonth()]} ${s.getDate()} – ${e.getDate()}` : `${MONTHS[s.getMonth()].slice(0, 3)} ${s.getDate()} – ${MONTHS[e.getMonth()].slice(0, 3)} ${e.getDate()}`;
  const thisWeek = S.weekStart === iso(mondayOf(new Date())); const past = sun < tIso;
  return `<div class="vh"><div><div class="eyebrow">${range}</div><div class="h1 s">${thisWeek ? 'This <em>week</em>' : `Week of <em>${MONTHS[s.getMonth()].slice(0, 3)} ${s.getDate()}</em>`}</div></div>
  <div style="display:flex;gap:10px;align-items:center">
  <span class="btn" data-wk="-7" title="Previous week"><i class="ti ti-chevron-left"></i></span><span class="btn" data-wk="0">This week</span><span class="btn" data-wk="7" title="Next week"><i class="ti ti-chevron-right"></i></span></div></div>
${past ? '' : `<div class="glass upn" id="pend" data-date=""><div class="uph"><i class="ti ti-stack-2" style="color:var(--gold);font-size:20px"></i><div><b>Up next</b> · ${w.ready.length ? `${w.ready.length} to plan` : 'all planned'}<div class="uhs">Anything whose start date has arrived waits here. Drag it onto a day or pick one. If the day passes and you didn’t work on it, it comes back here.</div></div>
  ${w.ready.length ? '<span class="btn p" id="autoPlan" style="margin-left:auto"><i class="ti ti-wand"></i>Plan my week</span>' : ''}</div>
  ${tray ? `<div class="upb">${tray}</div>` : '<div class="uhs" style="padding:4px 2px 2px">Nothing waiting. Drag a planned card back here to unplan it.</div>'}</div>`}
<div class="wk" id="wk">${w.days.map(d => `<div class="col glass ${d.is_today ? 'today' : ''} ${d.date < tIso ? 'pastd' : ''}" data-date="${d.date}"><div class="ch"><b>${d.label}</b><span>${d.num}</span></div>${mShown(d.meetings, d.date).map(meetingCard).join('')}${(d.spans || []).map(spanCard).join('')}${(d.work || []).map(workCard).join('')}${nextSteps((d.steps || []).filter(x => !mSteps(d.meetings).has(x.step_id))).map(stepCard).join('')}${d.items.map(dueCard).join('')}<div class="add" data-add="${d.date}"><i class="ti ti-plus"></i>Add</div></div>`).join('')}</div>`;
};
const spanCard = s => `<div class="spc ${s.done ? 'done' : ''} ${s.first ? 'first' : ''}" data-span="${s.id}" data-occ="${s.occ || ''}" style="--cc:${catColor(s.category)}" title="One task across these days"><i class="ti ti-arrows-right"></i><span class="n">${esc(s.title)}</span><small>${s.done ? 'Done' : 'due ' + esc(shortDate(s.due))}</small></div>`;
document.addEventListener('click', e => { const c = e.target.closest('.spc[data-span]'); if (c && !e.defaultPrevented) openTask(c.dataset.span, c.dataset.occ || null); });
V.week.wire = () => {
  bindSteps(); bindMeetings();
  const w = S._wk, sun = iso(addDays(parseIso(w.start), 6));
  $$('[data-wk]').forEach(b => b.onclick = () => { const n = +b.dataset.wk; S.weekStart = n ? iso(addDays(parseIso(S.weekStart), n)) : iso(mondayOf(new Date())); go('week'); });
  const planTo = async (id, occ, day, prev) => { await call('plan.set', { id, occ, day });
    toast('ti-calendar-event', day ? `Planned: ${niceDate(day)}` : 'Back in Up next', async () => { await call('plan.set', { id, occ, day: prev || null }); refresh(); }); refresh(); };
  let drag = null;
  $$('#view [draggable="true"]').forEach(c => { if (c.classList.contains('st')) return;
    c.ondragstart = e => { drag = c; c.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.stopPropagation(); }; c.ondragend = () => { c.classList.remove('dragging'); $$('.over').forEach(x => x.classList.remove('over')); };
    if (!c.classList.contains('wst')) c.onclick = e => { if (e.target.closest('select,[data-worked]')) return; openTask(c.dataset.id, c.dataset.occ || null); }; });
  $$('.col,#pend').forEach(col => { col.ondragover = e => { if (!drag) return; e.preventDefault(); col.classList.add('over'); }; col.ondragleave = e => { if (!col.contains(e.relatedTarget)) col.classList.remove('over'); };
    col.ondrop = async e => { e.preventDefault(); col.classList.remove('over'); const d = drag; drag = null; if (!d) return; const to = col.dataset.date || null;
      const id = d.dataset.id, occ = d.dataset.occ || null;
      if (d.classList.contains('wst')) { if (!to) return; await call('task.step', { id, occ, step_id: d.dataset.sid, plan: to }); toast('ti-list-check', `Step planned ${niceDate(to)}`); return refresh(); }
      const fromCol = d.closest('.col')?.dataset.date || null;
      if (d.dataset.plan || d.dataset.kind === 'firm' || d.dataset.win) { if (to === fromCol && d.dataset.plan) return; return planTo(id, occ, to, d.dataset.plan ? fromCol : null); }
      if (to === fromCol) return; // a flexible item with no start window: moving it moves its date
      const o = await call('task.move', { id, occ, to }); toast('ti-arrows-move', `Moved to ${to ? niceDate(to) : 'Up next'}`, () => call('task.move', { id, occ: o.occ || to, to: fromCol })); refresh(); }; });
  $$('[data-pick]').forEach(sel => sel.onchange = () => { const c = sel.closest('[data-id]'); let v = sel.value; if (!v) return;
    if (v === 'next') v = iso(addDays(parseIso(sun), 1)); planTo(c.dataset.id, c.dataset.occ || null, v, null); });
  $$('.wc [data-worked]').forEach(b => b.onclick = async e => { e.stopPropagation(); const c = b.closest('[data-id]'); const on = !b.dataset.worked;
    await call('plan.worked', { id: c.dataset.id, occ: c.dataset.occ || null, worked: on }); if (on) toast('ti-check', 'Logged. It won’t roll over.'); refresh(); });
  const ap = $('#autoPlan'); if (ap) ap.onclick = async () => { const r = await call('plan.auto', { start: w.start }); toast('ti-wand', `Planned ${r.planned} across the week, most urgent first`); refresh(); };
  $$('[data-add]').forEach(a => a.onclick = () => { const date = a.dataset.add; a.outerHTML = `<input class="inp" data-new="${date}" placeholder="New task…" style="font-size:12.5px">`; const i = $(`[data-new="${date}"]`); i.focus();
    i.onkeydown = async e => { if (e.key === 'Escape') refresh(); if (e.key === 'Enter' && i.value.trim()) { const p = await call('parse', { text: i.value.trim() }); await call('task.create', { title: p.title, date: p.date && p.date !== todayIso() ? p.date : date, time: p.time, rule: p.rule, category: p.category }); refresh(); } };
    i.onblur = () => setTimeout(() => { if (document.activeElement !== i && !i.value) refresh(); }, 150); });
};

V.cal = async () => {
  const [m, day] = await Promise.all([call('month', { year: S.calY, month: S.calM }), call('day', { date: S.calSel })]);
  const cells = m.weeks.flat().map(c => { const ms = mShown(c.meetings, c.date), n = c.items.length + ms.length, shown = c.items.slice(0, 3), mm = ms.slice(0, 3 - shown.length); return `<div class="cd ${c.in_month ? '' : 'o'} ${c.is_today ? 't' : ''} ${c.date === S.calSel ? 'sel' : ''}" data-day="${c.date}"><div class="n">${c.num}</div>${shown.map(o => `<div class="ev ${o.done ? 'done' : ''}" style="background:color-mix(in srgb,${catColor(o.category)} 18%,transparent);color:${catColor(o.category)}">${esc(o.title)}</div>`).join('')}${mm.map(m => `<div class="ev evm">${m.start ? `<b>${fmtTime(m.start).replace(':00', '').replace(' ', '').toLowerCase()}</b> ` : ''}${esc(m.subject)}</div>`).join('')}${n > 3 ? `<div class="more">+${n - 3} more</div>` : ''}</div>`; }).join('');
  const sel = parseIso(S.calSel); const timed = day.items.filter(o => o.time), anytime = day.items.filter(o => !o.time);
  const H0 = 6, now = new Date(), nowH = now.getHours() + now.getMinutes() / 60;
  const hrs = t => { const [h, mm] = t.split(':').map(Number); return h + mm / 60; }, dm = mShown(day.meetings, S.calSel);
  const bs = lanes([...timed.map(o => { const mt = mOfTask(day.meetings, o.id); return { at: hrs(o.time), len: Math.max(mt ? mt.minutes / 60 : 0, .9), o }; }), ...dm.filter(m => !m.all_day).map(m => ({ at: hrs(m.start), len: Math.max(m.minutes / 60, .45), m }))]);
  const pos = b => `top:${(b.at - H0) * 56 + 6}px;height:${b.len * 56 - 3}px;left:calc(64px + (100% - 74px) * ${b.col / b.of});width:calc((100% - 74px) * ${1 / b.of} - 3px);right:auto`;
  const blocks = bs.map(b => { const { o, m } = b; if (m) return `<div class="blk blkm ${mOver(m) ? 'past' : ''} ${b.len < .8 ? 'tiny' : ''}" data-m="${esc(m.id)}" title="${esc(m.subject)}" style="${pos(b)}"><b>${esc(m.subject)}</b><div>${fmtTime(m.start)}${m.location ? ' · ' + esc(m.location) : ''}</div></div>`;
    return `<div class="blk ${o.done ? 'done' : ''}" data-id="${o.id}" data-occ="${o.occ || ''}" style="${pos(b)};background:color-mix(in srgb,${catColor(o.category)} 16%,transparent);border-color:${catColor(o.category)}"><b style="font-weight:500">${esc(o.title)}</b><div style="font-size:11px;color:var(--mut)">${fmtTime(o.time)}</div></div>`; }).join('');
  return `<div class="vh"><div><div class="eyebrow">${m.year}</div><div class="h1 s"><em>${MONTHS[m.month - 1]}</em></div></div>
  <div style="display:flex;gap:8px"><span class="btn" data-cm="-1" title="Previous month"><i class="ti ti-chevron-left"></i></span><span class="btn" data-cm="0">Today</span><span class="btn" data-cm="1" title="Next month"><i class="ti ti-chevron-right"></i></span></div></div>
<div style="display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:20px">
<div><div class="cal" style="margin-bottom:6px">${['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map(x => `<div style="font-size:10.5px;letter-spacing:1.8px;color:var(--dim);padding:0 10px">${x}</div>`).join('')}</div><div class="cal">${cells}</div></div>
<div class="glass card"><div class="ct"><i class="ti ti-clock"></i>${DOW[(sel.getDay() + 6) % 7]} ${sel.getDate()}<span class="r" id="calAdd">+ Add</span></div>
  ${allDayChips(dm.filter(m => m.all_day))}${anytime.length ? `<div class="anytime">${anytime.map(o => `<span class="tag" style="margin:0;cursor:pointer" data-id="${o.id}" data-occ="${o.occ || ''}"><b style="background:${catColor(o.category)}"></b>${esc(o.title)}</span>`).join('')}</div>` : ''}
  <div class="tl" id="tl"><div style="position:relative">${Array.from({ length: 18 }, (_, i) => `<div class="hr"><span style="width:44px">${(i + H0) % 12 || 12} ${i + H0 < 12 ? 'AM' : 'PM'}</span></div>`).join('')}
  ${blocks}${S.calSel === todayIso() && nowH >= H0 ? `<div class="now" style="top:${(nowH - H0) * 56}px"></div>` : ''}</div></div></div></div>`;
};
V.cal.wire = () => {
  $$('[data-cm]').forEach(b => b.onclick = () => { const n = +b.dataset.cm; if (!n) { const t = new Date(); S.calY = t.getFullYear(); S.calM = t.getMonth() + 1; S.calSel = todayIso(); } else { S.calM += n; if (S.calM < 1) { S.calM = 12; S.calY--; } if (S.calM > 12) { S.calM = 1; S.calY++; } } go('cal'); });
  $$('[data-day]').forEach(c => { c.onclick = () => { S.calSel = c.dataset.day; refresh(); }; c.ondblclick = () => newTaskModal(c.dataset.day); });
  $$('.blk[data-id], .anytime [data-id]').forEach(b => b.onclick = () => openTask(b.dataset.id, b.dataset.occ || null));
  $('#calAdd').onclick = () => newTaskModal(S.calSel); bindMeetings();
  const tl = $('#tl'); if (tl && !tl.dataset.s) { tl.scrollTop = Math.max(0, (Math.min(new Date().getHours(), 20) - 8) * 56); }
};

// ---------- notes ----------
const PAPERS = { Cream: '#FBF3D5', Mint: '#DDF3E6', Sky: '#DCEBFA', Blush: '#F8E1E1', Linen: '#F4EFE6' };
const STICKY = ['#FBE38E', '#A8E6CF', '#FFC2B4', '#C9DBFF'];
V.notes = async () => {
  const d = await call('notes.list', {});
  if (!S.nb || !d.notebooks.find(n => n.id === S.nb)) { S.nb = d.notebooks[0]?.id || null; S.page = 0; }
  S.pages = S.nb ? await call('notes.pages', { notebook_id: S.nb }) : [];
  if (S.page >= S.pages.length) S.page = Math.max(0, S.pages.length - 1);
  S._stickies = d.stickies;
  const nbName = d.notebooks.find(n => n.id === S.nb)?.name || '';
  const cur = S.pages[S.page]; const paper = cur?.paper && PAPERS[cur.paper] ? cur.paper : 'Cream';
  return `<div class="vh"><div><div class="eyebrow">Notebook · ${esc(nbName)}</div><div class="h1 s">Your <em>notes</em></div></div>
  <div style="display:flex;gap:8px;align-items:center"><span style="font-size:12px;color:var(--mut);margin-right:4px">Paper</span>${Object.entries(PAPERS).map(([k, v]) => `<span class="pp" data-p="${k}" title="${k}" style="width:24px;height:24px;border-radius:50%;background:${v};cursor:pointer;border:2px solid ${k === paper ? 'var(--gold)' : 'transparent'};box-shadow:0 2px 6px rgba(0,0,0,.3)"></span>`).join('')}
  <span class="btn p" id="newPage" style="margin-left:10px"><i class="ti ti-plus"></i>New page</span></div></div>
<div class="nb"><div class="glass card" style="padding:12px;overflow:auto">
  ${d.notebooks.map(n => `<div class="nbi ${n.id === S.nb ? 'on' : ''}" data-nb="${n.id}"><span class="sw" style="background:${n.color || '#FBF3D5'}"></span>${esc(n.name)}<span style="margin-left:auto;font-size:11px;color:var(--dim)">${n.count}</span></div>`).join('')}
  <div class="nbi" id="newNb"><i class="ti ti-plus" style="font-size:16px"></i>New notebook</div>
  <div style="border-top:1px solid var(--line);margin:12px 4px;padding-top:12px;font-size:11.5px;color:var(--dim);line-height:1.6"><i class="ti ti-hand-finger" style="color:var(--gold)"></i> Lift the curled corner to turn the page, or press <span class="kbd">Ctrl →</span>. Click any line to write. <span class="kbd">Enter</span> adds a line.</div></div>
 <div class="desk" id="desk"><div>
   <div class="pad" id="pad" style="--paper:${PAPERS[paper]}"><div class="stackshadow"></div><div class="stackshadow b"></div><div class="binding"></div><div id="sheets"></div></div>
   <div class="pgctl"><span class="btn g" id="pgPrev" title="Previous page"><i class="ti ti-arrow-left"></i></span><span id="pgn"></span><span class="btn g" id="pgNext" title="Next page"><i class="ti ti-arrow-right"></i></span><span class="btn g" id="pgDel" title="Delete this page"><i class="ti ti-trash"></i></span></div></div>
  <div class="stickies">${d.stickies.slice(0, 4).map((s, i) => `<div class="sticky" contenteditable="true" spellcheck="false" data-st="${s.id}" style="background:${s.color || STICKY[i % 4]};transform:rotate(${[-4, 3, -2, 2][i % 4]}deg)">${esc(s.text)}</div>`).join('')}
   ${d.stickies.length < 4 ? '<div class="sticky new" id="newSticky"><span><i class="ti ti-plus"></i> Sticky note</span></div>' : ''}</div>
 </div></div>`;
};
function sheetHtml(p, k, top) {
  const lines = (p.lines && p.lines.length ? p.lines : [{ text: '', done: false }]);
  return `<div class="sheet ${top ? 'top' : ''}" data-k="${k}" style="z-index:${20 - k}"><div class="face front"><div class="pt" ${top ? 'contenteditable="true" spellcheck="false"' : ''}>${esc(p.title)}</div>
  <div class="lines">${lines.map((l, i) => `<div class="ln ${l.done ? 'x' : ''}" data-i="${i}"><span class="bx">${l.done ? '✓' : ''}</span><div class="tx" ${top ? 'contenteditable="true" spellcheck="false"' : ''}>${esc(l.text)}</div></div>`).join('')}</div>
  <div class="pnum">${k + 1}</div></div><div class="face back"></div>${top ? '<div class="curl" title="Turn the page"></div>' : ''}</div>`;
}
function drawSheets() {
  const s = $('#sheets'); if (!s) return;
  if (!S.pages.length) { s.innerHTML = `<div class="sheet top"><div class="face front" style="display:grid;place-items:center"><div style="font-family:Caveat;font-size:30px;color:#6b6250;text-align:center">An empty notebook.<br>Press “New page” to start.</div></div></div>`; $('#pgn').textContent = ''; return; }
  let h = ''; for (let k = Math.min(S.page + 1, S.pages.length - 1); k >= S.page; k--) h += sheetHtml(S.pages[k], k, k === S.page);
  s.innerHTML = h; $('#pgn').textContent = `PAGE ${S.page + 1} OF ${S.pages.length}`;
  const top = $(`.sheet[data-k="${S.page}"]`, s); const save = () => savePage(top);
  $('.curl', top).onclick = () => turn(1);
  $('.pt', top).oninput = debounceSave(save); $('.pt', top).onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('.tx', top)?.focus(); } };
  $$('.ln', top).forEach(ln => bindLine(ln, top, save));
}
function bindLine(ln, top, save) {
  const tx = $('.tx', ln);
  $('.bx', ln).onclick = () => { ln.classList.toggle('x'); $('.bx', ln).textContent = ln.classList.contains('x') ? '✓' : ''; save(); };
  tx.oninput = debounceSave(save);
  tx.onkeydown = e => {
    if (e.key === 'Enter') { e.preventDefault(); const lines = $('.lines', top); if (lines.scrollHeight > 290) { toast('ti-notebook', 'This page is full. Turn to a new page.'); return; }
      const n = document.createElement('div'); n.className = 'ln'; n.innerHTML = '<span class="bx"></span><div class="tx" contenteditable="true" spellcheck="false"></div>'; ln.after(n); bindLine(n, top, save); $('.tx', n).focus(); save(); }
    if (e.key === 'Backspace' && !tx.textContent && $('.lines', top).children.length > 1) { e.preventDefault(); const prev = ln.previousElementSibling; ln.remove(); save(); if (prev) { const t = $('.tx', prev); t.focus(); document.getSelection().selectAllChildren(t); document.getSelection().collapseToEnd(); } }
  };
}
const debounceSave = fn => { let t; return () => { clearTimeout(t); t = setTimeout(fn, 500); }; };
async function savePage(top) {
  const p = S.pages[S.page]; if (!p) return;
  p.title = $('.pt', top).textContent.trim(); p.lines = $$('.ln', top).map(l => ({ text: $('.tx', l).textContent, done: l.classList.contains('x') }));
  await call('notes.save_page', { id: p.id, notebook_id: S.nb, title: p.title, lines: p.lines, paper: p.paper });
}
function turn(dir) {
  if (!S.pages.length) return;
  if (dir > 0) { if (S.page >= S.pages.length - 1) { toast('ti-notebook', 'That’s the last page. Press “New page” for another.'); return; }
    const sh = $(`.sheet[data-k="${S.page}"]`); sh.classList.add('flipping'); setTimeout(() => { S.page++; drawSheets(); syncPaper(); }, S.reduce ? 0 : 880); }
  else { if (S.page === 0) return; S.page--; drawSheets(); syncPaper(); const sh = $(`.sheet[data-k="${S.page}"]`); sh.classList.add('unflip'); }
}
function syncPaper() { const p = S.pages[S.page]; const paper = p?.paper && PAPERS[p.paper] ? p.paper : 'Cream'; $('#pad').style.setProperty('--paper', PAPERS[paper]); $$('.pp').forEach(x => x.style.borderColor = x.dataset.p === paper ? 'var(--gold)' : 'transparent'); }
V.notes.wire = () => {
  drawSheets();
  $$('[data-nb]').forEach(n => n.onclick = () => { S.nb = n.dataset.nb; S.page = 0; go('notes'); });
  $('#newNb').onclick = () => promptModal('New notebook', 'Name', 'Recipes', async name => { const nb = await call('notes.save_notebook', { name, color: Object.values(PAPERS)[Math.floor(Math.random() * 5)] }); S.nb = nb.id; S.page = 0; go('notes'); });
  $('#newPage').onclick = async () => { const cur = S.pages[S.page]; await call('notes.save_page', { notebook_id: S.nb, title: '', lines: [{ text: '', done: false }], paper: cur?.paper || 'Cream' }); S.page = 1e6; await refresh(); setTimeout(() => $('.sheet.top .pt')?.focus(), 50); };
  $('#pgPrev').onclick = () => turn(-1); $('#pgNext').onclick = () => turn(1);
  $('#pgDel').onclick = () => { const p = S.pages[S.page]; if (!p) return; confirmModal('Delete this page?', 'Everything written on it will be removed.', 'Delete page', async () => { await call('notes.delete_page', { id: p.id }); refresh(); }); };
  $$('.pp').forEach(x => x.onclick = async () => { const p = S.pages[S.page]; if (!p) return; p.paper = x.dataset.p; syncPaper(); await call('notes.save_page', { id: p.id, notebook_id: S.nb, title: p.title, lines: p.lines, paper: p.paper }); });
  $$('.sticky[data-st]').forEach(s => { s.oninput = debounceSave(() => call('stickies.save', { id: s.dataset.st, text: s.innerText, color: s.style.background })); });
  const ns = $('#newSticky'); if (ns) ns.onclick = async () => { await call('stickies.save', { text: '', color: STICKY[S._stickies.length % 4] }); await refresh(); const all = $$('.sticky[data-st]'); all[all.length - 1]?.focus(); };
};

// ---------- brain inbox ----------
// Things captured without a day wait on Today under "Not planned yet" (this used to be its own Brain inbox page).
V.brain = async () => { setTimeout(() => go('today'), 0); return ''; };
function inboxRows(items) {
  return items.map(t => `${linkHint(t)}<div class="task" data-iid="${t.id}"><i class="ti ti-point-filled" style="color:${catColor(t.category)}"></i><div style="min-width:0"><div class="nm">${esc(t.title)}</div><div class="meta">${esc(t.category)}${t.suggestion?.basis ? ` · <span title="Learned on this PC from your own history">${esc(t.suggestion.basis)}</span>` : ''}</div></div>
    <span class="tag" style="border-color:color-mix(in srgb,var(--ac) 40%,transparent);color:var(--ac)"><i class="ti ${t.suggestion?.icon || 'ti-calendar'}"></i>${esc(t.suggestion?.label || 'Pick a day')}</span>
    <span class="btn g" data-tostep="${t.id}" title="Add it to a task as a step" style="padding:6px 10px"><i class="ti ti-git-merge"></i></span>
    <span class="btn" data-acc="${t.id}" title="Accept suggestion" style="padding:6px 10px"><i class="ti ti-check"></i></span></div>`).join('')
    + (items.length > 1 ? `<div style="display:flex;justify-content:flex-end;margin-top:10px"><span class="btn" id="accAll"><i class="ti ti-wand"></i>Accept all ${items.length} suggestions</span></div>` : '');
}
function wireInbox(root) {
  if (!$('#autoLink')) return;
  $('#autoLink').onchange = async e => { S.autolink = e.target.checked; await call('settings.set', { key: 'autolink', value: e.target.checked }); };
  $$('[data-lk]').forEach(b => b.onclick = async e => { e.stopPropagation(); const [k, iid, to] = b.dataset.lk.split('|'); const h = b.closest('.lkh');
    if (k === 'yes') { const r = await call('task.make_step', { id: iid, to, text: h.dataset.step }); linkedToast(r); refresh(); }
    if (k === 'pick') pickTaskFor(iid, $('.nm', $(`[data-iid="${iid}"]`))?.textContent || '');
    if (k === 'no') { await call('inbox.nolink', { id: iid }); h.remove(); }
    if (k === 'open') openTask(to, null);
    if (k === 'drop') { await call('task.delete', { id: iid }); toast('ti-trash', 'Removed the note'); refresh(); } });
  $$('[data-tostep]').forEach(b => b.onclick = e => { e.stopPropagation(); pickTaskFor(b.dataset.tostep, $('.nm', b.closest('.task')).textContent); });
  $$('[data-acc]').forEach(b => b.onclick = async e => { e.stopPropagation(); await call('inbox.accept', { id: b.dataset.acc }); toast('ti-check', 'Scheduled.'); refresh(); });
  $$('[data-iid]', root).forEach(r => r.onclick = () => openTask(r.dataset.iid, null));
  const a = $('#accAll'); if (a) a.onclick = async () => { const n = await call('inbox.accept', { all: true }); toast('ti-wand', `${n} items scheduled.`); refresh(); };
};

// ---- right-click a task: open, add a step to it, or make it a step of another task ----
document.addEventListener('contextmenu', async e => {
  const r = e.target.closest('#view [data-id], #view [data-iid]'); if (!r || e.target.closest('input,textarea,[contenteditable]')) return;
  const id = r.dataset.id || r.dataset.iid, occ = r.dataset.occ || null; e.preventDefault();
  let o; try { o = await API.call('task.get', { id, occ }); } catch (_) { return; }
  $('.dmenu')?.remove(); const m = document.createElement('div'); m.className = 'dmenu stmenu glass';
  const items = [['open', '<i class="ti ti-external-link"></i>Open'], ['add', '<i class="ti ti-list-check"></i>Add a step to it…']];
  if (!o.recurring) items.push(['into', '<i class="ti ti-git-merge"></i>Make it a step of another task…']);
  m.innerHTML = `<div class="dmh">${esc(o.title)}</div>` + items.map(([k, h]) => `<div data-k="${k}">${h}</div>`).join('');
  m.style.left = Math.min(innerWidth - 260, e.clientX) + 'px'; m.style.top = Math.min(innerHeight - 50 * items.length - 40, e.clientY) + 'px'; document.body.appendChild(m);
  m.onclick = ev => { const it = ev.target.closest('[data-k]'); if (!it) return; m.remove(); const k = it.dataset.k;
    if (k === 'open') openTask(id, occ);
    if (k === 'into') pickTaskFor(id, o.title);
    if (k === 'add') promptModalKeep(o.recurring ? `Step for ${niceDate(o.occ || o.date)} only` : 'Add a step', 'Step', 'e.g. Get sign-off from Dana', async v => {
      if (!v) return; const x = await call('step.add', { id, occ: o.occ, text: v }); toast('ti-list-check', `Added to ${o.title}${x.extra ? ' (this time only)' : ''}`, null, () => openTask(id, x.occ, 'stp')); refreshQuiet(); }); };
  setTimeout(() => addEventListener('mousedown', function off(ev) { if (!m.contains(ev.target)) { m.remove(); removeEventListener('mousedown', off); } }), 0);
});
// ---- notes that belong to a task ----
function linkHint(t) {
  const m = t.match; if (!m) return '';
  if (m.verdict === 'same') return `<div class="lkh"><i class="ti ti-copy-check"></i><span>Already on your tracker as <b>${esc(m.title)}</b></span>
    <span class="btn sm g" data-lk="open|${t.id}|${m.id}">Open it</span><span class="btn sm g" data-lk="drop|${t.id}|">Remove note</span><span class="btn sm g" data-lk="no|${t.id}|">Keep</span></div>`;
  return `<div class="lkh" data-step="${esc(m.step)}"><i class="ti ti-git-merge"></i><span>Part of <b>${esc(m.title)}</b>? Add “${esc(m.step)}” as a step${m.others?.length ? `, or <a data-lk="pick|${t.id}|">another task</a>` : ''}</span>
    <span class="btn sm p" data-lk="yes|${t.id}|${m.id}">Add as step</span><span class="btn sm g" data-lk="no|${t.id}|">Keep separate</span></div>`;
}
function linkedToast(r) {
  if (!r) return; toast('ti-git-merge', `Added “${r.text}” to ${r.task}${r.extra ? ' (this time only)' : ''}`,
    () => call('task.unmake_step', { id: r.id, step_id: r.step_id, src_id: r.src_id }), () => openTask(r.id, r.occ, 'stp'));
}
async function pickTaskFor(iid, note) {
  const rows = await call('tracker.list', { filter: 'all' }), sug = await API.call('link.match', { text: note, exclude: iid }).catch(() => null);
  const order = sug ? [sug.id, ...(sug.others || []).map(o => o.id)] : [];
  rows.sort((a, b) => ((order.indexOf(b.id) + 1 || 99) < (order.indexOf(a.id) + 1 || 99) ? 1 : -1));
  layer(`<div class="eyebrow">Add to a task</div><div class="serif" style="font-size:24px;margin:4px 0 4px">${esc(note)}</div>
    <div class="hint" style="margin-bottom:10px">It becomes a step${rows.some(r => r.recurring) ? '. On repeating work it belongs to the current one only' : ''}.</div>
    <div class="field"><label>Step</label><input class="inp" id="ptStep" value="${esc(sug?.step || note)}"></div>
    <input class="inp" id="ptQ" placeholder="Search your tasks"><div class="dclist" id="ptL"></div>
    <div style="display:flex;justify-content:flex-end;margin-top:12px"><span class="btn g" id="ptNo">Cancel</span></div>`, 'modal');
  const draw = () => { const q = $('#ptQ').value.toLowerCase(); $('#ptL').innerHTML = rows.filter(r => r.id !== iid && (!q || r.title.toLowerCase().includes(q))).slice(0, 40).map(r =>
    `<div class="dci" data-id="${r.id}" data-occ="${r.occ || ''}"><b>${order.includes(r.id) ? '<i class="ti ti-sparkles" style="color:var(--gold)"></i> ' : ''}${esc(r.title)}</b><span>${r.next_due ? esc(niceDate(r.next_due)) : ''}${r.recurring ? ' · <i class="ti ti-repeat"></i>' : ''}</span></div>`).join('') || '<div class="hint">No matches.</div>'; };
  draw(); $('#ptQ').oninput = draw; setTimeout(() => $('#ptQ').focus(), 30); $('#ptNo').onclick = closeLayer;
  $('#ptL').onclick = async e => { const r = e.target.closest('.dci'); if (!r) return; closeLayer();
    const res = await call('task.make_step', { id: iid, to: r.dataset.id, occ: r.dataset.occ || null, text: $('#ptStep')?.value || note }).catch(() => null); linkedToast(res); refresh(); };
}

// ---------- habits ----------
const HICONS = ['ti-run', 'ti-book', 'ti-glass-full', 'ti-device-mobile-off', 'ti-heart', 'ti-pig-money', 'ti-yoga', 'ti-moon', 'ti-pencil', 'ti-plant'];
V.habits = async () => {
  const hs = await call('habits.list', {}); const ti = (new Date().getDay() + 6) % 7;
  return `<div class="vh"><div><div class="eyebrow">Habits</div><div class="h1 s">Small things, <em>every day</em>.</div></div><span class="btn p" id="newHabit"><i class="ti ti-plus"></i>New habit</span></div>
  ${hs.length ? `<div class="hgrid">${hs.map(h => { const R = 44, C = 2 * Math.PI * R, c = catColor(h.category), doneToday = h.week[ti]; return `<div class="glass card" style="display:flex;gap:18px;align-items:center" data-h="${h.id}">
    <svg width="110" height="110" viewBox="0 0 110 110" style="cursor:pointer;flex:none" data-tog="1"><title>${doneToday ? 'Undo today' : 'Mark today done'}</title><circle cx="55" cy="55" r="${R}" fill="none" stroke="var(--line2)" stroke-width="8"/><circle cx="55" cy="55" r="${R}" fill="none" stroke="${c}" stroke-width="8" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - h.pct30 / 100)}" transform="rotate(-90 55 55)" style="filter:drop-shadow(0 0 6px ${c});transition:stroke-dashoffset .6s"/>
    ${doneToday ? `<text x="55" y="64" text-anchor="middle" font-family="tabler-icons" font-size="30" fill="${c}">&#xea5e;</text>` : `<text x="55" y="62" text-anchor="middle" font-family="Cormorant Garamond" font-size="26" fill="var(--tx)">${h.pct30}%</text>`}</svg>
    <div style="flex:1;min-width:0"><i class="ti ${h.icon || 'ti-flame'}" style="font-size:22px;color:${c}"></i><div style="font-size:15px;margin:6px 0 4px">${esc(h.name)}</div><div style="font-size:12px;color:var(--gold)"><i class="ti ti-flame"></i> ${h.streak}-day streak</div>
    <div class="hd" style="margin:10px 0 0">${h.week.map((v, i) => `<span class="${v ? 'on' : ''} ${i === ti ? 'td' : ''}" title="${DOW[i]}"></span>`).join('')}</div></div>
    <span class="btn g" data-hdel="${h.id}" title="Remove habit" style="align-self:flex-start;padding:4px 6px"><i class="ti ti-x"></i></span></div>`; }).join('')}</div>`
    : `<div class="glass card">${empty('ti-flame', 'Start a habit.', 'Pick something small you want to do most days. Tap its ring each day to keep the streak alive.')}</div>`}
  <div style="font-size:12px;color:var(--dim);margin-top:14px">Tap a ring to mark today. The ring shows your last 30 days.</div>`;
};
V.habits.wire = () => {
  $$('[data-h] [data-tog]').forEach(s => s.onclick = async () => { await call('habits.toggle', { id: s.closest('[data-h]').dataset.h }); refresh(); });
  $$('[data-hdel]').forEach(b => b.onclick = () => confirmModal('Remove this habit?', 'Its history is kept, but it stops showing here.', 'Remove', async () => { await call('habits.delete', { id: b.dataset.hdel }); refresh(); }));
  $('#newHabit').onclick = () => habitModal();
};

// ---------- insights ----------
V.ins = async () => {
  const d = await call('insights', {});
  const max = Math.max(1, ...d.heatmap), hm = d.heatmap.map(v => `<span title="${v} done" style="background:${v ? `color-mix(in srgb,var(--ac) ${Math.round(18 + 70 * v / max)}%,transparent)` : 'var(--line)'}"></span>`).join('');
  const hrs = d.hours.slice(6, 23), hmax = Math.max(1, ...hrs), best = hrs.indexOf(Math.max(...hrs)) + 6;
  const noData = !d.completed;
  return `<div class="eyebrow">Insights · last 6 months</div><div class="h1 s" style="margin-bottom:22px">How you <em>work best</em>.</div>
  ${noData ? `<div class="glass card" style="margin-bottom:18px">${empty('ti-chart-arcs', 'Your story starts here.', 'Finish a few tasks and this page fills in with your streaks, best hours and best days.')}</div>` : ''}
  <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:18px">${[['Completed', d.completed, 'tasks'], ['On time', d.on_time_pct ?? '—', d.on_time_pct == null ? '' : '%'], ['Best day', d.best_day || '—', ''], ['Longest streak', d.longest_streak, 'days']].map(([a, b, c]) => `<div class="glass card"><div class="ct">${a}</div><div class="kpi">${esc(b)}<small>${c}</small></div></div>`).join('')}</div>
  <div style="display:grid;grid-template-columns:1.6fr 1fr;gap:18px"><div class="glass card"><div class="ct"><i class="ti ti-grid-dots"></i>Activity<span class="r" style="color:var(--dim);cursor:default">26 weeks</span></div><div class="hm">${hm}</div></div>
  <div class="glass card"><div class="ct"><i class="ti ti-clock-hour-9"></i>Your peak hours</div><svg width="100%" height="150" viewBox="0 0 340 150">${hrs.map((h, i) => `<rect x="${i * 20 + 4}" y="${130 - h / hmax * 120}" width="12" height="${Math.max(2, h / hmax * 120)}" rx="4" fill="${h === hmax && h ? 'var(--gold)' : 'color-mix(in srgb,var(--ac) 55%,transparent)'}"><title>${fmtTime(String(i + 6).padStart(2, '0') + ':00')}: ${h}</title></rect>`).join('')}<text x="4" y="146" font-size="10" fill="var(--dim)" font-family="JetBrains Mono">6AM</text><text x="290" y="146" font-size="10" fill="var(--dim)" font-family="JetBrains Mono">10PM</text></svg>
  <div style="font-size:12.5px;color:var(--mut)">${noData ? 'Your sharpest hours will show here.' : `You finish the most around <span style="color:var(--gold)">${fmtTime(String(best).padStart(2, '0') + ':00')}</span>.`}</div></div></div>`;
};

// ---------- themes ----------
V.themes = async () => `<div class="vh"><div><div class="eyebrow">Appearance</div><div class="h1 s"><em>${THEMES.length}</em> themes</div><div class="sub">All 14 originals from the first ToDo It, rebuilt in glass, plus ${THEMES.length - 14} new ones. Click one to switch instantly.</div></div></div>
<div class="tg">${THEMES.map(t => { const [n, o, bg, sd, pn, cd, al, tx, ac, ac2, bd, gd] = t; return `<div class="th ${n === S.theme ? 'on' : ''}" data-t="${n}"><div class="mini" style="background:${bg}"><div class="ms" style="background:${sd};border-right:1px solid ${al}"><i style="background:${ac}"></i><i style="background:${tx};opacity:.25"></i><i style="background:${tx};opacity:.25"></i><i style="background:${tx};opacity:.25"></i></div><div class="mm" style="background:radial-gradient(200px 90px at 80% 0,${ac}33,transparent)"><i style="height:9px;width:56%;background:${tx};opacity:.85"></i><i style="height:22px;background:${cd};border:1px solid ${al}"></i><div style="display:flex;gap:5px"><i style="height:30px;flex:1;background:${cd}"></i><i style="height:30px;flex:1;background:${cd};box-shadow:inset 0 0 0 1px ${ac}"></i><i style="height:30px;width:16px;background:${gd};opacity:.85"></i></div></div></div><div class="thn"><span>${n}</span><span class="badge ${o ? '' : 'n'}">${o ? 'ORIGINAL' : 'NEW'}</span></div></div>`; }).join('')}</div>`;
V.themes.wire = () => $$('.th').forEach(t => t.onclick = () => { setTheme(t.dataset.t); $$('.th').forEach(x => x.classList.toggle('on', x === t)); });

// ---------- settings ----------
V.settings = async () => {
  const NK = ['notify_inapp', 'notify_windows', 'notify_start', 'notify_due', 'notify_late', 'digest_email'];
  const [lic, info, ...nv] = await Promise.all([call('license.status', {}), API.call('app.info', {}).catch(() => ({})), ...NK.map(key => call('settings.get', { key }))]);
  S.nset = Object.fromEntries(NK.map((k, i) => [k, nv[i] == null ? k !== 'digest_email' : !!nv[i]]));
  S.winrem = info.reminders;
  const st = { trial: `Free trial · ${lic.days_left} days left`, active: lic.via === 'code' ? 'Work access · active' : 'Premium · active', expired: lic.offer ? 'Try it free for a week' : 'Trial ended', dev: `Developer build · ${lic.days_left} trial days left` }[lic.state] || lic.state;
  return `<div class="eyebrow">Settings</div><div class="h1 s" style="margin-bottom:22px">Make it <em>yours</em>.</div>
  <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:18px">
   <div class="glass card ins"><div class="ct" style="color:var(--gold)"><i class="ti ti-crown" style="color:var(--gold)"></i>Membership</div><div class="serif" style="font-size:26px">${esc(st)}</div>
    <div style="font-size:12.5px;color:var(--mut);margin:8px 0 14px;line-height:1.5">Everything is included: unlimited tasks, notes, habits, all ${THEMES.length} themes and on-device learning. ${lic.via === 'code' ? 'Unlocked with an access code. Nothing to pay.' : `${API.mac ? `Free for 7 days, then ${esc(lic.price)}. Payment is charged to your Apple Account when the free week ends, and the subscription renews monthly until you cancel at least 24 hours before the end of the period in your Apple Account settings.` : `${esc(lic.price)} after your 7-day trial, cancel any time in the Microsoft Store.`}`}</div>
    ${lic.state === 'active' ? '' : `<button class="gbtn" id="buy" style="width:auto;padding:9px 18px">${lic.offer ? 'Start free week' : 'Keep everything'}</button>`}
    ${API.mac ? `<div class="maclegal"><span class="lnk" id="restore">Restore purchases</span> · <span class="lnk" data-url="https://www.apple.com/legal/internet-services/itunes/dev/stdeula/">Terms of Use</span> · <span class="lnk" data-url="${esc(info.privacy_url || '')}">Privacy Policy</span>${lic.state === 'active' && lic.via !== 'code' ? ' · <span class="lnk" id="manageSub">Manage subscription</span>' : ''}</div>` : ''}</div>
   <div class="glass card"><div class="ct"><i class="ti ti-adjustments"></i>Experience</div>
    <label class="habit" style="cursor:pointer"><span style="font-size:13.5px">Visual effects<small style="display:block;color:var(--mut);font-size:11.5px;margin-top:2px">Smooth runs well on every computer. Full glass adds a live blur and needs a good graphics card.</small></span><select class="inp" id="fxSel" style="margin-left:auto;width:190px"><option value="lite">Smooth (default)</option><option value="auto">Automatic</option><option value="full">Full glass</option></select></label>
    <label class="habit" style="cursor:pointer"><span style="font-size:13.5px">Reduce motion</span><input type="checkbox" id="reduce" ${S.reduce ? 'checked' : ''} style="margin-left:auto;flex:none;accent-color:var(--ac);width:18px;height:18px"></label>
    <div class="habit"><span style="font-size:13.5px">Guided tour</span><span class="btn" id="tourBtn" style="margin-left:auto">Play tour</span></div>
    <div class="habit"><span style="font-size:13.5px">Theme</span><span class="btn" data-go="themes" style="margin-left:auto">${esc(S.theme)}</span></div></div>
   ${notifyCard()}
   ${phoneCard()}
   ${m365Card()}
   <div class="glass card"><div class="ct"><i class="ti ti-database"></i>Your data</div>
    <div style="font-size:12.5px;color:var(--mut);line-height:1.6;margin-bottom:12px">${S.phone?.on ? 'Everything is stored on this computer. Phone sync keeps a copy of your tasks, calendar, habits and notes in your own OneDrive for your phone. Nothing goes to ToDo It.' : 'Everything is stored only on this computer. Nothing is uploaded.'}${S.m365?.signed_in ? ` Microsoft 365 is read only to show replies to emails you attach${S.m365.cal_on ? ' and your meetings, which are kept on this computer' : ''}.` : ''}</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><span class="btn" id="openData"><i class="ti ti-folder"></i>Open data folder</span><span class="btn" id="clearSamples"><i class="ti ti-eraser"></i>Remove sample items</span></div></div>
   <div class="glass card"><div class="ct"><i class="ti ti-info-circle"></i>About</div><div class="serif" id="ver" style="font-size:24px;user-select:none">ToDo It ${esc(info.version || '')}</div><div style="font-size:12.5px;color:var(--mut);margin-top:6px">Your second brain. Made with care.</div>
    <div style="font-size:12px;color:var(--dim);margin-top:12px">Shortcuts: <span class="kbd">Ctrl K</span> search · <span class="kbd">Ctrl N</span> new task · <span class="kbd">T M W C N H</span> views</div></div>
  </div>`;
};
function notifyCard() {
  const n = S.nset, m = S.m365 || {};
  const tg = (k, label, sub, dis) => `<label class="habit" style="cursor:pointer;${dis ? 'opacity:.45' : ''}"><span style="font-size:13.5px"><span class="nl">${label}</span>${sub ? `<small style="display:block;color:var(--mut);font-size:11.5px;margin-top:2px">${sub}</small>` : ''}</span><input type="checkbox" data-nk="${k}" ${n[k] ? 'checked' : ''} ${dis ? 'disabled' : ''} style="margin-left:auto;flex:none;accent-color:var(--ac);width:18px;height:18px"></label>`;
  const off = !n.notify_inapp;
  return `<div class="glass card" id="notifc"><div class="ct"><i class="ti ti-bell"></i>Notifications</div>
    ${tg('notify_inapp', 'In-app alerts', 'Pop-ups and the bell. They clear themselves after a week.')}
    ${S.winrem?.available ? tg('notify_windows', 'Windows reminders', 'Shown even when ToDo It is closed: timed reminders at their time, and one morning note at 9:00. Task names can appear on your screen.') : ''}
    ${S.winrem?.blocked && n.notify_windows ? '<div class="m365tip">Windows is blocking these. Turn on ToDo It in Windows Settings → System → Notifications.</div>' : ''}
    ${tg('notify_start', 'Start work today', 'When a task’s start-work day arrives', off)}
    ${tg('notify_due', 'Due today and tomorrow', 'Tasks with their own reminders use those instead', off)}
    ${tg('notify_late', 'Past due', 'Once for each one that slips', off)}
    <div style="border-top:1px solid var(--line);margin:10px 0 4px"></div>
    ${tg('digest_email', 'Daily digest email', m.configured ? 'Each morning: past due, starting this week and due in the next 7 days. Sent through your own Microsoft 365 to yourself while ToDo It is open.' : 'Needs Microsoft 365 (not set up in this version).', !m.configured)}
    ${n.digest_email && m.configured ? (!m.signed_in ? '<div class="m365tip">Connect Microsoft 365 below to send the digest.</div>'
      : !m.can_send ? `<div class="m365tip">One more step: allow ToDo It to send email as you.<br><span class="btn p" id="nAllow" style="margin-top:8px">${S.m365Busy ? '<i class="ti ti-loader-2 spin"></i>Waiting for Microsoft…' : '<i class="ti ti-mail-check"></i>Allow sending'}</span></div>`
      : '<div style="display:flex;gap:8px;margin-top:6px"><span class="btn" id="nTest"><i class="ti ti-send"></i>Send today’s digest now</span></div>') : ''}</div>`;
}
function ago(iso) { if (!iso) return 'not yet'; const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`; }
function phoneCard() {
  const p = S.phone; if (!p || p.configured === false) return '';
  const head = '<div class="ct"><i class="ti ti-device-mobile"></i>Your phone</div>';
  if (!p.on) return `<div class="glass card" id="phonec">${head}
    <div style="font-size:12.5px;color:var(--mut);margin:0 0 12px;line-height:1.55">Your day on your ${API.mac ? 'phone' : 'iPhone or Android'}: today at a glance, calendar, notes, habits, quick add and reminders on your phone. Turning it on puts a copy of those in your own OneDrive. It syncs through <b style="color:var(--ink)">your own OneDrive</b>, free with any Microsoft account (no Microsoft 365 needed). Nothing goes to ToDo It.</div>
    <span class="btn p" id="phIn">${S.phoneBusy ? '<i class="ti ti-loader-2 spin"></i>Waiting for Microsoft…' : '<i class="ti ti-device-mobile"></i>Turn on phone sync'}</span>
    ${p.error ? `<div class="m365tip"><i class="ti ti-alert-triangle"></i><span>${esc(p.error)}</span></div>` : ''}</div>`;
  return `<div class="glass card" id="phonec">${head}
    <div class="serif" style="font-size:22px">Syncing with your phone</div>
    <div style="font-size:12.5px;color:var(--mut);margin:6px 0 12px;line-height:1.6">${p.via === 'folder' ? esc(p.folder || '') : 'OneDrive · ' + esc(p.account || '')}<br>
      Updated ${ago(p.last_ok)}${p.phone_seen ? ` · last change from your phone ${ago(p.phone_seen)}` : ''}<br>
      <span style="color:var(--dim)">On your phone: get <b>ToDo It</b> and sign in with ${p.via === 'folder' ? 'this folder (preview)' : 'this same Microsoft account'}.</span></div>
    ${p.error ? `<div class="m365tip"><i class="ti ti-alert-triangle"></i><span>${esc(p.error)}</span></div>` : ''}
    <div style="display:flex;gap:8px;flex-wrap:wrap"><span class="btn" id="phSync"><i class="ti ti-refresh"></i>Sync now</span><span class="btn g" id="phOut">Turn off</span></div></div>`;
}
function calBlock(m) {
  const busy = S.m365Busy ? '<i class="ti ti-loader-2 spin"></i>Waiting for Microsoft…' : '';
  return `<div class="calb"><label class="habit" style="cursor:pointer"><span style="font-size:13.5px"><span class="nl">Outlook calendar</span><small style="display:block;color:var(--mut);font-size:11.5px;margin-top:2px;line-height:1.5">See your meetings on Today, Week and Calendar, and add them to the tasks they belong to. Reads titles, times, places and organizers, not descriptions or attachments. Kept on this computer.</small></span><input type="checkbox" id="calOn" ${m.cal_on ? 'checked' : ''} ${S.m365Busy ? 'disabled' : ''} style="margin-left:auto;accent-color:var(--ac);width:18px;height:18px;flex:none"></label>
    ${!m.cal_on ? (busy ? `<div class="hint">${busy}</div>` : '') : !m.can_cal ? `<div class="m365tip"><span>Microsoft needs your OK to read your calendar.</span><span class="btn p" id="calOk">${busy || 'Allow'}</span></div>`
      : `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px"><span class="btn" id="calSync"><i class="ti ti-refresh"></i>Check now</span><select class="inp" id="calArea" title="Where meetings belong" style="width:150px"><option value="work">Under Work</option><option value="personal">Under Personal</option></select><span style="font-size:12px;color:var(--dim)">Updated ${ago(m.cal_at)}</span></div><div id="calHid"></div>`}</div>`;
}
function wireCal() {
  const ask = () => { if (S.m365Busy) return; S.m365Busy = true; toast('ti-brand-office', 'Opening Microsoft sign-in…'); API.call('m365.allow_calendar', {}).catch(e => { S.m365Busy = false; toast('ti-alert-triangle', e.message); }); go('settings', false); };
  const c = $('#calOn'); if (c) c.onchange = () => { if (c.checked) return ask(); c.checked = true;
    confirmModal('Turn off your Outlook calendar?', 'Meetings disappear from ToDo It. Steps and tasks you made from them stay. Nothing changes in Outlook.', 'Turn off', () => API.call('m365.calendar_off', {})); };
  const o = $('#calOk'); if (o) o.onclick = ask;
  const s = $('#calSync'); if (s) s.onclick = async () => { await API.call('m365.calendar_sync', { quiet: false }); toast('ti-refresh', 'Checking your calendar…'); };
  const a = $('#calArea'); if (a) { call('settings.get', { key: 'cal_area' }).then(v => { a.value = v || 'work'; }); a.onchange = () => call('settings.set', { key: 'cal_area', value: a.value }); }
  if ($('#calHid')) call('meetings.hidden.get', {}).then(n => { const h = $('#calHid'); if (!n || !h) return; h.innerHTML = `<div class="hint" style="margin-top:8px">${n} hidden meeting${n === 1 ? '' : 's'} · <span class="lnk" id="calUn">Show again</span></div>`; $('#calUn').onclick = async () => { await call('meetings.unhide', {}); toast('ti-eye', 'Showing every meeting again'); go('settings', false); }; });
}
function m365Card() {
  const m = S.m365 || {}; if (!m.configured) return '';
  return `<div class="glass card" id="m365c"><div class="ct"><i class="ti ti-brand-office"></i>Microsoft 365</div>
    ${m.signed_in ? `<div class="serif" style="font-size:22px">Connected</div><div style="font-size:12.5px;color:var(--mut);margin:6px 0 12px;line-height:1.5">${esc(m.account || '')}<br>Emails attached to tasks follow their thread: new replies show up on the task and in your reminders. Read-only, nothing is ever sent or changed.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><span class="btn" id="mSync"><i class="ti ti-refresh"></i>Check for new emails</span><span class="btn g" id="mOut">Disconnect</span></div>${calBlock(m)}`
    : `<div style="font-size:12.5px;color:var(--mut);margin:0 0 12px;line-height:1.55">Sign in with your work or personal Microsoft account. Attached emails then pick up every new reply on their own, and you can attach emails straight from your mailbox. You can also turn on your Outlook calendar to see meetings next to your tasks. Read-only: ToDo It never moves, changes or deletes anything there.</div>
      <span class="btn p" id="mIn">${S.m365Busy ? '<i class="ti ti-loader-2 spin"></i>Waiting for Microsoft…' : '<i class="ti ti-brand-office"></i>Connect Microsoft 365'}</span>`}</div>`;
}
V.settings.wire = () => {
  wireCal();
  $$('[data-nk]').forEach(c => c.onchange = async () => { S.nset[c.dataset.nk] = c.checked; await call('settings.set', { key: c.dataset.nk, value: c.checked });
    toast('ti-bell', `${$('.nl', c.closest('label')).textContent}: ${c.checked ? 'on' : 'off'}`); go('settings', false); });
  const na = $('#nAllow'); if (na) na.onclick = () => { if (S.m365Busy) return; S.m365Busy = true; API.call('m365.allow_send', {}).catch(e => { S.m365Busy = false; toast('ti-alert-triangle', e.message); }); go('settings', false); };
  const nt = $('#nTest'); if (nt) nt.onclick = async () => { await API.call('m365.digest_now', {}); toast('ti-send', 'Sending your digest…'); };
  const mi = $('#mIn'); if (mi) mi.onclick = () => { if (!S.m365Busy) { m365Connect(); go('settings', false); } };
  const mo = $('#mOut'); if (mo) mo.onclick = () => confirmModal('Disconnect Microsoft 365?', 'Emails you attached stay on your tasks; they just stop picking up new replies. Outlook meetings disappear from here, but steps and tasks made from them stay. You can connect again any time.', 'Disconnect', () => API.call('m365.disconnect', {}));
  const ms = $('#mSync'); if (ms) ms.onclick = async () => { await API.call('m365.sync', { quiet: false }); toast('ti-refresh', 'Checking for new emails…'); };
  const pi = $('#phIn'); if (pi) pi.onclick = () => { if (S.phoneBusy) return; S.phoneBusy = true; toast('ti-device-mobile', 'Opening Microsoft sign-in…');
    API.call('phone.connect', {}).catch(e => { S.phoneBusy = false; toast('ti-alert-triangle', e.message); }); go('settings', false); };
  const psy = $('#phSync'); if (psy) psy.onclick = async () => { await API.call('phone.sync', {}).catch(() => { }); toast('ti-refresh', 'Syncing with your phone…'); };
  const po = $('#phOut'); if (po) po.onclick = () => confirmModal('Turn off phone sync?', 'Your phone keeps showing what it last saw but stops getting updates. Nothing on this computer changes. You can turn it back on any time.', 'Turn off', () => API.call('phone.disconnect', {}));
  $('#fxSel').value = localStorage.getItem('todoit.fx') || 'lite';
  $('#fxSel').onchange = e => { const v = e.target.value; localStorage.setItem('todoit.fx', v); localStorage.removeItem('todoit.fxAuto');
    setFx(v === 'lite' ? 'lite' : 'full'); toast('ti-sparkles', v === 'lite' ? 'Smooth mode on' : v === 'full' ? 'Full glass on' : 'Effects set automatically for this PC'); };
  $('#reduce').onchange = async e => { S.reduce = e.target.checked; document.body.classList.toggle('reduce', S.reduce); await call('settings.set', { key: 'reduce_motion', value: S.reduce }); };
  $('#tourBtn').onclick = () => tour(0);
  $('#openData').onclick = () => API.call('app.open_data_folder', {}).catch(() => toast('ti-folder', 'Available in the desktop app.'));
  $('#clearSamples').onclick = () => confirmModal('Remove sample items?', 'The getting-started tasks, habit, notebook and stickies are removed. Anything you created stays.', 'Remove samples', async () => { const n = await call('data.clear_samples', {}); toast('ti-eraser', `${n} sample items removed.`); refresh(); });
  const b = $('#buy'); if (b) b.onclick = buy;
  const rs = $('#restore'); if (rs) rs.onclick = async () => { toast('ti-refresh', 'Checking your App Store purchases…'); try { await API.call('license.restore', {}); } catch (e) { } };
  const mng = $('#manageSub'); if (mng) mng.onclick = () => API.call('app.open_path', { target: 'https://apps.apple.com/account/subscriptions' }).catch(() => { });
  $$('.maclegal [data-url]').forEach(x => x.onclick = () => x.dataset.url && API.call('app.open_path', { target: x.dataset.url }).catch(() => { }));
  // Work access code: deliberately unlabelled. Click the version 5 times quickly to open it.
  // Not in the Mac App Store app: Apple allows unlocking only through its in-app purchase.
  let taps = [];
  // 5 taps on the version: Windows asks for an access code; the Mac opens Apple's Redeem Code sheet (offer codes)
  $('#ver').onclick = () => { const t = Date.now(); taps = taps.filter(x => t - x < 3000).concat(t); if (taps.length >= 5) { taps = []; API.mac ? API.call('license.offer_code', {}).catch(() => {}) : accessCode(); } };
};
function accessCode() {
  layer(`<div class="eyebrow">Access code</div><div class="serif" style="font-size:28px;margin:6px 0 14px">Enter your code</div>
    <input class="inp" id="acIn" placeholder="Code" autocomplete="off" spellcheck="false" style="letter-spacing:2px;text-transform:uppercase;font-size:16px">
    <div id="acErr" style="color:var(--red,#ff6b6b);font-size:12.5px;min-height:18px;margin-top:8px"></div>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:6px"><span class="btn g" id="acNo">Cancel</span><span class="btn p" id="acOk">Unlock</span></div>`, 'modal');
  const go_ = async () => { const v = $('#acIn').value.trim(); if (!v) return $('#acIn').focus();
    try { await API.call('license.redeem', { code: v }); closeLayer(); toast('ti-lock-open', `Unlocked. Everything is free on this ${MACHINE()}.`); await renderPrem(); go('settings', false); }
    catch (e) { $('#acErr').textContent = "That code isn't valid. Check it and try again."; $('#acIn').select(); } };
  $('#acNo').onclick = closeLayer; $('#acOk').onclick = go_;
  $('#acIn').onkeydown = e => { if (e.key === 'Enter') go_(); if (e.key === 'Escape') closeLayer(); }; setTimeout(() => $('#acIn').focus(), 30);
}
async function buy() {
  closeLayer();
  try { const r = await API.call('license.purchase', {});
    if (r && r.status === 'started') toast('ti-building-store', `Opening the ${STORE()}…`);
    else if (r && r.status === 'not_packaged' && API.inQt) toast('ti-info-circle', `Purchases work in the ${STORE()} version of ToDo It.`); }
  catch (e) { toast('ti-info-circle', `Purchases work in the ${STORE()} version of ToDo It.`); }
}
const STORE = () => API.mac ? 'App Store' : 'Microsoft Store';
const MACHINE = () => API.mac ? 'Mac' : 'PC';
// After the trial: everything stays viewable and checkable; creating new things asks to subscribe.
const PAYWALLED = new Set(['task.create', 'meeting.link', 'meeting.task', 'inbox.add', 'habits.create', 'notes.save_notebook', 'export.excel']);
function paywall() {
  const offer = !!S.lic?.offer, price = esc(S.lic?.price || '$4.99/month');
  const m = layer(`<div style="text-align:center"><div class="pwc"><i class="ti ti-crown"></i></div>
    <div class="eyebrow" style="margin-top:14px">${offer ? 'Try everything free for a week' : 'Your free week is over'}</div>
    <div class="serif" style="font-size:34px;line-height:1.1;margin:8px 0 10px">${offer ? 'Build your second brain.' : 'Keep your second brain.'}</div>
    <div style="color:var(--mut);font-size:13.5px;line-height:1.55">${offer ? `Start your free week to add tasks, tracker items, notes and habits. Then ${price}, cancel any time.` : 'Everything you added is safe, and you can still open and check off all of it. Subscribe to keep adding, tracking and exporting.'}</div></div>
    <div class="pwl">${['Unlimited tasks, tracker items, notes and habits', 'Reminders before every due date', 'Excel export, all ' + THEMES.length + ' themes, on-device learning', API.mac ? 'Cancel any time in your Apple Account settings' : 'Cancel any time in your Microsoft account'].map(t => `<div><i class="ti ti-check"></i>${t}</div>`).join('')}</div>
    <div style="text-align:center"><span class="btn p" id="pwBuy" style="padding:12px 26px;font-size:14px"><i class="ti ti-crown"></i>${offer ? `Start free week · then ${price}` : `Subscribe · ${price}`}</span>
    <div><span class="btn g" id="pwNo" style="margin-top:10px">Not now</span></div>
    ${API.mac ? `<div class="maclegal">Renews monthly until cancelled. <span class="lnk" id="pwRestore">Restore purchases</span> · <span class="lnk" data-url="https://www.apple.com/legal/internet-services/itunes/dev/stdeula/">Terms of Use</span> · <span class="lnk" data-url="${esc(S.privacyUrl || '')}">Privacy Policy</span></div>` : ''}</div>`, 'modal');
  $('#pwBuy').onclick = buy; $('#pwNo').onclick = closeLayer;
  const r = $('#pwRestore'); if (r) r.onclick = () => { closeLayer(); toast('ti-refresh', 'Checking your App Store purchases…'); API.call('license.restore', {}).catch(() => { }); };
  $$('#layer .maclegal [data-url]').forEach(x => x.onclick = () => x.dataset.url && API.call('app.open_path', { target: x.dataset.url }).catch(() => { }));
}

// =====================================================================
// DRAWER (task editor), MODALS, PALETTE
// =====================================================================
function closeLayer() { $('#layer').innerHTML = ''; FORM_DROP = null; }
let PICKING = 0;
function layer(html, cls) { $('#layer').innerHTML = `<div class="scrim"></div><div class="${cls} glass">${html}</div>`; const sc = $('#layer .scrim'); let downOn = false;
  sc.onpointerdown = () => { downOn = !PICKING && Date.now() - (window.__pickedAt || 0) > 600; };
  sc.onclick = () => { if (downOn) closeLayer(); downOn = false; };
  return $('#layer .' + cls.split(' ')[0]); }
const RULES = [['', 'Does not repeat'], ['daily', 'Every day'], ['weekdays', 'Every weekday'], ['weekly', 'Every week on this day'], ['monthly', 'Every month on this date'], ['yearly', 'Every year']];
function ruleFrom(kind, date) { const d = date ? parseIso(date) : new Date(); const wd = (d.getDay() + 6) % 7;
  return { '': null, daily: { freq: 'daily', interval: 1 }, weekdays: { freq: 'weekly', interval: 1, byweekday: [0, 1, 2, 3, 4] }, weekly: { freq: 'weekly', interval: 1, byweekday: [wd] }, monthly: { freq: 'monthly', interval: 1, bymonthday: [d.getDate()] }, yearly: { freq: 'yearly', interval: 1 } }[kind]; }
function ruleKind(r) { if (!r) return ''; if (r.freq === 'weekly' && r.byweekday && r.byweekday.length === 5) return 'weekdays'; return r.freq || ''; }

let LAST_OPEN = null;
async function popOut(id, occ) { LAST_OPEN = null; closeLayer(); $('.spop')?.remove(); await call('window.pop', { id, occ: occ || null }); }
document.addEventListener('click', e => { const l = LAST_OPEN; if (!S.popout || e.detail < 2 || !l || Date.now() - l.t > 600) return; e.preventDefault(); e.stopPropagation(); popOut(l.id, l.occ); window.__popAt = Date.now(); }, true);
document.addEventListener('dblclick', e => { if (Date.now() - (window.__popAt || 0) < 300) e.stopPropagation(); }, true);
async function openTask(id, occ, startTab) {
  // a double-click opens the task in its own window: hold a mouse click for a moment to see if a second one follows
  const clicked = S.popout && window.event?.type === 'click' && window.event.detail === 1; const mine = LAST_OPEN = { id, occ, t: Date.now() };
  if (clicked) { await new Promise(r => setTimeout(r, 190)); if (LAST_OPEN !== mine) return; }
  let o; try { o = await call('task.get', { id, occ }); } catch (e) { return; }
  if (S.popout && LAST_OPEN !== mine) return;
  occ = occ || o.occ || null;
  const kind = ruleKind2(o.rule); const st = o.status || (o.done ? 'done' : 'not_started');
  const lead = o.lead_days == null || o.lead_auto ? '' : String(o.lead_days); const rems = new Set(o.reminders || []);
  const TABS = [['det', 'Details'], ['stp', `Steps${o.steps?.length ? ' ' + o.steps.filter(s => s.done).length + '/' + o.steps.length : ''}`], ['com', 'Comments'], ['his', 'History'], ['fil', 'Docs']];
  let tKind = o.kind === 'firm' ? 'firm' : 'flexible', tPri = o.priority ? 1 : 0;
  const stepsHead = () => { const rows = $$('#tSteps .st, #tXSteps .st'); const dn = rows.filter(r => $('.sck', r).checked).length; const nx = rows.find(r => !$('.sck', r).checked);
    const nxd = nx && $('.spd', nx).value; return rows.length ? `<div class="sprog"><div class="bar"><div style="width:${Math.round(100 * dn / rows.length)}%"></div></div><span><b>${dn} of ${rows.length}</b> done${nx ? ` · next: ${esc($('.stx', nx).value)}${nxd ? ' · ' + esc(niceDate(nxd)) : ''}` : ' · all steps done'}</span></div>` : ''; };
  const d = layer(`<div class="dhead"><div class="eyebrow">${o.area === 'work' ? 'Work' : 'Personal'} · ${o.recurring ? 'Repeating' : 'One time'}${occ ? ' · ' + niceDate(occ) : ''}</div><span style="flex:1"></span>
     <span class="kseg" title="Firm: a real deadline that stays on its date. Flexible: a target that rolls forward if it isn't done."><span data-k="firm" class="${tKind === 'firm' ? 'on' : ''}"><i class="ti ti-lock"></i>Firm deadline</span><span data-k="flexible" class="${tKind === 'flexible' ? 'on' : ''}">Flexible</span></span>
     <span class="star ${tPri ? 'on' : ''}" id="tStar" title="Priority"><i class="ti ti-star${tPri ? '-filled' : ''}"></i></span></div>
   <input class="dt" id="tTitle" value="${esc(o.title)}">
   <div class="strow">${SET_STATUSES.map(s => `<span class="sopt ${s === st ? 'on' : ''}" data-s="${s}">${pill(s)}</span>`).join('')}</div>
   <div class="tabs">${TABS.map(([k, l], i) => `<span class="tab ${i ? '' : 'on'}" data-tab="${k}">${l}</span>`).join('')}</div>
   <div class="tp" data-p="det">
     <div class="sticky-note"><div class="snh"><i class="ti ti-note"></i>Sticky note${o.recurring ? '<span>shared by every repeat</span>' : ''}</div><textarea id="tNotes" placeholder="Procedure, account numbers, where things live, anything you need every time">${esc(o.notes || '')}</textarea></div>
     <div class="row2"><div class="field"><label>${o.recurring ? 'Due (this one)' : 'Due'}</label><input class="inp" type="date" id="tDate" value="${o.date || ''}"></div><div class="field"><label>Time</label><input class="inp" type="time" id="tTime" value="${o.time || ''}"></div></div>
     <div class="field"><label>Repeats</label>${oftenField('tRule')}</div><div class="row2">
       <div class="field"><label>Start work</label><select class="inp" id="tLead">${LEADS.map(([k, l]) => `<option value="${k}" ${k === lead ? 'selected' : ''}>${k === '' ? (o.recurring ? `Automatic · ${leadWords(defaultLead(o.rule))}` : 'Not set') : l}</option>`).join('')}</select></div><div></div></div>
     <div class="row2"><div class="field"><label>Category</label><select class="inp" id="tCat">${Object.keys(CAT).map(c => `<option ${c === o.category ? 'selected' : ''}>${c}</option>`).join('')}</select></div>
       <div class="field"><label>Area</label><select class="inp" id="tArea"><option value="work" ${o.area === 'work' ? 'selected' : ''}>Work</option><option value="personal" ${o.area !== 'work' ? 'selected' : ''}>Personal</option></select></div></div>
     <div class="field"><label>Remind me before it's due</label><div class="rems">${REMS.map(r => `<span class="rm ${rems.has(r) ? 'on' : ''}" data-r="${r}">${remLabel(r)}</span>`).join('')}</div></div>
     <div class="field"><label>People</label><div id="tPeople">${(o.people || []).map(personRow).join('')}</div><span class="btn g" id="tAddP" style="align-self:flex-start"><i class="ti ti-user-plus"></i>Add person</span></div>
     <div class="field"><label>Tags</label><input class="inp" id="tTags" value="${esc((o.tags || []).join(', '))}" placeholder="e.g. tax, client A, Q1"></div>
   </div>
   <div class="tp" data-p="stp" hidden><div id="tSProg"></div><div class="steps" id="tSteps">${(o.steps || []).filter(s => !s.extra).map(s => stepRow(s, o.date)).join('')}</div><input class="inp" id="tStepNew" placeholder="Add a step and press Enter">
     <div class="stpl">${STEP_TEMPLATES.map(t => `<span data-tpl="${esc(t)}"><i class="ti ti-plus"></i>${esc(t)}</span>`).join('')}</div>
     <div class="stools" id="tSTools"></div>
     ${o.recurring ? `<div class="nsec xsec"><i class="ti ti-pin"></i>Only this time<small>Extra steps for ${esc(niceDate(occ || o.date))} only. Next time starts with just the standard steps.</small></div>
       <div class="steps" id="tXSteps">${(o.steps || []).filter(s => s.extra).map(xRow).join('')}</div><input class="inp" id="tXNew" placeholder="Add a step for this time only and press Enter">` : ''}
     <div class="hint"><b>Tip:</b> Enter adds the next step, paste a list to add many at once, Alt+↑/↓ moves a step. Plan each step on a day and it shows up on Today and the Week board on that day.${o.recurring ? ' Steps and their plan carry over to every repeat; check-offs and one-off date changes belong to this one.' : ''}</div></div>
   <div class="tp" data-p="com" hidden><input class="inp" id="tComQ" placeholder="Search comments" style="margin-bottom:10px;display:none"><div id="tCom" class="coms"></div><div style="display:flex;gap:8px;margin-top:10px"><input class="inp" id="tComNew" placeholder="Write a comment and press Enter"></div></div>
   <div class="tp" data-p="his" hidden><div id="tHis"></div></div>
   <div class="tp" data-p="fil" hidden><div id="tDocs"></div>
     ${(o.links || []).length ? `<div class="nsec" style="margin-top:16px"><i class="ti ti-link"></i>Older links</div>` : ''}<div id="tLinks">${(o.links || []).map(linkRow).join('')}</div></div>
   <div style="display:flex;gap:8px;margin-top:16px"><span class="btn p" id="tSave"><i class="ti ti-check"></i>Save</span>${S.popout ? '<span class="btn g" id="tPop" title="Open as a card in its own window (or double-click the task in a list)"><i class="ti ti-app-window"></i>Pop out</span>' : ''}<span style="flex:1"></span>${!o.recurring && !(o.steps || []).length ? '<span class="btn g" id="tMerge" title="Make it a step of another task"><i class="ti ti-git-merge"></i></span>' : ''}<span class="btn d" id="tDel"><i class="ti ti-trash"></i></span><span class="btn g" id="tClose"><i class="ti ti-x"></i></span></div>
   ${o.recurring ? '<div class="hint">Changes to repeat, people, steps, the sticky note and files apply to every repeat. Status, step check-offs, comments and the due date belong to this one.</div>' : ''}`, 'drawer');
  $$('.kseg [data-k]', d).forEach(b => b.onclick = () => { tKind = b.dataset.k; $$('.kseg [data-k]', d).forEach(x => x.classList.toggle('on', x === b)); });
  $('#tStar').onclick = () => { tPri = tPri ? 0 : 1; $('#tStar').classList.toggle('on', !!tPri); $('#tStar').innerHTML = `<i class="ti ti-star${tPri ? '-filled' : ''}"></i>`; };
  const syncSteps = () => { const rs = $$('#tSteps .st, #tXSteps .st'), dn = rs.filter(r => $('.sck', r).checked).length;
    $('#tSProg').innerHTML = stepsHead() + (dn >= 3 && rs.length >= 8 ? `<span class="sfold" id="tSFold">${S.hideDone ? `<i class="ti ti-eye"></i>Show ${dn} done` : '<i class="ti ti-eye-off"></i>Hide done'}</span>` : '');
    $('#tSteps').classList.toggle('hidedone', !!S.hideDone && dn >= 3 && rs.length >= 8);
    $('#tSFold') && ($('#tSFold').onclick = () => { S.hideDone = !S.hideDone; syncSteps(); }); const tab = $('.tab[data-tab=stp]', d); const rows = $$('#tSteps .st, #tXSteps .st');
    tab.textContent = 'Steps' + (rows.length ? ' ' + rows.filter(r => $('.sck', r).checked).length + '/' + rows.length : ''); if (tab.classList.contains('on')) tab.classList.add('on'); };
  mountOften('tRule', o.rule, () => $('#tDate').value || o.date || occ, null, null);
  $('#tSteps')._due = () => $('#tDate').value || o.date; $('#tSteps')._sync = syncSteps;
  const xs = $('#tXSteps');
  if (xs) {
    $('#tXNew').onkeydown = async e => { const v = e.target.value.trim(); if (e.key !== 'Enter' || !v) return; e.target.value = '';
      const r = await call('step.add', { id, occ, text: v }); xs.insertAdjacentHTML('beforeend', xRow({ id: r.step_id, text: v, done: false })); syncSteps(); refreshQuiet(); };
    xs.onchange = async e => { const row = e.target.closest('.st'); if (!row) return; const sid = row.dataset.xid;
      if (e.target.classList.contains('sck')) { row.classList.toggle('dn', e.target.checked); syncSteps(); await call('task.step', { id, occ, step_id: sid, done: e.target.checked }); }
      else if (e.target.classList.contains('spd')) { const v = e.target.value, l = e.target.closest('.xdate'); l.classList.toggle('set', !!v); $('span', l).textContent = v ? shortDate(v) : 'Plan';
        await call('task.step', { id, occ, step_id: sid, plan: v || null }); }
      else if (e.target.classList.contains('stx')) await call('step.edit', { id, step_id: sid, text: e.target.value });
      refreshQuiet(); };
    xs.onclick = async e => { const xd = e.target.closest('.xdate'); if (xd) { e.preventDefault(); try { $('input', xd).showPicker(); } catch (_) { $('input', xd).focus(); } return; }
      if (e.target.closest('[data-xup]')) { const row = e.target.closest('.st'); const r = await call('step.promote', { id, step_id: row.dataset.xid });
        const p = r.promoted; toast('ti-arrow-bar-to-up', `Now a standard step, #${p.position}${p.lead != null ? `, ${leadShort(String(p.lead))} the due date` : ''}. Every repeat gets it.`);
        closeLayer(); refreshQuiet(); return openTask(id, occ, 'stp'); }
      const b = e.target.closest('[data-xrm]'); if (!b) return; const row = b.closest('.st');
      await call('step.remove', { id, step_id: row.dataset.xid }); row.remove(); syncSteps(); refreshQuiet(); };
  }
  mountStepTools($('#tSTools'), $('#tSteps'), () => $('#tLead').value);
  syncSteps();

  // tabs
  $$('.tab', d).forEach(t => t.onclick = () => { $$('.tab', d).forEach(x => x.classList.toggle('on', x === t)); $$('.tp', d).forEach(p => p.hidden = p.dataset.p !== t.dataset.tab);
    if (t.dataset.tab === 'com') loadComments(); if (t.dataset.tab === 'his') loadHistory(); });
  // status
  $$('.sopt', d).forEach(s => s.onclick = async () => { await call('tracker.set_status', { id, occ, status: s.dataset.s }); $$('.sopt', d).forEach(x => x.classList.toggle('on', x === s)); toast(STATUS[s.dataset.s][2], STATUS[s.dataset.s][0]); refresh(); });
  // reminders, people, steps, links
  $$('.rm', d).forEach(r => r.onclick = () => r.classList.toggle('on'));
  $('#tAddP').onclick = () => { $('#tPeople').insertAdjacentHTML('beforeend', personRow({ role: '', name: '' })); $('#tPeople .pr2:last-child input').focus(); };
  $('#tPeople').onclick = e => { if (e.target.closest('[data-rm]')) e.target.closest('.pr2').remove(); };
  const addStep = text => { $('#tSteps').insertAdjacentHTML('beforeend', stepRow({ text, done: false, lead: null }, $('#tDate').value || o.date)); syncSteps(); };
  $('#tStepNew').onkeydown = e => { if (e.key === 'Enter' && e.target.value.trim()) { addStep(e.target.value.trim()); e.target.value = ''; } };
  $$('[data-tpl]', d).forEach(b => b.onclick = () => addStep(b.dataset.tpl));
  $('#tSteps').onclick = e => { if (e.target.closest('[data-rm]')) { e.target.closest('.st').remove(); syncSteps(); } };
  $('#tSteps').onchange = async e => { const row = e.target.closest('.st'); if (!row) return; const due = $('#tDate').value || o.date;
    if (e.target.classList.contains('sck')) { row.classList.toggle('dn', e.target.checked); syncSteps();
      if (row.dataset.sid) { await call('task.step', { id, occ, step_id: row.dataset.sid, done: e.target.checked }); refresh(); } return; }
    if (e.target.classList.contains('sld')) { const v = e.target.value; row.dataset.auto = due && v !== '' ? minusDays(due, +v) : '';
      const pd = $('.spd', row); if (!pd.classList.contains('cust')) pd.value = row.dataset.auto; syncSteps(); return; }
    if (e.target.classList.contains('spd')) { const v = e.target.value; const ld = $('.sld', row);
      if (v && due && ld.value === '' && v <= due) { ld.value = String(daysBetween(v, due)); if (![...ld.options].some(x => x.value === ld.value)) ld.insertAdjacentHTML('beforeend', `<option value="${ld.value}" selected>${ld.value} days before</option>`); ld.value = String(daysBetween(v, due)); row.dataset.auto = v; }
      e.target.classList.toggle('cust', !!v && v !== row.dataset.auto); syncSteps(); } };
  $('#tSteps').oninput = e => { if (e.target.classList.contains('stx')) syncSteps(); };
  $('#tSteps').onkeydown = null;
  let sdrag = null;
  $('#tSteps').ondragstart = e => { sdrag = e.target.closest('.st'); if (!sdrag || e.target.closest('input,select')) { sdrag = null; e.preventDefault(); return; } sdrag.classList.add('dragging'); };
  $('#tSteps').ondragover = e => { if (!sdrag) return; e.preventDefault(); const over = e.target.closest('.st'); if (!over || over === sdrag) return; const r = over.getBoundingClientRect();
    over.parentNode.insertBefore(sdrag, e.clientY > r.top + r.height / 2 ? over.nextSibling : over); };
  $('#tSteps').ondragend = () => { sdrag?.classList.remove('dragging'); sdrag = null; syncSteps(); };
  const docTab = ds => { const t = $('.tab[data-tab=fil]', d); if (!t) return; const nd = ds.filter(a => a.status === 'needed').length;
    t.innerHTML = 'Docs' + (ds.length ? ' ' + ds.length : '') + (nd ? ` <span class="ndot" title="${nd} waiting on">${nd}</span>` : ''); };
  CUR_TASK = { id, occ, title: o.title, recurring: o.recurring };
  mountTaskDocs($('#tDocs'), { id, occ, recurring: o.recurring }, docTab).then(r => { CUR_TASK.reloadDocs = async (show) => { await r(); if (show) $('.tab[data-tab=fil]', d)?.click(); }; });
  if (startTab) setTimeout(() => $(`.tab[data-tab=${startTab}]`, d)?.click(), 0);
  $('#tLinks').onclick = e => { const row = e.target.closest('.lk'); if (!row) return; if (e.target.closest('[data-rm]')) return row.remove(); call('app.open_path', { target: row.dataset.t }); };
  // comments + history
  let allComs = [];
  const drawComs = () => { const q = ($('#tComQ').value || '').trim().toLowerCase(); const cs = q ? allComs.filter(c => c.text.toLowerCase().includes(q)) : allComs;
    $('#tComQ').style.display = allComs.length > 3 ? '' : 'none';
    $('#tCom').innerHTML = cs.length ? cs.map(c => `<div class="cm" data-cid="${c.id}"><div class="ch"><b>${esc(new Date(c.created_at).toLocaleString([], { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }))}</b>${c.occ ? `<span class="dim">for ${esc(niceDate(c.occ))}</span>` : ''}${c.edited_at ? '<span class="dim">edited</span>' : ''}<span style="flex:1"></span><i class="ti ti-pencil" data-ed="1" title="Edit"></i><i class="ti ti-x" data-del="1" title="Delete"></i></div><div class="ctx">${esc(c.text)}</div></div>`).join('')
      : allComs.length ? '<div class="hint">No comments match.</div>' : '<div class="hint">No comments yet. Keep a running log here: who you emailed, what you are waiting on, what changed.</div>';
    $$('#tCom [data-del]').forEach(x => x.onclick = async () => { await call('comments.delete', { comment_id: x.closest('.cm').dataset.cid }); loadComments(); });
    $$('#tCom [data-ed]').forEach(x => x.onclick = () => { const cm = x.closest('.cm'), c = allComs.find(k => k.id === cm.dataset.cid); const box = $('.ctx', cm);
      box.innerHTML = `<textarea class="inp" style="width:100%;min-height:64px">${esc(c.text)}</textarea><div style="display:flex;gap:6px;justify-content:flex-end;margin-top:6px"><span class="btn g" data-cx>Cancel</span><span class="btn p" data-cs>Save</span></div>`;
      const ta = $('textarea', box); ta.focus(); $('[data-cx]', box).onclick = drawComs;
      $('[data-cs]', box).onclick = async () => { if (!ta.value.trim()) return; await call('comments.update', { comment_id: c.id, text: ta.value }); loadComments(); }; }); };
  async function loadComments() { allComs = await call('comments.list', { id }); drawComs(); }
  $('#tComQ').oninput = drawComs;
  $('#tComNew').onkeydown = async e => { if (e.key === 'Enter' && e.target.value.trim()) { await call('comments.add', { id, text: e.target.value.trim(), occ }); e.target.value = ''; loadComments(); } };
  async function loadHistory() { const h = await call('tracker.history', { id });
    const on = h.filter(x => x.on_time).length;
    $('#tHis').innerHTML = h.length ? `<div class="serif" style="font-size:22px;margin-bottom:10px">${on} of ${h.length} on time</div>` + h.map(x => `<div class="hi"><i class="ti ${x.on_time ? 'ti-circle-check' : 'ti-clock-exclamation'}" style="color:${x.on_time ? '#3DDC97' : '#F5B86B'}"></i><span>${esc(niceDate(x.occ))}</span><span class="dim">done ${esc(new Date(x.done_at).toLocaleDateString([], { month: 'short', day: 'numeric' }))}</span><span style="margin-left:auto" class="mono">${x.on_time ? 'On time' : x.days_late + 'd late'}</span></div>`).join('')
      : '<div class="hint">Nothing completed yet. Each time you finish this, it is logged here with whether it was on time.</div>'; }

  const save = async () => { const date = $('#tDate').value || null; const ld = $('#tLead').value;
    const people = $$('#tPeople .pr2').map(r => ({ role: $('[data-k=role]', r).value.trim(), name: $('[data-k=name]', r).value.trim() })).filter(p => p.name);
    const steps = $$('#tSteps .st').map(s => { const pd = $('.spd', s).value, ld = $('.sld', s).value;
      return { id: s.dataset.sid || undefined, text: $('.stx', s).value, lead: ld === '' ? null : +ld, firm: $('.sfirm', s).checked, done: $('.sck', s).checked, plan: pd && pd !== s.dataset.auto ? pd : null }; }).filter(s => s.text.trim());
    const links = $$('#tLinks .lk').map(r => ({ label: r.dataset.l, target: r.dataset.t }));
    const fields = { title: $('#tTitle').value.trim() || o.title, time: $('#tTime').value || null, category: $('#tCat').value, area: $('#tArea').value, notes: $('#tNotes').value, steps, people, links,
      tags: $('#tTags').value.split(',').map(t => t.trim()).filter(Boolean), reminders: $$('.rm.on', d).map(r => +r.dataset.r), lead_days: ld === '' ? null : +ld,
      kind: tKind, priority: tPri };
    const rp = $('#tRule')._read(), same = $('#tRule')._same(o.rule); let moveTo = null;
    if (o.recurring && rp.rule) { if (occ && date && date !== (o.date || occ)) moveTo = date; }  // asked below: just this one, or every one after
    else fields.date = date;
    if (!same) { fields.rule = rp.rule; if (moveTo) { fields.date = date; moveTo = null; } }
    if (rp.lead != null && !same) fields.lead_days = rp.lead;
    await call('task.update', { id, fields, occ }); closeLayer();
    if (moveTo) await changeDue(id, occ, moveTo, true, fields.title, o.date || occ);
    else toast('ti-check', 'Saved');
    refresh(); };
  $('#tSave').onclick = save; $('#tClose').onclick = closeLayer;
  if ($('#tPop')) $('#tPop').onclick = async () => { await save(); popOut(id, occ); };
  // the same task edited in its own window while this panel is open: take over its note and check-offs
  CUR_TASK.sync = async () => { const n = await call('task.get', { id, occ }).catch(() => null); if (!n || !$('#tNotes')) return;
    if ($('#tNotes').value === (o.notes || '')) $('#tNotes').value = n.notes || ''; o.notes = n.notes;
    (n.steps || []).forEach(s => { const row = $(`.st[data-sid="${s.id}"], .st[data-xid="${s.id}"]`, d); if (row) { $('.sck', row).checked = s.done; row.classList.toggle('dn', !!s.done); } }); syncSteps();
    $$('.sopt', d).forEach(x => x.classList.toggle('on', x.dataset.s === (n.status || (n.done ? 'done' : 'not_started')))); if (!$('.tp[data-p=com]', d).hidden) loadComments(); };
  if ($('#tMerge')) $('#tMerge').onclick = () => pickTaskFor(id, $('#tTitle').value.trim() || o.title);
  d.onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) save(); if (e.key === 'Escape') closeLayer(); };
  $('#tDel').onclick = () => { if (!o.recurring) return confirmModal(`Delete “${o.title}”?`, 'This can’t be undone.', 'Delete', async () => { await call('task.delete', { id }); toast('ti-trash', 'Deleted'); refresh(); });
    layer(`<div class="serif" style="font-size:28px;margin-bottom:8px">Delete “${esc(o.title)}”?</div><div style="color:var(--mut);font-size:13.5px;line-height:1.5">It repeats ${esc((o.rule_text || '').toLowerCase())}. What should go?</div>
      <div class="dchoices"><span data-dc="one"><i class="ti ti-calendar-x"></i><b>Only this one</b><small>Skip ${esc(niceDate(occ || o.date))}. The rest keep coming.</small></span>
      <span data-dc="future"><i class="ti ti-player-stop"></i><b>This and every one after</b><small>Stop repeating from ${esc(niceDate(occ || o.date))}. History stays.</small></span>
      <span data-dc="all" class="red"><i class="ti ti-trash"></i><b>The whole series</b><small>Every repeat and its history.</small></span></div>
      <div style="display:flex;justify-content:flex-end;margin-top:14px"><span class="btn g" id="mNo">Cancel</span></div>`, 'modal');
    $('#mNo').onclick = closeLayer;
    $$('[data-dc]').forEach(b => b.onclick = async () => { const c = b.dataset.dc; closeLayer();
      if (c === 'one') { await call('task.skip', { id, occ }); toast('ti-calendar-x', `Skipped ${niceDate(occ || o.date)}`); }
      else if (c === 'future') { await call('task.end_series', { id, occ }); toast('ti-player-stop', 'Stopped repeating'); }
      else { await call('task.delete', { id }); toast('ti-trash', 'Deleted'); } refresh(); }); };
  setTimeout(() => $('#tTitle').focus(), 50);
}
const personRow = p => `<div class="pr2"><input class="inp" data-k="role" value="${esc(p.role)}" placeholder="Role, e.g. Reviewer" style="width:42%"><input class="inp" data-k="name" value="${esc(p.name)}" placeholder="Name"><span class="btn g" data-rm="1" style="padding:4px 6px"><i class="ti ti-x"></i></span></div>`;
const linkRow = l => `<div class="lk" data-l="${esc(l.label)}" data-t="${esc(l.target)}" title="${esc(l.target)}"><i class="ti ${/^https?:/.test(l.target) ? 'ti-world' : /\.[a-z0-9]{2,5}$/i.test(l.target) ? 'ti-file' : 'ti-folder'}"></i><span>${esc(l.label)}</span><span style="flex:1"></span><i class="ti ti-external-link"></i><i class="ti ti-x" data-rm="1"></i></div>`;
function promptModalKeep(title, label, ph, fn, val = '') {
  // a small prompt layered above the drawer, so the drawer keeps its unsaved edits
  const w = document.createElement('div'); w.className = 'kprompt glass';
  w.innerHTML = `<div class="eyebrow">${esc(title)}</div><input class="inp" placeholder="${esc(ph)}" value="${esc(val || '')}" style="margin:10px 0"><div style="display:flex;gap:8px;justify-content:flex-end"><span class="btn g" data-x>Cancel</span><span class="btn p" data-ok>${val ? 'Save' : 'Add'}</span></div>`;
  document.body.appendChild(w); const i = $('input', w); i.focus(); i.select();
  const ok = () => { const v = i.value.trim(); w.remove(); if (v || val) fn(v); };
  $('[data-ok]', w).onclick = ok; $('[data-x]', w).onclick = () => w.remove(); i.onkeydown = e => { if (e.key === 'Enter') ok(); if (e.key === 'Escape') { e.stopPropagation(); w.remove(); } };
}
const xRow = s => `<div class="st xst ${s.done ? 'dn' : ''}" data-xid="${esc(s.id)}"><i class="ti ti-pin xpin" title="Only this time"></i>
  <input type="checkbox" ${s.done ? 'checked' : ''} class="sck"><input type="text" class="inp stx" value="${esc(s.text)}" placeholder="Step">
  <span class="xup" data-xup="1" title="Make it a standard step for every repeat"><i class="ti ti-arrow-bar-to-up"></i></span><label class="xdate ${s.plan ? 'set' : ''}" title="Plan it on a day"><i class="ti ti-calendar"></i><span>${s.plan ? esc(shortDate(s.plan)) : 'Plan'}</span><input type="date" class="spd xpd" value="${s.plan || ''}"></label><span class="srm" data-xrm="1" title="Remove"><i class="ti ti-x"></i></span></div>`;
const stepRow = (s, due) => { const lead = s.lead == null ? '' : String(s.lead); const auto = due && lead !== '' ? minusDays(due, +lead) : ''; const pd = s.plan || auto;
  const opts = STEP_LEADS.map(([k, l]) => `<option value="${k}" ${k === lead ? 'selected' : ''}>${l}</option>`).join('') + (lead !== '' && !STEP_LEADS.some(([k]) => k === lead) ? `<option value="${lead}" selected>${lead} days before</option>` : '');
  return `<div class="st ${s.done ? 'dn' : ''}" draggable="true" data-sid="${esc(s.id || '')}" data-auto="${auto}"><i class="ti ti-grip-vertical grip" title="Drag to reorder (or Alt+↑/↓)"></i>
  <input type="checkbox" ${s.done ? 'checked' : ''} class="sck"><input type="text" class="inp stx" value="${esc(s.text)}" placeholder="Step">
  <span class="sdate ${pd ? '' : 'none'} ${s.plan_custom ? 'cust' : ''} ${s.firm ? 'firm' : ''}" title="${pd ? 'Planned ' + niceDate(pd) + (lead !== '' ? ' · ' + leadShort(lead) + ' due, every repeat' : '') : 'Plan this step on a day'}">${chipHtml(pd, lead, s.firm)}</span>
  <div class="sdp glass"><label>Plan this step on</label><input type="date" class="inp spd ${s.plan_custom ? 'cust' : ''}" value="${pd}">
    <label>For every repeat</label><select class="inp sld">${opts}</select>
    <label class="sfl"><input type="checkbox" class="sfirm" ${s.firm ? 'checked' : ''}><span><b>Firm date</b> it must happen that day. Off: anytime before the due date, and it rolls forward if missed.</span></label>
    <span class="btn g sm" data-clr><i class="ti ti-calendar-off"></i>No date</span></div>
  <span class="srm" data-rm="1" title="Remove"><i class="ti ti-x"></i></span></div>`; };

function confirmModal(title, body, ok, fn) {
  const m = layer(`<div class="serif" style="font-size:28px;margin-bottom:8px">${esc(title)}</div><div style="color:var(--mut);font-size:13.5px;line-height:1.5">${esc(body)}</div>
  <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:22px"><span class="btn g" id="mNo">Cancel</span><span class="btn p" id="mOk">${esc(ok)}</span></div>`, 'modal');
  $('#mNo').onclick = closeLayer; $('#mOk').onclick = async () => { closeLayer(); await fn(); };
}
function promptModal(title, label, ph, fn) {
  layer(`<div class="serif" style="font-size:28px;margin-bottom:14px">${esc(title)}</div><div class="field"><label>${esc(label)}</label><input class="inp" id="mIn" placeholder="${esc(ph)}"></div>
  <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:8px"><span class="btn g" id="mNo">Cancel</span><span class="btn p" id="mOk">Create</span></div>`, 'modal');
  const go_ = async () => { const v = $('#mIn').value.trim(); if (!v) { $('#mIn').focus(); return; } closeLayer(); await fn(v); };
  $('#mNo').onclick = closeLayer; $('#mOk').onclick = go_; $('#mIn').onkeydown = e => { if (e.key === 'Enter') go_(); if (e.key === 'Escape') closeLayer(); }; setTimeout(() => $('#mIn').focus(), 30);
}
function newTaskModal(date) {
  layer(`<div class="eyebrow">New task · ${niceDate(date)}</div><div class="capture glass" style="margin-top:12px"><i class="ti ti-sparkles sp"></i><input id="mIn" placeholder="What needs doing? Add a time like “3pm”"></div>
  <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px"><span class="btn g" id="mNo">Cancel</span><span class="btn p" id="mOk">Add</span></div>`, 'modal');
  const go_ = async () => { const v = $('#mIn').value.trim(); if (!v) return; const p = await call('parse', { text: v }); closeLayer(); await call('task.create', { title: p.title, date: p.date && p.date !== todayIso() ? p.date : date, time: p.time, rule: p.rule, category: p.category }); toast('ti-circle-check', 'Added'); refresh(); };
  $('#mNo').onclick = closeLayer; $('#mOk').onclick = go_; $('#mIn').onkeydown = e => { if (e.key === 'Enter') go_(); if (e.key === 'Escape') closeLayer(); }; setTimeout(() => $('#mIn').focus(), 30);
}
function habitModal() {
  let icon = HICONS[0];
  layer(`<div class="serif" style="font-size:28px;margin-bottom:14px">New habit</div><div class="field"><label>Name</label><input class="inp" id="mIn" placeholder="Read 20 pages"></div>
  <div class="field"><label>Icon</label><div style="display:flex;gap:6px;flex-wrap:wrap" id="mIc">${HICONS.map((c, i) => `<span class="ibtn glass" data-ic="${c}" style="${i ? '' : 'color:var(--ac);border-color:var(--ac)'}"><i class="ti ${c}"></i></span>`).join('')}</div></div>
  <div class="field"><label>Category</label><select class="inp" id="mCat">${Object.keys(CAT).map(c => `<option ${c === 'Health' ? 'selected' : ''}>${c}</option>`).join('')}</select></div>
  <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:8px"><span class="btn g" id="mNo">Cancel</span><span class="btn p" id="mOk">Create habit</span></div>`, 'modal');
  $$('[data-ic]').forEach(b => b.onclick = () => { icon = b.dataset.ic; $$('[data-ic]').forEach(x => { x.style.color = x === b ? 'var(--ac)' : ''; x.style.borderColor = x === b ? 'var(--ac)' : ''; }); });
  const go_ = async () => { const v = $('#mIn').value.trim(); if (!v) { $('#mIn').focus(); return; } closeLayer(); await call('habits.create', { name: v, icon, category: $('#mCat').value }); toast('ti-flame', 'Habit added. Tap its ring each day.'); refresh(); };
  $('#mNo').onclick = closeLayer; $('#mOk').onclick = go_; $('#mIn').onkeydown = e => { if (e.key === 'Enter') go_(); }; setTimeout(() => $('#mIn').focus(), 30);
}

const JUMPS = [['today', 'ti-sun-high', 'Today'], ['tracker', 'ti-list-check', 'Tracker'], ['week', 'ti-layout-columns', 'Week'], ['cal', 'ti-calendar-month', 'Calendar'], ['today', 'ti-inbox', 'Not planned yet'], ['notes', 'ti-notebook', 'Notes'], ['habits', 'ti-flame', 'Habits'], ['ins', 'ti-chart-arcs', 'Insights'], ['themes', 'ti-palette', 'Themes'], ['settings', 'ti-settings', 'Settings']];
function palette() {
  const p = layer(`<input id="pq" placeholder="Search tasks and notes, jump to a view, or type a new task…" autocomplete="off"><div class="res" id="pr"></div>`, 'palette');
  let sel = 0, rows = [];
  const render = async () => { const q = $('#pq').value.trim(); const ql = q.toLowerCase();
    rows = JUMPS.filter(j => !q || j[2].toLowerCase().includes(ql)).map(j => ({ icon: j[1], label: 'Go to ' + j[2], sub: 'View', run: () => go(j[0]) }));
    if (q) { const r = await API.call('search', withArea('search', { q })).catch(() => ({ tasks: [], pages: [] }));
      rows.push(...r.tasks.map(t => ({ icon: t.done ? 'ti-circle-check' : 'ti-circle', label: t.title, sub: t.recurring ? (t.rule_text || 'Repeats') : niceDate(t.date), run: () => openTask(t.id, t.occ) })));
      rows.push(...r.pages.map(pg => ({ icon: 'ti-notebook', label: pg.title || 'Untitled page', sub: 'Note', run: async () => { S.nb = pg.notebook_id; await go('notes'); const i = S.pages.findIndex(x => x.id === pg.id); if (i >= 0) { S.page = i; drawSheets(); syncPaper(); } } })));
      rows.push({ icon: 'ti-plus', label: `Add task “${q}”`, sub: 'Enter', run: async () => { const o = await call('task.create', { text: q }); toast('ti-circle-check', `Added “${o.title}”`); refresh(); } }); }
    sel = Math.min(sel, rows.length - 1); $('#pr').innerHTML = rows.map((r, i) => `<div class="pr ${i === sel ? 'on' : ''}" data-i="${i}"><i class="ti ${r.icon}"></i>${esc(r.label)}<span class="s">${esc(r.sub)}</span></div>`).join('');
    $$('#pr .pr').forEach(el => el.onclick = () => { closeLayer(); rows[+el.dataset.i].run(); }); };
  let t; $('#pq').oninput = () => { sel = 0; clearTimeout(t); t = setTimeout(render, 90); };
  $('#pq').onkeydown = e => { if (e.key === 'ArrowDown') { sel = Math.min(rows.length - 1, sel + 1); e.preventDefault(); render(); } if (e.key === 'ArrowUp') { sel = Math.max(0, sel - 1); e.preventDefault(); render(); }
    if (e.key === 'Enter' && rows[sel]) { const r = rows[sel]; closeLayer(); r.run(); } if (e.key === 'Escape') closeLayer(); };
  render(); setTimeout(() => $('#pq').focus(), 20);
}

// =====================================================================
// TRACKER: the master list of everything you are responsible for
// =====================================================================
const STATUS = { not_started: ['Not started', '#9FB4FF', 'ti-circle-dashed'], in_progress: ['In progress', '#00E5FF', 'ti-progress'], waiting: ['Waiting', '#F5B86B', 'ti-hourglass'], past_due: ['Past due', '#FF6B7D', 'ti-alert-triangle'], done: ['Done', '#3DDC97', 'ti-circle-check'] };
const SET_STATUSES = ['not_started', 'in_progress', 'waiting', 'done'];
const pill = (st) => { const [l, c, i] = STATUS[st] || STATUS.not_started; return `<span class="stp" style="--c:${c}"><i class="ti ${i}"></i>${l}</span>`; };
const FILTERS = [['all', 'All'], ['week', 'This week'], ['due_soon', 'Due soon'], ['past_due', 'Past due'], ['priority', 'Priority'], ['firm', 'Firm deadlines'], ['recurring', 'Recurring'], ['one_time', 'One-time'], ['done', 'Done']];
const stepTxt = r => r.steps?.length ? `<span class="sbar" title="${r.steps_done} of ${r.steps.length} steps"><i style="width:${Math.round(100 * r.steps_done / r.steps.length)}%"></i></span>${r.steps_done}/${r.steps.length}${r.next_step ? ` · next: ${esc(r.next_step.text)}${r.next_step.plan ? ' ' + esc(niceDate(r.next_step.plan)) : ''}` : ''}` : '';
function dueChip(r) {
  if (!r.next_due) return '<span class="dim">—</span>';
  const d = r.days_until; const txt = d === 0 ? 'Today' : d === 1 ? 'Tomorrow' : d < 0 ? `${-d}d late` : `in ${d}d`;
  const cls = d < 0 ? 'late' : d <= 3 ? 'soon' : '';
  return `<div class="due"><b>${esc(niceDate(r.next_due))}${r.weekend && r.status !== 'done' ? ' <i class="ti ti-alert-circle wkd" title="Due on a weekend: plan to finish it by Friday"></i>' : ''}</b><span class="dc ${cls}">${txt}</span></div>`;
}
const peopleTxt = (ps) => (ps || []).map(p => `<span class="pp2" title="${esc(p.role || '')}">${esc(p.name)}</span>`).join('') || '<span class="dim">—</span>';

V.tracker = async () => {
  S.tf = S.tf || 'all'; S.tmode = S.tmode || 'week';
  S.tweek = S.tweek || iso(mondayOf(new Date()));
  if (S.tf === 'week') { S.tf = 'all'; S.tmode = 'week'; }
  const [rows, all, wk] = await Promise.all([
    S.tmode === 'week' ? [] : call('tracker.list', { filter: S.tf, q: S.tq || undefined, category: S.tcat || undefined }),
    call('tracker.list', { filter: 'all' }),
    S.tmode === 'week' ? call('tracker.week', { start: S.tweek, q: S.tq || undefined, category: S.tcat || undefined }) : null]);
  const n = k => all.filter(k).length;
  const stats = [['Past due', n(r => r.status === 'past_due'), '#FF6B7D', 'past_due'], ['Due in 7 days', n(r => r.status !== 'past_due' && r.status !== 'done' && r.days_until != null && r.days_until <= 7), 'var(--ac)', 'due_soon'],
    ['In progress', n(r => r.status === 'in_progress'), 'var(--gold)', 'all'], ['Recurring', n(r => r.recurring), '#9FB4FF', 'recurring']];
  let body;
  if (S.tmode === 'week') body = weekList(wk);
  else if (S.tmode === 'docs') body = await docsBody();
  else if (!rows.length) body = `<div class="glass card">${empty('ti-list-check', S.tf === 'all' && !S.tq ? 'Your master list is empty.' : 'Nothing matches.', S.tf === 'all' && !S.tq ? 'Add the things you are responsible for: reports, renewals, bills, projects. Set how often they repeat and ToDo It tracks every due date for you.' : 'Try another filter.')}</div>`;
  else if (S.tmode === 'board') {
    const cols = ['past_due', 'not_started', 'in_progress', 'waiting', 'done'];
    body = `<div class="tboard">${cols.map(c => { const its = rows.filter(r => r.status === c); return `<div class="tcol glass" data-st="${c}"><div class="tch">${pill(c)}<span class="dim">${its.length}</span></div>
      ${its.map(r => `<div class="tcard ${r.priority ? 'pri' : ''}" draggable="true" data-id="${r.id}" data-occ="${r.occ || ''}"><div class="n">${r.priority ? '<i class="ti ti-star-filled" style="color:var(--gold)"></i> ' : ''}${esc(r.title)}${r.kind === 'firm' ? ' ' + lockTag('firm') : ''}</div>${r.steps?.length ? `<div class="m">${stepTxt(r)}</div>` : ''}<div class="m">${r.next_due ? esc(niceDate(r.next_due)) : 'No date'} · ${esc(r.frequency)}</div>
        ${r.people?.length ? `<div class="m">${r.people.map(p => esc(p.name)).join(', ')}</div>` : ''}<span class="cb2" style="background:${catColor(r.category)}"></span></div>`).join('') || '<div class="dim" style="font-size:12px;padding:8px 2px">Drop here</div>'}</div>`; }).join('')}</div>`;
  } else {
    body = `<div class="glass ttable"><div class="tr th"><span></span><span>Task</span><span>Next due</span><span>Start work</span><span>Status</span><span>People</span><span>Last done</span><span>On time</span><span></span></div>
    ${rows.map(r => `<div class="tr ${r.priority ? 'pri' : ''}" data-id="${r.id}" data-occ="${r.occ || ''}">
      <span class="cbx ${r.status === 'done' ? 'on' : ''}" data-done="1" title="Mark done"><i class="ti ti-check"></i></span>
      <span class="tt"><b><span class="star sm ${r.priority ? 'on' : ''}" data-pri="1" title="${r.priority ? 'Priority' : 'Mark as priority'}"><i class="ti ti-star${r.priority ? '-filled' : ''}"></i></span>${esc(r.title)}${lockTag(r.kind)}<span class="snote ${r.notes ? 'has' : ''}" data-note="1" title="${r.notes ? esc(r.notes.slice(0, 160)) : 'Add a sticky note'}"><i class="ti ti-note"></i></span></b>
        <small><i class="ti ${r.recurring ? 'ti-repeat' : 'ti-point'}"></i>${esc(r.frequency)}${r.area === 'work' ? ' · <span class="wtag">Work</span>' : ''}${r.comments ? ` · <i class="ti ti-message"></i>${r.comments}` : ''}${(r.links || []).length + (r.docs || 0) ? ` · <i class="ti ti-paperclip"></i>${(r.links || []).length + (r.docs || 0)}` : ''}${r.docs_needed ? ` · <span class="needb"><i class="ti ti-hourglass"></i>${r.docs_needed} waiting on</span>` : ''}${r.mail_new ? ` · <span class="mnew" data-mailnew title="New replies to emails on this task"><i class="ti ti-mail"></i>${r.mail_new} new</span>` : ''}</small>
        ${r.steps?.length ? `<small class="ssum">${stepTxt(r)}</small>` : ''}</span>
      <span>${dueChip(r)}</span>
      <span class="mono">${r.start_work ? esc(niceDate(r.start_work)) : '<span class="dim">—</span>'}</span>
      <span><span class="stbtn" data-st="1">${pill(r.status)}<i class="ti ti-chevron-down"></i></span></span>
      <span class="ppl">${peopleTxt(r.people)}</span>
      <span class="mono">${r.last_done ? esc(niceDate(r.last_done.slice(0, 10))) : '<span class="dim">—</span>'}</span>
      <span class="mono">${r.on_time_pct == null ? '<span class="dim">—</span>' : r.on_time_pct + '%'}</span>
      <span class="cat" style="background:${catColor(r.category)}" title="${esc(r.category)}"></span></div>`).join('')}</div>`;
  }
  return `<div class="vh"><div><div class="eyebrow">Master list</div><div class="h1 s">Everything you <em>track</em>.</div>
    <div class="sub">${S.tmode === 'week' ? 'Week by week: everything to start, work on or finish, what is past due, and a record of what got done.' : "Everything you're responsible for, work or personal, in one place. Repeating ones show their next due date, so nothing slips."}</div></div>
    <div style="display:flex;gap:8px;align-items:center"><div class="seg glass"><span class="btn ${S.tmode === 'week' ? 'on' : ''}" data-mode="week"><i class="ti ti-calendar-week"></i>Week</span><span class="btn ${S.tmode === 'table' ? 'on' : ''}" data-mode="table"><i class="ti ti-list"></i>All</span><span class="btn ${S.tmode === 'board' ? 'on' : ''}" data-mode="board"><i class="ti ti-layout-kanban"></i>Board</span><span class="btn ${S.tmode === 'docs' ? 'on' : ''}" data-mode="docs"><i class="ti ti-paperclip"></i>Documents</span></div>
    <span class="btn" id="tExport"><i class="ti ti-file-spreadsheet"></i>Export to Excel</span><span class="btn p" id="tNew"><i class="ti ti-plus"></i>Add to tracker</span></div></div>
  <div class="tstats">${stats.map(([l, v, c, f]) => `<div class="glass card tsc" data-f="${f}"><div class="v" style="color:${c}">${v}</div><div class="l">${l}</div></div>`).join('')}</div>
  <div class="tbar"><div class="seg glass" ${S.tmode === 'docs' || S.tmode === 'week' ? 'style="display:none"' : ''}>${FILTERS.filter(f => f[0] !== 'week').map(([k, l]) => `<span class="btn ${S.tf === k ? 'on' : ''}" data-f="${k}">${l}</span>`).join('')}</div>
    ${S.tmode === 'week' ? (() => { const ws = parseIso(S.tweek), we = addDays(ws, 6), cur = iso(mondayOf(new Date())); const tag = S.tweek === cur ? 'This week' : S.tweek < cur ? 'Past week' : 'Upcoming week';
      return `<div class="wnav"><span class="btn" data-tw="-7" title="Previous week"><i class="ti ti-chevron-left"></i></span><span class="wl"><b>Sun ${MONTHS[ws.getMonth()].slice(0, 3)} ${ws.getDate()} – Sat ${MONTHS[we.getMonth()].slice(0, 3)} ${we.getDate()}</b><small>${tag}</small></span><span class="btn" data-tw="7" title="Next week"><i class="ti ti-chevron-right"></i></span>${S.tweek !== cur ? '<span class="btn p" data-tw="0"><i class="ti ti-calendar-event"></i>This week</span>' : ''}</div>`; })() : ''}<span style="flex:1"></span>
    <select class="inp" id="tCatF" style="width:150px;${S.tmode === 'docs' ? 'display:none' : ''}"><option value="">All categories</option>${Object.keys(CAT).map(c => `<option ${c === S.tcat ? 'selected' : ''}>${c}</option>`).join('')}</select>
    <input class="inp" id="tQ" placeholder="Filter by name, person, tag…" value="${esc(S.tq || '')}" style="width:240px"></div>
  ${body}`;
};
V.tracker.wire = () => {
  $$('[data-mode]').forEach(b => b.onclick = () => { S.tmode = b.dataset.mode; refresh(); });
  $$('[data-df]').forEach(b => b.onclick = () => { S.df = b.dataset.df; refresh(); });
  if ($('#dView')) bindDocs($('#dView'), { all: true }, refresh);
  $$('.tbar [data-f], .tsc[data-f]').forEach(b => b.onclick = () => { S.tf = b.dataset.f; if (S.tmode === 'week' || S.tmode === 'docs') S.tmode = 'table'; refresh(); });
  wireWeekList();
  $('#tCatF').onchange = e => { S.tcat = e.target.value; refresh(); };
  let qt; $('#tQ').oninput = e => { clearTimeout(qt); qt = setTimeout(async () => { S.tq = e.target.value; await refresh(); const q = $('#tQ'); q.focus(); q.setSelectionRange(q.value.length, q.value.length); }, 300); };
  $('#tNew').onclick = () => trackerModal();
  $('#tExport').onclick = exportExcel;
  $$('.ttable:not(.wlist) .tr[data-id]').forEach(r => r.onclick = async e => {
    const id = r.dataset.id, occ = r.dataset.occ || null;
    if (e.target.closest('[data-done]')) { const done = !e.target.closest('[data-done]').classList.contains('on'); await call('task.complete', { id, occ, done }); toast('ti-circle-check', done ? 'Marked done' : 'Reopened'); return refresh(); }
    if (e.target.closest('[data-st]')) return statusMenu(e.target.closest('[data-st]'), id, occ);
    if (e.target.closest('[data-pri]')) { const on = !e.target.closest('[data-pri]').classList.contains('on'); await call('task.update', { id, fields: { priority: on ? 1 : 0 } }); toast('ti-star', on ? 'Marked as priority' : 'Priority removed'); return refresh(); }
    if (e.target.closest('[data-note]')) return stickyPop(e.target.closest('[data-note]'), id);
    openTask(id, occ);
  });
  $$('[data-tw]').forEach(b => b.onclick = () => { const n = +b.dataset.tw; S.tweek = n ? iso(addDays(parseIso(S.tweek), n)) : iso(mondayOf(new Date())); refresh(); });
  $$('.tcard').forEach(c => { c.ondragstart = e => { e.dataTransfer.setData('text/plain', JSON.stringify({ id: c.dataset.id, occ: c.dataset.occ || null })); c.classList.add('drag'); };
    c.ondragend = () => c.classList.remove('drag'); c.onclick = () => openTask(c.dataset.id, c.dataset.occ || null); });
  $$('.tcol').forEach(col => { col.ondragover = e => { e.preventDefault(); col.classList.add('over'); }; col.ondragleave = () => col.classList.remove('over');
    col.ondrop = async e => { e.preventDefault(); col.classList.remove('over'); const st = col.dataset.st; if (st === 'past_due') return toast('ti-info-circle', 'Past due is set by the date. Move the due date instead.');
      const { id, occ } = JSON.parse(e.dataTransfer.getData('text/plain')); await call('tracker.set_status', { id, occ, status: st }); toast(STATUS[st][2], `Moved to ${STATUS[st][0]}`); refresh(); }; });
};
// ---- the weekly list (default Tracker view): like the original app's week view, with sections
const WSEC = [['past_due', 'Past due', 'ti-alert-triangle', 'Carried over until they are done'], ['due', 'Due this week', 'ti-calendar-due', ''],
  ['working', 'Work on this week', 'ti-hammer', 'Started: due later'], ['quick', 'Quick tasks', 'ti-bolt', 'One-offs added on Today or the Week board'], ['done', 'Done this week', 'ti-circle-check', 'The record of what got finished']];
const DOT_DAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
function weekDue(r) {
  const d = r.days_until, late = r.status === 'past_due';
  const txt = r.status === 'done' ? (r.days_late ? `${r.days_late}d late` : 'On time') : late ? `${r.late_by} day${r.late_by === 1 ? '' : 's'} late` : d === 0 ? 'Due today' : d === 1 ? 'Due tomorrow' : d < 0 ? '' : `in ${d}d`;
  const cls = r.status === 'done' ? (r.days_late ? 'soon' : 'ok') : late ? 'late' : d === 0 ? 'today' : d === 1 ? 'tmrw' : '';
  return `<div class="due"><b>${esc(niceDate(r.due))}${r.weekend && r.status !== 'done' ? ' <i class="ti ti-alert-circle wkd" title="Due on a weekend: plan to finish it by Friday"></i>' : ''}</b><span class="dc ${cls}">${txt}</span>
    ${r.extended_from ? `<span class="ext" title="One-time extension: the repeat keeps its usual day"><i class="ti ti-arrow-forward-up"></i>Extended from ${esc(shortDate(r.extended_from))}</span>` : r.rolled_from ? `<span class="ext"><i class="ti ti-arrow-forward-up"></i>Moved from ${esc(shortDate(r.rolled_from))}</span>` : ''}</div>`;
}
function weekRow(r) {
  const done = r.status === 'done';
  if (r.section === 'quick') return quickRow(r);
  return `<div class="tr wr ${r.priority ? 'pri' : ''} ${done ? 'wdone' : ''} ${r.status === 'past_due' ? 'wlate' : ''} ${!done && r.status !== 'past_due' && r.days_until === 0 ? 'wtoday' : ''}" data-id="${r.id}" data-occ="${r.occ || ''}" data-due="${r.due}" data-rec="${r.recurring ? 1 : ''}">
    <span class="cbx ${done ? 'on' : ''}" data-done="1" title="${done ? 'Reopen' : 'Mark done'}"><i class="ti ti-check"></i></span>
    <span class="tt"><b><span class="star sm ${r.priority ? 'on' : ''}" data-pri="1" title="${r.priority ? 'Priority' : 'Mark as priority'}"><i class="ti ti-star${r.priority ? '-filled' : ''}"></i></span>${esc(r.title)}${lockTag(r.kind)}<span class="snote ${r.notes ? 'has' : ''}" data-note="1" title="${r.notes ? esc(r.notes.slice(0, 160)) : 'Add a sticky note'}"><i class="ti ti-note"></i></span></b>
      <small><i class="ti ${r.recurring ? 'ti-repeat' : 'ti-point'}"></i>${esc(r.frequency)}${r.area === 'work' ? ' · <span class="wtag">Work</span>' : ''}${r.comments ? ` · <i class="ti ti-message"></i>${r.comments}` : ''}${(r.links || []).length + (r.docs || 0) ? ` · <i class="ti ti-paperclip"></i>${(r.links || []).length + (r.docs || 0)}` : ''}${r.docs_needed ? ` · <span class="needb"><i class="ti ti-hourglass"></i>${r.docs_needed} waiting on</span>` : ''}${r.mail_new ? ` · <span class="mnew" data-mailnew><i class="ti ti-mail"></i>${r.mail_new} new</span>` : ''}</small>
      ${r.steps?.length ? `<small class="ssum">${stepTxt(r)}</small>` : ''}</span>
    <span class="wdue">${weekDue(r)}<span class="wmv" data-mv="1" title="Change this due date"><i class="ti ti-calendar-event"></i><input type="date" class="mvd" value="${r.due}"></span></span>
    <span class="mono">${r.start_work ? esc(niceDate(r.start_work)) : '<span class="dim">—</span>'}</span>
    <span>${done ? `<span class="wdn"><i class="ti ti-circle-check"></i>${esc(niceDate(r.done_at.slice(0, 10)))}</span>` : `<span class="stbtn" data-st="1">${pill(r.status)}<i class="ti ti-chevron-down"></i></span>`}</span>
    <span class="ppl">${peopleTxt(r.people)}</span>
    <span class="mono">${r.on_time_pct == null ? '<span class="dim">—</span>' : r.on_time_pct + '%'}</span>
    <span class="cat" style="background:${catColor(r.category)}" title="${esc(r.category)}"></span></div>`;
}
function quickRow(r) {
  const done = r.status === 'done';
  return `<div class="tr wr wq ${done ? 'wdone' : ''} ${!done && r.days_until === 0 ? 'wtoday' : ''}" data-id="${r.id}" data-occ="" data-due="${r.due}">
    <span class="cbx ${done ? 'on' : ''}" data-done="1" title="${done ? 'Reopen' : 'Mark done'}"><i class="ti ti-check"></i></span>
    <span class="tt"><b>${esc(r.title)}${r.area === 'work' ? ' <span class="wtag">Work</span>' : ''}</b></span>
    <span class="wqd ${!done && r.days_until === 0 ? 'today' : ''}">${done ? `<i class="ti ti-circle-check"></i>Done ${esc(niceDate(r.done_at.slice(0, 10)))}` : esc(niceDate(r.due))}</span>
    <span class="wmv" data-mv="1" title="Change the day"><i class="ti ti-calendar-event"></i><input type="date" class="mvd" value="${r.due}"></span>
    <span class="cat" style="background:${catColor(r.category)}"></span></div>`;
}
function weekList(w) {
  const t = iso(new Date());
  const dailies = w.daily.length ? `<div class="wsec"><div class="wsh"><i class="ti ti-repeat"></i>Every day<span class="n">${w.daily.length}</span><small>Tick a day's dot when it's done</small></div>
    ${w.daily.map(r => `<div class="tr wr wdaily ${r.priority ? 'pri' : ''}" data-id="${r.id}"><span></span><span class="tt"><b>${esc(r.title)}${lockTag(r.kind)}</b><small><i class="ti ti-repeat"></i>${esc(r.frequency)} · ${r.done_n} of ${r.total} done${r.missed_n ? ` · <span class="red">${r.missed_n} missed</span>` : ''}</small></span>
      <span class="dots">${r.dots.map((d, i) => `<span class="wdot ${d.state || 'off'}" ${d.occ ? `data-dot="${d.occ}" title="${esc(niceDate(d.date))}: ${d.state === 'done' ? 'done (click to undo)' : d.state === 'missed' ? 'missed (click to mark done)' : 'click when done'}"` : ''}>${DOT_DAYS[i]}</span>`).join('')}</span>
      <span class="ppl">${peopleTxt(r.people)}</span><span></span><span class="cat" style="background:${catColor(r.category)}"></span></div>`).join('')}</div>` : '';
  const secs = WSEC.map(([k, l, ic, hint]) => { const rs = w.rows.filter(r => r.section === k); if (!rs.length) return '';
    return `<div class="wsec s-${k}"><div class="wsh"><i class="ti ${ic}"></i>${l}<span class="n">${rs.length}</span>${hint ? `<small>${hint}</small>` : ''}</div>${rs.map(weekRow).join('')}</div>`; }).join('');
  if (!secs && !dailies) return `<div class="glass card">${empty('ti-calendar-week', w.current ? 'Nothing to work on this week.' : 'Nothing in this week.', 'Tasks show here from their start-work date until they are due. Set "Start work" days ahead on a task to see it early.')}</div>`;
  const c = w.counts;
  return `<div class="wsum">${c.past_due ? `<span class="wpill late"><i class="ti ti-alert-triangle"></i>${c.past_due} past due</span>` : ''}<span class="wpill"><i class="ti ti-calendar-due"></i>${c.due} due</span><span class="wpill"><i class="ti ti-hammer"></i>${c.working} in progress</span><span class="wpill ok"><i class="ti ti-circle-check"></i>${c.done} done</span>${w.start > t ? '<span class="dim" style="font-size:12px">Upcoming: past due items only show in the current week</span>' : ''}</div>
  <div class="glass ttable wlist"><div class="tr th"><span></span><span>Task</span><span>Due</span><span>Start work</span><span>Status</span><span>People</span><span>On time</span><span></span></div>${secs}${dailies}</div>`;
}
function wireWeekList() {
  $$('.wlist .wr[data-id]:not(.wdaily)').forEach(r => r.onclick = async e => {
    const id = r.dataset.id, occ = r.dataset.occ || null;
    if (e.target.closest('[data-mv]')) { const inp = $('.mvd', r); if (e.target !== inp) { try { inp.showPicker(); } catch { inp.focus(); } } return; }
    if (e.target.closest('[data-done]')) { const done = !e.target.closest('[data-done]').classList.contains('on'); await call('task.complete', { id, occ, done });
      toast('ti-circle-check', done ? 'Done: kept in this week as a record' : 'Reopened', done ? async () => { await call('task.complete', { id, occ, done: false }); refresh(); } : null); return refresh(); }
    if (e.target.closest('[data-st]')) return statusMenu(e.target.closest('[data-st]'), id, occ);
    if (e.target.closest('[data-pri]')) { const on = !e.target.closest('[data-pri]').classList.contains('on'); await call('task.update', { id, fields: { priority: on ? 1 : 0 } }); return refresh(); }
    if (e.target.closest('[data-note]')) return stickyPop(e.target.closest('[data-note]'), id);
    openTask(id, occ);
  });
  $$('.wlist .mvd').forEach(inp => inp.onchange = async () => { const r = inp.closest('.wr'); if (!inp.value || inp.value === r.dataset.due) return;
    await changeDue(r.dataset.id, r.dataset.occ || null, inp.value, !!r.dataset.rec, $('.tt b', r).textContent.trim(), r.dataset.due); refresh(); });
  $$('.wlist .wdaily').forEach(r => r.onclick = async e => { const dot = e.target.closest('[data-dot]');
    if (!dot) return openTask(r.dataset.id, null);
    await call('task.complete', { id: r.dataset.id, occ: dot.dataset.dot, done: !dot.classList.contains('done') }); refresh(); });
}
// Recurring tasks: ask whether a new due date is a one-time extension or a permanent change.
function askScope(title, from, to) {
  return new Promise(res => {
    layer(`<div class="serif" style="font-size:26px;margin-bottom:6px">Move “${esc(title)}” to ${esc(niceDate(to))}?</div><div style="color:var(--mut);font-size:13.5px;line-height:1.5">It's due ${esc(shortDate(from))} and it repeats. Which ones move?</div>
      <div class="dchoices"><span data-sc="one"><i class="ti ti-arrow-forward-up"></i><b>Just this one</b><small>A one-time extension. It shows as “Extended from ${esc(shortDate(from))}”; later ones keep their usual day.</small></span>
      <span data-sc="future"><i class="ti ti-calendar-repeat"></i><b>This and every one after</b><small>The repeat moves to the new day from now on. Finished ones stay in the record.</small></span></div>
      <div style="display:flex;justify-content:flex-end;margin-top:14px"><span class="btn g" id="mNo">Cancel</span></div>`, 'modal');
    $('#mNo').onclick = () => { closeLayer(); res(null); };
    $$('[data-sc]').forEach(b => b.onclick = () => { closeLayer(); res(b.dataset.sc); });
  });
}
async function changeDue(id, occ, to, recurring, title, from) {
  const scope = recurring ? await askScope(title, from, to) : 'one';
  if (!scope) return false;
  const o = await call('task.reschedule', { id, occ, to, scope });
  toast('ti-calendar-event', scope === 'future' ? `From now on: due ${niceDate(to)} and every repeat after` : `Due ${niceDate(to)}${recurring ? ' (just this one)' : ''}`,
    scope === 'one' ? async () => { await call('task.move', { id, occ: o.occ || to, to: occ || from }); refresh(); } : null);
  return true;
}

async function stickyPop(anchor, id) {
  $('.spop')?.remove(); const o = await call('task.get', { id }); const r = anchor.getBoundingClientRect();
  const m = document.createElement('div'); m.className = 'spop sticky-note';
  m.style.left = Math.min(innerWidth - 340, r.left) + 'px'; m.style.top = Math.min(innerHeight - 280, r.bottom + 8) + 'px';
  m.innerHTML = `<div class="snh"><i class="ti ti-note"></i>${esc(o.title)}<span style="flex:1"></span>${S.popout ? '<i class="ti ti-app-window" data-pop title="Open in its own window" style="cursor:pointer"></i>' : ''}<i class="ti ti-x" data-x title="Close"></i></div><textarea placeholder="Sticky note: how it's done, who to ask, where things live…">${esc(o.notes || '')}</textarea><div class="sns">Saves as you type</div>`;
  document.body.appendChild(m); const ta = $('textarea', m); ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
  let t, dirty = false; const saveN = async () => { if (!dirty) return; dirty = false; await call('task.update', { id, fields: { notes: ta.value } }); $('.sns', m).textContent = 'Saved'; };
  ta.oninput = () => { dirty = true; $('.sns', m).textContent = 'Saving…'; clearTimeout(t); t = setTimeout(saveN, 500); };
  const close = async () => { clearTimeout(t); await saveN(); m.remove(); removeEventListener('mousedown', out); refresh(); };
  const out = ev => { if (!m.contains(ev.target)) close(); };
  if ($('[data-pop]', m)) $('[data-pop]', m).onclick = async () => { await close(); popOut(id, o.occ); };
  $('[data-x]', m).onclick = close; ta.onkeydown = e => { if (e.key === 'Escape') close(); };
  setTimeout(() => addEventListener('mousedown', out), 0);
}
function statusMenu(anchor, id, occ) {
  $('.stmenu')?.remove(); const r = anchor.getBoundingClientRect();
  const m = document.createElement('div'); m.className = 'stmenu glass'; m.style.left = r.left + 'px'; m.style.top = (r.bottom + 6) + 'px';
  m.innerHTML = SET_STATUSES.map(s => `<div data-s="${s}">${pill(s)}</div>`).join(''); document.body.appendChild(m);
  m.onclick = async e => { const s = e.target.closest('[data-s]'); if (!s) return; m.remove(); await call('tracker.set_status', { id, occ, status: s.dataset.s }); refresh(); };
  setTimeout(() => addEventListener('click', function off(ev) { if (!m.contains(ev.target)) { m.remove(); removeEventListener('click', off); } }), 0);
}
async function exportExcel() {
  const name = `ToDo It ${todayIso()}.xlsx`;
  const path = await call('app.pick_save', { name }); if (!path) return;
  try { const out = await call('export.excel', { path, area: S.area }); toast('ti-file-spreadsheet', `Exported to ${out.split(/[\\/]/).pop()}`, null, () => call('app.open_path', { target: out })); } catch (e) { }
}
const FREQS = [['', 'One time'], ['daily', 'Daily'], ['weekdays', 'Every weekday'], ['weekly', 'Weekly'], ['biweekly', 'Every 2 weeks'], ['monthly', 'Monthly'], ['quarterly', 'Quarterly'], ['semiannual', 'Every 6 months'], ['yearly', 'Yearly'], ['biennial', 'Every 2 years']];
function ruleFrom2(kind, date) {
  if (kind === 'biweekly') { const d = date ? parseIso(date) : new Date(); return { freq: 'weekly', interval: 2, byweekday: [(d.getDay() + 6) % 7] }; }
  if (kind === 'biennial') return { freq: 'yearly', interval: 2 };
  if (kind === 'quarterly' || kind === 'semiannual') { const d = date ? parseIso(date) : new Date(); return { freq: 'monthly', interval: kind === 'quarterly' ? 3 : 6, bymonthday: [d.getDate()] }; }
  return ruleFrom(kind, date);
}
// ---- Repeat picker: the common choices in a short list, everything else under "Custom…"
const WD_SUN = [6, 0, 1, 2, 3, 4, 5];                 // display order Sun..Sat -> rule index (Mon=0)
const WD_LBL = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const POS = [[1, '1st'], [2, '2nd'], [3, '3rd'], [4, '4th'], [-1, 'last']];
const nthOf = d => d.getDate() > 28 || addDays(d, 7).getMonth() !== d.getMonth() ? -1 : Math.ceil(d.getDate() / 7);
function repeatPresets(date) { const d = date ? parseIso(date) : new Date(), wd = (d.getDay() + 6) % 7, n = nthOf(d);
  return [['', 'Does not repeat'], ['daily', 'Every day'], ['weekdays', 'Every weekday (Mon–Fri)'], ['weekly', `Every week on ${WD_LBL[wd]}`], ['biweekly', `Every 2 weeks on ${WD_LBL[wd]}`],
    ['monthly', `Monthly on the ${ordinal(d.getDate())}`], ['nth', `Monthly on the ${POS.find(p => p[0] === n)[1]} ${WD_LBL[wd]}`], ['quarterly', 'Quarterly'], ['semiannual', 'Every 6 months'], ['yearly', 'Every year'], ['custom', 'Custom…']]; }
function ordinal(n) { return n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th')); }
function presetRule(kind, date) { if (kind === 'nth') { const d = date ? parseIso(date) : new Date(); return { freq: 'monthly', interval: 1, byweekday: [(d.getDay() + 6) % 7], bysetpos: nthOf(d) }; }
  return kind === 'custom' ? null : ruleFrom2(kind, date); }
function normRule(r) { if (!r) return null; return JSON.stringify({ f: r.freq, i: r.interval || 1, w: [...(r.byweekday || [])].sort(), m: r.bysetpos != null ? [] : [...(r.bymonthday || [])].sort(), p: r.bysetpos ?? null, s: r.span_from ?? null, u: r.until || null }); }
function presetOf(rule, date) { if (!rule) return ''; const k = repeatPresets(date).map(p => p[0]).find(k => k && k !== 'custom' && normRule(presetRule(k, date)) === normRule(rule)); return k || 'custom'; }
function repeatText(r) { if (!r) return 'Does not repeat';
  const n = r.interval || 1, days = r.byweekday || [], sh = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  let t;
  if (r.freq === 'daily') t = n === 1 ? 'Every day' : `Every ${n} days`;
  else if (r.freq === 'weekly') { const ds = [...days].sort((a, b) => WD_SUN.indexOf(a) - WD_SUN.indexOf(b));
    t = (n === 1 ? 'Every week' : `Every ${n} weeks`) + (r.span_from != null ? `, ${sh[r.span_from]}–${sh[ds[0]]} (one task)` : ds.length ? ` on ${ds.map(x => sh[x]).join(', ')}` : ''); }
  else if (r.freq === 'monthly') t = (n === 1 ? 'Monthly' : n === 3 ? 'Quarterly' : `Every ${n} months`) + (r.bysetpos != null ? ` on the ${POS.find(p => p[0] === r.bysetpos)[1]} ${days.map(x => WD_LBL[x]).join(', ')}` : (r.bymonthday || []).length ? ` on the ${r.bymonthday.map(x => x === -1 ? 'last day' : ordinal(x)).join(', ')}` : '');
  else t = n === 1 ? 'Every year' : `Every ${n} years`;
  return t + (r.until ? ` until ${niceDate(r.until)}` : ''); }
function repeatField(id, rule, date) {
  const k = presetOf(rule, date);
  return `<div class="rpw" id="${id}W"><select class="inp" id="${id}">${repeatPresets(date).map(([v, l]) => `<option value="${v}" ${v === k ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <div class="rpx glass" ${k === 'custom' ? '' : 'hidden'}></div></div>`;
}
function mountRepeat(id, rule, getDate) {
  const sel = $('#' + id), box = $('#' + id + 'W .rpx'); let st = null;
  const fromRule = r => { const d = getDate() ? parseIso(getDate()) : new Date(), wd = (d.getDay() + 6) % 7;
    r = r || { freq: 'weekly', interval: 1, byweekday: [wd] };
    return { unit: r.freq, n: r.interval || 1, days: r.freq === 'weekly' ? [...(r.byweekday || [wd])] : [wd], span: r.span_from != null, spanFrom: r.span_from,
      mmode: r.bysetpos != null ? 'nth' : 'day', mday: (r.bymonthday || [])[0] ?? d.getDate(), pos: r.bysetpos ?? nthOf(d), pwd: (r.freq === 'monthly' && r.byweekday?.[0] != null) ? r.byweekday[0] : wd, until: r.until || '' }; };
  const toRule = () => { if (!st) return null; const r = { freq: st.unit, interval: Math.max(1, +st.n || 1) };
    if (st.unit === 'weekly') { const ds = [...st.days].sort((a, b) => WD_SUN.indexOf(a) - WD_SUN.indexOf(b));
      if (st.span && ds.length >= 2) { r.byweekday = [ds[ds.length - 1]]; r.span_from = ds[0]; } else r.byweekday = ds.length ? ds : [((getDate() ? parseIso(getDate()) : new Date()).getDay() + 6) % 7]; }
    if (st.unit === 'monthly') { if (st.mmode === 'nth') { r.byweekday = [+st.pwd]; r.bysetpos = +st.pos; } else r.bymonthday = [+st.mday]; }
    if (st.until) r.until = st.until; return r; };
  const draw = () => { if (!st) { box.hidden = true; return; } box.hidden = false; const u = st.unit, pl = +st.n > 1 ? 's' : '';
    const ds = [...st.days].sort((a, b) => WD_SUN.indexOf(a) - WD_SUN.indexOf(b));
    box.innerHTML = `<div class="rpr"><span>Every</span><input class="inp rpn" type="number" min="1" max="99" value="${st.n}"><select class="inp rpu">${[['daily', 'day'], ['weekly', 'week'], ['monthly', 'month'], ['yearly', 'year']].map(([v, l]) => `<option value="${v}" ${v === u ? 'selected' : ''}>${l}${pl}</option>`).join('')}</select></div>
      ${u === 'weekly' ? `<div class="rpr"><span>On</span><span class="rpd">${WD_SUN.map((x, i) => `<b data-wd="${x}" class="${st.days.includes(x) ? 'on' : ''}" title="${WD_LBL[x]}">${'SMTWTFS'[i]}</b>`).join('')}</span></div>
        ${ds.length >= 2 ? `<div class="rpsp"><label><input type="radio" name="${id}sp" value="each" ${st.span ? '' : 'checked'}><span><b>Due each of these days</b><small>${ds.length} separate due dates every week</small></span></label>
          <label><input type="radio" name="${id}sp" value="span" ${st.span ? 'checked' : ''}><span><b>One task across them</b><small>Work ${WD_LBL[ds[0]]}–${WD_LBL[ds[ds.length - 1]]}, due ${WD_LBL[ds[ds.length - 1]]}. Shows on each day.</small></span></label></div>` : ''}` : ''}
      ${u === 'monthly' ? `<div class="rpr"><span class="kseg rpm"><span data-mm="day" class="${st.mmode === 'day' ? 'on' : ''}">On day</span><span data-mm="nth" class="${st.mmode === 'nth' ? 'on' : ''}">On the</span></span>
        ${st.mmode === 'day' ? `<select class="inp rpmd">${[...Array(31)].map((_, i) => `<option value="${i + 1}" ${+st.mday === i + 1 ? 'selected' : ''}>${ordinal(i + 1)}</option>`).join('')}<option value="-1" ${+st.mday === -1 ? 'selected' : ''}>Last day</option></select>`
          : `<select class="inp rpp">${POS.map(([v, l]) => `<option value="${v}" ${+st.pos === v ? 'selected' : ''}>${l}</option>`).join('')}</select><select class="inp rpw2">${WD_SUN.map(x => `<option value="${x}" ${+st.pwd === x ? 'selected' : ''}>${WD_LBL[x]}</option>`).join('')}</select>`}</div>` : ''}
      <div class="rpr"><span>Ends</span><select class="inp rpe"><option value="">Never</option><option value="on" ${st.until ? 'selected' : ''}>On a date</option></select>${st.until ? `<input class="inp rpud" type="date" value="${st.until}">` : ''}</div>
      <div class="rpt"><i class="ti ti-repeat"></i>${esc(repeatText(toRule()))}</div>`;
    $('.rpn', box).oninput = e => { st.n = e.target.value; $('.rpt', box).lastChild.textContent = repeatText(toRule()); const o = $('.rpu', box); [...o.options].forEach((op, i) => op.textContent = ['day', 'week', 'month', 'year'][i] + (+st.n > 1 ? 's' : '')); };
    $('.rpu', box).onchange = e => { st.unit = e.target.value; draw(); };
    $$('[data-wd]', box).forEach(b => b.onclick = () => { const x = +b.dataset.wd; st.days = st.days.includes(x) ? st.days.filter(y => y !== x) : [...st.days, x]; if (!st.days.length) st.days = [x]; draw(); });
    $$(`[name="${id}sp"]`, box).forEach(r => r.onchange = () => { st.span = r.value === 'span' && r.checked; draw(); });
    $$('[data-mm]', box).forEach(b => b.onclick = () => { st.mmode = b.dataset.mm; draw(); });
    const md = $('.rpmd', box); if (md) md.onchange = e => { st.mday = +e.target.value; draw(); };
    const pp = $('.rpp', box); if (pp) pp.onchange = e => { st.pos = +e.target.value; draw(); };
    const pw = $('.rpw2', box); if (pw) pw.onchange = e => { st.pwd = +e.target.value; draw(); };
    $('.rpe', box).onchange = e => { st.until = e.target.value ? (getDate() ? iso(addDays(parseIso(getDate()), 90)) : iso(addDays(new Date(), 90))) : ''; draw(); };
    const ud = $('.rpud', box); if (ud) ud.onchange = e => { st.until = e.target.value; draw(); };
  };
  if (sel.value === 'custom') { st = fromRule(rule); draw(); }
  sel.onfocus = sel.onmousedown = () => { const ps = repeatPresets(getDate()); [...sel.options].forEach((op, i) => { if (ps[i]) op.textContent = ps[i][1]; }); };  // labels follow the due date
  sel.onchange = () => { if (sel.value === 'custom') { st = fromRule(presetRule(sel.dataset.last || 'weekly', getDate()) || rule); draw(); } else { st = null; draw(); sel.dataset.last = sel.value; } };
  // read back: {rule, lead} (lead only for "one task across days")
  sel._read = () => { const date = getDate(); if (sel.value !== 'custom') return { rule: presetRule(sel.value, date), lead: null };
    const r = toRule(); let lead = null;
    if (r && r.span_from != null) lead = (r.byweekday[0] - r.span_from + 7) % 7;
    return { rule: r, lead }; };
  sel._same = r => normRule(sel._read().rule) === normRule(r);
}
// ---- "How often": one row of choices; the details for the chosen one appear right under it
const OFTEN = [['once', 'Once'], ['daily', 'Daily'], ['weekly', 'Weekly'], ['monthly', 'Monthly'], ['quarterly', 'Quarterly'], ['yearly', 'Yearly']];
function ruleMatches(r, d) {  // is date d (Date) an occurrence of rule r? (first-match search; intervals counted from it)
  if (!r) return true; const wd = (d.getDay() + 6) % 7;
  if (r.freq === 'daily') return !(r.byweekday || []).length || r.byweekday.includes(wd);
  if (r.freq === 'weekly') return (r.byweekday || []).includes(wd);
  if (r.freq === 'monthly') { if (r.bysetpos != null) { if (!(r.byweekday || []).includes(wd)) return false; return r.bysetpos === -1 ? addDays(d, 7).getMonth() !== d.getMonth() : Math.ceil(d.getDate() / 7) === r.bysetpos; }
    const last = addDays(d, 1).getDate() === 1; return (r.bymonthday || []).some(x => x === d.getDate() || (x === -1 && last) || (x > 28 && last && d.getDate() < x)); }
  return true; }
function nextMatch(r, fromIso) { let d = parseIso(fromIso || todayIso()); for (let i = 0; i < 400; i++, d = addDays(d, 1)) if (ruleMatches(r, d)) return iso(d); return fromIso; }
function oftenField(id) { return `<div class="often" id="${id}"><div class="ofp">${OFTEN.map(([k, l]) => `<span data-of="${k}">${l}</span>`).join('')}</div><div class="ofd"></div></div>`; }
// mountOften(id, rule, getDate, setDate, onChange): el._read() -> {rule, lead}; el._same(rule); el._set(rule, date)
function mountOften(id, rule, getDate, setDate, onChange) {
  const el = $('#' + id), det = $('.ofd', el);
  const dd = () => getDate() ? parseIso(getDate()) : new Date(); const wdOf = d => (d.getDay() + 6) % 7;
  let st;
  const load = r => { const d = dd(); r = r || null;
    st = { kind: !r ? 'once' : r.freq === 'monthly' && (r.interval || 1) === 3 ? 'quarterly' : r.freq === 'weekly' && (r.byweekday || []).length === 5 && !r.span_from && (r.interval || 1) === 1 && r.byweekday.join() === '0,1,2,3,4' ? 'daily' : r.freq,
      wkdays: r && r.freq === 'weekly' && r.byweekday?.join() === '0,1,2,3,4', n: r?.interval || 1,
      days: r?.freq === 'weekly' ? (r.span_from != null ? (() => { const out = []; for (let x = r.span_from; ; x = (x + 1) % 7) { out.push(x); if (x === r.byweekday[0] || out.length > 7) break; } return out; })() : [...r.byweekday]) : [wdOf(d)],
      span: r?.span_from != null, mmode: r?.bysetpos != null ? 'nth' : 'day', mday: (r?.bymonthday || [])[0] ?? d.getDate(), pos: r?.bysetpos ?? nthOf(d), pwd: r?.freq === 'monthly' && r.byweekday?.length ? r.byweekday[0] : wdOf(d), until: r?.until || '' };
    if (st.kind === 'daily' && r?.freq === 'weekly') st.n = 1; };
  const toRule = () => { const k = st.kind, d = dd(); let r;
    if (k === 'once') return null;
    if (k === 'daily') r = st.wkdays ? { freq: 'weekly', interval: 1, byweekday: [0, 1, 2, 3, 4] } : { freq: 'daily', interval: 1 };
    else if (k === 'weekly') { const ds = [...st.days].sort((a, b) => WD_SUN.indexOf(a) - WD_SUN.indexOf(b));
      r = { freq: 'weekly', interval: st.n }; if (st.span && ds.length >= 2) { r.byweekday = [ds[ds.length - 1]]; r.span_from = ds[0]; } else r.byweekday = ds.length ? ds : [wdOf(d)]; }
    else if (k === 'monthly' || k === 'quarterly') { r = { freq: 'monthly', interval: k === 'quarterly' ? 3 : st.n };
      if (st.mmode === 'nth') { r.byweekday = [+st.pwd]; r.bysetpos = +st.pos; } else r.bymonthday = [+st.mday]; }
    else r = { freq: 'yearly', interval: st.n };
    if (st.until) r.until = st.until; return r; };
  const spanLead = r => r && r.span_from != null ? (r.byweekday[0] - r.span_from + 7) % 7 : null;
  let follow = true;  // keep the due date in step with the repeat until the person picks a date themselves
  const changed = () => { const r = toRule();
    if (follow && r && setDate) { const nx = nextMatch(r, todayIso()); if (nx && nx !== getDate()) setDate(nx); }
    draw(); onChange && onChange(); };
  const draw = () => { const k = st.kind, d = dd(); $$('[data-of]', el).forEach(b => b.classList.toggle('on', b.dataset.of === k));
    const ds = [...st.days].sort((a, b) => WD_SUN.indexOf(a) - WD_SUN.indexOf(b)); const pl = (n, w) => `${w}${+n > 1 ? 's' : ''}`;
    const nSel = (unit, max) => `<span class="ofn"><select class="inp ofni">${[...Array(max)].map((_, i) => `<option value="${i + 1}" ${+st.n === i + 1 ? 'selected' : ''}>${i === 0 ? `Every ${unit}` : `Every ${i + 1} ${unit}s`}</option>`).join('')}</select></span>`;
    let h = '';
    if (k === 'once') h = `<div class="ofh">Happens once, on the due date.</div>`;
    if (k === 'daily') h = `<div class="ofr"><span class="kseg"><span data-wk="0" class="${st.wkdays ? '' : 'on'}">Every day</span><span data-wk="1" class="${st.wkdays ? 'on' : ''}">Weekdays only</span></span></div>`;
    if (k === 'weekly') h = `<div class="ofr"><span class="rpd ofdays">${WD_SUN.map((x, i) => `<b data-wd="${x}" class="${st.days.includes(x) ? 'on' : ''}" title="${WD_LBL[x]}">${['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'][i]}</b>`).join('')}</span>${nSel('week', 4)}</div>
      <div class="ofh">Tap every day it's due${ds.length < 2 ? '. Tap more than one for things like Tue & Thu or Mon–Wed' : ''}.</div>
      ${ds.length >= 2 ? `<div class="ofr"><span class="kseg ofsp"><span data-sp="0" class="${st.span ? '' : 'on'}" title="${ds.length} separate due dates each week">Due each day</span><span data-sp="1" class="${st.span ? 'on' : ''}" title="Work ${WD_LBL[ds[0]]} through ${WD_LBL[ds[ds.length - 1]]}, due ${WD_LBL[ds[ds.length - 1]]}">One task, ${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][(ds[0] + 1) % 7]}–${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][(ds[ds.length - 1] + 1) % 7]}</span></span></div>` : ''}`;
    if (k === 'monthly' || k === 'quarterly') h = `<div class="ofr"><span class="kseg"><span data-mm="day" class="${st.mmode === 'day' ? 'on' : ''}">On a date</span><span data-mm="nth" class="${st.mmode === 'nth' ? 'on' : ''}">On a weekday</span></span>
        ${st.mmode === 'day' ? `<span class="ofn">the <select class="inp ofmd">${[...Array(31)].map((_, i) => `<option value="${i + 1}" ${+st.mday === i + 1 ? 'selected' : ''}>${ordinal(i + 1)}</option>`).join('')}<option value="-1" ${+st.mday === -1 ? 'selected' : ''}>last day</option></select></span>`
        : `<span class="ofn">the <select class="inp ofpos">${POS.map(([v, l]) => `<option value="${v}" ${+st.pos === v ? 'selected' : ''}>${l}</option>`).join('')}</select><select class="inp ofpwd">${WD_SUN.map(x => `<option value="${x}" ${+st.pwd === x ? 'selected' : ''}>${WD_LBL[x]}</option>`).join('')}</select></span>`}
        ${k === 'monthly' ? nSel('month', 12) : ''}</div>`;
    if (k === 'yearly') h = `<div class="ofr"><span class="ofh" style="margin:0">Every year on ${MONTHS[d.getMonth()]} ${d.getDate()}</span>${nSel('year', 5)}</div>`;
    if (k !== 'once') h += `<div class="ofr ofend">${st.until ? `<span class="ofn">ends <input type="date" class="inp ofu" value="${st.until}"></span><span class="lnk" data-noend>no end</span>` : '<span class="lnk" data-end><i class="ti ti-plus"></i>End date</span>'}</div>`;
    det.innerHTML = h;
    $$('[data-wk]', det).forEach(b => b.onclick = () => { st.wkdays = b.dataset.wk === '1'; changed(); });
    $$('[data-wd]', det).forEach(b => b.onclick = () => { const x = +b.dataset.wd; st.days = st.days.includes(x) ? st.days.filter(y => y !== x) : [...st.days, x]; if (!st.days.length) st.days = [x]; if (st.days.length < 2) st.span = false; changed(); });
    $$('[data-sp]', det).forEach(b => b.onclick = () => { st.span = b.dataset.sp === '1'; changed(); });
    $$('[data-mm]', det).forEach(b => b.onclick = () => { st.mmode = b.dataset.mm; changed(); });
    const on = (c, f) => { const x = $(c, det); if (x) x.onchange = e => { f(e.target.value); changed(); }; };
    on('.ofni', v => st.n = +v); on('.ofmd', v => st.mday = +v); on('.ofpos', v => st.pos = +v); on('.ofpwd', v => st.pwd = +v); on('.ofu', v => st.until = v);
    const en = $('[data-end]', det); if (en) en.onclick = () => { st.until = iso(addDays(dd(), 365)); changed(); };
    const ne = $('[data-noend]', det); if (ne) ne.onclick = () => { st.until = ''; changed(); };
  };
  $$('[data-of]', el).forEach(b => b.onclick = () => { const k = b.dataset.of, d = dd();
    if (k === st.kind) return; st.kind = k; st.n = 1;
    if (k === 'weekly' && !st.days.length) st.days = [wdOf(d)];
    if (k === 'monthly' || k === 'quarterly') { st.mday = d.getDate(); st.pos = nthOf(d); st.pwd = wdOf(d); }
    changed(); });
  load(rule); draw();
  el._read = () => { const r = toRule(); return { rule: r, lead: spanLead(r) }; };
  el._same = r => normRule(toRule()) === normRule(r);
  el._set = (r, date) => { load(r); follow = true; if (setDate) { const nx = r ? nextMatch(r, todayIso()) : date; if (nx || date) setDate(nx || date); } draw(); onChange && onChange(); };
  el._dateChanged = () => { follow = false;  // a one-day weekly/monthly repeat follows the picked date
    const d = dd(); if (st.kind === 'weekly' && st.days.length === 1) st.days = [wdOf(d)];
    if ((st.kind === 'monthly' || st.kind === 'quarterly') && st.mmode === 'day') st.mday = d.getDate();
    if ((st.kind === 'monthly' || st.kind === 'quarterly') && st.mmode === 'nth') { st.pos = nthOf(d); st.pwd = wdOf(d); }
    draw(); onChange && onChange(); };
  el._text = () => repeatText(toRule());
}
function defaultLead(r) {
  if (!r) return null; const n = r.interval || 1, days = [...(r.byweekday || [])].sort((a, b) => a - b);
  if (r.freq === 'daily') return days.length ? 0 : n - 1;
  if (r.freq === 'weekly') { if (r.span_from != null) return (days[0] - r.span_from + 7) % 7; if (days.length <= 1) return 7 * n;
    const gap = Math.min(...days.map((d, i) => ((days[(i + 1) % days.length] - d + 7) % 7) || 7)); return gap <= 1 ? 0 : gap; }
  if (r.freq === 'monthly') return (r.bymonthday || []).length > 1 || days.length > 1 ? 14 : 30;
  return 30; }
const leadWords = n => n == null ? 'no start date' : n === 0 ? 'when due' : n % 7 === 0 && n < 30 ? `${n / 7} week${n > 7 ? 's' : ''} before` : n === 30 ? '1 month before' : `${n} day${n > 1 ? 's' : ''} before`;
function ruleKind2(r) { if (!r) return ''; if (r.freq === 'weekly' && (r.interval || 1) === 2) return 'biweekly'; if (r.freq === 'monthly' && r.interval === 3) return 'quarterly'; if (r.freq === 'monthly' && r.interval === 6) return 'semiannual'; if (r.freq === 'yearly' && r.interval === 2) return 'biennial'; return ruleKind(r); }
function trackerModal() {
  const QD = [['Today', 0], ['Tomorrow', 1], ['In a week', 7], ['End of month', 'eom']];
  const LQ = [['auto', 'Auto'], ['0', 'When due'], ['1', '1 day'], ['3', '3 days'], ['7', '1 week'], ['14', '2 weeks'], ['30', '1 month']];
  const m = layer(`<div class="eyebrow">Add to tracker</div><div class="serif" style="font-size:30px;margin:6px 0 14px">What are you responsible for?</div>
    <div class="nform">
    <div class="field" style="margin-bottom:6px"><label>Name</label><input class="inp big" id="nTitle" autocomplete="off" placeholder="e.g. Payroll every Tue and Thu · Sales tax the 20th quarterly · Board deck 2nd Tuesday"></div>
    <div class="nauto" id="nAuto"></div>
    <div class="ngrid">
      <div class="field"><label>How often</label>${oftenField('nFreq')}</div>
      <div>
        <div class="field"><label>Next due</label><input class="inp" type="date" id="nDate" value="${todayIso()}"><div class="qchips" id="nQD">${QD.map(([l, v]) => `<span data-qd="${v}">${l}</span>`).join('')}</div></div>
        <div class="field"><label>Start working</label><input type="hidden" id="nLead" value="auto"><div class="qchips" id="nLQ">${LQ.map(([v, l]) => `<span data-lq="${v}" class="${v === 'auto' ? 'on auto' : ''}" ${v === 'auto' ? 'title="Picked for how often it repeats: a week ahead for weekly, a month ahead for monthly, quarterly and yearly"' : ''}>${l}${+v > 0 ? ' before' : ''}</span>`).join('')}<select class="inp qmore" id="nLeadMore" title="Other"><option value="">More…</option>${LEADS.filter(([k]) => k && k !== '0' && !LQ.some(q => q[0] === k)).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div></div>
        <div class="field"><label>Deadline</label><span class="kseg big" id="nKind" title="Firm: a real deadline that stays on its date. Flexible: a target that rolls forward if it isn't done."><span data-k="firm" class="on"><i class="ti ti-lock"></i>Firm</span><span data-k="flexible">Flexible</span></span></div>
      </div>
    </div>
    <div class="nsum" id="nWhen"></div>
    <details class="nmore"><summary><i class="ti ti-chevron-right"></i>More details<span>area, category, people, status, priority</span></summary>
    <div class="row3"><div class="field"><label>Area</label><select class="inp" id="nArea"><option value="work" ${S.area === 'work' ? 'selected' : ''}>Work</option><option value="personal" ${S.area !== 'work' ? 'selected' : ''}>Personal</option></select></div>
      <div class="field"><label>Category</label><select class="inp" id="nCat">${Object.keys(CAT).map(c => `<option>${c}</option>`).join('')}</select></div>
      <div></div></div>
    <div class="row3"><div class="field" style="grid-column:span 2"><label>People</label><input class="inp" id="nPeople" placeholder="Optional · e.g. Sam (reviewer), Dana"></div>
      <div class="field"><label>Status</label><select class="inp" id="nStatus"><option value="not_started">Not started</option><option value="in_progress">In progress</option><option value="waiting">Waiting</option></select></div></div>
    <label class="chk" style="padding:0 0 6px"><input type="checkbox" id="nPri"> <i class="ti ti-star" style="color:var(--gold)"></i> Mark as priority</label>
    </details>
    <details class="nmore"><summary><i class="ti ti-chevron-right"></i>Advanced<span>steps with dates, sticky note, folder, first comment</span></summary>
    <div class="nsec"><i class="ti ti-list-check"></i>Steps<span>Plan each step on a day. The plan repeats with every due date.</span></div>
    <div class="steps" id="nSteps"></div><input class="inp" id="nStepNew" placeholder="Add a step and press Enter">
    <div class="stpl">${STEP_TEMPLATES.map(t => `<span data-tpl="${esc(t)}"><i class="ti ti-plus"></i>${esc(t)}</span>`).join('')}</div><div class="stools" id="nSTools"></div>
    <div class="nsec"><i class="ti ti-note"></i>Sticky note</div>
    <div class="sticky-note" style="margin-bottom:10px"><textarea id="nNotes" placeholder="Procedure, account numbers, where things live, anything you need every time"></textarea></div>
    <div class="nsec"><i class="ti ti-paperclip"></i>Documents &amp; emails<span>Drag emails from Outlook or files onto this window</span></div>
    <div class="nfiles" id="nFiles"></div>
    <div class="dbtns" style="margin-top:6px"><span class="btn" id="nAttach"><i class="ti ti-paperclip"></i>Attach files or emails</span><span class="btn" id="nNeed"><i class="ti ti-hourglass"></i>Waiting on a document</span></div>
    <div class="row2" style="margin-top:10px"><div class="field"><label>Folder (network folders work)</label><div style="display:flex;gap:6px"><input class="inp" id="nFolder" placeholder="\\\\server\\share\\Folder or S:\\Shared" style="flex:1"><span class="btn g" id="nPick" title="Browse"><i class="ti ti-folder-search"></i></span></div></div>
      <div class="field"><label>First comment</label><input class="inp" id="nCom" placeholder="e.g. Waiting on Q3 numbers"></div></div>
    </details>
    </div>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><span class="btn g" id="nCancel">Cancel</span><span class="btn p" id="nOk"><i class="ti ti-plus"></i>Add to tracker</span></div>`, 'modal wide xw');
  let kind = 'firm';
  $$('#nKind [data-k]').forEach(b => b.onclick = () => { kind = b.dataset.k; $$('#nKind [data-k]').forEach(x => x.classList.toggle('on', x === b)); });
  const due = () => $('#nDate').value;
  let leadTouched = false;
  // "Auto": one cycle ahead (a week for weekly, a month for monthly/quarterly/yearly); one-time tasks get a week
  const effLead = () => { const rp = $('#nFreq')._read ? $('#nFreq')._read() : { rule: null, lead: null }; const v = $('#nLead').value;
    if (rp.lead != null) return rp.lead; if (v === 'auto') return rp.rule ? defaultLead(rp.rule) : 7; return v === '' ? null : +v; };
  const when = () => { const d = due(), rp = $('#nFreq')._read ? $('#nFreq')._read() : { rule: null, lead: null };
    const ea = effLead(), l = ea == null ? '' : String(ea);
    const ac = $('#nLQ [data-lq="auto"]'); if (ac) ac.textContent = `Auto · ${leadWords(rp.rule ? defaultLead(rp.rule) : 7)}`;
    $$('#nLQ [data-lq]').forEach(b => b.classList.toggle('on', rp.lead == null && b.dataset.lq === $('#nLead').value)); $('#nLQ').classList.toggle('off', rp.lead != null);
    if ($('#nLead').value === 'auto' && rp.lead == null) { const mo = $('#nLeadMore'); if (mo) mo.value = ''; }
    $('#nWhen').innerHTML = d ? `<i class="ti ti-${rp.rule ? 'repeat' : 'calendar'}"></i><span><b>${esc(rp.rule ? repeatText(rp.rule) : 'Once')}</b> · next due <b>${esc(niceDate(d))}</b>${l !== '' && l !== '0' ? ` · start working <b>${esc(niceDate(minusDays(d, +l)))}</b>` : ''}${rp.lead != null ? ' <span class="dim">(one task across those days)</span>' : ''}</span>` : ''; };
  const setLead = v => { $('#nLead').value = v; const mo = $('#nLeadMore'); if (mo) mo.value = LQ.some(q => q[0] === v) ? '' : v; when(); restep(); $$('#nSteps .st').forEach(updChip); };
  $$('#nLQ [data-lq]').forEach(b => b.onclick = () => { leadTouched = true; setLead(b.dataset.lq); });
  $('#nLeadMore').onchange = e => { if (e.target.value) { leadTouched = true; setLead(e.target.value); } };
  const setDate = v => { $('#nDate').value = v; when(); restep(); $$('#nSteps .st').forEach(updChip); };
  $$('#nQD [data-qd]').forEach(b => b.onclick = () => { const v = b.dataset.qd, t = new Date(); const d = v === 'eom' ? new Date(t.getFullYear(), t.getMonth() + 1, 0) : addDays(t, +v); setDate(iso(d)); $('#nFreq')._dateChanged(); });
  const restep = () => { $$('#nSteps .st').forEach(r => { const ld = $('.sld', r).value, pd = $('.spd', r); r.dataset.auto = due() && ld !== '' ? minusDays(due(), +ld) : ''; if (!pd.classList.contains('cust')) pd.value = r.dataset.auto; }); };
  mountOften('nFreq', null, due, setDate, when);
  $('#nDate').onchange = () => { $('#nFreq')._dateChanged(); when(); restep(); $$('#nSteps .st').forEach(updChip); }; when();
  // Type it the way you'd say it: "Payroll every Tue and Thu" fills in how often and the next due date
  let auto = null, autoT, touched = false;
  $('#nFreq').addEventListener('click', () => { touched = true; }, true); $('#nDate').addEventListener('input', () => { touched = true; });
  $('#nTitle').oninput = () => { clearTimeout(autoT); autoT = setTimeout(async () => { const v = $('#nTitle').value.trim(); if (!v) { auto = null; $('#nAuto').innerHTML = ''; return; }
    const p = await call('parse', { text: v }).catch(() => null); if (!p || $('#nTitle').value.trim() !== v) return;
    if (!(p.rule || p.date) || !p.title) { auto = null; $('#nAuto').innerHTML = ''; return; }
    auto = p; if (!touched) $('#nFreq')._set(p.rule, p.date);
    $('#nAuto').innerHTML = `<i class="ti ti-sparkles"></i>Got it: <b>${esc(p.title)}</b> · ${esc(p.rule ? repeatText(p.rule) : 'once')}${p.date ? ' · next ' + esc(niceDate(p.date)) : ''}${touched ? ' <span class="lnk" data-apply>Use this</span>' : ''}`;
    const ap = $('[data-apply]', $('#nAuto')); if (ap) ap.onclick = () => { touched = false; $('#nFreq')._set(p.rule, p.date); ap.remove(); }; }, 280); };
  $('#nSteps')._due = due; mountStepTools($('#nSTools'), $('#nSteps'), () => { const e = effLead(); return e == null ? '' : String(e); });
  const STD = [['Gather documents', 7], ['Review documents', 5], ['Get approval', 3], ['Submit / file', 1], ['Confirm receipt', 0], ['Archive', 0]];
  const add = (text, lead = null) => { $('#nSteps').insertAdjacentHTML('beforeend', stepRow({ text, done: false, lead }, due())); };
  $$('[data-tpl]', m).forEach(b => b.onclick = () => add(b.dataset.tpl, null));
  $('#nStepNew').onkeydown = e => { if (e.key === 'Enter') { e.stopPropagation(); if (e.target.value.trim()) { add(e.target.value.trim()); e.target.value = ''; } } };
  $('#nSteps').onclick = e => { if (e.target.closest('[data-rm]')) e.target.closest('.st').remove(); };
  $('#nSteps').onchange = e => { const row = e.target.closest('.st'); if (!row) return;
    if (e.target.classList.contains('sld')) { const v = e.target.value; row.dataset.auto = due() && v !== '' ? minusDays(due(), +v) : ''; const pd = $('.spd', row); pd.classList.remove('cust'); pd.value = row.dataset.auto; }
    if (e.target.classList.contains('spd')) { const v = e.target.value, ld = $('.sld', row);
      if (v && due() && v <= due()) { const n = String(daysBetween(v, due())); if (![...ld.options].some(x => x.value === n)) ld.insertAdjacentHTML('beforeend', `<option value="${n}">${n} days before</option>`); ld.value = n; row.dataset.auto = v; }
      e.target.classList.toggle('cust', !!v && v !== row.dataset.auto); } };
  let sdrag = null;
  $('#nSteps').ondragstart = e => { sdrag = e.target.closest('.st'); if (!sdrag || e.target.closest('input,select')) { sdrag = null; e.preventDefault(); return; } sdrag.classList.add('dragging'); };
  $('#nSteps').ondragover = e => { if (!sdrag) return; e.preventDefault(); const over = e.target.closest('.st'); if (!over || over === sdrag) return; const r = over.getBoundingClientRect(); over.parentNode.insertBefore(sdrag, e.clientY > r.top + r.height / 2 ? over.nextSibling : over); };
  $('#nSteps').ondragend = () => { sdrag?.classList.remove('dragging'); sdrag = null; };
  $('#nPick').onclick = async () => { const ps = await pickPaths(true); if (ps[0]) $('#nFolder').value = ps[0]; };
  const staged = []; // {path} files or {name} documents you're waiting on
  const drawFiles = () => { $('#nFiles').innerHTML = staged.map((f, i) => `<span class="nfile ${f.name && !f.path ? 'need' : ''}"><i class="ti ${f.path ? (/\.(msg|eml)$/i.test(f.path) ? 'ti-mail' : fileIcon(f.path)) : 'ti-hourglass'}"></i>${esc(f.path ? f.path.split(/[\\/]/).pop().replace(/^[0-9a-f]{6}-/, '') : f.name)}<i class="ti ti-x" data-ri="${i}"></i></span>`).join(''); };
  $('#nFiles').onclick = e => { const x = e.target.closest('[data-ri]'); if (x) { staged.splice(+x.dataset.ri, 1); drawFiles(); } };
  $('#nAttach').onclick = async () => { const ps = await pickPaths(); ps.forEach(p => staged.push({ path: p })); drawFiles(); };
  $('#nNeed').onclick = () => promptModalKeep('What are you waiting on?', 'Document', 'e.g. Signed W-9 from Acme', v => { if (v) { staged.push({ name: v }); drawFiles(); } });
  FORM_DROP = files => { $$('.nmore')[1].open = true; files.forEach(p => staged.push({ path: p })); drawFiles(); toast('ti-paperclip', `${files.length} added to this new task`); };
  const ok = async () => { let title = $('#nTitle').value.trim(); if (!title) return $('#nTitle').focus(); const date = due() || null; const lead = $('#nLead').value;
    if (auto && auto.title && !touched) title = auto.title;  // "Payroll every Tue and Thu" is saved as Payroll
    const people = $('#nPeople').value.split(/[,;]/).map(x => x.trim()).filter(Boolean).map(x => { const m = x.match(/^(.*?)\s*\((.+)\)\s*$/); return m ? { name: m[1], role: m[2] } : { name: x, role: '' }; });
    const folder = $('#nFolder').value.trim();
    const steps = $$('#nSteps .st').map(r => { const pd = $('.spd', r).value, ld = $('.sld', r).value; return { text: $('.stx', r).value, lead: ld === '' ? null : +ld, firm: $('.sfirm', r).checked, done: $('.sck', r).checked, plan: pd && pd !== r.dataset.auto ? pd : null }; }).filter(x => x.text.trim());
    const rp = $('#nFreq')._read();
    const o = await call('task.create', { title, date, rule: rp.rule, category: $('#nCat').value, area: $('#nArea').value,
      lead_days: rp.lead != null ? rp.lead : lead === 'auto' ? (rp.rule ? null : 7) : lead === '' ? null : +lead,  // null = Auto (keeps fitting if the repeat changes) reminders: [7, 3, 1, 0], people, kind, priority: $('#nPri').checked ? 1 : 0,
      notes: $('#nNotes').value, steps: steps.map(x => ({ text: x.text, lead: x.lead, firm: x.firm })), status: $('#nStatus').value,
      links: [] });
    for (const f of staged) { try { await API.call('attachments.add', f.path ? { id: o.id, occ: o.recurring ? o.date : null, path: f.path } : { id: o.id, occ: o.recurring ? o.date : null, name: f.name }); } catch (e) { toast('ti-alert-circle', e.message); } }
    if (folder) { try { await API.call('attachments.add', { id: o.id, path: folder, copy: false, shared: true }); } catch (e) { toast('ti-alert-circle', e.message); } }
    const occ = o.recurring ? o.date : null;
    for (const [i, st] of steps.entries()) if ((st.plan || st.done) && o.steps?.[i]) await call('task.step', { id: o.id, occ, step_id: o.steps[i].id, done: st.done, plan: st.plan || '__keep__' });
    if ($('#nCom').value.trim()) await call('comments.add', { id: o.id, text: $('#nCom').value.trim(), occ });
    if ($('#nStatus').value !== 'not_started') await call('tracker.set_status', { id: o.id, status: $('#nStatus').value, occ });
    FORM_DROP = null; closeLayer(); toast('ti-list-check', `Tracking “${o.title}”${o.date ? ' · next due ' + niceDate(o.date) : ''}`); refresh(); };
  $('#nOk').onclick = ok; $('#nCancel').onclick = () => { FORM_DROP = null; closeLayer(); }; $('#nTitle').onkeydown = e => { if (e.key === 'Enter') ok(); };
  setTimeout(() => $('#nTitle').focus(), 30);
}
const LEADS = [['', 'Automatic'], ['0', 'When it is due'], ['1', '1 day before'], ['2', '2 days before'], ['3', '3 days before'], ['5', '5 days before'], ['7', '1 week before'], ['10', '10 days before'], ['14', '2 weeks before'], ['21', '3 weeks before'], ['30', '1 month before'], ['45', '45 days before'], ['60', '2 months before'], ['90', '3 months before']];
const STEP_LEADS = [['', 'No plan'], ['0', 'Due day'], ['1', '1 day before'], ['2', '2 days before'], ['3', '3 days before'], ['5', '5 days before'], ['7', '1 week before'], ['10', '10 days before'], ['14', '2 weeks before'], ['21', '3 weeks before'], ['30', '1 month before']];
const STEP_TEMPLATES = ['Gather documents', 'Review documents', 'Prepare draft', 'Get approval', 'Submit / file', 'Pay', 'Confirm receipt', 'Follow up', 'Archive'];
const minusDays = (isoD, n) => iso(addDays(parseIso(isoD), -n));
const daysBetween = (a, b) => Math.round((parseIso(b) - parseIso(a)) / 864e5);
const REMS = [30, 14, 10, 7, 5, 3, 1, 0];
const remLabel = d => d === 0 ? 'Day of' : d === 1 ? '1 day' : d === 7 ? '1 week' : d === 14 ? '2 weeks' : d === 30 ? '1 month' : d + ' days';



// ---------------------------------------------------------------------
// FAST STEP EDITING: one line per step, date chip, keyboard flow, bulk paste,
// spread dates, copy from another task, saved step lists
// ---------------------------------------------------------------------
const shortDate = isoD => { const d = parseIso(isoD); return `${MONTHS[d.getMonth()].slice(0, 3)} ${d.getDate()}`; };
const leadShort = ld => ld === '' ? '' : ld === '0' ? 'due day' : (+ld % 7 === 0 && +ld >= 7 ? (+ld / 7) + 'w' : ld + 'd') + ' before';
const chipHtml = (pd, ld, firm) => pd ? `<i class="ti ${firm ? 'ti-lock' : ld !== '' ? 'ti-repeat' : 'ti-calendar'}"></i>${shortDate(pd)}` : '<i class="ti ti-calendar-plus"></i>Plan';
function updChip(row) { if (row.classList.contains("xst")) return; const pd = $('.spd', row).value, ld = $('.sld', row).value, c = $('.sdate', row);
  const firm = !!$('.sfirm', row)?.checked; c.classList.toggle('firm', firm);
  c.innerHTML = chipHtml(pd, ld, firm); c.title = pd ? `Planned ${niceDate(pd)}${ld !== '' ? ' · ' + leadShort(ld) + ' due, every repeat' : ''}` : 'Plan this step on a day'; c.classList.toggle('none', !pd); c.classList.toggle('cust', $('.spd', row).classList.contains('cust')); }
const splitLines = t => t.split(/\r?\n/).map(x => x.replace(/^\s*([-*•▪◦·]|\d+[.)]|[a-z][.)]|\[\s?[xX ]?\]|step\s*\d+\s*[:.)-])\s*/i, '').trim()).filter(Boolean);
function stepAppend(c, text, lead = null, after = null) {
  const html = stepRow({ text, done: false, lead }, c._due?.());
  if (after) after.insertAdjacentHTML('afterend', html); else c.insertAdjacentHTML('beforeend', html);
  const row = after ? after.nextElementSibling : c.lastElementChild; c._sync?.(); return row;
}
function closeSdp() { $$('.st.open').forEach(r => r.classList.remove('open')); }
// keyboard + paste + chips for every step list (drawer and add form)
document.addEventListener('click', e => {
  const chip = e.target.closest('.st .sdate');
  if (chip) { const row = chip.closest('.st'), was = row.classList.contains('open'); closeSdp(); if (was) return;
    row.classList.add('open'); const p = $('.sdp', row), r = chip.getBoundingClientRect();
    p.style.left = Math.min(innerWidth - 250, r.right - 240) + 'px'; p.style.top = (r.bottom + 230 > innerHeight ? r.top - 200 : r.bottom + 6) + 'px';
    setTimeout(() => $('.spd', row).focus(), 0); return; }
  if (e.target.closest('.sdp [data-clr]')) { const row = e.target.closest('.st'); $('.spd', row).value = ''; $('.sld', row).value = ''; $('.spd', row).classList.remove('cust'); row.dataset.auto = ''; updChip(row); row.closest('.steps')?._sync?.(); closeSdp(); return; }
  if (!e.target.closest('.sdp')) closeSdp();
});
document.addEventListener('change', e => { const row = e.target.closest('.st'); if (row && (e.target.classList.contains('spd') || e.target.classList.contains('sld') || e.target.classList.contains('sfirm'))) updChip(row); });
document.addEventListener('keydown', e => {
  const t = e.target; if (!t.classList?.contains('stx')) return; const row = t.closest('.st'), c = row.closest('.steps');
  if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); const nr = stepAppend(c, '', $('.sld', row).value === '' ? null : null, row); $('.stx', nr).focus(); }
  else if (e.key === 'Backspace' && !t.value) { e.preventDefault(); const prev = row.previousElementSibling; row.remove(); c._sync?.(); const f = prev ? $('.stx', prev) : c.parentElement.querySelector('#tStepNew, #nStepNew'); f?.focus(); }
  else if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); const sib = e.key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling;
    if (sib) { e.key === 'ArrowUp' ? sib.before(row) : sib.after(row); t.focus(); c._sync?.(); } }
  else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { const sib = e.key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling; if (sib) { e.preventDefault(); $('.stx', sib).focus(); } }
}, true);
document.addEventListener('paste', e => {
  const t = e.target; if (!(t.classList?.contains('stx') || t.id === 'tStepNew' || t.id === 'nStepNew')) return;
  const lines = splitLines(e.clipboardData.getData('text') || ''); if (lines.length < 2) return; e.preventDefault();
  const c = t.classList.contains('stx') ? t.closest('.steps') : $(t.id === 'tStepNew' ? '#tSteps' : '#nSteps');
  let after = t.classList.contains('stx') ? t.closest('.st') : null;
  if (after && !$('.stx', after).value.trim()) { $('.stx', after).value = lines.shift(); }
  lines.forEach(l => { after = stepAppend(c, l, null, after); }); if (!after) return; toast('ti-list-check', `Added ${lines.length + (t.classList.contains('stx') ? 1 : 0)} steps`);
});
// the tools row under a step list
const STD_STEPS = [['Gather documents', 7], ['Review documents', 5], ['Get approval', 3], ['Submit / file', 1], ['Confirm receipt', 0], ['Archive', 0]];
async function mountStepTools(el, c, startLead) {
  const lists = (await call('settings.get', { key: 'step_lists' }).catch(() => null)) || [];
  el.innerHTML = `<span data-sx="tpl"><i class="ti ti-plus"></i>Add a standard step <i class="ti ti-chevron-down"></i></span><span data-sx="std" class="gold"><i class="ti ti-wand"></i>Standard steps</span>${lists.map((l, i) => `<span data-sx="list" data-i="${i}" class="mine" title="${esc(l.steps.map(s => s.text).join(' → '))}"><i class="ti ti-bookmark"></i>${esc(l.name)} <small>${l.steps.length}</small><i class="ti ti-x" data-del="${i}" title="Forget this list"></i></span>`).join('')}
    <span class="sep"></span><span data-sx="spread"><i class="ti ti-calendar-stats"></i>Spread dates</span><span data-sx="copy"><i class="ti ti-copy"></i>Copy from a task</span><span data-sx="save"><i class="ti ti-bookmark-plus"></i>Save as my list</span><span data-sx="clear" class="dim2"><i class="ti ti-eraser"></i>Clear</span>`;
  el.onclick = async e => {
    const del = e.target.closest('[data-del]'); if (del) { e.stopPropagation(); lists.splice(+del.dataset.del, 1); await call('settings.set', { key: 'step_lists', value: lists }); return mountStepTools(el, c, startLead); }
    const b = e.target.closest('[data-sx]'); if (!b) return; const k = b.dataset.sx; const rows = () => $$('.st', c);
    if (k === 'tpl') return popMenu(b, STEP_TEMPLATES.map(t => [t, `<i class="ti ti-plus"></i>${esc(t)}`]), t => stepAppend(c, t, null));
    if (k === 'std') STD_STEPS.forEach(([t, l]) => stepAppend(c, t, l));
    if (k === 'list') lists[+b.dataset.i].steps.forEach(s => stepAppend(c, s.text, s.lead));
    if (k === 'clear') { if (rows().length && confirm(`Remove all ${rows().length} steps?`)) { rows().forEach(r => r.remove()); c._sync?.(); } }
    if (k === 'save') { const st = rows().map(r => ({ text: $('.stx', r).value.trim(), lead: $('.sld', r).value === '' ? null : +$('.sld', r).value, firm: $('.sfirm', r).checked || undefined })).filter(s => s.text);
      if (!st.length) return toast('ti-info-circle', 'Add some steps first.');
      promptModalKeep('Save these steps as a list', 'Name', 'e.g. Monthly close, Vendor onboarding', async v => { if (!v) return; lists.push({ name: v, steps: st }); await call('settings.set', { key: 'step_lists', value: lists }); toast('ti-bookmark', `Saved “${v}”. One click adds it to any task.`); mountStepTools(el, c, startLead); }); }
    if (k === 'spread') { const rs = rows().filter(r => !$('.sck', r).checked); if (!rs.length) return; const L = Math.max(rs.length - 1, +(startLead?.() || 0) || 7);
      rs.forEach((r, i) => { const ld = String(rs.length === 1 ? 0 : Math.round(L - i * L / (rs.length - 1))); const s = $('.sld', r);
        if (![...s.options].some(o => o.value === ld)) s.insertAdjacentHTML('beforeend', `<option value="${ld}">${ld} days before</option>`); s.value = ld;
        const due = c._due?.(); r.dataset.auto = due ? minusDays(due, +ld) : ''; const pd = $('.spd', r); pd.classList.remove('cust'); pd.value = r.dataset.auto; updChip(r); });
      c._sync?.(); toast('ti-calendar-stats', `Spread ${rs.length} steps from start work to the due date`); }
    if (k === 'copy') { const all = (await call('tracker.list', { filter: 'all' })).filter(r => r.steps?.length);
      if (!all.length) return toast('ti-info-circle', 'No other task has steps yet.');
      popMenu(b, all.slice(0, 14).map(r => [r.id, `<i class="ti ti-list-check"></i>${esc(r.title)} <span class="dim">${r.steps.length}</span>`]), id => {
        const r = all.find(x => x.id === id); r.steps.forEach(s => stepAppend(c, s.text, s.lead ?? null)); toast('ti-copy', `Copied ${r.steps.length} steps`); }); }
  };
}

// ---------------------------------------------------------------------
// DOCUMENTS & EMAILS: attach, drag in from Outlook / Explorer, track status
// ---------------------------------------------------------------------
const DOC_ST = { none: ['No status', 'var(--dim)', 'ti-point'], needed: ['Waiting on it', '#F5B86B', 'ti-hourglass'], received: ['Received', '#3DDC97', 'ti-inbox'],
  review: ['In review', '#9FB4FF', 'ti-eye'], sent: ['Sent', 'var(--ac)', 'ti-send'], final: ['Final', 'var(--gold)', 'ti-rosette-discount-check'] };
const docPill = s => `<span class="dpill" style="--c:${(DOC_ST[s] || DOC_ST.none)[1]}"><i class="ti ${(DOC_ST[s] || DOC_ST.none)[2]}"></i>${(DOC_ST[s] || DOC_ST.none)[0]}</span>`;
const fileIcon = n => { const e = (n || '').split('.').pop().toLowerCase();
  return { pdf: 'ti-file-type-pdf', doc: 'ti-file-type-doc', docx: 'ti-file-type-doc', xls: 'ti-file-spreadsheet', xlsx: 'ti-file-spreadsheet', csv: 'ti-file-spreadsheet',
    ppt: 'ti-file-type-ppt', pptx: 'ti-file-type-ppt', png: 'ti-photo', jpg: 'ti-photo', jpeg: 'ti-photo', gif: 'ti-photo', zip: 'ti-file-zip', txt: 'ti-file-text' }[e] || 'ti-file'; };
const docIcon = a => ({ email: 'ti-mail', folder: 'ti-folder', link: 'ti-world', placeholder: 'ti-file-dots' })[a.kind] || fileIcon(a.path || a.name);
const fmtSize = b => b == null ? '' : b < 1024 ? b + ' B' : b < 1048576 ? Math.round(b / 1024) + ' KB' : (b / 1048576).toFixed(1) + ' MB';
const fmtWhen = s => { if (!s) return ''; const d = new Date(s); return d.toLocaleString([], { month: 'short', day: 'numeric', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}), hour: 'numeric', minute: '2-digit' }); };
function docRow(a, o = {}) {
  const sub = a.kind === 'email' ? `${a.sender ? 'From ' + esc(a.sender) : 'Email'}${a.sent_at ? ' · ' + esc(fmtWhen(a.sent_at)) : ''}`
    : a.kind === 'placeholder' ? 'Not attached yet' : a.kind === 'link' ? esc((a.path || '').replace(/^https?:\/\//, '').slice(0, 60)) : a.kind === 'folder' ? 'Folder' : `${esc(((a.path || a.name).split('.').pop() || '').toUpperCase())}${a.size ? ' · ' + fmtSize(a.size) : ''}`;
  return `<div class="doc ${a.status === 'needed' ? 'need' : ''}" data-aid="${a.id}">
    <i class="ti ${docIcon(a)} dic k-${a.kind}"></i>
    <div class="dm"><div class="dn" ${a.kind !== 'placeholder' ? 'data-open' : ''} title="${esc(a.path || '')}">${esc(a.name)}</div>
      <div class="ds">${sub}${a.shared && o.recurring ? ' · <i class="ti ti-repeat"></i> every repeat' : ''}${a.missing ? ' · <span style="color:#FF6B7D">file not found</span>' : ''}${o.task ? ` · <span class="dtask" data-tid="${a.item_id}" data-tocc="${a.occ || ''}"><i class="ti ti-list-check"></i>${esc(a.task)}</span>` : ''}</div>
      ${a.note ? `<div class="dnote">${esc(a.note)}</div>` : ''}${a.kind === 'email' ? threadHtml(a) : ''}</div>
    <span class="dst" data-dst title="Change status">${docPill(a.status)}</span>
    ${a.kind === 'placeholder' ? '<span class="btn sm" data-fill><i class="ti ti-paperclip"></i>Attach</span>' : '<i class="ti ti-external-link dac" data-open title="Open"></i>'}
    <i class="ti ti-dots dac" data-more title="More"></i>${a.kind === 'email' ? threadList(a) : ''}</div>`;
}
// An attached email's conversation in Microsoft 365: replies show up here on their own.
function threadHtml(a) {
  const t = a.thread || [];
  if (!t.length) return S.m365?.signed_in && a.msg_id ? `<div class="thr q">${a.synced_at ? '<i class="ti ti-mail-off"></i>Not in your mailbox, so replies can’t be followed' : '<i class="ti ti-loader-2 spin"></i>Looking for replies…'}</div>` : '';
  const last = t[t.length - 1], more = t.length - 1;
  return `<div class="thr ${a.thread_new ? 'new' : ''}" data-thr><i class="ti ti-messages"></i><span>${t.length} in thread${a.thread_new ? ` · <b>${a.thread_new} new</b>` : ''} · last from ${esc(last.sent ? 'you' : (last.from || 'someone'))}, ${esc(fmtWhen(last.at))}</span><i class="ti ti-chevron-down chev"></i></div>
    `;
}
function threadList(a) {
  const t = a.thread || []; if (!t.length) return '';
  return `<div class="thl">${t.slice().reverse().map((m, i) => `<div class="thm ${i < a.thread_new ? 'new' : ''} ${m.sent ? 'me' : ''}"><div class="thh"><b>${esc(m.sent ? 'You' : (m.from || 'Unknown'))}</b><span>${esc(fmtWhen(m.at))}</span>${m.link ? `<i class="ti ti-external-link" data-mlink="${esc(m.link)}" title="Open in Outlook"></i>` : ''}</div><div class="thp">${esc(m.preview || '')}</div></div>`).join('')}</div>`;
}
function popMenu(anchor, items, onPick) {
  $('.dmenu')?.remove(); const r = anchor.getBoundingClientRect();
  const m = document.createElement('div'); m.className = 'dmenu stmenu glass'; m.style.left = Math.min(innerWidth - 230, r.left) + 'px'; m.style.top = Math.min(innerHeight - 40 * items.length - 20, r.bottom + 6) + 'px';
  m.innerHTML = items.map(([k, html]) => `<div data-k="${k}">${html}</div>`).join(''); document.body.appendChild(m);
  m.onclick = e => { const it = e.target.closest('[data-k]'); if (!it) return; m.remove(); onPick(it.dataset.k); };
  setTimeout(() => addEventListener('mousedown', function off(ev) { if (!m.contains(ev.target)) { m.remove(); removeEventListener('mousedown', off); } }), 0);
}
const PICKS = {};
API.on(ev => { if (ev.type === 'picked' && PICKS[ev.token]) { window.__pickedAt = Date.now(); PICKING = Math.max(0, PICKING - 1); PICKS[ev.token](ev.paths || []); delete PICKS[ev.token]; } });
async function pickPaths(folder) {
  if (API.inQt) { const token = Math.random().toString(36).slice(2); PICKING++;
    const p = new Promise(res => { PICKS[token] = res; }); try { await call('app.pick', { kind: folder ? 'folder' : 'files', token }); } catch (e) { PICKING--; delete PICKS[token]; return []; } return p; }
  return new Promise(res => promptModalKeep(folder ? 'Link a folder' : 'Attach a file', 'Full path', folder ? '\\\\server\\share\\Project' : 'C:\\Users\\you\\Documents\\file.pdf', v => res(v ? [v] : [])));
}
// folder: paste a path (network paths like \\server\share work) or browse
function folderPrompt(fn) {
  $('.kprompt')?.remove(); const w = document.createElement('div'); w.className = 'kprompt glass';
  w.innerHTML = `<div class="eyebrow">Link a folder</div><div class="hint" style="margin:4px 0 0">Paste a path, including network folders like \\\\server\\share\\Team, or browse.</div>
    <div style="display:flex;gap:6px;margin:10px 0"><input class="inp" placeholder="\\\\server\\share\\Folder or S:\\Shared\\Folder" style="flex:1"><span class="btn g" data-b><i class="ti ti-folder-search"></i>Browse</span></div>
    <div style="display:flex;gap:8px;justify-content:flex-end"><span class="btn g" data-x>Cancel</span><span class="btn p" data-ok>Link</span></div>`;
  document.body.appendChild(w); const i = $('input', w); i.focus();
  const ok = () => { const v = i.value.trim().replace(/^"|"$/g, ''); w.remove(); if (v) fn(v); };
  $('[data-b]', w).onclick = async () => { const ps = await pickPaths(true); if (ps[0]) { i.value = ps[0]; i.focus(); } };
  $('[data-ok]', w).onclick = ok; $('[data-x]', w).onclick = () => w.remove(); i.onkeydown = e => { if (e.key === 'Enter') ok(); if (e.key === 'Escape') { e.stopPropagation(); w.remove(); } };
}
async function attachPaths(id, occ, paths, extra = {}) {
  let n = 0; for (const p of paths) { try { await API.call('attachments.add', { id, occ, path: p, ...extra }); n++; } catch (e) { toast('ti-alert-circle', e.message || 'Could not attach that'); } }
  if (n) toast('ti-paperclip', n === 1 ? 'Attached' : `${n} attached`); return n;
}
// One list of documents, wired. ctx: {id, occ, recurring} for a task; {all:true} for the Documents view.
function bindDocs(root, ctx, reload) {
  root.onclick = async e => {
    const tk = e.target.closest('[data-tid]'); if (tk) return openTask(tk.dataset.tid, tk.dataset.tocc || null, 'fil');
    const ml = e.target.closest('[data-mlink]'); if (ml) return call('app.open_path', { target: ml.dataset.mlink }).catch(() => { });
    const row = e.target.closest('.doc'); if (!row) return; const aid = row.dataset.aid;
    if (e.target.closest('[data-thr]')) { const open = row.classList.toggle('thopen'); if (open && $('.thr.new', row)) { await call('attachments.seen', { att_id: aid }); $('.thr.new', row).classList.remove('new'); refreshQuiet(); } return; }
    if (e.target.closest('[data-open]')) { const p = await call('attachments.path', { att_id: aid }); if (p) call('app.open_path', { target: p }).then(ok => { if (ok === false) toast('ti-alert-circle', 'Could not open it. The file may have moved.'); }).catch(() => toast('ti-file', p)); return; }
    if (e.target.closest('[data-dst]')) return popMenu(e.target.closest('[data-dst]'), Object.keys(DOC_ST).map(s => [s, docPill(s)]), async s => { await call('attachments.update', { att_id: aid, status: s }); reload(); refreshQuiet(); });
    if (e.target.closest('[data-fill]')) { const ps = await pickPaths(); if (ps[0]) { await call('attachments.fill', { att_id: aid, path: ps[0] }); toast('ti-paperclip', 'Attached'); reload(); refreshQuiet(); } return; }
    if (e.target.closest('[data-more]')) {
      const a = (await (ctx.all ? call('attachments.all', {}) : call('attachments.list', { id: ctx.id, occ: ctx.occ }))).find(x => x.id === aid); if (!a) return;
      const items = [['note', `<i class="ti ti-note"></i>${a.note ? 'Edit note' : 'Add a note'}`], ['rename', '<i class="ti ti-pencil"></i>Rename']];
      if (a.kind !== 'link' && a.kind !== 'placeholder') items.push(['replace', '<i class="ti ti-replace"></i>Replace file']);
      if (ctx.recurring) items.push(['share', a.shared ? '<i class="ti ti-calendar"></i>Only this repeat' : '<i class="ti ti-repeat"></i>Keep for every repeat']);
      items.push(['del', '<i class="ti ti-trash" style="color:#FF6B7D"></i>Remove']);
      popMenu(e.target.closest('[data-more]'), items, async k => {
        if (k === 'note') promptModalKeep('Note', 'Note', 'e.g. Sent to AP on 12/15, waiting for signature', async v => { await call('attachments.update', { att_id: aid, note: v }); reload(); }, a.note);
        if (k === 'rename') promptModalKeep('Rename', 'Name', a.name, async v => { if (v) { await call('attachments.update', { att_id: aid, name: v }); reload(); } }, a.name);
        if (k === 'replace') { const ps = await pickPaths(); if (ps[0]) { await call('attachments.fill', { att_id: aid, path: ps[0] }); reload(); } }
        if (k === 'share') { await call('attachments.update', { att_id: aid, shared: !a.shared, occ: ctx.occ }); reload(); }
        if (k === 'del') { await call('attachments.delete', { att_id: aid }); toast('ti-trash', 'Removed'); reload(); refreshQuiet(); }
      });
    }
  };
}
async function mountTaskDocs(box, ctx, onCount) {
  const reload = async () => {
    const ds = await call('attachments.list', { id: ctx.id, occ: ctx.occ }); onCount?.(ds);
    const hasMail = ds.some(a => a.kind === 'email'), m = S.m365 || {};
    box.innerHTML = `<div class="dropzone"><i class="ti ti-mail-forward"></i><div><b>Drag emails from Outlook or files here</b><small>A copy is kept with this task, so it stays even if the original moves.${m.signed_in ? ' Replies to attached emails show up here on their own.' : ''}</small></div></div>
      ${hasMail && m.configured && !m.signed_in ? '<div class="m365tip"><i class="ti ti-brand-office"></i><span>Connect Microsoft 365 to see new replies to these emails automatically.</span><span class="btn sm" data-a="connect">Connect</span></div>' : ''}
      <div class="docs">${ds.map(a => docRow(a, ctx)).join('') || ''}</div>
      <div class="dbtns">${m.configured ? '<span class="btn" data-a="outlook"><i class="ti ti-mail-search"></i>From Outlook</span>' : ''}<span class="btn" data-a="files"><i class="ti ti-paperclip"></i>Attach files or emails</span><span class="btn" data-a="need"><i class="ti ti-hourglass"></i>Waiting on a document</span>
        <span class="btn g" data-a="folder"><i class="ti ti-folder"></i>Folder</span><span class="btn g" data-a="url"><i class="ti ti-link"></i>Web link</span></div>`;
    $$('[data-a]', box).forEach(b => b.onclick = async () => { const a = b.dataset.a;
      if (a === 'files') { const ps = await pickPaths(); if (await attachPaths(ctx.id, ctx.occ, ps)) { reload(); refreshQuiet(); mailSync(); } }
      if (a === 'connect') m365Connect();
      if (a === 'outlook') { if (!S.m365?.signed_in) return m365Connect(); mailPicker(ctx); }
      if (a === 'folder') folderPrompt(async v => { if (await attachPaths(ctx.id, ctx.occ, [v], { copy: false })) reload(); else toast('ti-alert-circle', 'Could not link that folder.'); });
      if (a === 'url') promptModalKeep('Add a web link', 'Address', 'https://…', async v => { if (v) { await call('attachments.add', { id: ctx.id, occ: ctx.occ, url: v }); reload(); } });
      if (a === 'need') promptModalKeep('What are you waiting on?', 'Document', 'e.g. Signed W-9 from Acme, Q3 numbers from Dana', async v => { if (v) { await call('attachments.add', { id: ctx.id, occ: ctx.occ, name: v }); toast('ti-hourglass', 'Tracking it until it arrives'); reload(); refreshQuiet(); } });
    });
  };
  bindDocs(box, ctx, reload); await reload(); mailSync(); return reload;
}
// ---- Microsoft 365 ----
const mailSync = () => { if (S.m365?.signed_in) API.call('m365.sync', { quiet: true }).catch(() => { }); };
async function m365Connect() {
  toast('ti-brand-office', 'Opening Microsoft sign-in…'); S.m365Busy = true;
  try { await API.call('m365.connect', {}); } catch (e) { S.m365Busy = false; toast('ti-alert-triangle', e.message); }
}
function mailPicker(ctx) {
  $('.kprompt')?.remove(); const w = document.createElement('div'); w.className = 'kprompt glass mpick';
  w.innerHTML = `<div class="eyebrow">Attach from Outlook</div><div class="hint" style="margin:4px 0 0">Search your mailbox. The email is kept with this task and new replies show up on their own.</div>
    <input class="inp" placeholder="Search subject, sender or words…" style="margin:10px 0 8px"><div class="mpl"><div class="hint"><i class="ti ti-loader-2 spin"></i> Loading your inbox…</div></div>
    <div style="display:flex;justify-content:flex-end;margin-top:8px"><span class="btn g" data-x>Close</span></div>`;
  document.body.appendChild(w); const i = $('input', w), list = $('.mpl', w); let tok = '', items = [], tm;
  const search = () => { tok = Math.random().toString(36).slice(2); list.innerHTML = '<div class="hint"><i class="ti ti-loader-2 spin"></i> Searching…</div>'; API.call('m365.search', { q: i.value.trim(), token: tok }).catch(e => { list.innerHTML = `<div class="hint">${esc(e.message)}</div>`; }); };
  S.mailResults = ev => { if (ev.token !== tok || !document.body.contains(w)) return; items = ev.items || [];
    list.innerHTML = !ev.ok ? `<div class="hint" style="color:#ff9a8a">${esc(ev.error || 'Couldn’t search your mailbox.')}</div>` : items.map((m, k) => `<div class="mpi" data-k="${k}"><div class="mph"><b>${esc(m.subject)}</b><span>${esc(fmtWhen(m.at))}</span></div><div class="mps">${esc(m.sent ? 'You' : (m.from || ''))} · ${esc(m.preview || '')}</div></div>`).join('') || '<div class="hint">No emails match.</div>'; };
  list.onclick = async e => { const r = e.target.closest('.mpi'); if (!r) return; const m = items[+r.dataset.k]; r.classList.add('busy');
    await API.call('m365.attach', { id: ctx.id, occ: ctx.occ, message: m }).catch(err => toast('ti-alert-triangle', err.message)); w.remove(); };
  i.oninput = () => { clearTimeout(tm); tm = setTimeout(search, 350); };
  i.onkeydown = e => { if (e.key === 'Escape') { e.stopPropagation(); w.remove(); } if (e.key === 'Enter') { clearTimeout(tm); search(); } };
  $('[data-x]', w).onclick = () => w.remove(); i.focus(); search();
}
let _rq; function refreshQuiet() { clearTimeout(_rq); _rq = setTimeout(() => { if (!$('#layer .drawer')) refresh(); }, 250); }

// ---- drag and drop from outside the app (Qt hands us the files) ----
let CUR_TASK = null, FORM_DROP = null;
function dropTargetAt(x, y) {
  const el = document.elementFromPoint(x, y); if (!el) return null;
  if (FORM_DROP && $('#nFiles')) return { form: true, title: 'this new task', el: $('#layer .modal') };
  if (el.closest('#layer .drawer') && CUR_TASK) return { ...CUR_TASK, el: $('#layer .drawer') };
  if (el.closest('#layer .modal')) return null;
  const r = el.closest('[data-id]:not(.srow):not(.wst)');
  if (r && r.dataset.id) return { id: r.dataset.id, occ: r.dataset.occ || null, title: [...($('.tt b, .n, .nm, .t', r) || r).childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim() || 'this task', el: r };
  return null;
}
function onDrag(ev) {
  $$('.droptgt').forEach(x => x.classList.remove('droptgt'));
  let h = $('#dropHint'); if (ev.state === 'leave') { h?.remove(); return; }
  if (!h) { h = document.createElement('div'); h.id = 'dropHint'; h.className = 'glass'; document.body.appendChild(h); }
  const t = dropTargetAt(ev.x, ev.y); t?.el.classList.add('droptgt');
  h.innerHTML = `<i class="ti ti-paperclip"></i>${t ? `Drop to attach to <b>${esc(t.title)}</b>` : 'Drop on a task, or anywhere to pick one'}`;
}
async function onDrop(ev) {
  $('#dropHint')?.remove(); const t = dropTargetAt(ev.x, ev.y); $$('.droptgt').forEach(x => x.classList.remove('droptgt'));
  if (!ev.files?.length) return toast('ti-alert-circle', 'Could not read that. Save the email to your desktop first, then drop the file here.');
  if (t?.form) return FORM_DROP(ev.files);
  if (t) { const n = await attachPaths(t.id, t.occ, ev.files);
    if (n && CUR_TASK && t.id === CUR_TASK.id && $('#layer .drawer')) CUR_TASK.reloadDocs?.(true); else if (n) { toast('ti-paperclip', `Added to ${t.title}`, null, () => openTask(t.id, t.occ, 'fil')); refresh(); } return; }
  dropChooser(ev.files);
}
async function dropChooser(files) {
  const rows = await call('tracker.list', { filter: 'all' }); const nm = files.length === 1 ? files[0].split(/[\\/]/).pop().replace(/^[0-9a-f]{6}-/, '') : `${files.length} files`;
  const m = layer(`<div class="eyebrow">Attach</div><div class="serif" style="font-size:26px;margin:4px 0 4px">${esc(nm)}</div><div class="hint" style="margin-bottom:12px">Pick the task it belongs to, or start a new one from it.</div>
    <input class="inp" id="dcQ" placeholder="Search your tasks"><div class="dclist" id="dcL"></div>
    <div style="display:flex;gap:8px;justify-content:space-between;margin-top:12px"><span class="btn" id="dcNew"><i class="ti ti-plus"></i>New task from it</span><span class="btn g" id="dcNo">Cancel</span></div>`, 'modal');
  const draw = () => { const q = $('#dcQ').value.toLowerCase(); $('#dcL').innerHTML = rows.filter(r => !q || r.title.toLowerCase().includes(q)).slice(0, 40).map(r => `<div class="dci" data-id="${r.id}" data-occ="${r.occ || ''}"><b>${esc(r.title)}</b><span>${r.next_due ? esc(niceDate(r.next_due)) : ''}</span></div>`).join('') || '<div class="hint">No matches.</div>'; };
  draw(); $('#dcQ').oninput = draw; setTimeout(() => $('#dcQ').focus(), 30); $('#dcNo').onclick = closeLayer;
  $('#dcL').onclick = async e => { const r = e.target.closest('.dci'); if (!r) return; closeLayer(); if (await attachPaths(r.dataset.id, r.dataset.occ || null, files)) openTask(r.dataset.id, r.dataset.occ || null, 'fil'); };
  $('#dcNew').onclick = async () => { const o = await call('task.create', { title: nm.replace(/\.(msg|eml|pdf|docx?|xlsx?|pptx?|txt|csv)$/i, ''), date: todayIso(), area: S.area === 'personal' ? 'personal' : 'work' });
    const added = []; for (const p of files) added.push(await call('attachments.add', { id: o.id, path: p }).catch(() => null));
    const em = added.find(a => a && a.kind === 'email' && a.subject); if (em) await call('task.update', { id: o.id, fields: { title: em.subject } });
    closeLayer(); refresh(); openTask(o.id, null, 'fil'); };
}

// ---- Documents view (Tracker > Documents) ----
const DOC_FILTERS = [['all', 'All'], ['needed', 'Waiting on'], ['email', 'Emails'], ['file', 'Files'], ['link', 'Links & folders']];
async function docsBody() {
  S.df = S.df || 'all';
  const args = { q: S.tq || undefined, area: S.area };
  if (S.df === 'needed') args.status = 'needed'; else if (S.df === 'email' || S.df === 'file') args.kind = S.df;
  let ds = await call('attachments.all', args); if (S.df === 'link') ds = ds.filter(a => a.kind === 'link' || a.kind === 'folder');
  const need = ds.filter(a => a.status === 'needed').length;
  return `<div class="tbar"><div class="seg glass">${DOC_FILTERS.map(([k, l]) => `<span class="btn ${S.df === k ? 'on' : ''}" data-df="${k}">${l}</span>`).join('')}</div><span class="dim" style="font-size:12.5px;margin-left:10px">${ds.length} document${ds.length === 1 ? '' : 's'}${need ? ` · <span style="color:#F5B86B">${need} waiting on</span>` : ''}</span></div>
    <div class="glass card docs dview" id="dView">${ds.map(a => docRow(a, { task: true, recurring: a.recurring })).join('') || empty('ti-paperclip', 'No documents yet.', 'Drag an email from Outlook or a file from your PC onto any task, or open a task and use its Docs tab.')}</div>`;
}

// ---------------------------------------------------------------------
// NOTIFICATION CENTER + DAILY RECAP
// ---------------------------------------------------------------------
async function bellCount() { try { const ns = await API.call('notifications.list', {}); const u = ns.filter(n => !n.read).length; $('#bellDot').style.display = u ? 'block' : 'none'; } catch (e) { } }
async function openBell() {
  const ns = await call('notifications.list', {});
  const d = layer(`<div style="display:flex;align-items:center;gap:10px"><div class="eyebrow">Notifications</div><span style="flex:1"></span><span class="btn g" id="bClose"><i class="ti ti-x"></i></span></div>
    <div class="serif" style="font-size:30px;margin:4px 0 16px">Reminders</div>
    ${ns.length ? ns.map(n => `<div class="nt ${n.read ? '' : 'un'}" ${n.item_id ? `data-id="${n.item_id}"` : ''}><i class="ti ${n.icon || 'ti-bell'}"></i><div><div>${esc(n.text)}</div><small>${esc(new Date(n.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }))}</small></div></div>`).join('')
      : empty('ti-bell', 'All quiet.', 'Reminders for due dates and timed tasks land here, and pop up while ToDo It is open.')}`, 'drawer');
  $('#bClose').onclick = closeLayer; $$('.nt[data-id]', d).forEach(n => n.onclick = () => { closeLayer(); openTask(n.dataset.id); });
  await call('notifications.read_all', {}); bellCount();
}
async function recapCard() {
  try { const r = await API.call('recap.daily', { area: S.area }); if (!r || !(r.done_count + r.missed_count)) return '';
    return `<div class="glass card"><div class="ct"><i class="ti ti-history"></i>Yesterday's recap</div><div class="serif" style="font-size:21px;line-height:1.25">${esc(r.text)}</div>
      <div style="display:flex;gap:16px;margin-top:10px;font-size:12px;color:var(--mut)"><span><b style="color:#3DDC97">${r.done_count}</b> done</span><span><b style="color:${r.missed_count ? '#FF6B7D' : 'var(--mut)'}">${r.missed_count}</b> carried over</span></div></div>`; } catch (e) { return ''; }
}

// =====================================================================
// ROUTER, PREMIUM CARD, TOUR, BOOT
// =====================================================================
async function go(v, animate) {
  if (animate === undefined) animate = S.view !== v; // re-showing the page you're on: no blank-and-fade
  S.view = v; $$('.nav').forEach(n => n.classList.toggle('on', n.dataset.v === v));
  const el = $('#view'); const keep = animate ? 0 : el.scrollTop;
  try { const html = await V[v](); if (S.view !== v) return;
    if (animate) { el.style.animation = 'none'; el.offsetHeight; el.style.animation = ''; } else el.style.animation = 'none';
    el.innerHTML = html; el.scrollTop = keep; (V[v].wire || (() => { }))(el);
    $$('[data-go]', el).forEach(b => b.onclick = () => go(b.dataset.go));
  } catch (e) { console.error(e); el.innerHTML = `<div class="glass card">${empty('ti-alert-triangle', 'This view hit a snag.', esc(e.message))}</div>`; }
}
const refresh = () => go(S.view, false);

async function renderPrem() {
  const lic = await call('license.status', {}).catch(() => null); S.lic = lic; const el = $('#prem'); if (!lic) { el.style.display = 'none'; return; }
  if (lic.state === 'active') { el.innerHTML = lic.via === 'code' ? `<div class="t">WORK ACCESS</div><div class="h">Unlocked</div><div class="s">Everything is included on this PC.</div>` : `<div class="t">PREMIUM</div><div class="h">Thank you</div><div class="s">Everything is unlocked.</div>`; return; }
  const left = Math.max(0, lic.days_left ?? 0), pct = Math.round(100 * (7 - left) / 7);
  el.innerHTML = lic.offer ? `<div class="t">PREMIUM</div><div class="h">Try it free</div><div class="s">7 days free, then ${esc(lic.price)}. Cancel any time.</div><button class="gbtn" id="premBuy">Start free week</button>`
   : `<div class="t">${lic.state === 'expired' ? 'TRIAL ENDED' : 'PREMIUM TRIAL'}</div><div class="h">${lic.state === 'expired' ? 'Keep your second brain' : `${left} day${left === 1 ? '' : 's'} remaining`}</div>
   <div class="s">${lic.state === 'expired' ? `Your data is safe. Subscribe for ${esc(lic.price)} to keep adding.` : `Everything unlocked. ${esc(lic.price)} after.`}</div><div class="bar"><div style="width:${pct}%"></div></div><button class="gbtn" id="premBuy">${lic.state === 'expired' ? 'Subscribe' : 'Keep everything'}</button>`;
  $('#premBuy').onclick = buy;
}

const TOUR = [
  ['today', '#capWrap', 'Capture anything', 'Type the way you talk. “Pay rent every 1st at 9am” becomes a monthly task. Say “someday” to plan it later, and right-click any task to add steps.'],
  ['today', '#focus', 'Your day, in order', 'Tap a circle to complete a task. Click the task itself to edit it, add steps, or make it repeat. Anything unfinished rolls to tomorrow on its own.'],
  ['today', '#insight', 'It learns you', 'As you finish things, ToDo It learns your best hours and days and suggests better times. Your history never leaves this PC.'],
  ['tracker', '.tstats', 'Your master list', 'Everything you are responsible for, work or personal. Set how often it repeats and when to start, and ToDo It tracks every due date, reminds you ahead of time, and logs whether you finished on time.'],
  ['week', '#wk', 'Plan the week', 'Once a task’s start date arrives it waits in Up next. Drag it onto the day you’ll work on it, or let Plan my week spread things out. Missed days roll back into Up next, so nothing slips.'],
  ['notes', '#desk', 'Real paper, real pages', 'Click any line to write. Lift the curled corner to turn the page, and pick a paper color up top.'],
  ['themes', '.tg', 'Make it yours', `${THEMES.length} themes, including every one from the original app. Press Ctrl K any time to search or jump anywhere.`]];
// ---------------------------------------------------------------------
// FIRST MINUTE: instead of a seven-step tour before anything is yours, ask
// for one real thing, show what ToDo It understood and where it went, then
// let the person start (the tour is one click away, here and in the sidebar).
// ---------------------------------------------------------------------
let W_TODAY = false;  // did anything added in the welcome land on today?
const WELCOME_EX = ['Pay rent every 1st', 'Team report every Friday at 10am', 'Renew car registration every year on March 3', 'Call the dentist tomorrow 3pm'];
async function welcome() {
  const done = async () => { closeLayer(); await call('settings.set', { key: 'tour_done', value: true }); };
  const m = layer(`<div class="eyebrow">Welcome to ToDo It</div>
    <div class="wh">What do you need to <em>stay on top of?</em></div>
    <p class="wsub">Type one thing the way you'd say it. ToDo It works out the date and how often it repeats, then keeps track of it for you.</p>
    <div class="capture glass"><i class="ti ti-sparkles sp"></i><input id="wIn" placeholder="Pay rent every 1st" autocomplete="off" spellcheck="false"><span class="kbd">Enter</span></div>
    <div class="parse" id="wParse"><span class="hint">Try one of these:</span>${WELCOME_EX.map(t => `<span class="wex" data-ex="${esc(t)}">${esc(t)}</span>`).join('')}</div>
    <div class="wft"><span class="wskip" id="wSkip">Skip for now</span><span style="flex:1"></span><span class="btn p" id="wAdd">Add it<i class="ti ti-arrow-right"></i></span></div>`, 'modal welcome');
  const inp = $('#wIn', m), box = $('#wParse', m); let tm, seq = 0, busy = false;
  const examples = box.innerHTML;
  const wireEx = () => $$('[data-ex]', box).forEach(b => b.onclick = () => { inp.value = b.dataset.ex; render(); inp.focus(); });
  const render = async () => { const my = ++seq; const v = inp.value.trim(); if (!v) { box.innerHTML = examples; wireEx(); return; }
    const p = await API.call('parse', { text: v }).catch(() => null); if (!p || my !== seq) return;
    box.innerHTML = (p.chips || []).map(c => `<span class="pc ${c.kind === 'category' || c.kind === 'remind' ? 'g' : ''}"><i class="ti ${c.icon}"></i>${esc(c.label)}</span>`).join('') + `<span class="hint">“${esc(p.title)}”</span>`; };
  wireEx();
  inp.oninput = () => { clearTimeout(tm); tm = setTimeout(render, 120); };
  const add = async () => { const v = inp.value.trim(); if (!v) { inp.focus(); return; } if (busy) return; busy = true;
    const p = await call('parse', { text: v }); const r = await call('capture', { text: v, split: false });
    const o = r.tasks[0] || null; if (o && o.date === todayIso()) W_TODAY = true; refresh();
    const rep = p.rule ? (p.chips || []).find(c => /^(Every|Monthly|Weekly|Daily|Yearly|Quarterly)/i.test(c.label)) : null;
    const when = o ? (o.date === todayIso() ? 'today' : niceDate(o.date)) + (o.time ? ' at ' + fmtTime(o.time) : '') : 'when you plan it';
    m.innerHTML = `<div class="eyebrow">Got it</div>
      <div class="wh">“${esc(o ? o.title : p.title)}” is <em>on your list.</em></div>
      <div class="wgot">
        <div><i class="ti ti-calendar-event"></i><span>${p.rule ? `${esc(rep ? rep.label : 'Repeats')}. Next one is ${esc(when)}.` : `Due ${esc(when)}.`}</span></div>
        <div><i class="ti ti-bell-ringing"></i><span>${p.rule ? 'Each time, it comes onto your day when it’s time to start, ' + (S.winrem?.available ? 'and Windows reminds you before it’s due, even if ToDo It is closed.' : 'with a heads-up in the app before it’s due.') : 'It shows up on your day, and moves to the next day if you don’t get to it.' + (S.winrem?.available ? ' Windows reminds you too, even if ToDo It is closed.' : '')}</span></div>
        <div><i class="ti ti-chart-line"></i><span>Your tracker keeps a record of what you finished and whether it was on time.</span></div>
      </div>
      <label class="wclr"><input type="checkbox" id="wClr" checked> Remove the example tasks, habit and notes, so the list is all yours</label>
      <div class="wft"><span class="btn g" id="wMore"><i class="ti ti-plus"></i>Add another</span><span class="btn g" id="wTour">Show me around · 1 min</span><span style="flex:1"></span><span class="btn p" id="wGo">Start<i class="ti ti-arrow-right"></i></span></div>`;
    const clr = async () => { if ($('#wClr', m)?.checked) { await call('data.clear_samples', {}).catch(() => 0); refresh(); } };
    $('#wMore', m).onclick = async () => { await clr(); welcome(); };
    $('#wGo', m).onclick = async () => { await clr(); await done();
      if (W_TODAY) { await go('today'); toast('ti-sparkles', 'You’re all set. The tour is in the sidebar whenever you want it.'); }
      else { await go('tracker'); toast('ti-sparkles', 'This is your tracker: everything you’re keeping on top of. It comes onto Today when it’s time.'); } };
    $('#wTour', m).onclick = async () => { await clr(); closeLayer(); tour(0, true); };
  };
  $('#wAdd', m).onclick = add;
  inp.onkeydown = e => { if (e.key === 'Enter') add(); };
  $('#wSkip', m).onclick = async () => { await done(); toast('ti-sparkles', 'Add anything in the box at the top. The tour is in the sidebar whenever you want it.'); };
  setTimeout(() => inp.focus(), 60);
}

async function tour(i, first) {
  const T = $('#tour'); if (first || T.style.display === 'none') { T.classList.add('tinit'); setTimeout(() => T.classList.remove('tinit'), 700); }
  if (i >= TOUR.length) { T.style.display = 'none'; await call('settings.set', { key: 'tour_done', value: true }); go('today'); toast('ti-sparkles', 'You’re all set. Replay the tour any time from the sidebar.'); return; }
  const [v, sel, h, p] = TOUR[i]; if (S.view !== v) await go(v); T.style.display = 'block';
  return new Promise(done => setTimeout(() => { setTimeout(done, 30); const el = $(sel); if (!el) return tour(i + 1); const r = el.getBoundingClientRect();
    const x = r.left - 8, y = r.top - 8, w = r.width + 16, hh = Math.min(r.height + 16, innerHeight - y - 20);
    Object.assign($('#spot').style, { left: x + 'px', top: y + 'px', width: w + 'px', height: hh + 'px' });
    let tx = x + w + 22, ty = y; if (tx + 340 > innerWidth - 20) { tx = Math.max(20, x + w - 340); ty = y + hh + 18; if (ty + 240 > innerHeight) ty = Math.max(20, y - 250); }
    const tip = $('#tip'); Object.assign(tip.style, { left: tx + 'px', top: Math.min(ty, innerHeight - 260) + 'px' });
    tip.innerHTML = `<div class="st">STEP ${i + 1} OF ${TOUR.length}</div><h4>${h}</h4><p>${p}</p><div class="ft"><div class="pips">${TOUR.map((_, k) => `<span class="${k === i ? 'on' : ''}"></span>`).join('')}</div><span style="flex:1"></span><span class="btn g" id="tskip">Skip</span><span class="btn p" id="tnext">${i === TOUR.length - 1 ? 'Finish' : 'Next'}<i class="ti ti-arrow-right"></i></span></div>`;
    $('#tnext').onclick = () => tour(i + 1); $('#tskip').onclick = () => tour(TOUR.length); }, first ? 60 : 380));
}


// ---------------------------------------------------------------------
// FOCUS TIMER (the original app's Pomodoro): 25 min focus, 5 min break,
// 15 min long break after every 4th session. Survives restarts.
// ---------------------------------------------------------------------
const FT_MODES = { focus: ['Focus', 25], short: ['Short break', 5], long: ['Long break', 15] };
const FT = Object.assign({ mode: 'focus', left: 25 * 60, endsAt: null, task: '', day: '', done: 0 },
  JSON.parse(localStorage.getItem('todoit.focus') || '{}'));
const ftSave = () => localStorage.setItem('todoit.focus', JSON.stringify(FT));
const ftLeft = () => FT.endsAt ? Math.max(0, Math.round((FT.endsAt - Date.now()) / 1000)) : FT.left;
const ftFmt = n => `${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`;
function ftChime() { try { const a = new AudioContext(); [660, 880, 990].forEach((f, i) => { const o = a.createOscillator(), g = a.createGain(); o.frequency.value = f; o.type = 'sine';
  g.gain.setValueAtTime(0, a.currentTime + i * .18); g.gain.linearRampToValueAtTime(.18, a.currentTime + i * .18 + .02); g.gain.exponentialRampToValueAtTime(.001, a.currentTime + i * .18 + .9);
  o.connect(g).connect(a.destination); o.start(a.currentTime + i * .18); o.stop(a.currentTime + i * .18 + 1); }); } catch (e) { } }
function ftSet(mode) { FT.mode = mode; FT.left = FT_MODES[mode][1] * 60; FT.endsAt = null; ftSave(); ftTick(); }
function ftTick() {
  if (FT.day !== todayIso()) { FT.day = todayIso(); FT.done = 0; ftSave(); }
  const n = ftLeft(), el = $('#focusT'); if (!el) return;
  if (FT.endsAt && n === 0) { FT.endsAt = null; ftChime();
    if (FT.mode === 'focus') { FT.done++; const next = FT.done % 4 === 0 ? 'long' : 'short'; ftSet(next); toast('ti-hourglass-high', `Focus session done${FT.task ? ' on “' + FT.task + '”' : ''}. Take a ${FT_MODES[next][1]}-minute break.`); }
    else { ftSet('focus'); toast('ti-hourglass-high', 'Break over. Ready for the next focus session?'); }
    return; }
  const running = !!FT.endsAt;
  const txt = running || n !== FT_MODES[FT.mode][1] * 60 ? ftFmt(n) : 'Focus'; const tx = $('#focusTx');
  if (tx.textContent !== txt) tx.textContent = txt;  // repaint only when something changed
  el.classList.toggle('run', running && FT.mode === 'focus'); el.classList.toggle('brk', running && FT.mode !== 'focus');
  const pop = $('.fpop'); if (pop) { $('.ft', pop).textContent = ftFmt(n); $('[data-go]', pop).innerHTML = running ? '<i class="ti ti-player-pause"></i>Pause' : '<i class="ti ti-player-play"></i>Start'; }
}
async function ftOpen() {
  if ($('.fpop')) return $('.fpop').remove();
  const r = $('#focusT').getBoundingClientRect(); const today = await call('today', {}).catch(() => ({ items: [] }));
  const opts = today.items.filter(o => !o.done).map(o => o.title);
  const m = document.createElement('div'); m.className = 'fpop glass'; m.style.top = (r.bottom + 8) + 'px'; m.style.left = Math.max(10, r.right - 320) + 'px';
  m.innerHTML = `<div class="eyebrow">Focus timer</div><div class="fm">${Object.entries(FT_MODES).map(([k, [l, mi]]) => `<span data-m="${k}" class="${FT.mode === k ? 'on' : ''}">${l} · ${mi}m</span>`).join('')}</div>
    <div class="ft">${ftFmt(ftLeft())}</div><div class="fd">${[0, 1, 2, 3].map(i => `<i class="${i < FT.done % 4 || (FT.done && FT.done % 4 === 0) ? 'on' : ''}"></i>`).join('')}</div>
    <div class="field"><label>Working on</label><select class="inp" id="ftTask"><option value="">Nothing specific</option>${[...new Set([FT.task, ...opts].filter(Boolean))].map(t => `<option ${t === FT.task ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
    <div style="display:flex;gap:8px"><span class="btn p" data-go style="flex:1;justify-content:center"></span><span class="btn g" data-reset><i class="ti ti-rotate"></i>Reset</span></div>
    <div class="hint" style="text-align:center;margin-top:10px">${FT.done} focus session${FT.done === 1 ? '' : 's'} today</div>`;
  document.body.appendChild(m); ftTick();
  $$('[data-m]', m).forEach(b => b.onclick = () => { ftSet(b.dataset.m); $$('[data-m]', m).forEach(x => x.classList.toggle('on', x === b)); });
  $('#ftTask', m).onchange = e => { FT.task = e.target.value; ftSave(); };
  $('[data-go]', m).onclick = () => { if (FT.endsAt) { FT.left = ftLeft(); FT.endsAt = null; } else FT.endsAt = Date.now() + FT.left * 1000; ftSave(); ftTick(); };
  $('[data-reset]', m).onclick = () => ftSet(FT.mode);
  setTimeout(() => addEventListener('mousedown', function off(ev) { if (!m.contains(ev.target) && !ev.target.closest('#focusT')) { m.remove(); removeEventListener('mousedown', off); } }), 0);
}
function clock() { $('#clock').textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); }

addEventListener('keydown', e => {
  const mod = e.ctrlKey || (API.mac && e.metaKey);
  if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); palette(); return; }
  if (mod && e.key.toLowerCase() === 'n') { e.preventDefault(); newTaskModal(S.view === 'cal' ? S.calSel : todayIso()); return; }
  if (e.key === 'Escape' && $('#layer').innerHTML) { closeLayer(); return; }
  const tag = (e.target.tagName || '').toLowerCase(); if (tag === 'input' || tag === 'textarea' || e.target.isContentEditable || $('#layer').innerHTML) return;
  if (S.view === 'notes' && mod && e.key === 'ArrowRight') turn(1);
  if (S.view === 'notes' && mod && e.key === 'ArrowLeft') turn(-1);
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const k = { t: 'today', m: 'tracker', w: 'week', c: 'cal', n: 'notes', h: 'habits' }[e.key.toLowerCase()]; if (k) go(k);
});

function markArea() { $$('#areaSw [data-a]').forEach(b => b.classList.toggle('on', b.dataset.a === S.area)); }
async function setArea(a) { S.area = a; markArea(); API.call('settings.set', { key: 'area_filter', value: a }).catch(() => { }); refresh(); }
async function boot() {
  window.__t = { start: Math.round(performance.now()) };
  setTimeout(() => $('#cover')?.remove(), 5000); // never stuck, even if the window starts hidden
  stars(); clock(); setInterval(clock, 15000); ftTick(); setInterval(ftTick, 1000); $('#focusT').onclick = ftOpen;
  $('#cThemes').textContent = THEMES.length;
  $$('.nav').forEach(n => n.onclick = () => go(n.dataset.v));
  $('#search').onclick = palette; $('#replay').onclick = () => tour(0); $('#bell').onclick = openBell;
  $$('#areaSw [data-a]').forEach(b => b.onclick = () => setArea(b.dataset.a));
  API.on(ev => { if (ev.type === 'toast') { toast(ev.icon || 'ti-info-circle', ev.text); bellCount(); } if (ev.type === 'changed') { refresh(); if ($('#layer .drawer')) CUR_TASK?.reloadDocs?.(); }
    if (ev.type === 'm365') { S.m365Busy = false; S.m365 = { ...ev }; if (S.view === 'settings') go('settings', false); if ($('#layer .drawer')) CUR_TASK?.reloadDocs?.(); }
    if (ev.type === 'edited') { phoneSoon('task.update'); refresh(); if ($('#layer .drawer') && CUR_TASK?.id === ev.id) CUR_TASK.sync?.(); }
    if (ev.type === 'open') { closeLayer(); openTask(ev.id, ev.occ); }
    if (ev.type === 'phone') { S.phoneBusy = false; S.phone = ev; if (S.view === 'settings') go('settings', false); }
    if (ev.type === 'm365.results') S.mailResults?.(ev); if (ev.type === 'license') renderPrem().then(refresh); if (ev.type === 'drag') onDrag(ev); if (ev.type === 'drop') onDrop(ev); });
  const [theme, reduce, tourDone, area] = await Promise.all(['theme', 'reduce_motion', 'tour_done', 'area_filter'].map(k => API.call('settings.get', { key: k }).catch(() => null)));
  S.area = area || 'all'; markArea(); await setTheme(theme || 'Ambiance', false); S.reduce = !!reduce; document.body.classList.toggle('reduce', S.reduce);
  __t.settings = Math.round(performance.now()); await go('today'); __t.today = Math.round(performance.now()); await renderPrem(); if (S.lic?.state === 'expired' && tourDone) setTimeout(paywall, 900); API.call('inbox.list', {}).then(i => $('#cInbox').textContent = i.length || '').catch(() => { });
  API.start(); bellCount();
  API.call('app.info', {}).then(i => { S.privacyUrl = i?.privacy_url; S.popout = !!i?.popout; S.winrem = i?.reminders; }).catch(() => { });
  API.call('m365.status', {}).then(st => { S.m365 = st; }).catch(() => { S.m365 = { configured: false }; });
  API.call('phone.status', {}).then(st => { S.phone = st; }).catch(() => { S.phone = { configured: false }; });
  API.call('settings.get', { key: 'autolink' }).then(v => { S.autolink = v !== false; }).catch(() => { });
  if (!document.documentElement.classList.contains('fx-lite') && (localStorage.getItem('todoit.fx') || 'lite') === 'auto') {
    const info = await API.call('app.info', {}).catch(() => null); S.privacyUrl = info?.privacy_url; if (info?.remote) setFx('lite', true); }
  document.fonts?.load?.('16px Caveat').catch(() => { }); // sticky-note font, so the first pop-up doesn't stall loading it
  if (!tourDone) welcome();
  await Promise.race([document.fonts?.ready, new Promise(r => setTimeout(r, 1200))]);
  window.__t = window.__t || {}; __t.ready = Math.round(performance.now());
  // two frames so the finished screen is really on screen, then lift the cover
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (API.inQt) { $('#cover')?.remove(); await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); API.call('app.reveal', {}).catch(() => { }); }
  else { const c = $('#cover'); if (c) { c.style.opacity = 0; setTimeout(() => c.remove(), 380); } }
  if ((localStorage.getItem('todoit.fx') || 'lite') === 'auto' && !document.documentElement.classList.contains('fx-lite')) setTimeout(fxProbe, 1500);
}
// "auto" effects: if this PC can't keep up with the blur, switch to smooth mode and remember it
function setFx(mode, auto) { document.documentElement.classList.toggle('fx-lite', mode === 'lite'); if (auto) localStorage.setItem('todoit.fxAuto', mode); }
async function fxProbe() { const ts = []; await new Promise(r => { const t0 = performance.now(); const f = t => { ts.push(t); t - t0 < 1000 ? requestAnimationFrame(f) : r(); }; requestAnimationFrame(f); });
  const gaps = ts.slice(1).map((t, i) => t - ts[i]); const slow = gaps.filter(g => g > 40).length;
  if (ts.length < 30 || slow > 4) { setFx('lite', true); } }
boot();
})();

// Mac app: Mac words and keys everywhere ("this Mac", ⌘K), without touching every template
if (API.mac) {
  document.documentElement.classList.add('mac');
  const MAC_WORDS = [[/\bthis PC\b/g, 'this Mac'], [/\byour PC\b/g, 'your Mac'], [/\bthe PC\b/g, 'the Mac'], [/\bwork PCs\b/g, 'work computers'], [/\bCtrl ([A-Z]|Enter)\b/g, '⌘ $1'], [/\bPress Ctrl\b/g, 'Press ⌘'], [/\bExplorer\b/g, 'Finder']];
  const fix = root => { const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
    while ((n = w.nextNode())) { const v = n.nodeValue; if (!/PC|Ctrl|Explorer/.test(v)) continue; let t = v; MAC_WORDS.forEach(([a, b]) => { t = t.replace(a, b); }); if (t !== v) n.nodeValue = t; } };
  new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(x => x.nodeType === 1 ? fix(x) : x.nodeType === 3 && fix(x.parentNode || document.body)))).observe(document.body, { childList: true, subtree: true });
  fix(document.body);
}
