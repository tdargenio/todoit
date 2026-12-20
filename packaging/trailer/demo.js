// Store trailer: a scripted walk through the real app (run by TODOIT_RECORD, dev only).
// Draws a fake cursor and captions in the app's own style. Sets window.__demoDone at the end.
(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const $ = s => document.querySelector(s);
  const find = (sel, text) => [...document.querySelectorAll(sel)].find(e => e.textContent.includes(text));

  // ---------- stage: cursor, caption, full-screen cards ----------
  const css = document.createElement('style');
  css.textContent = `
  #fc{position:fixed;left:960px;top:620px;z-index:9999;width:30px;height:30px;pointer-events:none;transition:left .7s cubic-bezier(.6,0,.2,1),top .7s cubic-bezier(.6,0,.2,1);filter:drop-shadow(0 4px 10px rgba(0,0,0,.6))}
  #fc .rp{position:absolute;left:-16px;top:-16px;width:34px;height:34px;border-radius:50%;border:2px solid #00E5FF;opacity:0;transform:scale(.3)}
  #fc .rp.go{animation:rp .55s ease-out}
  @keyframes rp{0%{opacity:.9;transform:scale(.3)}100%{opacity:0;transform:scale(1.6)}}
  #cap2{position:fixed;left:50%;bottom:54px;transform:translate(-50%,30px);z-index:9998;opacity:0;transition:all .55s cubic-bezier(.2,.9,.2,1);
    padding:18px 34px 20px;border-radius:22px;background:rgba(2,14,32,.82);border:1px solid rgba(140,200,255,.22);backdrop-filter:blur(18px);
    box-shadow:0 30px 80px rgba(0,0,0,.55);text-align:center;white-space:nowrap}
  #cap2.on{opacity:1;transform:translate(-50%,0)}
  #cap2 small{display:block;font:500 12px Inter;letter-spacing:3px;color:#D9B77A;text-transform:uppercase;margin-bottom:6px}
  #cap2 b{font:500 46px/1.05 'Cormorant Garamond',serif;color:#EAF3FF;font-variant-numeric:lining-nums}
  #cap2 b em{color:#00E5FF}
  #card{position:fixed;inset:0;z-index:10000;display:grid;place-items:center;text-align:center;opacity:0;transition:opacity .7s;pointer-events:none;
    background:radial-gradient(1100px 600px at 70% 20%,#0b3158 0%,transparent 60%),radial-gradient(900px 500px at 10% 90%,#062440 0%,transparent 60%),#00050F}
  #card.on{opacity:1}
  #card .l{width:96px;height:96px;margin:0 auto 26px;border-radius:28px;display:grid;place-items:center;background:linear-gradient(145deg,#26f0ff,#0093b8);box-shadow:0 20px 60px rgba(0,229,255,.35)}
  #card .l svg{width:52px;height:52px}
  #card h1{font:500 92px/1.02 'Cormorant Garamond',serif;color:#EAF3FF;margin:0}
  #card h1 em{color:#00E5FF}
  #card p{font:400 26px Inter;color:#9fb3cf;margin:22px 0 0}
  #card .g{color:#D9B77A;font:500 15px Inter;letter-spacing:4px;text-transform:uppercase;margin-bottom:20px}
  #card .line{opacity:0;transform:translateY(18px);transition:all .8s cubic-bezier(.2,.9,.2,1)}
  #card .line.on{opacity:1;transform:none}`;
  document.head.appendChild(css);
  const fc = document.createElement('div'); fc.id = 'fc';
  fc.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M4 2l15 11-6.5 1.2L16.5 21l-3 1.4-3.6-6.9L4 20z" fill="#fff" stroke="#00121f" stroke-width="1.3" stroke-linejoin="round"/></svg><span class="rp"></span>';
  document.body.appendChild(fc);
  const cap = document.createElement('div'); cap.id = 'cap2'; document.body.appendChild(cap);
  const card = document.createElement('div'); card.id = 'card'; document.body.appendChild(card);
  const LOGO = '<div class="l"><svg viewBox="0 0 24 24" fill="none" stroke="#00151f" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></div>';

  async function say(eyebrow, html) { cap.classList.remove('on'); await sleep(250); cap.innerHTML = `<small>${eyebrow}</small><b>${html}</b>`; cap.classList.add('on'); }
  async function hush() { cap.classList.remove('on'); await sleep(300); }
  async function moveTo(el, dx = 0, dy = 0) { if (!el) return; const r = el.getBoundingClientRect(); fc.style.left = (r.left + r.width / 2 + dx) + 'px'; fc.style.top = (r.top + r.height / 2 + dy) + 'px'; await sleep(760); }
  async function click(el, dx, dy) { if (!el) return; await moveTo(el, dx, dy); const rp = fc.querySelector('.rp'); rp.classList.remove('go'); void rp.offsetWidth; rp.classList.add('go'); await sleep(120); el.click(); await sleep(200); }
  async function nav(v) { await click($(`.nav[data-v=${v}]`)); await sleep(700); }
  async function type(input, text, cps = 18) { input.focus(); input.value = ''; for (const ch of text) { input.value += ch; input.dispatchEvent(new Event('input', { bubbles: true })); await sleep(1000 / cps); } }
  async function showCard(html, hold) { card.innerHTML = html; card.classList.add('on'); await sleep(500); for (const l of card.querySelectorAll('.line')) { l.classList.add('on'); await sleep(650); } await sleep(hold); }

  // ---------- 1. hook ----------
  await showCard(`<div><div class="line"><h1>Your brain wasn't built<br>to remember <em>everything.</em></h1></div></div>`, 1200);
  card.innerHTML = `<div>${'<div class="line on">' + LOGO + '</div>'}<div class="line"><h1>Meet your <em>second brain.</em></h1></div></div>`;
  await sleep(250); card.querySelectorAll('.line')[1].classList.add('on'); await sleep(1500);
  card.classList.remove('on'); await sleep(700);

  // ---------- 2. capture ----------
  await nav('today');
  await say('Type like you talk', 'It understands <em>dates, times and repeats</em>');
  const capIn = $('#cap'); await click(capIn, -300);
  await type(capIn, 'pay phone bill every 15th at 9am');
  await sleep(1100);
  capIn.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  await sleep(900);
  await type($('#cap'), 'call Sam tomorrow 3pm', 20);
  await sleep(900);
  $('#cap').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  await sleep(900);

  // ---------- 3. check things off ----------
  await say('Done feels good', 'Check it off. <em>Watch it go.</em>');
  for (const name of ['Lunch with Priya', 'Approve expense reports']) {
    const row = find('#focus .task', name); if (row) { await click(row.querySelector('.cb')); await sleep(650); }
  }
  await sleep(500);

  // ---------- 4. tracker ----------
  await hush(); await nav('tracker');
  await say('The master list', 'Every deadline. Every filing. <em>Every bill.</em>');
  await sleep(900);
  await click($('.tbar [data-f=recurring]')); await sleep(1100);
  await click(find('.ttable .tr[data-id]', 'Quarterly sales'), -260); await sleep(1200);
  await say('Never miss what repeats', 'Steps, people, files and <em>on-time history</em>');
  await click($('.tab[data-tab=stp]')); await sleep(1000);
  await click($('.tab[data-tab=com]')); await sleep(1100);
  await click($('.tab[data-tab=his]')); await sleep(1300);
  await click($('#tClose')); await sleep(500);

  // ---------- 5. work / personal + board ----------
  await say('Work and life', 'One app. <em>One switch.</em>');
  await click($('.tbar [data-f=all]')); await sleep(500);
  await click($('[data-mode=board]')); await sleep(900);
  await click($('#areaSw [data-a=work]')); await sleep(1200);
  await click($('#areaSw [data-a=personal]')); await sleep(1200);
  await click($('#areaSw [data-a=all]')); await sleep(600);
  await click($('[data-mode=table]')); await sleep(300);

  // ---------- 6. week ----------
  await hush(); await nav('week');
  await say('Plan the week', 'Drag. Drop. <em>Nothing slips.</em>');
  await moveTo($('.col:nth-child(4)')); await sleep(1600);

  // ---------- 7. notes ----------
  await hush(); await nav('notes'); await sleep(400);
  await say('Real paper', 'Notes you can <em>actually turn.</em>');
  await moveTo($('.sheet.top'), 120, 140); await sleep(600);
  await click($('#pgNext')); await sleep(1400);
  await click($('#pgPrev')); await sleep(1400);

  // ---------- 8. themes ----------
  await hush(); await nav('themes');
  await say('Make it yours', '<em>22</em> themes');
  for (const t of ['Crimson Royal', 'Emerald Lounge', 'Pearl', 'Galaxy', 'Obsidian Gold', 'Ambiance']) {
    await click($(`.th[data-t="${t}"]`)); await sleep(t === 'Ambiance' ? 600 : 750);
  }

  // ---------- 9. insights ----------
  await hush(); await nav('ins');
  await say('It learns you', 'Your best hours, found. <em>Privately.</em>');
  await moveTo($('.nav[data-v=ins]'), 900, 120); await sleep(2000);
  await hush();

  // ---------- 10. end card ----------
  await showCard(`<div><div class="line">${LOGO}</div><div class="line"><div class="g">To-Do It</div><h1>Your <em>second brain.</em></h1></div>
    <div class="line"><p>Free for 7 days on the Microsoft Store</p></div></div>`, 2600);
  window.__demoDone = true;
})();
