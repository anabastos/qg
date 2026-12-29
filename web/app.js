/* QG — front-end (vanilla, sem build). Todo dado vem de /qg/api/state. */
(() => {
  const BASE = document.querySelector('script[src*="app.js"]').src.replace(/\/static\/app\.js.*$/, '');
  const API = BASE + '/api';

  // ---- autenticação por token (localStorage), sem depender de cookie nas APIs
  let QG_TOKEN = window.QG_TOKEN || '';
  try {
    if (!QG_TOKEN) QG_TOKEN = localStorage.getItem('qg_token') || '';
    if (window.QG_TOKEN) localStorage.setItem('qg_token', window.QG_TOKEN);
  } catch (e) { /* modo privado sem storage */ }
  const _rawFetch = window.fetch.bind(window);
  window.fetch = (url, opts) => {
    const o = Object.assign({}, opts || {});
    o.headers = Object.assign({}, (opts && opts.headers) || {});
    if (QG_TOKEN) o.headers.Authorization = 'Bearer ' + QG_TOKEN;
    return _rawFetch(url, o);
  };
  async function refreshToken() {
    try {
      const r = await _rawFetch(API + '/token', {
        headers: QG_TOKEN ? { Authorization: 'Bearer ' + QG_TOKEN } : {},
      });
      if (!r.ok) return false;
      const d = await r.json();
      if (d && d.token) {
        QG_TOKEN = d.token;
        try { localStorage.setItem('qg_token', d.token); } catch (e) { /* noop */ }
        return true;
      }
    } catch (e) { /* noop */ }
    return false;
  }
  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (tag, cls, html) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  };
  const esc = (s) => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

  // confirmação antes de marcar feito (clique acidental no QG)
  function askConfirm(title, message, okLabel) {
    return new Promise((resolve) => {
      const back = el('div', 'modal-back');
      const box = el('div', 'modal');
      box.innerHTML = `<div class="modal-title">${esc(title)}</div>
        <div class="modal-body">${esc(message)}</div>`;
      const row = el('div', 'modal-actions');
      const no = el('button', 'chip', 'cancelar');
      const yes = el('button', 'chip neon', okLabel || 'confirmar');
      row.appendChild(no); row.appendChild(yes);
      box.appendChild(row);
      back.appendChild(box);
      document.body.appendChild(back);
      requestAnimationFrame(() => back.classList.add('on'));
      const onKey = (ev) => { if (ev.key === 'Escape') done(false); };
      const done = (value) => {
        back.classList.remove('on');
        setTimeout(() => back.remove(), 180);
        document.removeEventListener('keydown', onKey);
        resolve(value);
      };
      no.addEventListener('click', () => done(false));
      yes.addEventListener('click', () => done(true));
      back.addEventListener('click', (ev) => { if (ev.target === back) done(false); });
      document.addEventListener('keydown', onKey);
      yes.focus();
    });
  }

  function toast(msg, kind) {
    const t = el('div', 'toast' + (kind ? ' ' + kind : ''));
    t.textContent = msg;
    document.body.appendChild(t);
    requestAnimationFrame(() => t.classList.add('on'));
    setTimeout(() => { t.classList.remove('on'); setTimeout(() => t.remove(), 300); }, 4200);
  }

  async function notionMarkDone(payload) {
    try {
      const res = await fetch(API + '/notion/done', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!data.ok) {
        toast('Notion: ' + (data.error || 'não deu pra marcar'), 'pink');
        return false;
      }
      return true;
    } catch (e) {
      toast('Notion: falha de rede', 'pink');
      return false;
    }
  }

  let STATE = null;
  let TAB = 'hoje';
  let MUS = 'dj';          // sub-aba dentro de Música: 'dj' | 'tabs'
  let MUS_DJ = 'soundcloud'; // dentro de DJ: soundcloud | midia | eventos
  let CAIXA_VIEW = 'mail';
  let MAIL_ALL = false;
  let CAIXA_ACC = '';

  // ------------------------------------------------------------------ helpers
  const hm = (iso) => (iso ? iso.slice(11, 16) : '');
  const dayOf = (iso) => (iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) : '');
  const dateOf = (iso) => (iso ? iso.slice(0, 10) : '');
  const DOW = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];

  function mdToHtml(text) {
    if (!text) return '';
    const lines = esc(text).split('\n');
    let out = [];
    let inList = false;
    const closeList = () => { if (inList) { out.push('</ul>'); inList = false; } };
    for (const raw of lines) {
      const line = raw.replace(/\s+$/, '');
      if (!line.trim()) { closeList(); continue; }
      if (/^[━─—-]{3,}$/.test(line.trim())) { closeList(); out.push('<hr>'); continue; }
      const m = line.match(/^\s*[•\-*]\s+(.*)$/);
      const bullet = line.match(/^\s*•\s+(.*)$/) || (m && !/^\s*[-*]\s*\[[ x]\]/.test(line) ? m : null);
      if (bullet) {
        if (!inList) { out.push('<ul>'); inList = true; }
        out.push('<li>' + inline(bullet[1]) + '</li>');
        continue;
      }
      closeList();
      out.push('<p>' + inline(line) + '</p>');
    }
    closeList();
    return out.join('');
  }

  function inline(s) {
    return s
      .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g,
        '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/(^|[\s(])(https?:\/\/[^\s<>()]+)/g,
        '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])\*([^*\n]+?)\*(?=[\s).,;:!?]|$)/g, '$1<strong>$2</strong>')
      .replace(/(^|[\s(])_([^_\n]+?)_(?=[\s).,;:!?]|$)/g, '$1<em>$2</em>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  function relDays(n) {
    if (n === 0) return 'hoje';
    if (n === 1) return 'amanhã';
    if (n === -1) return 'ontem';
    return n > 0 ? `em ${n} dias` : `há ${Math.abs(n)} dias`;
  }

  function pad(n) { return String(n).padStart(2, '0'); }

  function daysBetween(isoA, isoB) {
    const a = new Date(isoA + 'T12:00:00-03:00');
    const b = new Date(isoB + 'T12:00:00-03:00');
    return Math.round((a - b) / 86400000);
  }

  // ------------------------------------------------------------------- ciclo
  function cycleMarkFor(dateIso) {
    const ov = (STATE && STATE.cycle_overlay) || {};
    if (!ov.period_start) return null;
    const start = ov.period_start;
    const perdEnd = new Date(new Date(start + 'T12:00:00-03:00').getTime() + (ov.period_days - 1) * 86400000)
      .toISOString().slice(0, 10);
    if (dateIso >= start && dateIso <= perdEnd) return { cls: 'pink', label: '🩸 menstruação prevista' };
    if (dateIso === ov.ovulation) return { cls: 'cyan', label: '🥚 ovulação prevista' };
    if (dateIso >= ov.fertile_from && dateIso <= ov.fertile_to) return { cls: 'neon', label: '🌱 janela fértil' };
    if (dateIso >= ov.pms_from && dateIso <= ov.pms_to) return { cls: 'orchid', label: '🌙 TPM' };
    return null;
  }

  function moonFor(dateIso) {
    const list = (STATE && STATE.astro && STATE.astro.per_day) || [];
    return list.find((m) => m.date === dateIso) || null;
  }

  // ------------------------------------------------------------------- fetch
  async function fetchState() {
    let res = await fetch(API + '/state', { headers: { 'Accept': 'application/json' } });
    if (res.status === 401 || res.redirected) {
      if (await refreshToken()) {
        res = await fetch(API + '/state', { headers: { 'Accept': 'application/json' } });
      }
    }
    if (res.status === 401) { location.href = BASE + '/login'; return null; }
    const data = await res.json().catch(() => null);
    if (!data) return null;
    if (data.pending) return null;
    return data;
  }

  async function boot() {
    // aba e resultado do login do Whering vêm na query (?tab=guardaroupa&wh=ok)
    const qs = new URLSearchParams(location.search);
    let wantTab = qs.get('tab');
    // abas antigas que agora vivem dentro de Música (links velhos continuam valendo)
    const MOVED = { eventos: ['dj', 'eventos'], midia: ['dj', 'midia'],
                    soundcloud: ['dj', 'soundcloud'], tabs: ['tabs', null] };
    if (wantTab && MOVED[wantTab]) {
      MUS = MOVED[wantTab][0];
      if (MOVED[wantTab][1]) MUS_DJ = MOVED[wantTab][1];
      wantTab = 'musica';
    }
    if (wantTab === 'posts') wantTab = null;   // aba Posts DJ não existe mais
    if (wantTab === 'zap') wantTab = null;     // aba Zap removida (pedido dela)
    if (wantTab) {
      TAB = wantTab;
      document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('on', t.dataset.tab === wantTab));
    }
    if (wantTab) {
      try { history.replaceState(null, '', BASE + '/'); } catch (e) { /* noop */ }
    }
    try {
      const data = await fetchState();
      if (!data) { setTimeout(boot, 4000); return; }
      STATE = data;
      render();
    } catch (e) {
      console.error(e);
      $('#main').innerHTML = '<div class="banner">Não consegui carregar agora. Tenta ↻ em cima.</div>' +
        '<div class="card"><div class="tiny dim">' + esc(String(e && e.message || e)) + '</div></div>';
    }
  }

  // ------------------------------------------------------------------ render
  let FORCE_RENDER = false;

  function render() {
    if (!STATE) return;
    $('#dateSub').textContent = STATE.date_short + ' · ' + STATE.clock;
    // guard só vale pro refresh automático; clique em aba SEMPRE re-renderiza
    if (!FORCE_RENDER) {
      if (TAB === 'roteiros' && WR.mounted && WR.loaded) return;
      if (TAB === 'guardaroupa' && WH.mounted && WH.loaded) return;
      if (TAB === 'musica') {
        if (MUS === 'tabs' && SH.mounted && SH.loaded) return;
        if (MUS === 'dj') {
          if (MUS_DJ === 'eventos' && EV.mounted && EV.loaded) return;
          if (MUS_DJ === 'midia' && MK.mounted && MK.loaded) return;
          if (MUS_DJ === 'soundcloud' && SC.loaded) return;
        }
      }
    }
    FORCE_RENDER = false;
    const main = $('#main');
    main.innerHTML = '';
    const warn = (STATE.errors || []).filter((e) => e.section !== 'rotas'
      && !(agendaNeedsLogin() && e.section === 'agenda'));
    if (warn.length) {
      const b = el('div', 'banner', '⚠️ Falhou: ' + warn.map((e) => esc(e.section)).join(', '));
      main.appendChild(b);
    }
    const view = {
      hoje: renderHome, agenda: renderAgenda, ciclo: renderCiclo,
      tarefas: renderTarefas, transitos: renderTransitos, caixa: renderCaixa,
      rotina: renderRotina, roteiros: renderWriter, musica: renderMusica,
      guardaroupa: renderGuardaRoupa, zap: renderZap,
    }[TAB];
    if (!view) return;
    view(main);
    $('#footer').textContent = 'QG · dados de ' + (STATE.generated_at || '').slice(11, 16) +
      ' · atualiza sozinho a cada 15 min';
  }

  // --------------------------------------------------------------------- Hoje
  function homeCycleCard(cy) {
    const card = el('div', 'card hw-cycle');
    card.innerHTML = '<h2>Ciclo</h2>';
    if (!cy.ok) {
      card.appendChild(el('div', 'empty', 'sem dados de ciclo'));
      return card;
    }
    card.appendChild(el('div', 'row wrap', `
      <div class="ring" style="width:88px;height:88px">${ringSvg(cy.day, cy.cycle_len, 88)}</div>
      <div>
        <div style="font-size:16px;font-weight:600">${cy.phase_emoji} ${esc(cy.phase_label)}</div>
        <div class="small muted">dia ${cy.day} de ~${cy.cycle_len}</div>
        <div class="small" style="margin-top:6px">${cy.days_to_period >= 0
          ? `próxima <b style="color:var(--pink)">${esc(cy.next_period_label)}</b> · ${relDays(cy.days_to_period)}`
          : `atrasada ${Math.abs(cy.days_to_period)} dia(s)`}</div>
        ${cy.pms.active ? '<div class="chip orchid" style="margin-top:8px">🌙 TPM ativa</div>' : ''}
        ${cy.fertile.active ? '<div class="chip neon" style="margin-top:8px">🌱 fértil</div>' : ''}
      </div>`));
    return card;
  }

  function homeNextCard(ag, agendaOff) {
    const next = ag.next;
    const card = el('div', 'card hw-next');
    if (!next) {
      if (agendaOff) {
        card.appendChild(connectCalendarCard ? connectCalendarCard() : el('div', 'empty', 'agenda desconectada'));
        return card;
      }
      card.className = 'card tight hw-next';
      card.innerHTML = '<div class="small muted">Nada mais marcado hoje. 🎉</div>';
      return card;
    }
    const r = next.route;
    card.innerHTML = `<h2>Próximo</h2>
      <div class="row spread wrap">
        <div>
          <div class="small dim">${esc(next.hm)}${next.hm_end ? '–' + esc(next.hm_end) : ' · dia todo'}</div>
          <div style="font-size:19px;font-weight:600;margin:3px 0">${esc(next.title)}</div>
          <div class="small muted">${next.online ? '💻 online' : esc(next.location || 'sem local')}</div>
        </div>
        ${r ? `<div style="text-align:right">
          <div class="tiny dim">sair às</div>
          <div style="font-size:26px;font-weight:600;color:var(--neon)">${hm(r.leave_at)}</div>
          <div class="tiny dim">${esc(r.icon)} ${esc(r.label)} ~${r.minutes}min${r.has_traffic ? ' · trânsito' : ''}</div>
        </div>` : ''}
      </div>
      ${r && r.steps.length ? `<div class="route"><div class="steps">🚏 ${r.steps.map(esc).join(' · ')}</div></div>` : ''}
      ${r ? `<div class="route">Comece a se arrumar às <b>${hm(r.ready_at)}</b> · chegar ${hm(r.arrive_by)}</div>` : ''}`;
    return card;
  }

  function renderHome(main) {
    const agendaOff = agendaNeedsLogin();
    const w = STATE.weather || {};
    const ag = STATE.agenda || {};
    const cy = STATE.cycle || {};
    const ast = STATE.astro || {};
    const todo = STATE.todos || {};
    const mail = STATE.email || {};
    const wa = STATE.whatsapp || {};

    // hero: clima
    const hero = el('div', 'card hero');
    const heroTop = el('div', 'row spread wrap');
    heroTop.appendChild(el('div', '', `<div class="small dim">${esc(STATE.greeting)}</div>
      <div style="font-size:20px;font-weight:600;margin-top:2px">${esc(STATE.date_label)}</div>`));
    heroTop.appendChild(el('div', 'chip neon', ast.moon ? `${ast.moon.emoji} ${ast.moon.name} · ${ast.moon.illum}%` : 'lua —'));
    hero.appendChild(heroTop);

    if (w.ok) {
      const body = el('div', 'wx-main');
      body.style.marginTop = '16px';
      body.innerHTML = `
        <div class="wx-temp">${w.now}<sup>°</sup></div>
        <div class="wx-meta">
          <div class="wx-line">sensação <b>${w.feels}°</b> · ${esc(w.label)}</div>
          <div class="wx-line">máx <b>${w.tmax}°</b> · mín <b>${w.tmin}°</b>${w.uv ? ` · UV <b>${w.uv}</b>` : ''}</div>
          <div class="wx-line">${w.rain && w.rain.from
            ? `chuva <b>${w.rain.from}–${w.rain.to}</b> · pico <b>${w.rain.peak}%</b>`
            : 'sem chuva relevante prevista'}</div>
        </div>`;
      hero.appendChild(body);

      if ((w.hourly || []).length) {
        const strip = el('div', 'hours');
        for (const h of w.hourly) {
          strip.appendChild(el('div', 'hour' + (h.rain >= 40 ? ' wet' : ''),
            `<div class="h">${esc(h.h)}</div><div class="t">${h.t}°</div><div class="r">${h.rain}%</div>`));
        }
        hero.appendChild(strip);
      }
      if ((w.wardrobe || []).length) {
        const box = el('div', 'list');
        box.style.marginTop = '12px';
        for (const line of w.wardrobe) box.appendChild(el('div', 'small', esc(line)));
        hero.appendChild(box);
      }
    } else {
      hero.appendChild(el('div', 'empty', 'clima indisponível agora'));
    }
    main.appendChild(hero);

    // linha 1: ciclo à esquerda, próximo compromisso à direita
    const top = el('div', 'grid two home-top');
    top.style.marginTop = '12px';
    top.appendChild(homeCycleCard(cy));
    top.appendChild(homeNextCard(ag, agendaOff));
    main.appendChild(top);

    // linha 2: compromissos do dia à esquerda, tarefas à direita
    const mid = el('div', 'grid two home-mid');
    mid.style.marginTop = '12px';

    if (!agendaOff) {
      const todayCard = el('div', 'card');
      const events = (ag.today && ag.today.events) || [];
      todayCard.innerHTML = `<h2>Hoje · ${events.length} ${events.length === 1 ? 'compromisso' : 'compromissos'}</h2>`;
      if (!events.length) todayCard.appendChild(el('div', 'empty', 'Dia livre.'));
      else {
        const list = el('div', 'list');
        for (const ev of events) list.appendChild(eventItem(ev, false));
        todayCard.appendChild(list);
      }
      mid.appendChild(todayCard);
    }

    const tcard = el('div', 'card');
    const open = (todo.items || []).filter((t) => !t.done).slice(0, 5);
    tcard.innerHTML = `<h2>Tarefas · ${todo.open || 0} abertas</h2>`;
    if (!open.length) tcard.appendChild(el('div', 'empty', 'Tudo em ordem.'));
    else {
      const l = el('div', 'list');
      for (const t of open) {
        const row = todoRow(t, true);
        if (t.section) {
          const lab = ((todo.section_labels || {})[t.section]) || t.section;
          row.appendChild(el('span', 'todo-sec', esc(lab)));
        }
        l.appendChild(row);
      }
      tcard.appendChild(l);
    }
    mid.appendChild(tcard);
    main.appendChild(mid);

    // linha 2.5: plano do Notion (pai + data + fast)
    main.appendChild(homePlanCard());

    // linha 3: caixa
    const box = el('div', 'card');
    box.style.marginTop = '12px';
    box.innerHTML = `<h2>Inbox</h2>
      <div class="row spread" style="margin-bottom:10px">
        <span class="small muted">e-mails (${mail.hours || 24}h)</span>
        <span><b>${mail.total || 0}</b>${mail.unread != null ? ` <span class="dim small">· ${mail.unread} não lidos</span>` : ''}</span>
      </div>
      <div class="row spread">
        <span class="small muted">WhatsApp (24h)</span>
        <span><b>${wa.total || 0}</b> <span class="dim small">· ${(wa.chats || []).length} conversas</span></span>
      </div>
      ${(wa.pending || []).length ? `<div class="banner info" style="margin:12px 0 0">
        ⏳ ${wa.pending.length} conversa(s) esperando resposta: ${wa.pending.slice(0, 3).map((p) => esc(p.name)).join(', ')}</div>` : ''}`;
    main.appendChild(box);
  }

  function agendaNeedsLogin() {
    const ag = STATE.agenda || {};
    return !ag.ok && !!ag.needs_login;
  }

  function connectCalendarCard() {
    const c = el('div', 'card tight');
    c.style.marginTop = '12px';
    c.innerHTML = `<div class="row spread wrap">
      <div class="small muted">📅 A agenda precisa do Google conectado.</div>
      <a class="chip neon" href="${BASE}/auth/google">entrar com Google →</a>
    </div>`;
    return c;
  }

  function eventItem(ev, withRoute) {
    const wrap = el('div', 'item' + (ev.past ? ' past' : ''));
    const when = ev.all_day ? 'dia todo' : (ev.hm || '') + (ev.hm_end ? '–' + ev.hm_end : '');
    wrap.innerHTML = `<div class="when">${esc(when)}</div>
      <div class="what">
        <b>${esc(ev.title)}</b>
        <div class="meta">${ev.online ? '💻 online' : esc(ev.location || 'sem local')}</div>
        ${withRoute && ev.route ? `<div class="route">
          ⏰ sair <b>${hm(ev.route.leave_at)}</b> · ${esc(ev.route.icon)} ${esc(ev.route.label)} ~${ev.route.minutes}min
          ${ev.route.steps.length ? `<div class="steps">🚏 ${ev.route.steps.map(esc).join(' · ')}</div>` : ''}
        </div>` : ''}
      </div>`;
    return wrap;
  }

  // ------------------------------------------------------------------- Agenda
  // ------------------------------------------------------------------ Agenda
  let AGENDA_VIEW = 'lista';
  let AGENDA_OFF = 0;          // semanas (semana) ou meses (mês)
  const MESES_PT = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
                    'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];

  function agDay(iso) { return new Date(iso + 'T12:00:00Z'); }
  function agIsoOf(d) { return d.toISOString().slice(0, 10); }
  function agAdd(d, n) { const x = new Date(d); x.setUTCDate(x.getUTCDate() + n); return x; }
  function agMonday(d) {
    const x = new Date(d);
    const wd = x.getUTCDay();
    return agAdd(x, wd === 0 ? -6 : 1 - wd);
  }
  function agMap() {
    const m = {};
    ((STATE.agenda || {}).days || []).forEach((d) => { m[d.date] = d; });
    return m;
  }
  function agSame(a, b) { return a.toISOString().slice(0, 10) === b.toISOString().slice(0, 10); }

  function agCell(iso, opts) {
    const o = opts || {};
    const day = agMap()[iso];
    const moon = moonFor(iso);
    const mark = cycleMarkFor(iso);
    const cell = el('div', 'ag-cell');
    if (iso === (STATE.date || '')) cell.classList.add('today');
    if (day && day.is_weekend) cell.classList.add('weekend');
    if (o.other) cell.classList.add('other');

    const top = el('div', 'ag-top');
    top.innerHTML = `<span class="ag-d">${Number(iso.slice(8, 10))}</span>` +
      (moon ? `<span class="ag-moon" title="${esc(moon.name)} ${moon.illum}%">${moon.emoji}</span>` : '');
    cell.appendChild(top);
    if (mark) {
      const bar = el('div', 'ag-bar ' + mark.cls);
      bar.title = mark.label;
      cell.appendChild(bar);
    }

    const evs = (day && day.events) || [];
    const max = o.max || 3;
    const list = el('div', 'ag-evs');
    evs.slice(0, max).forEach((ev) => {
      const line = el('div', 'ag-ev' + (ev.past ? ' past' : ''));
      line.innerHTML = ev.all_day
        ? '<span class="ag-t">dia</span> ' + esc(ev.title)
        : `<span class="ag-t">${esc(ev.hm || '')}</span> ${esc(ev.title)}`;
      list.appendChild(line);
    });
    if (evs.length > max) {
      list.appendChild(el('div', 'ag-more', '+' + (evs.length - max) + ' evento' + (evs.length - max > 1 ? 's' : '')));
    }
    cell.appendChild(list);
    return cell;
  }

  function agNav(main, label, canPrev, canNext) {
    const nav = el('div', 'ag-nav');
    const prev = el('button', 'btn-sm', '‹');
    prev.disabled = !canPrev;
    prev.addEventListener('click', () => { AGENDA_OFF -= 1; render(); });
    const mid = el('span', 'ag-label', esc(label));
    const next = el('button', 'btn-sm', '›');
    next.disabled = !canNext;
    next.addEventListener('click', () => { AGENDA_OFF += 1; render(); });
    const today = el('button', 'btn-sm', 'hoje');
    today.addEventListener('click', () => { AGENDA_OFF = 0; render(); });
    nav.appendChild(prev); nav.appendChild(mid); nav.appendChild(next); nav.appendChild(today);
    main.appendChild(nav);
  }

  function renderAgendaSemana(main, days) {
    const first = agDay(days[0].date);
    const last = agDay(days[days.length - 1].date);
    const todayIso = STATE.date || days[days.length - 1].date;
    const anchor = agMonday(agDay(todayIso));          // semana de hoje = offset 0
    let start = agAdd(anchor, AGENDA_OFF * 7);
    if (start < agMonday(first)) start = agMonday(first);
    const canPrev = agAdd(start, -7) >= agMonday(first);
    const end = agAdd(start, 6);
    const canNext = agAdd(end, 7) <= last;

    const label = Number(agIsoOf(start).slice(8, 10)) + '/' + agIsoOf(start).slice(5, 7) +
      ' – ' + Number(agIsoOf(end).slice(8, 10)) + '/' + agIsoOf(end).slice(5, 7);
    agNav(main, 'semana de ' + label, canPrev, canNext);

    const card = el('div', 'card');
    const head = el('div', 'ag-grid ag-head');
    ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].forEach((d) => {
      head.appendChild(el('div', 'ag-hcell', d));
    });
    card.appendChild(head);
    const grid = el('div', 'ag-grid ag-week');
    for (let i = 0; i < 7; i++) {
      const iso = agIsoOf(agAdd(start, i));
      grid.appendChild(agCell(iso, { max: 6 }));
    }
    card.appendChild(grid);
    main.appendChild(card);
  }

  function renderAgendaMes(main, days) {
    const first = agDay(days[0].date);
    const last = agDay(days[days.length - 1].date);
    const m0 = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + AGENDA_OFF, 1, 12));
    const m1 = new Date(Date.UTC(m0.getUTCFullYear(), m0.getUTCMonth() + 1, 0, 12));
    const canPrev = agMonday(m0) > first || agIsoOf(agMonday(m0)) >= agIsoOf(first);
    const canNext = agAdd(m1, 1) <= last;

    const mLabel = MESES_PT[m0.getUTCMonth()];
    agNav(main, mLabel.charAt(0).toUpperCase() + mLabel.slice(1) + ' ' + m0.getUTCFullYear(),
          canPrev, canNext);

    const card = el('div', 'card');
    const head = el('div', 'ag-grid ag-head');
    ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].forEach((d) => head.appendChild(el('div', 'ag-hcell', d)));
    card.appendChild(head);

    const grid = el('div', 'ag-grid ag-month');
    let cur = agMonday(m0);
    while (cur <= m1 || cur.getUTCDay() !== 1) {
      const iso = agIsoOf(cur);
      grid.appendChild(agCell(iso, { max: 2, other: cur.getUTCMonth() !== m0.getUTCMonth() }));
      cur = agAdd(cur, 1);
      if (grid.childElementCount > 42) break;
    }
    card.appendChild(grid);
    main.appendChild(card);
  }

  function renderAgenda(main) {
    const ag = STATE.agenda || {};
    const days = ag.days || [];
    if (!ag.ok || !days.length) {
      main.appendChild(ag.needs_login
        ? connectCalendarCard()
        : el('div', 'card', '<div class="empty">agenda indisponível agora</div>'));
      return;
    }

    const seg = el('div', 'seg ag-views');
    [['lista', '14 dias'], ['semana', 'Semana'], ['mes', 'Mês']].forEach(([v, label]) => {
      const b = el('button', AGENDA_VIEW === v ? 'on' : '', label);
      b.addEventListener('click', () => { AGENDA_VIEW = v; AGENDA_OFF = 0; render(); });
      seg.appendChild(b);
    });
    main.appendChild(seg);

    const legend = el('div', 'row wrap');
    legend.style.marginBottom = '12px';
    legend.innerHTML = `<span class="chip pink">🩸 menstruação prevista</span>
      <span class="chip neon">🌱 janela fértil</span><span class="chip cyan">🥚 ovulação</span>
      <span class="chip orchid">🌙 TPM</span>`;
    main.appendChild(legend);

    if (AGENDA_VIEW === 'semana') return renderAgendaSemana(main, days);
    if (AGENDA_VIEW === 'mes') return renderAgendaMes(main, days);

    const todayIso = STATE.date || days[days.length - 1].date;
    const from = days.filter((d) => d.date >= todayIso).slice(0, 14);
    for (const d of from) {
      const card = el('div', 'card day' + (d.is_today ? ' today' : ''));
      card.style.marginBottom = '10px';
      const moon = moonFor(d.date);
      const mark = cycleMarkFor(d.date);
      card.innerHTML = `<div class="day-head">
        <span class="dow">${esc(DOW[new Date(d.date + 'T12:00:00-03:00').getDay()])}</span>
        <span class="dm">${esc(d.dm)}</span>
        ${d.is_today ? '<span class="chip neon">hoje</span>' : ''}
        ${moon ? `<span class="chip">${moon.emoji} ${esc(moon.name)}</span>` : ''}
        ${mark ? `<span class="chip ${mark.cls}">${esc(mark.label)}</span>` : ''}
        <span class="count">${d.events.length ? d.events.length + ' ev.' : 'livre'}</span>
      </div>`;
      if (!d.events.length) {
        card.appendChild(el('div', 'empty', 'livre'));
      } else {
        const list = el('div', 'list');
        for (const ev of d.events) list.appendChild(eventItem(ev, true));
        card.appendChild(list);
      }
      main.appendChild(card);
    }
  }

  // -------------------------------------------------------------------- Ciclo
  function ringSvg(day, total, size = 132) {
    const r = (size - 16) / 2;
    const c = 2 * Math.PI * r;
    const pct = Math.max(0, Math.min(1, day / Math.max(total, 1)));
    const color = { menstrual: 'var(--pink)', folicular: 'var(--neon)',
      'ovulatória': 'var(--cyan)', 'lútea': 'var(--orchid)' }[(STATE.cycle || {}).phase]
      || 'var(--neon)';
    return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#262c35" stroke-width="8"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="8"
        stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - pct)}"/>
    </svg><div class="center"><div class="n">${day}</div><div class="l">dia</div></div>`;
  }

  function renderCiclo(main) {
    const cy = STATE.cycle || {};
    if (!cy.ok) {
      main.appendChild(el('div', 'card', '<div class="empty">sem dados de ciclo</div>'));
      return;
    }
    const head = el('div', 'card hero');
    head.innerHTML = `<div class="ring-wrap">
      <div class="ring">${ringSvg(cy.day, cy.cycle_len)}</div>
      <div style="flex:1;min-width:200px">
        <h2 style="margin-bottom:6px">Estado atual</h2>
        <div style="font-size:22px;font-weight:600">${cy.phase_emoji} ${esc(cy.phase_label)}</div>
        <div class="small muted" style="margin-top:4px">dia ${cy.day} do ciclo · começou ${esc(dayOf(cy.cycle_start))}</div>
        <div class="row wrap" style="margin-top:10px">
          ${cy.pms.active ? '<span class="chip orchid">🌙 TPM ativa</span>' : ''}
          ${cy.fertile.active ? '<span class="chip neon">🌱 fértil</span>' : ''}
          ${cy.overdue ? `<span class="chip pink">atrasada ${cy.overdue}d</span>` : ''}
          <span class="chip">ciclo ~${cy.cycle_len}d · fluxo ~${cy.period_len}d</span>
        </div>
      </div>
    </div>`;
    main.appendChild(head);

    const facts = el('div', 'grid three');
    facts.style.marginTop = '12px';
    facts.innerHTML = `
      <div class="fact pink"><div class="k">próxima menstruação</div>
        <div class="v">${esc(cy.next_period_label)}</div>
        <div class="s">${relDays(cy.days_to_period)}</div></div>
      <div class="fact neon"><div class="k">janela fértil</div>
        <div class="v">${esc(cy.fertile.from_label)} – ${esc(cy.fertile.to_label)}</div>
        <div class="s">${cy.fertile.active ? 'ativa' : (cy.days_since_ovulation > 0 ? `fechada · ${cy.days_since_ovulation}d após ovulação` : 'à frente')}</div></div>
      <div class="fact"><div class="k">ovulação estimada</div>
        <div class="v">${esc(cy.ovulation_label)}</div>
        <div class="s">dia ${cy.ovulation_day} · ±3–4 dias</div></div>
      <div class="fact orchid"><div class="k">janela de TPM</div>
        <div class="v">${esc(cy.pms.from_label)} – ${esc(cy.pms.to_label)}</div>
        <div class="s">${cy.pms.active ? 'ativa agora' : 'fechada'}</div></div>
      <div class="fact"><div class="k">ciclos registrados</div>
        <div class="v">${(cy.periods || []).length}</div>
        <div class="s">${esc(cy.source || '')}</div></div>
      <div class="fact"><div class="k">base</div>
        <div class="v">lútea ${cy.luteal_len}d</div>
        <div class="s">previsão, não medição</div></div>`;
    main.appendChild(facts);

    // histórico
    if ((cy.periods || []).length) {
      const hist = el('div', 'card');
      hist.style.marginTop = '12px';
      hist.innerHTML = '<h2>Histórico</h2>';
      const bars = el('div', 'bars');
      const last = cy.periods.slice(-12);
      for (const p of last) {
        const b = el('div', 'bar');
        b.style.height = Math.max(8, Math.min(70, (p.len || 5) * 11)) + 'px';
        b.title = `${dayOf(p.start)} — ${p.len || '?'} dias`;
        b.appendChild(el('span', '', dayOf(p.start).slice(0, 5)));
        bars.appendChild(b);
      }
      hist.appendChild(bars);
      const ivs = cy.intervals || [];
      if (ivs.length) {
        const avg = ivs.reduce((a, b) => a + b, 0) / ivs.length;
        hist.appendChild(el('div', 'small dim', `<div style="margin-top:26px">ciclos: ${ivs.map((i) => i + 'd').join(' · ')} · média ${avg.toFixed(1)}d</div>`));
      }
      main.appendChild(hist);
    }

    // hormônios da fase (gráfico + texto), corrimento e sintomas da fase atual
    main.appendChild(cycleHormoneCard(cy));
    main.appendChild(cycleMucusCard(cy));
    main.appendChild(cycleSymptomsCard(cy));
  }

  // ------------------------------------------------------------------ Tarefas
  const BLOCK_SEP = ' → ';

  function todoRow(t, interactive, canBlock) {
    const arrow = t.text.indexOf(BLOCK_SEP);
    const mainTxt = arrow > 0 ? t.text.slice(0, arrow) : t.text;
    const why = arrow > 0 ? t.text.slice(arrow + BLOCK_SEP.length) : '';
    const blocked = !!why;
    const row = el('div', 'todo' + (t.done ? ' done' : '') + (t.pending ? ' pending' : '')
      + (blocked ? ' blocked' : ''));
    // ícone da página pai (DJ Practice 📀, Projetinhos 🚧…) marca de qual projeto é a tarefa
    const pic = t.parent_icon
      ? `<span class="ta-pic" title="${esc(t.parent || 'projeto')}">${esc(t.parent_icon)}</span>`
      : '';
    row.innerHTML = `<div class="box">✓</div><div class="txt">${pic}${esc(mainTxt)}`
      + (why ? `<div class="why">→ ${esc(why)}</div>` : '') + '</div>';

    if (canBlock && !t.done) {
      const lock = el('button', 'ta-lock', blocked ? '🔓' : '🔒');
      lock.title = blocked ? 'desbloquear' : 'bloquear (com motivo)';
      lock.addEventListener('click', async (e) => {
        e.stopPropagation();
        let body;
        if (blocked) body = { id: t.id };
        else {
          const reason = window.prompt('por que está bloqueada?');
          if (!reason || !reason.trim()) return;
          body = { id: t.id, reason: reason.trim() };
        }
        lock.disabled = true;
        try {
          const res = await fetch(API + (blocked ? '/todo/unblock' : '/todo/block'), {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          });
          const data = await res.json();
          if (data.ok) { STATE.todos = data.todos; render(); return; }
          alert(data.error || 'não deu');
        } catch (err) { alert('falha de rede'); }
        lock.disabled = false;
      });
      row.appendChild(lock);
    }
    if (interactive) {
      // ✓ marca feita; clicar no resto da linha abre os detalhes da tarefa
      const box = row.querySelector('.box');
      if (box) {
        box.title = 'marcar como feita';
        box.addEventListener('click', async (e) => {
          e.stopPropagation();
          if (t.pending || t.done) return;
          const ok = await askConfirm('marcar como feita?', mainTxt, 'marcar feita');
          if (!ok) return;
          t.pending = true;
          row.classList.add('pending');
          try {
            const res = await fetch(API + '/todo/toggle', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: t.id, done: true }),
            });
            const data = await res.json();
            if (data.ok) {
              STATE.todos = data.todos;
              render();
              return;
            }
            alert(data.error || 'não deu');
          } catch (err) { alert('falha de rede'); }
          t.pending = false;
          row.classList.remove('pending');
        });
      }
      row.classList.add('has-detail');
      row.addEventListener('click', (e) => {
        if (row.dataset.suppressClick) return;        // acabou de arrastar
        if (e.target.closest('.ta-lock') || e.target.closest('.box')) return;
        openTodoDetail(t);
      });
    }
    return row;
  }

  // ------------------------------------------------ Tarefas: detalhes/edição
  function closeTodoDetail() {
    const m = document.querySelector('.td-overlay');
    if (m) m.remove();
  }

  async function openTodoDetail(t) {
    if ((STATE.todos || {}).source === 'arquivo') {
      alert('Notion sem token: a lista está vindo do .md antigo e os detalhes ainda não abrem.');
      return;
    }
    closeTodoDetail();
    const overlay = el('div', 'td-overlay');
    const card = el('div', 'td-card card');
    card.innerHTML = '<div class="small dim">carregando…</div>';
    overlay.appendChild(card);
    overlay.addEventListener('click', (e) => { if (e.target === overlay) closeTodoDetail(); });
    document.body.appendChild(overlay);
    let data;
    try {
      const res = await fetch(API + '/todo/detail?id=' + encodeURIComponent(t.id));
      data = await res.json();
    } catch (err) {
      card.innerHTML = '<div class="empty">falha de rede</div>';
      return;
    }
    if (!data || !data.ok) {
      card.innerHTML = `<div class="empty">${esc((data && data.error) || 'não deu')}</div>`;
      return;
    }
    renderTodoDetail(card, data);
  }

  function renderTodoDetail(card, data) {
    const task = data.task || {};
    const opts = data.options || {};
    const cats = (opts.categories || []).slice();
    for (const c of (task.category || [])) if (!cats.includes(c)) cats.push(c);
    const chosenCats = new Set(task.category || []);
    // data única (só Fim) x intervalo (Início → Fim)
    const iniIso = (task.inicio || '').slice(0, 10);
    const fimIso = (task.fim_date || task.fim || '').slice(0, 10);
    const multi = !!(iniIso && fimIso && iniIso !== fimIso);

    card.innerHTML = `
      <div class="td-head">
        <input class="td-name" maxlength="200" value="${esc(task.name || '')}">
        <button class="td-x" title="fechar">×</button>
      </div>
      <div class="td-sec small dim">${esc(task.section || '')}${task.parent_name ? ' · ' + esc(task.parent_name) : ''}</div>
      <div class="td-span-toggle">
        <label class="td-check" title="desmarcado = um só dia (só Fim no Notion); marcado = Início → Fim">
          <input type="checkbox" class="td-multi"${multi ? ' checked' : ''}> intervalo (início → fim)
        </label>
      </div>
      <div class="td-grid">
        <label>Status<select class="td-status"></select></label>
        <label>Pai<select class="td-parent"></select></label>
        <label class="td-lbl-inicio">Início<input type="date" class="td-inicio" value="${esc((task.inicio || '').slice(0, 10))}"></label>
        <label class="td-lbl-fim">Fim<input type="date" class="td-fim" value="${esc((task.fim_date || task.fim || '').slice(0, 10))}"></label>
        <label>Hora<input type="time" class="td-hm" value="${esc(task.hm || '')}"></label>
      </div>
      <div class="td-agenda-row">
        <button class="btn-sm td-agenda">${task.in_agenda ? '📅 tirar da agenda' : '📅 colocar na agenda'}</button>
        <span class="small dim">${task.in_agenda ? 'evento criado no Google Calendar' : 'cria o evento com a data e a hora'}</span>
      </div>
      <div class="td-flags">
        <label class="td-check"><input type="checkbox" class="td-fast"${task.fast ? ' checked' : ''}> Fast</label>
        <label class="td-check"><input type="checkbox" class="td-blocked"${task.blocked ? ' checked' : ''}> Bloqueada</label>
      </div>
      <div class="td-cats"></div>
      <label class="td-note">Nota / motivo do bloqueio
        <textarea class="td-text" rows="2" maxlength="2000">${esc(task.note || '')}</textarea>
      </label>
      <div class="td-extra small dim"></div>
      <div class="td-actions">
        <button class="td-done">marcar feita</button>
        <a class="td-link small" href="${task.url || '#'}" target="_blank" rel="noreferrer">abrir no Notion ↗</a>
        <span class="grow"></span>
        <button class="td-cancel">cancelar</button>
        <button class="td-save neon">salvar</button>
      </div>`;

    const statusSel = card.querySelector('.td-status');
    for (const s of (opts.statuses || [])) {
      const o = el('option', '', esc(s));
      o.value = s;
      if (s === task.status) o.selected = true;
      statusSel.appendChild(o);
    }
    const parentSel = card.querySelector('.td-parent');
    taFillParents(parentSel, opts.parents || [], task.parent_id || '', task.parent_name);

    const catWrap = card.querySelector('.td-cats');
    for (const c of cats) {
      const b = el('button', 'chip' + (chosenCats.has(c) ? ' neon' : ''), esc(c));
      b.type = 'button';
      b.addEventListener('click', () => {
        if (chosenCats.has(c)) chosenCats.delete(c); else chosenCats.add(c);
        b.classList.toggle('neon');
      });
      catWrap.appendChild(b);
    }

    const extra = card.querySelector('.td-extra');
    if (data.children && data.children.length) {
      extra.textContent = `${data.children.length} subtarefa(s): `
        + data.children.map((c) => c.name).join(', ');
    } else if (task.url) {
      extra.textContent = '';
    }

    card.querySelector('.td-x').addEventListener('click', closeTodoDetail);
    card.querySelector('.td-cancel').addEventListener('click', closeTodoDetail);

    const multiEl = card.querySelector('.td-multi');
    const applyMulti = () => {
      const on = multiEl.checked;
      card.classList.toggle('td-single', !on);
      const lab = card.querySelector('.td-lbl-fim');
      if (lab && lab.firstChild && lab.firstChild.nodeType === 3) lab.firstChild.textContent = on ? 'Fim' : 'Data';
      if (on) {
        const i = card.querySelector('.td-inicio');
        const f = card.querySelector('.td-fim');
        if (i && !i.value && f && f.value) i.value = f.value;
      }
    };
    multiEl.addEventListener('change', applyMulti);
    applyMulti();
    card.querySelector('.td-done').addEventListener('click', async (e) => {
      const ok = await askConfirm('marcar como feita?', task.name, 'marcar feita');
      if (!ok) return;
      await saveTodoDetail(task.id, { status: 'Done' }, e.target, 'marcando…');
    });

    const agBtn = card.querySelector('.td-agenda');
    if (agBtn) {
      agBtn.addEventListener('click', async (e) => {
        e.preventDefault();
        agBtn.disabled = true;
        const out = !!task.in_agenda;
        try {
          const res = await fetch(API + (out ? '/todo/agenda/remove' : '/todo/agenda'), {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: task.id }),
          });
          const data = await res.json();
          if (data.ok) {
            STATE.todos = data.todos;
            const L = STATE.links || (STATE.links = {});
            L.tasks = L.tasks || {};
            const key = String(task.id).replace(/-/g, '');
            if (data.agenda && data.agenda.event_id) L.tasks[key] = data.agenda.event_id;
            else delete L.tasks[key];
            closeTodoDetail();
            render();
            return;
          }
          alert(data.error || 'não deu');
        } catch (err) { alert('falha de rede'); }
        agBtn.disabled = false;
      });
    }

    card.querySelector('.td-save').addEventListener('click', async (e) => {
      const spanOn = multiEl.checked;
      const fimV = (card.querySelector('.td-fim').value || '').trim() || null;
      const iniV = (card.querySelector('.td-inicio').value || '').trim() || null;
      if (!fimV && !spanOn) { toast('escolhe a data', 'pink'); return; }
      const fields = {
        name: card.querySelector('.td-name').value.trim(),
        status: statusSel.value,
        parent_id: parentSel.value || null,
        // data única: grava só o Fim e limpa o Início (o Notion fica com uma data só)
        inicio: spanOn ? (iniV || fimV) : null,
        fim: fimV || iniV || null,
        hm: (card.querySelector('.td-hm').value || '').trim(),
        category: [...chosenCats],
        fast: card.querySelector('.td-fast').checked,
        blocked: card.querySelector('.td-blocked').checked,
        note: card.querySelector('.td-text').value.trim(),
      };
      await saveTodoDetail(task.id, fields, e.target, 'salvando…');
    });
  }

  async function saveTodoDetail(id, fields, btn, busyLabel) {
    const card = document.querySelector('.td-overlay .td-card');
    const label = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = busyLabel || 'salvando…'; }
    if (card) card.classList.add('td-busy');
    // sem teto de tempo a request do Notion pode pendurar e o painel fica "morto"
    const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), 25000) : null;
    try {
      const res = await fetch(API + '/todo/update', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, fields }),
        signal: ctrl ? ctrl.signal : undefined,
      });
      const data = await res.json();
      if (data.ok) {
        STATE.todos = data.todos;
        closeTodoDetail();
        toast('salvo ✓');
        render();
        return;
      }
      throw new Error(data.error || 'não deu');
    } catch (err) {
      const msg = (err && err.name === 'AbortError')
        ? 'o Notion demorou demais — tente de novo'
        : ((err && err.message && err.message !== 'Failed to fetch') ? err.message : 'falha de rede');
      toast(msg, 'pink');
      alert(msg);
    } finally {
      if (timer) clearTimeout(timer);
      if (card) card.classList.remove('td-busy');
      if (btn) { btn.disabled = false; btn.textContent = label; }
    }
  }

  // --------------------------------------------- Tarefas: arrastar e adicionar
  let TODO_ADD_OPEN = false;

  function todoHintClear() {
    document.querySelectorAll('.drop-before,.drop-after,.drop-on')
      .forEach((n) => n.classList.remove('drop-before', 'drop-after', 'drop-on'));
  }

  function todoTargetAt(x, y, dragRow) {
    let row = null, head = null, list = null;
    for (const n of document.elementsFromPoint(x, y)) {
      if (n === dragRow || !n.classList) continue;
      if (!row && n.classList.contains('todo')) row = n;
      else if (!head && n.classList.contains('sec-head')) head = n;
      else if (!list && n.classList.contains('list') && n.dataset.sec != null) list = n;
    }
    if (row) {
      const r = row.getBoundingClientRect();
      const before = y < r.top + r.height / 2;
      let after = row.dataset.id;
      if (before) {
        const prev = row.previousElementSibling;
        after = (prev && prev.classList && prev.classList.contains('todo')) ? prev.dataset.id : null;
      }
      return { el: row, cls: before ? 'drop-before' : 'drop-after',
               section: row.dataset.sec || '', after };
    }
    if (head) return { el: head, cls: 'drop-on', section: head.dataset.sec || '', after: '__end__' };
    if (list) return { el: list, cls: 'drop-on', section: list.dataset.sec || '', after: '__end__' };
    return null;
  }

  async function todoDrop(st) {
    const hit = st.hint;
    todoHintClear();
    st.row.style.transform = '';
    st.row.classList.remove('dragging', 'armed');
    document.body.classList.remove('todo-dragging');
    if (!hit) return;
    if (hit.after === st.t.id) return;
    try {
      const res = await fetch(API + '/todo/move', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: st.t.id, section: hit.section, after_id: hit.after }),
      });
      const data = await res.json();
      if (data.ok) { STATE.todos = data.todos; render(); return; }
      alert(data.error || 'não deu');
    } catch (e) { alert('falha de rede'); }
    render();
  }

  function attachTodoDrag(row, t) {
    row.dataset.id = t.id;
    row.dataset.sec = t.section || '';
    if (t.done) return;
    let st = null, timer = null;
    const stop = () => {
      if (timer) { clearTimeout(timer); timer = null; }
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    function onMove(e) {
      if (!st) return;
      if (!st.active) {
        if (Math.hypot(e.clientX - st.startX, e.clientY - st.startY) < 9) return;
        if (st.touch) return;            // no toque, só arrasta depois do long-press
        st.active = true;
        st.row.classList.add('dragging');
        document.body.classList.add('todo-dragging');
      }
      if (e.cancelable) e.preventDefault();
      st.row.style.transform = `translateY(${e.clientY - st.startY}px)`;
      const hit = todoTargetAt(e.clientX, e.clientY, st.row);
      todoHintClear();
      st.hint = hit ? { section: hit.section, after: hit.after } : null;
      if (hit) hit.el.classList.add(hit.cls);
    }
    function onUp() {
      stop();
      const cur = st;
      st = null;
      if (!cur) return;
      if (cur.active) {
        row.dataset.suppressClick = '1';   // o click vem depois do pointerup
        setTimeout(() => { delete row.dataset.suppressClick; }, 400);
        todoDrop(cur);
      } else {
        row.classList.remove('armed');
      }
    }
    row.addEventListener('pointerdown', (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      st = { t, row, startX: e.clientX, startY: e.clientY,
             touch: e.pointerType === 'touch', active: false, hint: null };
      window.addEventListener('pointermove', onMove, { passive: false });
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
      if (st.touch) {
        timer = setTimeout(() => {
          if (st && !st.active) {
            st.active = true;
            st.row.classList.add('dragging', 'armed');
            document.body.classList.add('todo-dragging');
            if (navigator.vibrate) { try { navigator.vibrate(12); } catch (err) { /* noop */ } }
          }
        }, 260);
      }
    });
  }

  document.addEventListener('touchmove', (e) => {
    if (document.body.classList.contains('todo-dragging') && e.cancelable) e.preventDefault();
  }, { passive: false });

  function todoAddBlock(todo) {
    const secs = (todo.sections || []).filter(Boolean);
    const options = secs.length ? secs : ['Hoje'];
    let chosen = options[0];
    const box = el('div', 'todo-add');
    box.innerHTML = `<input class="ta-input" maxlength="180" placeholder="nova tarefa…" autocomplete="off">
      <div class="ta-row"><div class="ta-secs"></div><button class="ta-ok">adicionar</button></div>`;
    const input = box.querySelector('.ta-input');
    const ok = box.querySelector('.ta-ok');
    const wrap = box.querySelector('.ta-secs');
    for (const s of options) {
      const b = el('button', 'chip' + (s === chosen ? ' neon' : ''), esc(s));
      b.addEventListener('click', () => {
        chosen = s;
        [...wrap.children].forEach((c) => c.classList.toggle('neon', c === b));
      });
      wrap.appendChild(b);
    }
    const submit = async () => {
      const text = input.value.trim();
      if (!text || ok.disabled) return;
      ok.disabled = true;
      try {
        const res = await fetch(API + '/todo/add', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, section: chosen }),
        });
        const data = await res.json();
        if (data.ok) { STATE.todos = data.todos; render(); return; }
        alert(data.error || 'não deu');
      } catch (e) { alert('falha de rede'); }
      ok.disabled = false;
    };
    ok.addEventListener('click', submit);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
    if (TODO_ADD_OPEN) setTimeout(() => input.focus(), 30);
    return box;
  }

  // --------------------------------------------------------- Notion · plano
  const NOTION_BUCKET_CHIP = {
    hoje: 'neon', 'amanhã': 'cyan', atrasada: 'pink',
    'esta semana': 'orchid', depois: 'moss', 'sem data': '',
  };

  function notionRange(t) {
    const d = (v) => (v ? v.slice(8, 10) + '/' + v.slice(5, 7) : '');
    if (t.start && t.end && t.start !== t.end) return d(t.start) + '→' + d(t.end);
    if (t.end) return d(t.end);
    if (t.start) return 'início ' + d(t.start);
    return '';
  }

  function notionTaskRow(t) {
    const a = document.createElement('a');
    a.className = 'nt' + (t.fast ? ' is-fast' : '');
    a.href = t.url || '#';
    a.target = '_blank';
    a.rel = 'noopener';
    a.innerHTML = `<span class="nt-title">${esc(t.name)}</span>
      ${t.parent ? `<span class="nt-parent">${esc(t.parent)}</span>` : '<span class="nt-parent dim">sem pai</span>'}
      ${t.fast ? '<span class="chip neon nt-fast">⚡ fast</span>' : ''}
      ${t.bucket && t.bucket !== 'sem data' ? `<span class="chip ${NOTION_BUCKET_CHIP[t.bucket] || ''} nt-bucket">${esc(t.bucket)}</span>` : ''}
      ${notionRange(t) ? `<span class="nt-date">${esc(notionRange(t))}</span>` : ''}`;
    const done = document.createElement('button');
    done.type = 'button';
    done.className = 'nt-done';
    done.title = 'marcar como feita no Notion';
    done.textContent = '✓';
    done.addEventListener('click', async (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const ok = await askConfirm('marcar como feita?', t.name, 'marcar feita');
      if (!ok) return;
      done.disabled = true;
      if (await notionMarkDone({ id: t.id })) {
        const fresh = await fetchState();
        if (fresh) { STATE = fresh; render(); }
      } else {
        done.disabled = false;
      }
    });
    a.appendChild(done);
    return a;
  }

  const PLAN_GROUPS = [
    ['In progress', 'Prioridades', 'o que está em andamento'],
    ['Scheduled', 'Next', 'agendado — com a data'],
    ['On going', 'Rotina', 'rotinas do dia a dia'],
  ];

  function planRow(c, status) {
    const a = document.createElement('a');
    a.className = 'nt';
    a.href = c.url || '#';
    a.target = '_blank';
    a.rel = 'noopener';
    const icon = c.icon ? `<span class="ta-pic">${esc(c.icon)}</span>` : '';
    const range = notionRange({ start: c.start, end: c.end });
    const kids = c.open ? `<span class="nt-parent">${c.open} aberta${c.open > 1 ? 's' : ''}</span>` : '';
    const today = (STATE.date || '').slice(0, 10);
    const late = (status === 'Scheduled' && c.end && today && c.end.slice(0, 10) < today)
      ? ' <span class="chip pink nt-bucket">atrasada</span>' : '';
    a.innerHTML = `${icon}<span class="nt-title">${esc(c.name)}</span>${kids}`
      + `${range ? `<span class="nt-date">${esc(range)}</span>` : ''}${late}`;
    return a;
  }

  function homePlanCard() {
    const n = STATE.notion || {};
    const card = el('div', 'card');
    card.style.marginTop = '12px';
    card.innerHTML = `<div class="row spread wrap"><h2>Prioridades · Next · Rotina</h2>
      <span class="small dim">${n.synced_at ? 'Notion · sync ' + esc(String(n.synced_at).slice(11, 16)) : 'sem sync'}</span></div>`;
    if (!n.ok) {
      card.appendChild(el('div', 'empty', n.error ? 'Notion: ' + n.error : 'sem dados do Notion'));
      return card;
    }
    const byStatus = {};
    for (const col of (n.kanban || [])) byStatus[col.status] = col.cards || [];
    for (const [status, label] of PLAN_GROUPS) {
      const cards = byStatus[status] || [];
      const head = el('div', 'sec-head' + (status === 'In progress' ? ' is-prio' : ''),
        esc(label) + `<span class="sec-count">${cards.length}</span>`);
      card.appendChild(head);
      if (!cards.length) {
        card.appendChild(el('div', 'small dim', '—'));
        continue;
      }
      const list = el('div', 'list');
      for (const c of cards) list.appendChild(planRow(c, status));
      card.appendChild(list);
    }
    return card;
  }



  // ============================================== Tarefas + agenda numa página só
  // A agenda do Google e TODAS as tarefas do Notion no mesmo desenho. Arrastar uma
  // tarefa pra um dia = `Fim` com data; pra um horário = `Fim` com hora; pra
  // "esta semana" = domingo dela; pra "não prioritário" = sem data nenhuma.
  // Os itens da agenda podem ser marcados como `rotina` (recorrente, hábito) ou
  // `tarefa`, e viram tarefa no Notion com um clique (com tarefa pai).
  const TA = { view: 'dia', off: 0, add: false, orfaos: false, parent: '' };
  const TA_VIEWS = [['dia', 'dia'], ['3d', '3 dias'], ['semana', 'semana'], ['14', '14 dias'], ['mes', 'mês']];
  const TG_HOURS = [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22];

  function taToday() { return (STATE.todos || {}).today || STATE.date || ''; }
  function taTasks() { return ((STATE.todos || {}).items || []); }
  function taLinks() { return (STATE.links || {}); }

  // seletor de "tarefa pai", comum ao formulário de nova tarefa e ao painel do card:
  // projetos (páginas com sub-itens) primeiro, páginas soltas depois — é o que separa
  // "projeto" de tarefa avulsa na hora de escolher o pai no Notion.
  function taFillParents(sel, parents, current, currentName) {
    const norm = (s) => String(s || '').replace(/-/g, '');
    const cur = norm(current);
    sel.innerHTML = '';
    const none = el('option', '', '— sem pai —');
    none.value = '';
    if (!cur) none.selected = true;
    sel.appendChild(none);
    const add = (p, parent) => {
      const o = el('option', '', esc((p.icon ? p.icon + ' ' : '') + p.name));
      o.value = p.id;
      if (norm(p.id) === cur) o.selected = true;
      parent.appendChild(o);
    };
    const groups = [['projetos', parents.filter((p) => p.is_parent)],
                    ['páginas soltas', parents.filter((p) => !p.is_parent)]];
    for (const [label, group] of groups) {
      if (!group.length) continue;
      const g = el('optgroup');
      g.label = label;
      sel.appendChild(g);
      group.forEach((p) => add(p, g));
    }
    if (cur && !parents.some((p) => norm(p.id) === cur)) {
      const o = el('option', '', esc(currentName || '(pai atual)'));
      o.value = current || '';
      o.selected = true;
      sel.appendChild(o);
    }
  }

  function taAgendaMap() {
    const m = {};
    for (const d of ((STATE.agenda || {}).days || [])) m[d.date] = d.events || [];
    return m;
  }

  function taRange(n) {
    const out = [];
    for (let i = 0; i < n; i++) out.push(agIsoOf(agAdd(this.start, i)));
    return out;
  }

  // dias entre início e fim (inclusive), na ordem; tolera início depois do fim
  function taIsoRange(a, b) {
    if (!a || !b) return [];
    const lo = a <= b ? a : b;
    const hi = a <= b ? b : a;
    const out = [];
    let d = agDay(lo);
    for (let i = 0; i < 400; i++) {
      const iso = agIsoOf(d);
      if (iso > hi) break;
      out.push(iso);
      d = agAdd(d, 1);
    }
    return out;
  }

  function taView() {
    const today = agDay(taToday() || '2000-01-01');
    // `dia` e `3 dias` andam em dias (não em semanas): é a visão de perto, onde a
    // tarefa aparece grande com prazo e tags.
    if (TA.view === 'dia') {
      const start = agAdd(today, TA.off);
      return { kind: 'dia', start, today: agIsoOf(today), dates: [agIsoOf(start)] };
    }
    if (TA.view === '3d') {
      const start = agAdd(today, TA.off * 3);
      return { kind: '3d', start, today: agIsoOf(today), dates: taRange.call({ start }, 3) };
    }
    if (TA.view === 'semana') {
      const start = agAdd(agMonday(today), TA.off * 7);
      return { kind: 'semana', start, today: agIsoOf(today), dates: taRange.call({ start }, 7) };
    }
    if (TA.view === '14') {
      const start = agAdd(agMonday(today), TA.off * 14);
      return { kind: '14', start, today: agIsoOf(today), dates: taRange.call({ start }, 14) };
    }
    const m0 = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth() + TA.off, 1, 12));
    const start = agMonday(m0);
    return { kind: 'mes', start, month: m0, today: agIsoOf(today), dates: taRange.call({ start }, 42) };
  }

  function taDm(iso) { return iso ? Number(iso.slice(8, 10)) + '/' + iso.slice(5, 7) : ''; }

  // "até quando" da tarefa, do jeito que ela lê: prazo, intervalo ou atraso.
  function taUntil(t) {
    const today = taToday();
    const fim = (t.fim_date || '').slice(0, 10);
    const ini = (t.inicio || '').slice(0, 10);
    const hora = t.hm ? ' às ' + t.hm : '';
    if (ini && fim && ini !== fim) return '📆 ' + taDm(ini) + ' → ' + taDm(fim) + hora;
    if (!fim) return ini ? 'desde ' + taDm(ini) : '';
    if (fim === today) return '⏳ hoje' + hora;
    if (fim < today) return '⏰ atrasada · ' + taDm(fim) + hora;
    return 'até ' + taDm(fim) + hora;
  }

  const TA_TAG_TONES = ['neon', 'cyan', 'orchid', 'moss', 'pink'];
  function taTagTone(tag) {
    let h = 0;
    for (const ch of String(tag)) h = (h * 31 + ch.charCodeAt(0)) % 997;
    return TA_TAG_TONES[h % TA_TAG_TONES.length];
  }

  // linha de meta do card grande: tags do Notion + até quando + projeto
  function taMeta(t) {
    const tags = (t.category || []).map((c) =>
      `<span class="ta-tag ${taTagTone(c)}">${esc(c)}</span>`).join('');
    const until = taUntil(t);
    const parent = t.parent
      ? `<span class="ta-par">${t.parent_icon ? esc(t.parent_icon) + ' ' : ''}${esc(t.parent)}</span>` : '';
    return tags + (until ? `<span class="ta-until">${esc(until)}</span>` : '') + parent;
  }

  function taRangeLabel(r) {
    if (r.kind === 'dia') {
      const d = agDay(r.dates[0]);
      const hj = r.dates[0] === (r.today || taToday()) ? ' · hoje' : '';
      return DOW[d.getUTCDay()] + ' ' + taDm(r.dates[0]) + hj;
    }
    if (r.kind === 'mes') {
      const m = MESES_PT[r.month.getUTCMonth()];
      return m.charAt(0).toUpperCase() + m.slice(1) + ' ' + r.month.getUTCFullYear();
    }
    return taDm(r.dates[0]) + ' – ' + taDm(r.dates[r.dates.length - 1]);
  }

  function taHasTask(t) { return !!(taLinks().tasks || {})[String(t.id || '').replace(/-/g, '')]; }

  // ---------------------------------------------------------------- chips
  function taChip(t, opts) {
    const o = opts || {};
    const pos = o.pos || '';
    const big = !!o.big;
    const meta = big || !!o.meta;
    const c = el('div', 'ta-chip' + (big ? ' ta-big' : '') + (meta ? ' has-meta' : '')
      + (t.fast ? ' is-fast' : '') + (t.hm ? ' is-timed' : '')
      + (t.blocked ? ' is-blocked' : '') + (pos ? ' ta-span ta-span-' + pos : ''));
    c.dataset.id = t.id;
    if (pos) c.dataset.span = pos;
    c.title = t.name + (t.parent ? ' · ' + t.parent : '') + (taHasTask(t) ? ' · 📅 na agenda' : '')
      + (pos === 's' ? ' · começa ' + t.inicio : pos === 'e' ? ' · termina ' + t.fim_date : pos === 'm' ? ' · em andamento desde ' + t.inicio : '');
    const body = (t.parent_icon ? `<span class="ta-cic">${esc(t.parent_icon)}</span>` : '')
      + (t.hm ? `<span class="ta-hm">${esc(t.hm)}</span>` : '')
      + (t.fast ? '<span class="ta-bolt">⚡</span>' : '')
      + (taHasTask(t) ? '<span class="ta-cal-ico">📅</span>' : '')
      + (pos === 's' ? '<span class="ta-mark" title="começa aqui">▸</span>' : '')
      + `<span class="ta-txt">${esc(t.name)}</span>`
      + (o.check === false ? '' : '<button class="ta-check" title="marcar feita">✓</button>');
    c.innerHTML = meta
      ? `<div class="ta-line">${body}</div><div class="ta-meta">${taMeta(t)}</div>`
      : body;
    const chk = c.querySelector('.ta-check');
    if (chk) {
      chk.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (t.pending || t.done) return;
        const ok = await askConfirm('marcar como feita?', t.name, 'marcar feita');
        if (!ok) return;
        chk.disabled = true;
        t.pending = true;
        try {
          const res = await fetch(API + '/todo/toggle', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: t.id, done: true }),
          });
          const data = await res.json();
          if (data.ok) { STATE.todos = data.todos; render(); return; }
          alert(data.error || 'não deu');
        } catch (err) { alert('falha de rede'); }
        t.pending = false;
        chk.disabled = false;
      });
    }
    c.addEventListener('click', (e) => {
      if (c.dataset.suppressClick) return;
      if (e.target.closest('.ta-check')) return;
      openTodoDetail(t);
    });
    taDrag(c, t);
    return c;
  }

  function taEvChip(ev) {
    const kind = ev.kind || (ev.recurring_id ? 'rotina' : 'tarefa');
    const c = el('div', 'ta-ev is-' + kind + (ev.past ? ' past' : '') + (ev.task_id ? ' has-task' : ''));
    c.innerHTML = `<span class="ta-hm">${ev.all_day ? 'dia' : esc(ev.hm || '')}</span>`
      + `<span class="ta-txt">${esc(ev.title)}</span>`
      + (ev.task_id ? '<span class="ta-bolt">▣</span>' : '');
    c.title = `${ev.title} · ${kind}${ev.task_id ? ' · já é tarefa' : ''}`;
    c.addEventListener('click', () => taEventMenu(ev));
    return c;
  }

  // ---------------------------------------------------------------- arrastar
  function taDrag(chip, t) {
    let st = null, timer = null;
    const clearOver = () => document.querySelectorAll('.tg-over').forEach((n) => n.classList.remove('tg-over'));
    const stop = () => {
      if (timer) { clearTimeout(timer); timer = null; }
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    function zoneAt(x, y) {
      for (const n of document.elementsFromPoint(x, y)) {
        if (n === chip || !n.dataset) continue;
        if (n.dataset.drop) return n;
      }
      return null;
    }
    function onMove(e) {
      if (!st) return;
      if (!st.active) {
        if (Math.hypot(e.clientX - st.x, e.clientY - st.y) < 9) return;
        if (st.touch) return;               // no toque só arrasta depois do long-press
        st.active = true;
        chip.classList.add('dragging');
        document.body.classList.add('todo-dragging');
      }
      if (e.cancelable) e.preventDefault();
      clearOver();
      st.zone = zoneAt(e.clientX, e.clientY);
      if (st.zone) st.zone.classList.add('tg-over');
    }
    function onUp() {
      stop();
      const cur = st;
      st = null;
      clearOver();
      if (!cur) return;
      chip.classList.remove('dragging');
      document.body.classList.remove('todo-dragging');
      if (!cur.active) return;
      chip.dataset.suppressClick = '1';
      setTimeout(() => { delete chip.dataset.suppressClick; }, 400);
      if (!cur.zone) return;
      const section = cur.zone.dataset.drop;
      if (!section || section === t.section) return;
      taMove(t, section);
    }
    chip.addEventListener('pointerdown', (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      st = { x: e.clientX, y: e.clientY, touch: e.pointerType === 'touch', active: false, zone: null };
      window.addEventListener('pointermove', onMove, { passive: false });
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
      if (st.touch) {
        timer = setTimeout(() => {
          if (st && !st.active) {
            st.active = true;
            chip.classList.add('dragging');
            document.body.classList.add('todo-dragging');
            if (navigator.vibrate) { try { navigator.vibrate(12); } catch (err) { /* noop */ } }
          }
        }, 260);
      }
    });
  }

  async function taMove(t, section) {
    try {
      const res = await fetch(API + '/todo/move', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: t.id, section }),
      });
      const data = await res.json();
      if (data.ok) { STATE.todos = data.todos; render(); return; }
      alert(data.error || 'não deu');
    } catch (e) { alert('falha de rede'); }
    render();
  }

  // ---------------------------------------------------------------- calendário
  function taDropCell(cls, drop, extra) {
    const c = el('div', cls + (extra ? ' ' + extra : ''));
    c.dataset.drop = drop;
    return c;
  }

  // opções do chip dentro da grade: a visão de 3 dias mostra prazo e tags no card
  function taCellOpts(r, extra) {
    return Object.assign({ check: false, meta: r.kind === '3d' }, extra || {});
  }

  // visão de 1 dia: card grande, com prazo e tags. É a leitura de perto.
  function taDayCard(r) {
    const card = el('div', 'card ta-cal ta-day-card');
    const day = r.dates[0];
    const today = taToday();
    const evs = taAgendaMap()[day] || [];
    const timed = (list) => list.slice().sort((a, b) =>
      (a.hm || '99').localeCompare(b.hm || '99'));

    const byDate = {};
    const spanMap = {};
    const spanIds = new Set();
    for (const t of taTasks()) {
      const anchor = (t.fim_date || t.inicio || '').slice(0, 10);
      if (t.blocked || !anchor) continue;
      if (anchor === day) (byDate[day] = byDate[day] || []).push(t);
    }
    for (const t of taTasks()) {
      const ini = (t.inicio || '').slice(0, 10);
      const fim = (t.fim_date || '').slice(0, 10);
      if (t.blocked || t.hm || !ini || !fim || ini === fim) continue;
      const days = taIsoRange(ini, fim);
      if (days.length < 2 || !days.includes(day)) continue;
      spanIds.add(t.id);
      const i = days.indexOf(day);
      spanMap[day] = spanMap[day] || [];
      spanMap[day].push({ t, pos: i === 0 ? 's' : (i === days.length - 1 ? 'e' : 'm') });
    }
    const tasks = timed((byDate[day] || []).filter((t) => !spanIds.has(t.id)));
    const spans = spanMap[day] || [];
    // atrasadas só aparecem no dia de hoje: é o que ela precisa ver de manhã
    const late = day === today
      ? timed(taTasks().filter((t) => !t.blocked && !spanIds.has(t.id)
        && (t.fim_date || '') && t.fim_date.slice(0, 10) < day && !(byDate[day] || []).includes(t)))
      : [];

    const wrap = el('div', 'ta-day');
    const head = (label, n) => el('div', 'sec-head',
      esc(label) + `<span class="sec-count">${n}</span>`);

    if (late.length) {
      wrap.appendChild(head('atrasadas', late.length));
      const l = el('div', 'ta-day-list is-late');
      late.forEach((t) => l.appendChild(taChip(t, { big: true })));
      wrap.appendChild(l);
    }

    wrap.appendChild(head('tarefas do dia', tasks.length + spans.length));
    const list = el('div', 'ta-day-list');
    list.dataset.drop = day;
    spans.forEach(({ t, pos }) => list.appendChild(taChip(t, { big: true, pos })));
    tasks.forEach((t) => list.appendChild(taChip(t, { big: true })));
    if (!tasks.length && !spans.length) {
      list.appendChild(el('div', 'small dim', 'nada marcado pra esse dia — arraste uma tarefa pra cá'));
    }
    wrap.appendChild(list);

    if (evs.length) {
      wrap.appendChild(head('agenda do dia', evs.length));
      const evList = el('div', 'ta-day-ev');
      evs.forEach((ev) => evList.appendChild(taEvChip(ev)));
      wrap.appendChild(evList);
    }
    card.appendChild(wrap);
    return card;
  }

  function taGridCard(r) {
    if (r.kind === 'dia') return taDayCard(r);
    const card = el('div', 'card ta-cal');
    const byDate = {};
    const spanMap = {};
    const spanIds = new Set();
    for (const t of taTasks()) {
      // âncora do dia: Fim, senão Início (tarefa de data única pode ter só um dos dois)
      const anchor = (t.fim_date || t.inicio || '').slice(0, 10);
      if (t.blocked || !anchor) continue;
      (byDate[anchor] = byDate[anchor] || []).push(t);
    }
    // tarefa com Início ≠ Fim ocupa o intervalo inteiro, não só o dia do Fim
    for (const t of taTasks()) {
      const ini = (t.inicio || '').slice(0, 10);
      const fim = (t.fim_date || '').slice(0, 10);
      if (t.blocked || t.hm || !ini || !fim || ini === fim) continue;
      const days = taIsoRange(ini, fim);
      if (days.length < 2) continue;
      spanIds.add(t.id);
      days.forEach((iso, i) => {
        const pos = i === 0 ? 's' : (i === days.length - 1 ? 'e' : 'm');
        (spanMap[iso] = spanMap[iso] || []).push({ t, pos });
      });
    }
    for (const iso of Object.keys(byDate)) {
      const keep = byDate[iso].filter((t) => !spanIds.has(t.id));
      if (keep.length) byDate[iso] = keep; else delete byDate[iso];
    }
    const evs = taAgendaMap();
    const today = taToday();

    if (r.kind === 'mes') {
      const head = el('div', 'tg-mhead');
      ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].forEach((d) => head.appendChild(el('div', 'tg-mh', d)));
      card.appendChild(head);
      const grid = el('div', 'tg-mgrid');
      const monthKey = r.month.getUTCFullYear() + '-' + String(r.month.getUTCMonth() + 1).padStart(2, '0');
      for (const iso of r.dates) {
        const cell = taDropCell('tg-mcell', iso,
          (iso === today ? 'today ' : '') + (iso.slice(0, 7) === monthKey ? '' : 'other'));
        cell.appendChild(el('div', 'tg-mday', String(Number(iso.slice(8, 10)))));
        const list = el('div', 'tg-mchips');
        const tasks = (byDate[iso] || []).slice().sort((a, b) => (a.hm || '99').localeCompare(b.hm || '99'));
        const chips = [];
        // no mês o intervalo vira chip no começo e no fim + pontinhos no meio
        const dots = [];
        for (const { t, pos } of (spanMap[iso] || [])) {
          if (pos === 'm') dots.push(t); else chips.push({ n: taChip(t, { check: false, pos }) });
        }
        for (const t of tasks) chips.push({ n: taChip(t, { check: false }) });
        for (const ev of (evs[iso] || [])) chips.push({ n: taEvChip(ev) });
        chips.slice(0, 3).forEach((c) => list.appendChild(c.n));
        if (chips.length > 3) list.appendChild(el('div', 'tg-more', '+' + (chips.length - 3)));
        if (dots.length) {
          const row = el('div', 'tg-span-dots');
          row.title = dots.map((t) => t.name).join(' · ');
          dots.slice(0, 4).forEach(() => row.appendChild(el('span', 'tg-span-dot', '')));
          list.appendChild(row);
        }
        cell.appendChild(list);
        grid.appendChild(cell);
      }
      card.appendChild(grid);
      return card;
    }

    const withHours = r.kind !== '14';
    const grid = el('div', 'tg-grid' + (withHours ? '' : ' no-hours'));
    grid.style.setProperty('--n', String(r.dates.length));
    grid.appendChild(el('div', 'tg-hour tg-corner', ''));
    for (const iso of r.dates) {
      const d = agDay(iso);
      const h = taDropCell('tg-hcell', iso, iso === today ? 'today' : '');
      const dm = r.kind === '3d' ? ' ' + taDm(iso) : ' ' + Number(iso.slice(8, 10));
      h.innerHTML = `<b>${esc(DOW[d.getUTCDay()])}</b><span>${dm}</span>`;
      grid.appendChild(h);
    }
    grid.appendChild(el('div', 'tg-hour', 's/ hora'));
    for (const iso of r.dates) {
      const free = taDropCell('tg-free', iso);
      for (const { t, pos } of (spanMap[iso] || [])) {
        free.appendChild(taChip(t, taCellOpts(r, { pos })));
      }
      for (const t of (byDate[iso] || []).filter((t) => !t.hm)) free.appendChild(taChip(t, taCellOpts(r)));
      for (const ev of (evs[iso] || []).filter((e) => e.all_day)) free.appendChild(taEvChip(ev));
      grid.appendChild(free);
    }
    if (withHours) {
      for (const hh of TG_HOURS) {
        grid.appendChild(el('div', 'tg-hour', String(hh).padStart(2, '0') + 'h'));
        for (const iso of r.dates) {
          const slot = taDropCell('tg-slot', `${iso}T${String(hh).padStart(2, '0')}:00`);
          for (const t of (byDate[iso] || []).filter((t) => t.hm && Number(t.hm.slice(0, 2)) === hh)) {
            slot.appendChild(taChip(t, taCellOpts(r)));
          }
          for (const ev of (evs[iso] || []).filter((e) => !e.all_day && Number((e.hm || '00:00').slice(0, 2)) === hh)) {
            slot.appendChild(taEvChip(ev));
          }
          grid.appendChild(slot);
        }
      }
    } else {
      grid.appendChild(el('div', 'tg-hour', 'com hora'));
      for (const iso of r.dates) {
        const cell = taDropCell('tg-free', iso);
        for (const t of (byDate[iso] || []).filter((t) => t.hm)) cell.appendChild(taChip(t, taCellOpts(r)));
        for (const ev of (evs[iso] || []).filter((e) => !e.all_day)) cell.appendChild(taEvChip(ev));
        grid.appendChild(cell);
      }
    }
    card.appendChild(grid);
    return card;
  }

  // ---------------------------------------------------------------- pais em foco
  function taParentsCard(r) {
    const todos = STATE.todos || {};
    const parents = (todos.plan_parents || []).slice();
    if (!parents.length) return null;
    const items = todos.items || [];
    const inRange = new Set(r.dates);
    const first = r.dates[0];
    const last = r.dates[r.dates.length - 1];
    const rows = [];
    for (const p of parents) {
      const kids = items.filter((t) => t.parent_id === p.id);
      const here = kids.filter((t) => t.fim_date && inRange.has(t.fim_date));
      const spanHit = (p.inicio || p.fim)
        && (!p.inicio || p.inicio <= last) && (!p.fim || p.fim >= first);
      if (!here.length && !spanHit) continue;
      rows.push({ p, here, total: kids.length });
    }
    if (!rows.length) return null;
    const card = el('div', 'card ta-parents');
    card.innerHTML = `<h2 style="font-size:14px;margin-bottom:8px">foco · tarefas pai (${rows.length})</h2>`;
    const wrap = el('div', 'row wrap');
    const dm = (iso) => (iso ? Number(iso.slice(8, 10)) + '/' + iso.slice(5, 7) : '');
    for (const { p, here, total } of rows) {
      const tone = p.status === 'In progress' ? 'neon'
        : p.status === 'Scheduled' ? 'cyan'
          : p.status === 'On going' ? 'moss' : '';
      const c = el('button', 'chip parent-chip ' + tone);
      let span;
      if (p.inicio && p.fim) span = dm(p.inicio) + ' → ' + dm(p.fim);
      else if (p.fim) span = 'até ' + dm(p.fim);
      else if (p.inicio) span = 'desde ' + dm(p.inicio);
      else span = 'sem prazo';
      c.innerHTML = `${p.icon ? esc(p.icon) + ' ' : ''}<b>${esc(p.name)}</b>`
        + `<span class="dim tiny"> · ${esc(span)} · ${here.length} nesta visão / ${total}</span>`;
      c.title = `${p.name} · ${p.status || ''}`;
      c.addEventListener('click', () => openTodoDetail({ id: p.id, name: p.name }));
      wrap.appendChild(c);
    }
    card.appendChild(wrap);
    return card;
  }

  // ---------------------------------------------------------------- faixas (pistas)
  function taLane(key, label, list) {
    const card = el('div', 'card tg-lane-card');
    card.style.marginTop = '10px';
    const head = el('div', 'sec-head');
    head.innerHTML = `${esc(label)} <span class="sec-count">${list.length}</span>`;
    card.appendChild(head);
    const lane = el('div', 'tg-lane');
    if (key) lane.dataset.drop = key;
    if (!list.length) lane.appendChild(el('div', 'small dim', 'vazia — arraste uma tarefa pra cá'));
    for (const t of list) lane.appendChild(taChip(t));
    card.appendChild(lane);
    return card;
  }

  // ---------------------------------------------------------------- nova tarefa
  function taAddBlock() {
    const today = taToday();
    let pick = today;
    const box = el('div', 'todo-add ta-add');
    box.innerHTML = `<input class="ta-input" maxlength="180" placeholder="nova tarefa…" autocomplete="off">
      <div class="ta-row wrap">
        <div class="ta-secs">
          <button class="chip neon" data-p="${today}">hoje</button>
          <button class="chip" data-p="${agIsoOf(agAdd(agDay(today), 1))}">amanhã</button>
          <button class="chip" data-p="semana">esta semana</button>
          <button class="chip" data-p="sem-data">não prioritário</button>
        </div>
        <input type="date" class="ta-date" value="${today}">
        <label class="chip check" title="tarefa de data única: só esse dia, sem Início no Notion">
          <input type="checkbox" class="ta-multi"> 📆 tem data de fim diferente
        </label>
        <input type="date" class="ta-date2" hidden>
        <input type="time" class="ta-hm">
        <select class="ta-parent-sel" title="tarefa pai: vira sub-item desse projeto no Notion"></select>
        <label class="chip check"><input type="checkbox" class="ta-fast"> ⚡ fast</label>
        <label class="chip check"><input type="checkbox" class="ta-agenda"> 📅 agenda</label>
        <button class="ta-ok">adicionar</button>
      </div>
      <div class="small dim ta-add-hint">um dia = data única (só Fim no Notion) · 📆 marca dois dias e a tarefa ocupa o intervalo · 🧩 pai = a tarefa nasce dentro do projeto · ⚡ fast = prioridade do dia · 📅 agenda = cria o evento (só com hora)</div>`;
    const input = box.querySelector('.ta-input');
    const ok = box.querySelector('.ta-ok');
    const dateEl = box.querySelector('.ta-date');
    const date2El = box.querySelector('.ta-date2');
    const multiEl = box.querySelector('.ta-multi');
    const hmEl = box.querySelector('.ta-hm');
    const fastEl = box.querySelector('.ta-fast');
    const agendaEl = box.querySelector('.ta-agenda');
    const parentEl = box.querySelector('.ta-parent-sel');
    taFillParents(parentEl, (STATE.todos || {}).parent_options || [], TA.parent || '');
    const chips = [...box.querySelectorAll('.ta-secs .chip')];
    const setPick = (v) => {
      pick = v;
      chips.forEach((c) => c.classList.toggle('neon', c.dataset.p === v));
      if (/^\d{4}-/.test(v)) dateEl.value = v;
    };
    const syncMulti = () => {
      const on = multiEl.checked;
      date2El.hidden = !on;
      if (on && !date2El.value && dateEl.value) date2El.value = dateEl.value;
    };
    multiEl.addEventListener('change', syncMulti);
    chips.forEach((c) => c.addEventListener('click', () => setPick(c.dataset.p)));
    dateEl.addEventListener('change', () => {
      if (dateEl.value) setPick(dateEl.value);
    });
    const submit = async () => {
      const text = input.value.trim();
      if (!text || ok.disabled) return;
      let section = pick;
      let inicio = '';
      if (multiEl.checked) {
        const ini = /^\d{4}-/.test(pick) ? pick : (dateEl.value || today);
        let end = date2El.value || '';
        if (!end) { alert('escolhe a data de fim (ou desmarca "tem data de fim diferente")'); return; }
        if (end < ini) { const tmp = ini; inicio = end; section = tmp; } else { inicio = ini; section = end; }
      }
      ok.disabled = true;
      const hm = (hmEl.value || '').trim();
      try {
        const res = await fetch(API + '/todo/add', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, section, inicio, hm, fast: fastEl.checked, agenda: agendaEl.checked && !!hm, parent_id: parentEl.value || '' }),
        });
        const data = await res.json();
        if (data.ok) {
          if (data.agenda && data.agenda.ok === false) alert('tarefa criada, mas a agenda falhou: ' + data.agenda.error);
          if (data.agenda && data.agenda.ok && data.created && data.agenda.event_id) {
            const L = STATE.links || (STATE.links = {});
            L.tasks = L.tasks || {};
            L.tasks[String(data.created.id).replace(/-/g, '')] = data.agenda.event_id;
          }
          input.value = '';
          hmEl.value = '';
          agendaEl.checked = false;
          fastEl.checked = false;
          multiEl.checked = false;
          date2El.hidden = true;
          date2El.value = '';
          // lembra o projeto escolhido: ela costuma cadastrar várias tarefas do mesmo pai
          TA.parent = parentEl.value || '';
          STATE.todos = data.todos;
          render();
          return;
        }
        alert(data.error || 'não deu');
      } catch (e) { alert('falha de rede'); }
      ok.disabled = false;
    };
    ok.addEventListener('click', submit);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
    setTimeout(() => input.focus(), 30);
    return box;
  }

  // ---------------------------------------------------------------- evento da agenda
  function taEventMenu(ev) {
    const prev = document.querySelector('.td-overlay');
    if (prev) prev.remove();
    const back = el('div', 'td-overlay');
    const card = el('div', 'td-card card');
    const parents = ((STATE.todos || {}).plan_parents || []).slice()
      .sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
    const kind = ev.kind || (ev.recurring_id ? 'rotina' : 'tarefa');
    const when = ev.all_day ? 'dia inteiro' : `${ev.hm}${ev.hm_end ? '–' + ev.hm_end : ''}`;
    card.innerHTML = `<div class="td-head">
        <div class="td-name" style="border:0;padding:0;font-weight:600">${esc(ev.title)}</div>
        <button class="td-x" title="fechar">×</button>
      </div>
      <div class="td-sec small dim">${esc(ev.day || '')} · ${esc(when)} · ${ev.online ? '💻 online' : esc(ev.location || 'sem local')}${ev.recurring_id ? ' · 🔁 recorrente' : ''}</div>
      <div class="td-kinds">
        <span class="small dim">isso é:</span>
        <button class="chip ${kind === 'rotina' ? 'neon' : ''}" data-k="rotina">🔁 rotina</button>
        <button class="chip ${kind === 'tarefa' ? 'cyan' : ''}" data-k="tarefa">✓ tarefa</button>
      </div>
      ${ev.task_id ? '<div class="small" style="margin:10px 0">▣ já virou tarefa no Notion</div>' : `
        <label class="td-note">tarefa pai<select class="ta-ev-parent">
          <option value="">— nenhum —</option>
          ${parents.map((p) => `<option value="${esc(p.id)}">${esc((p.icon ? p.icon + ' ' : '') + p.name)}</option>`).join('')}
        </select></label>
        <div class="small dim" style="margin-top:8px">${ev.recurring_id
          ? 'evento recorrente: cria 1 tarefa só, com a data desta ocorrência.'
          : 'cria uma tarefa com essa data/hora no Notion.'}</div>`}
      <div class="td-actions">
        <span class="grow"></span>
        <button class="td-cancel">fechar</button>
        ${ev.task_id ? '' : '<button class="td-save neon">criar tarefa</button>'}
      </div>`;
    back.appendChild(card);
    back.addEventListener('click', (e) => { if (e.target === back) back.remove(); });
    document.body.appendChild(back);
    card.querySelector('.td-x').addEventListener('click', () => back.remove());
    card.querySelector('.td-cancel').addEventListener('click', () => back.remove());
    card.querySelectorAll('.td-kinds .chip').forEach((b) => {
      b.addEventListener('click', async () => {
        const k = b.dataset.k;
        card.querySelectorAll('.td-kinds .chip').forEach((x) => x.classList.remove('neon', 'cyan'));
        b.classList.add(k === 'rotina' ? 'neon' : 'cyan');
        ev.kind = k;
        try {
          const res = await fetch(API + '/agenda/kind', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kind: k, event: { id: ev.id, recurring_id: ev.recurring_id, title: ev.title } }),
          });
          const data = await res.json();
          if (!data.ok) alert(data.error || 'não deu');
        } catch (err) { alert('falha de rede'); }
      });
    });
    const save = card.querySelector('.td-save');
    if (!save) return;
    save.addEventListener('click', async () => {
      save.disabled = true;
      const parent_id = card.querySelector('.ta-ev-parent').value;
      try {
        const res = await fetch(API + '/agenda/task', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            parent_id,
            event: {
              id: ev.id, recurring_id: ev.recurring_id, title: ev.title,
              start: ev.start, all_day: ev.all_day, calendar: ev.calendar,
            },
          }),
        });
        const data = await res.json();
        if (data.ok) { STATE.todos = data.todos; back.remove(); render(); return; }
        alert(data.error || 'não deu');
      } catch (err) { alert('falha de rede'); }
      save.disabled = false;
    });
  }

  // ---------------------------------------------------------------- a aba
  function renderTarefas(main) {
    const todo = STATE.todos || {};
    const r = taView();
    const items = (todo.items || []).filter((t) => !t.done);
    const inRange = new Set(r.dates);

    const bar = el('div', 'card ta-bar');
    const seg = el('div', 'seg');
    for (const [v, label] of TA_VIEWS) {
      const b = el('button', TA.view === v ? 'on' : '', label);
      b.addEventListener('click', () => { TA.view = v; TA.off = 0; render(); });
      seg.appendChild(b);
    }
    bar.appendChild(seg);

    const nav = el('div', 'ag-nav');
    const prev = el('button', 'btn-sm', '‹');
    prev.addEventListener('click', () => { TA.off -= 1; render(); });
    const next = el('button', 'btn-sm', '›');
    next.addEventListener('click', () => { TA.off += 1; render(); });
    nav.appendChild(prev);
    nav.appendChild(el('span', 'ag-label', esc(taRangeLabel(r))));
    nav.appendChild(next);
    const hj = el('button', 'btn-sm', 'hoje');
    hj.addEventListener('click', () => { TA.off = 0; render(); });
    nav.appendChild(hj);
    bar.appendChild(nav);

    const plus = el('button', 'ta-plus', '+');
    plus.title = 'nova tarefa';
    plus.addEventListener('click', () => { TA.add = !TA.add; render(); });
    bar.appendChild(plus);
    bar.appendChild(el('div', 'small dim ta-counts',
      `${todo.open || 0} abertas · ${(todo.counts || {}).com_hora || 0} com hora`));
    main.appendChild(bar);

    if (todo.notice) {
      const n = el('div', 'card small dim');
      n.textContent = todo.notice;
      main.appendChild(n);
    }
    if (TA.add) main.appendChild(taAddBlock());

    const pc = taParentsCard(r);
    if (pc) main.appendChild(pc);

    main.appendChild(taGridCard(r));
    main.appendChild(el('div', 'small dim ta-legend',
      'arraste uma tarefa pra um dia (só data), pra um horário (data + hora) ou pra uma faixa · '
      + 'clique num item da agenda pra marcar 🔁 rotina / ✓ tarefa ou criar tarefa no Notion'));

    const week = items.filter((t) => t.section === 'semana');
    const anchorOf = (t) => t.fim_date || t.inicio || '';
    // "não prioritário (sem data)" mostra só as tarefas FILHAS: as páginas sem
    // projeto (guarda-chuva tipo Chess/Piano/CONTEUDOS) são card pai, não tarefa.
    // As soltas ficam atrás do botão — some da vista, nunca do Notion.
    const noneAll = items.filter((t) => t.section === 'sem-data' && !anchorOf(t));
    const none = noneAll.filter((t) => t.parent);
    const noneSoltas = noneAll.filter((t) => !t.parent);
    const blocked = items.filter((t) => t.section === 'Blocked');
    const other = items.filter((t) => {
      const a = anchorOf(t);
      return a && !inRange.has(a) && t.section !== 'semana' && !t.blocked;
    });
    main.appendChild(taLane('semana', 'rotina · sem data (pai on going)', week));
    const lane = taLane('sem-data', 'não prioritário (sem data)', TA.orfaos ? none.concat(noneSoltas) : none);
    if (noneSoltas.length) {
      const foot = el('div', 'small dim ta-lane-foot');
      const b = el('button', 'btn-sm', TA.orfaos ? 'esconder sem projeto' : `mostrar ${noneSoltas.length} sem projeto`);
      b.addEventListener('click', () => { TA.orfaos = !TA.orfaos; render(); });
      foot.appendChild(b);
      foot.appendChild(el('span', '', ' páginas sem projeto ficam fora da lista'));
      lane.appendChild(foot);
    }
    main.appendChild(lane);
    if (other.length) {
      other.sort((a, b) => anchorOf(a).localeCompare(anchorOf(b)));
      main.appendChild(taLane('', 'outras datas (fora desta visão)', other));
    }
    if (blocked.length) main.appendChild(taLane('Blocked', '🚫 blocked', blocked));
  }

  // ------------------------------------------------------------------ Rotina
  async function rotPost(path, payload) {
    try {
      const res = await fetch(API + path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload || {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!data.ok) { toast('Rotina: ' + (data.error || 'não deu'), 'pink'); return false; }
      if (data.rotinas) { STATE.rotinas = data.rotinas; render(); }
      return true;
    } catch (e) { toast('Rotina: falha de rede', 'pink'); return false; }
  }

  const ROT_ICON = { manha: '🌅', tarde: '☀️', noite: '🌙', qualquer: '⚡' };

  // selo do item: no modo semana mostra o contador da semana; 🔥 = streak
  function rotBadge(it) {
    const parts = [];
    if (it.modo === 'semana') {
      const cls = it.restante_semana === 0 ? 'moss' : 'cyan';
      parts.push(`<span class="chip ${cls}">${it.feito_semana}/${it.meta_semana} na semana</span>`);
    }
    if (it.streak) parts.push(`<span class="chip moss" title="seguidas">🔥 ${it.streak}</span>`);
    return parts.length ? `<div class="row wrap" style="gap:6px;margin-top:5px">${parts.join('')}</div>` : '';
  }

  function rotAddForm(periodo, LABELS) {
    const box = el('div', 'todo-add');
    box.style.margin = '8px 0 0';
    const inp = el('input', 'ta-input');
    inp.placeholder = '+ ' + (LABELS[periodo] || periodo) + '…';
    inp.setAttribute('maxlength', '120');
    let modo = 'dias';
    const chips = el('div', 'ta-secs');
    const cDias = el('button', 'chip neon', 'dias fixos');
    const cSem = el('button', 'chip', 'meta na semana');
    cDias.type = 'button'; cSem.type = 'button';
    const pick = (m) => {
      modo = m;
      cDias.className = 'chip' + (m === 'dias' ? ' neon' : '');
      cSem.className = 'chip' + (m === 'semana' ? ' neon' : '');
    };
    cDias.addEventListener('click', () => pick('dias'));
    cSem.addEventListener('click', () => pick('semana'));
    chips.appendChild(cDias); chips.appendChild(cSem);
    const ok = el('button', 'ta-ok', 'adicionar');
    ok.type = 'button';
    const submit = async () => {
      const nome = inp.value.trim();
      if (!nome) return;
      ok.disabled = true; inp.disabled = true;
      const body = { nome, periodo, modo };
      if (modo === 'semana') body.meta = 3;
      const fine = await rotPost('/rotina/add', body);
      if (!fine) { ok.disabled = false; inp.disabled = false; inp.focus(); }
    };
    ok.addEventListener('click', submit);
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
    const row = el('div', 'ta-row');
    row.appendChild(inp); row.appendChild(ok);
    box.appendChild(row); box.appendChild(chips);
    return box;
  }

  function rotEditorCard(it, DIAS) {
    const card = el('div', 'todo-add');
    card.style.margin = '0';
    const top = el('div', 'row spread wrap');
    const nm = el('div', 'txt');
    nm.style.fontWeight = '600';
    nm.textContent = it.nome;
    const del = el('button', 'ta-lock', '✕');
    del.title = 'apagar rotina';
    del.addEventListener('click', async () => {
      if (!(await askConfirm('apagar rotina?', it.nome, 'apagar'))) return;
      rotPost('/rotina/delete', { id: it.id });
    });
    top.appendChild(nm); top.appendChild(del);
    card.appendChild(top);

    if (it.modo === 'semana') {
      const row = el('div', 'rot-days');
      row.style.alignItems = 'center';
      const minus = el('button', 'chip rday', '−');
      const num = el('span', 'small', `<b>${it.meta_semana}×</b> por semana`);
      const plus = el('button', 'chip rday', '+');
      minus.type = 'button'; plus.type = 'button';
      minus.title = 'diminuir'; plus.title = 'aumentar';
      minus.addEventListener('click', () => {
        if (it.meta_semana <= 1) return;
        rotPost('/rotina/update', { id: it.id, meta: it.meta_semana - 1 });
      });
      plus.addEventListener('click', () => {
        if (it.meta_semana >= 7) return;
        rotPost('/rotina/update', { id: it.id, meta: it.meta_semana + 1 });
      });
      row.appendChild(minus); row.appendChild(num); row.appendChild(plus);
      const toDias = el('button', 'chip rday', '→ dias fixos');
      toDias.type = 'button';
      toDias.addEventListener('click', () => rotPost('/rotina/update', { id: it.id, modo: 'dias' }));
      row.appendChild(toDias);
      card.appendChild(row);
    } else {
      const chips = el('div', 'rot-days');
      for (let d = 0; d < 7; d++) {
        const on = (it.dias || []).includes(d);
        const b = el('button', 'chip rday' + (on ? ' neon' : ''), esc(DIAS[d]));
        b.type = 'button';
        b.title = on ? 'tirar ' + DIAS[d] : 'incluir ' + DIAS[d];
        b.addEventListener('click', () => {
          const dias = new Set(it.dias || []);
          if (dias.has(d)) dias.delete(d); else dias.add(d);
          if (!dias.size) { toast('precisa de pelo menos 1 dia', 'pink'); return; }
          rotPost('/rotina/update', { id: it.id, dias: Array.from(dias).sort() });
        });
        chips.appendChild(b);
      }
      const toSem = el('button', 'chip rday', '→ meta/semana');
      toSem.type = 'button';
      toSem.addEventListener('click', () => rotPost('/rotina/update', { id: it.id, modo: 'semana', meta: (it.dias || []).length || 3 }));
      chips.appendChild(toSem);
      card.appendChild(chips);
    }
    return card;
  }

  function rotEditorCol(periodo, R) {
    const LABELS = R.periodo_label || {};
    const DIAS = R.dias_label || ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
    const col = el('div');
    col.appendChild(el('div', 'sec-head',
      `${ROT_ICON[periodo] || ''} ${esc(LABELS[periodo] || periodo)}`));
    const list = el('div', 'list');
    const itens = (R.itens || []).filter((x) => x.periodo === periodo);
    for (const it of itens) list.appendChild(rotEditorCard(it, DIAS));
    if (!itens.length) list.appendChild(el('div', 'small dim', '—'));
    col.appendChild(list);
    col.appendChild(rotAddForm(periodo, LABELS));
    return col;
  }

  function renderRotina(main) {
    const R = STATE.rotinas || {};
    if (!R.ok) {
      main.appendChild(el('div', 'card', '<div class="empty">sem dados de rotina</div>'));
      return;
    }
    const LABELS = R.periodo_label || {};
    const res = R.resumo || {};
    const total = res.total || 0;

    // ---- hoje
    const head = el('div', 'card');
    head.innerHTML = `<div class="row spread wrap">
        <h2 style="margin:0">Rotina · ${esc(R.hoje_label || '')} ${esc(dayOf(R.hoje))}</h2>
        <span class="small dim">${total ? 'faltam ' + total + ' hoje' : 'nada pendente hoje 🎉'}</span>
      </div>`;
    const wrap = el('div', 'grid three');
    wrap.style.marginTop = '10px';
    const PER = R.periodos || ['manha', 'tarde', 'noite', 'qualquer'];
    const fixos = PER.filter((p) => p !== 'qualquer');
    for (const p of fixos) {
      const col = el('div');
      const itens = (R.grupos || {})[p] || [];
      col.appendChild(el('div', 'sec-head',
        `${ROT_ICON[p] || ''} ${esc(LABELS[p] || p)}<span class="sec-count">${itens.length}</span>`));
      const list = el('div', 'list');
      if (!itens.length) list.appendChild(el('div', 'small dim', '—'));
      for (const it of itens) {
        const row = el('div', 'todo' + (it.feito_hoje ? ' done' : ''));
        row.innerHTML = `<div class="box">✓</div><div class="txt">${esc(it.nome)}${rotBadge(it)}</div>`;
        row.addEventListener('click', () => rotPost('/rotina/toggle', { id: it.id }));
        list.appendChild(row);
      }
      col.appendChild(list);
      wrap.appendChild(col);
    }
    head.appendChild(wrap);
    // bloco sem período (duolingo, etc.) — vale o dia inteiro
    const livres = (R.grupos || {}).qualquer || [];
    if (PER.includes('qualquer')) {
      const bloco = el('div');
      bloco.style.marginTop = '12px';
      bloco.appendChild(el('div', 'sec-head',
        `${ROT_ICON.qualquer} ${esc(LABELS.qualquer || 'qualquer hora')}<span class="sec-count">${livres.length}</span>`));
      const list = el('div', 'list rot-livre');
      if (!livres.length) list.appendChild(el('div', 'small dim', '—'));
      for (const it of livres) {
        const row = el('div', 'todo' + (it.feito_hoje ? ' done' : ''));
        row.innerHTML = `<div class="box">✓</div><div class="txt">${esc(it.nome)}${rotBadge(it)}</div>`;
        row.addEventListener('click', () => rotPost('/rotina/toggle', { id: it.id }));
        list.appendChild(row);
      }
      bloco.appendChild(list);
      head.appendChild(bloco);
    }

    // ---- semana (meta geral)
    const sw = R.semana_atual || {};
    if (sw.meta) {
      const box = el('div');
      box.style.marginTop = '12px';
      box.innerHTML = `<div class="row spread wrap small">
          <span>semana ${esc(dayOf(sw.inicio))} → ${esc(dayOf(sw.fim))}</span>
          <b>${sw.feito} de ${sw.meta}${sw.pct != null ? ' · ' + sw.pct + '%' : ''}</b>
        </div>
        <div class="progress" style="margin-top:6px"><span style="width:${Math.min(100, sw.pct || 0)}%"></span></div>`;
      head.appendChild(box);
    }
    main.appendChild(head);

    // ---- últimos 7 dias: quantos checks por dia
    const maxMarks = Math.max(1, ...(R.ultimos7 || []).map((d) => d.feitos));
    const wk = el('div', 'card');
    wk.style.marginTop = '12px';
    wk.innerHTML = '<h2>Últimos 7 dias</h2>';
    const grid = el('div', 'rot-week');
    for (const d of (R.ultimos7 || [])) {
      const c = el('div', 'rot-day' + (d.data === R.hoje ? ' is-today' : ''));
      const h = Math.round(46 * d.feitos / maxMarks);
      c.innerHTML = `<div class="tiny dim">${esc(d.label)} ${d.dia}</div>
        <div class="rot-pct">${d.feitos}</div>
        <div class="rot-bar"><span style="height:${d.feitos ? Math.max(4, h) : 0}px"></span></div>`;
      grid.appendChild(c);
    }
    wk.appendChild(grid);
    wk.appendChild(el('div', 'tiny dim', 'número de checks marcados no dia'));
    main.appendChild(wk);

    // ---- editor
    const ed = el('div', 'card');
    ed.style.marginTop = '12px';
    ed.innerHTML = '<h2>Editar rotina</h2>'
      + '<div class="small dim" style="margin-bottom:6px">cada rotina mora num período. '
      + '<b>dias fixos</b>: aparece só nos dias marcados. <b>meta na semana</b>: aparece todo dia até bater a meta. '
      + 'Marcar feito é na lista de cima.</div>';
    const cols = el('div', 'grid three');
    cols.style.marginTop = '10px';
    for (const p of PER.filter((x) => x !== 'qualquer')) cols.appendChild(rotEditorCol(p, R));
    ed.appendChild(cols);
    if (PER.includes('qualquer')) {
      const bloco = el('div');
      bloco.style.marginTop = '14px';
      bloco.appendChild(rotEditorCol('qualquer', R));
      ed.appendChild(bloco);
    }
    main.appendChild(ed);
  }

  // ---------------------------------------------------------------- Trânsitos
  function renderTransitos(main) {
    const ast = STATE.astro || {};
    const moon = ast.moon || {};
    const c = el('div', 'card hero');
    c.innerHTML = `<div class="row spread wrap">
        <div>
          <h2 style="margin-bottom:6px">Lua</h2>
          <div style="font-size:22px;font-weight:600">${moon.emoji || '🌗'} ${esc(moon.name || '—')}</div>
          <div class="small muted">${esc(moon.sign || '')} · ${moon.illum || 0}% iluminada</div>
        </div>
        <div style="text-align:right" class="small muted">
          ${(ast.next || []).map((n) => `${esc(n.name)} <b style="color:var(--ink)">${esc(n.dm)}</b>`).join('<br>')}
        </div>
      </div>`;
    main.appendChild(c);

    main.appendChild(renderPlanetsCard(ast));

    if ((ast.eclipses || []).length) {
      const e = el('div', 'card');
      e.style.marginTop = '12px';
      e.innerHTML = '<h2>Eclipses</h2>';
      const l = el('div', 'list');
      for (const ec of ast.eclipses) {
        l.appendChild(el('div', 'small', `🌑 ${esc(ec.kind)} ${esc(ec.sub)} — ${esc(ec.dm)} às ${esc(ec.time)} · ${relDays(ec.days)}`));
      }
      e.appendChild(l);
      main.appendChild(e);
    }

    const t = el('div', 'card');
    t.style.marginTop = '12px';
    t.innerHTML = '<h2>Trânsitos de hoje</h2><div class="md">' + mdToHtml(ast.text_body || ast.text || '') + '</div>';
    main.appendChild(t);
  }

  // -------------------------------------------------------------------- Caixa
  function mailBackdrop(cls) {
    const back = el('div', 'modal-back');
    back.classList.add(cls || '');
    requestAnimationFrame(() => back.classList.add('on'));
    back.addEventListener('click', (ev) => { if (ev.target === back) { back.classList.remove('on'); setTimeout(() => back.remove(), 180); } });
    return back;
  }

  // -------------------------------------------------- ler e-mail (modal)
  let MAIL_SEL = null;
  let MAIL_Q = '';             // última busca executada (INBOX inteiro)
  let MAIL_RES = null;         // {query, items, total, errors} da busca
  let MAIL_BUSY = false;
  const MAIL_PICK = new Set(); // 'conta:id' marcados pra excluir em lote
  const mailKey = (m) => String(m.account) + ':' + String(m.id);
  const mailState = () => (STATE && STATE.email) || { accounts: [], items: [], total: 0 };
  function mailFind(account, id) {
    const k = account + ':' + id;
    const lista = (mailState().items || []).concat((MAIL_RES && MAIL_RES.items) || []);
    return lista.find((x) => mailKey(x) === k) || {
      account, id, subject: '',
      account_email: ((mailState().accounts || []).find((a) => a.name === account) || {}).email || account,
    };
  }

  // exclui 1 ou N e-mails: some da tela na hora (otimista) e, se o servidor falhar, volta.
  async function mailDelete(list) {
    list = (list || []).filter(Boolean);
    if (!list.length) return false;
    const n = list.length;
    const contas = [...new Set(list.map((m) => m.account_email || m.account))].join(', ');
    const msg = n === 1
      ? 'Manda "' + (list[0].subject || '') + '" pra lixeira da conta ' + contas + '.'
      : 'Manda ' + n + ' e-mails pra lixeira (' + contas + ').';
    const ok = await askConfirm(n === 1 ? 'Excluir e-mail' : 'Excluir ' + n + ' e-mails', msg, 'excluir');
    if (!ok) return false;
    const keys = new Set(list.map(mailKey));
    const mail = mailState();
    const bakItems = mail.items || [];
    const bakTotal = mail.total;
    const bakRes = MAIL_RES;
    mail.items = bakItems.filter((m) => !keys.has(mailKey(m)));
    if (typeof bakTotal === 'number') mail.total = Math.max(0, bakTotal - list.length);
    if (MAIL_RES) {
      MAIL_RES = Object.assign({}, MAIL_RES, {
        items: (MAIL_RES.items || []).filter((m) => !keys.has(mailKey(m))),
        total: Math.max(0, (MAIL_RES.total || 0) - list.length),
      });
    }
    list.forEach((m) => MAIL_PICK.delete(mailKey(m)));
    if (MAIL_SEL && keys.has(MAIL_SEL.account + ':' + MAIL_SEL.id)) MAIL_SEL = null;
    render();
    toast('excluindo ' + (n === 1 ? 'e-mail…' : n + ' e-mails…'));
    try {
      const res = await fetch(API + '/email/delete_batch', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: list.map((m) => ({ account: m.account, id: m.id })) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
      if (data.email && data.email.ok) STATE.email = data.email;
      const saiu = new Set((data.deleted || []).map((d) => d.account + ':' + d.id));
      if (MAIL_RES) {
        MAIL_RES = Object.assign({}, MAIL_RES, {
          items: (MAIL_RES.items || []).filter((m) => !saiu.has(mailKey(m))),
          total: Math.max(0, (MAIL_RES.total || 0) - saiu.size),
        });
      }
      render();
      const errs = data.errors || [];
      toast('✓ ' + (n === 1 ? 'excluído' : saiu.size + ' excluídos') +
        (errs.length ? ' · ' + errs.length + ' falharam' : ''), errs.length ? 'pink' : '');
      if (errs.length) toast('⚠️ ' + errs[0], 'pink');
      return true;
    } catch (e) {
      mail.items = bakItems;
      mail.total = bakTotal;
      MAIL_RES = bakRes;
      render();
      toast('⚠️ ' + (e.message || e), 'pink');
      return false;
    }
  }

  // Backspace / Delete com um e-mail aberto = excluir (só teclado): abre a
  // confirmação (o botão "excluir" já vem focado) e Enter confirma, Esc cancela.
  // O mesmo handler é pendurado no documento do iframe (o foco fica lá dentro
  // quando ela clica num link do e-mail).
  function mailDeleteHotkey(ev) {
    if (!ev || (ev.key !== 'Backspace' && ev.key !== 'Delete')) return;
    if (TAB !== 'caixa' || CAIXA_VIEW !== 'mail' || !MAIL_SEL) return;
    const alvo = ev.target;
    if (alvo && (alvo.tagName === 'INPUT' || alvo.tagName === 'TEXTAREA' || alvo.isContentEditable)) return;
    if (document.querySelector('.modal-back')) return;
    ev.preventDefault();
    mailDelete([mailFind(MAIL_SEL.account, MAIL_SEL.id)]);
  }

  function mailSyncBar() {
    const bar = document.getElementById('mailBar');
    const list = document.getElementById('mailList');
    if (!bar || !list) return;
    const rows = [...list.querySelectorAll('.mail')];
    const total = rows.length;
    const picked = rows.filter((r) => MAIL_PICK.has(r.dataset.k)).length;
    bar.style.display = total ? '' : 'none';
    bar.querySelector('.mail-cnt').textContent = picked
      ? picked + ' de ' + total + ' marcado' + (picked === 1 ? '' : 's')
      : total + ' e-mail' + (total === 1 ? '' : 's');
    const all = bar.querySelector('.mail-all input');
    all.disabled = !total;
    all.checked = total > 0 && picked === total;
    all.indeterminate = picked > 0 && picked < total;
    const del = bar.querySelector('.mail-del');
    del.disabled = !picked;
    del.textContent = picked ? 'excluir ' + picked : 'excluir marcados';
    bar.querySelector('.mail-clear').style.display = picked ? '' : 'none';
  }

  function mailMeasure(fr) {
    // iframe sandbox="allow-same-origin" (sem scripts): dá pra medir a altura e a
    // página cresce junto -> rola com a barra do navegador, sem scroll interno
    try {
      const d = fr.contentDocument;
      if (!d) return;
      const h = Math.max(d.documentElement.scrollHeight, d.body ? d.body.scrollHeight : 0);
      if (h > 80) fr.style.height = (h + 24) + 'px';
    } catch (e) { /* noop */ }
  }

  // Links do e-mail abrem em OUTRA ABA. O iframe é sandbox sem scripts; com
  // `allow-popups` (+ escape do sandbox na aba nova) o clique num <a target=_blank>
  // abre a aba no navegador de qualquer engine — sem JS interceptando o clique.
  // Antes tentávamos `window.open` num listener do documento de cima, o que falha
  // em alguns navegadores (popup bloqueado) e deixava o clique navegar o próprio
  // iframe até o site -> "Este conteúdo está bloqueado" (X-Frame-Options).
  function mailLinks(fr) {
    let d;
    try { d = fr.contentDocument; } catch (e) { return; }
    if (!d || d.__qgLinks) return;
    d.__qgLinks = true;
    try {
      d.querySelectorAll('a[href]').forEach((a) => {
        const bruto = (a.getAttribute('href') || '').trim();
        if (!bruto || bruto.startsWith('#') || /^javascript:/i.test(bruto)) return;
        a.setAttribute('target', '_blank');
        a.setAttribute('rel', 'noopener noreferrer');
      });
      if (!d.querySelector('base') && d.head) {
        const base = d.createElement('base');
        base.setAttribute('target', '_blank');
        d.head.appendChild(base);
      }
      d.addEventListener('keydown', mailDeleteHotkey, true);
    } catch (e) { /* noop */ }
  }

  function mailPlainHtml(texto) {
    // texto puro: escapa tudo e só transforma URL http(s) em link clicável
    return esc(texto || '(mensagem vazia)').replace(
      /(https?:\/\/[^\s<>"']*[^\s<>"'.,;:!?)])/g,
      '<a href="$1" target="_blank" rel="noopener">$1</a>');
  }

  async function openMail(m, rowEl, keepScroll) {
    MAIL_SEL = { account: m.account, id: m.id };
    if (rowEl) {
      document.querySelectorAll('.mail.sel').forEach((r) => r.classList.remove('sel'));
      rowEl.classList.add('sel');
    }
    const pane = document.getElementById('mailPane');
    if (!pane) return;
    pane.innerHTML = '';
    const head = el('div', 'mail-read-head');
    head.innerHTML = `<div class="mail-pane-title">${esc(m.subject || '(sem assunto)')}</div>
      <div class="tiny dim">${esc(m.from || '')} &lt;${esc(m.addr || '')}&gt; · ${esc(m.day || '')} ${esc(m.hm || '')} · ${esc(m.account_email || m.account)}</div>`;
    pane.appendChild(head);
    const actions = el('div', 'row wrap mail-pane-actions');
    const del = el('button', 'chip danger', 'excluir');
    const close = el('button', 'chip', 'fechar leitura');
    actions.appendChild(del); actions.appendChild(close);
    pane.appendChild(actions);
    const corpo = el('div', 'mail-read-body');
    corpo.innerHTML = '<div class="empty">abrindo…</div>';
    pane.appendChild(corpo);
    close.addEventListener('click', () => {
      MAIL_SEL = null;
      document.querySelectorAll('.mail.sel').forEach((r) => r.classList.remove('sel'));
      pane.innerHTML = '<div class="empty">escolhe um e-mail na lista →</div>';
      if (!keepScroll) pane.scrollIntoView({ block: 'nearest' });
    });
    del.addEventListener('click', async () => {
      del.disabled = true; del.textContent = 'excluindo…';
      const feito = await mailDelete([m]);
      if (!feito) { del.disabled = false; del.textContent = 'excluir'; }
    });
    if (!keepScroll) pane.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    try {
      const res = await fetch(API + '/email/message?account=' + encodeURIComponent(m.account) + '&id=' + encodeURIComponent(m.id));
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
      corpo.innerHTML = '';
      if (data.html) {
        const fr = document.createElement('iframe');
        fr.className = 'mail-html';
        fr.setAttribute('sandbox', 'allow-same-origin allow-popups allow-popups-to-escape-sandbox');   // sem scripts; só pra medir a altura
        fr.srcdoc = data.html;
        fr.addEventListener('load', () => {
          mailLinks(fr);
          mailMeasure(fr);
          [300, 900, 1800].forEach((t) => setTimeout(() => mailMeasure(fr), t));
        });
        corpo.appendChild(fr);
      } else {
        const pre = el('pre', 'mail-plain');
        pre.innerHTML = mailPlainHtml(data.text);
        corpo.appendChild(pre);
      }
    } catch (e) {
      corpo.innerHTML = '<div class="banner">⚠️ ' + esc(e.message || String(e)) + '</div>';
    }
  }

  // -------------------------------------------------- conectar conta Gmail
  function openAddAccount() {
    const back = el('div', 'modal-back');
    const box = el('div', 'modal');
    box.innerHTML = `<div class="modal-title">Conectar conta Gmail</div>
      <div class="modal-body">
        <div class="tiny dim" style="margin-bottom:10px">Gmail precisa de <b>senha de app</b> (16 letras), não a senha normal —
        em <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener">myaccount.google.com/apppasswords</a>
        (precisa ter 2FA ligada).</div></div>`;
    const f = el('div', 'ev-form');
    const iEmail = evInput('text', '', 'conta@gmail.com');
    const iPw = evInput('password', '', 'senha de app (16 letras)');
    const iNome = evInput('text', '', 'nome (opcional)');
    f.appendChild(evField('E-mail', iEmail));
    f.appendChild(evField('Senha de app', iPw));
    f.appendChild(evField('Nome', iNome));
    box.appendChild(f);
    const actions = el('div', 'modal-actions');
    const cancel = el('button', 'chip', 'cancelar');
    const ok = el('button', 'chip neon', 'conectar');
    actions.appendChild(cancel); actions.appendChild(ok);
    box.appendChild(actions);
    back.appendChild(box);
    document.body.appendChild(back);
    requestAnimationFrame(() => back.classList.add('on'));
    const fechar = () => { back.classList.remove('on'); setTimeout(() => back.remove(), 200); };
    cancel.addEventListener('click', fechar);
    back.addEventListener('click', (ev) => { if (ev.target === back) fechar(); });
    ok.addEventListener('click', async () => {
      ok.disabled = true; ok.textContent = 'conectando…';
      try {
        const res = await fetch(API + '/email/accounts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: iEmail.value.trim(), password: iPw.value.replace(/\s+/g, ''), name: iNome.value.trim() }) });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
        if (data.email) STATE.email = data.email;
        fechar();
        toast('✓ conta conectada: ' + iEmail.value.trim());
        render();
      } catch (e) {
        ok.disabled = false; ok.textContent = 'conectar';
        toast('⚠️ ' + (e.message || e), 'pink');
      }
    });
  }

  function renderCaixa(main) {
    const seg = el('div', 'seg');
    seg.innerHTML = `<button class="${CAIXA_VIEW === 'mail' ? 'on' : ''}" data-v="mail">E-mails</button>
      <button class="${CAIXA_VIEW === 'wa' ? 'on' : ''}" data-v="wa">WhatsApp</button>`;
    seg.addEventListener('click', (ev) => {
      const b = ev.target.closest('button');
      if (!b) return;
      CAIXA_VIEW = b.dataset.v;
      ZAP.mounted = false;
      ZAP.loaded = false;
      ZAP.loading = false;
      render();
    });
    main.appendChild(seg);

    if (CAIXA_VIEW === 'mail') {
      const mail = STATE.email || {};
      const card = el('div', 'card');
      const contas = mail.accounts || [];
      const accBtn = (nome, label, count, extra, priority) => {
        const b = el('button', 'chip' + (priority ? ' neon' : '') + (CAIXA_ACC === nome ? ' acc-on' : ''));
        b.textContent = label + ' ' + count + (extra || '');
        b.title = CAIXA_ACC === nome ? 'clique pra mostrar todas' : 'clique pra filtrar por esta conta';
        b.addEventListener('click', () => {
          CAIXA_ACC = (CAIXA_ACC === nome) ? '' : nome;
          MAIL_ALL = false;
          MAIL_SEL = null;
          MAIL_Q = ''; MAIL_RES = null; MAIL_PICK.clear();
          render();
        });
        return b;
      };
      const chipsBox = el('div', 'row wrap');
      chipsBox.style.marginBottom = '14px';
      contas.forEach((a) => chipsBox.appendChild(accBtn(
        a.name, esc(a.email || a.name), a.ok ? a.count : '—',
        a.unread ? ` · ${a.unread} novos` : '', !!a.priority)));
      if (CAIXA_ACC) {
        const all = el('button', 'chip'); all.textContent = 'todas ×';
        all.addEventListener('click', () => {
          CAIXA_ACC = ''; MAIL_Q = ''; MAIL_RES = null; MAIL_PICK.clear(); render();
        });
        chipsBox.appendChild(all);
      }
      const addBtn = el('button', 'chip neon', '+ conectar conta');
      addBtn.addEventListener('click', openAddAccount);
      chipsBox.appendChild(addBtn);
      const accSel = contas.find((a) => a.name === CAIXA_ACC);

      // ---- busca por palavra-chave no INBOX inteiro (assunto, corpo, remetente)
      const busca = el('div', 'mail-search');
      const inQ = el('input', 'mail-q');
      inQ.type = 'search';
      inQ.placeholder = 'buscar em todos os e-mails (palavra-chave)…';
      inQ.value = MAIL_Q;
      const bGo = el('button', 'chip neon', 'buscar');
      const bClr = el('button', 'chip', 'limpar busca');
      if (!MAIL_Q && !MAIL_RES) bClr.style.display = 'none';
      const doBusca = async () => {
        const q = inQ.value.trim();
        if (q.length < 2) { toast('digita pelo menos 2 letras', 'pink'); inQ.focus(); return; }
        MAIL_Q = q; MAIL_RES = null; MAIL_BUSY = true; MAIL_SEL = null; MAIL_PICK.clear();
        render();
        try {
          const res = await fetch(API + '/email/search?q=' + encodeURIComponent(q) +
            (CAIXA_ACC ? '&account=' + encodeURIComponent(CAIXA_ACC) : ''));
          const data = await res.json().catch(() => ({ ok: false, error: 'resposta inválida' }));
          if (!res.ok || !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
          MAIL_RES = data;
        } catch (e) {
          MAIL_RES = { ok: false, query: q, items: [], total: 0, errors: [String((e && e.message) || e)] };
        }
        MAIL_BUSY = false;
        render();
      };
      bGo.addEventListener('click', doBusca);
      inQ.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') { ev.preventDefault(); doBusca(); }
      });
      bClr.addEventListener('click', () => {
        MAIL_Q = ''; MAIL_RES = null; MAIL_BUSY = false; MAIL_PICK.clear(); render();
      });
      busca.appendChild(inQ); busca.appendChild(bGo); busca.appendChild(bClr);

      card.innerHTML = `<h2>${MAIL_BUSY ? 'buscando no INBOX…'
        : MAIL_RES
          ? `${(MAIL_RES.items || []).length} resultado${(MAIL_RES.items || []).length === 1 ? '' : 's'} para “${esc(MAIL_RES.query || MAIL_Q)}”`
            + ((MAIL_RES.total || 0) > (MAIL_RES.items || []).length
              ? ` · mostrando ${(MAIL_RES.items || []).length} de ${MAIL_RES.total}` : '')
          : `${mail.total || 0} e-mails · últimas ${mail.hours || 24}h`}` +
        (CAIXA_ACC ? ` · <span class="dim">${esc((accSel && accSel.email) || CAIXA_ACC)}</span>` : '') + `</h2>`;
      card.appendChild(chipsBox);
      card.appendChild(busca);

      let items, shown;
      if (MAIL_BUSY) {
        items = []; shown = [];
      } else if (MAIL_RES) {
        items = MAIL_RES.items || [];
        shown = items;
      } else {
        items = (mail.items || []).filter((m) => !CAIXA_ACC || m.account === CAIXA_ACC);
        shown = MAIL_ALL ? items : items.slice(0, 18);
      }
      const bar = el('div', 'mail-bar');
      bar.id = 'mailBar';
      bar.innerHTML = `<label class="mail-all"><input type="checkbox"><span> todos</span></label>
        <span class="tiny dim mail-cnt"></span>
        <button class="chip danger mail-del" disabled>excluir marcados</button>
        <button class="chip mail-clear" style="display:none">limpar</button>`;
      const listBox = el('div', 'mail-list');
      listBox.id = 'mailList';
      if (MAIL_BUSY) {
        listBox.appendChild(el('div', 'empty', 'buscando…'));
      } else if (!items.length) {
        listBox.appendChild(el('div', 'empty', MAIL_RES
          ? 'Nada com “' + esc(MAIL_RES.query || MAIL_Q) + '”.'
          : 'Nada novo.'));
      }
      for (const m of shown) {
        const k = mailKey(m);
        const row = el('div', 'mail clickable' + (m.unread ? ' unread' : ' dimmed'));
        row.dataset.k = k;
        if (MAIL_SEL && MAIL_SEL.account === m.account && MAIL_SEL.id === m.id) row.classList.add('sel');
        if (MAIL_PICK.has(k)) row.classList.add('picked');
        const pick = el('label', 'mail-pick');
        pick.title = 'marcar pra excluir';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = MAIL_PICK.has(k);
        pick.appendChild(cb);
        pick.addEventListener('click', (ev) => ev.stopPropagation());
        cb.addEventListener('change', () => {
          if (cb.checked) MAIL_PICK.add(k); else MAIL_PICK.delete(k);
          row.classList.toggle('picked', cb.checked);
          mailSyncBar();
        });
        row.appendChild(pick);
        row.appendChild(el('div', 'dot'));
        const quando = MAIL_RES ? (esc(m.day || '') + ' ' + esc(m.hm || '')) : esc(m.hm || '');
        const body = el('div', 'body');
        body.innerHTML = `<div class="row spread"><span class="from">${esc(m.from)}</span><span class="time">${quando}</span></div>
            <div class="subj">${esc(m.subject)}</div>
            <div class="tiny dim">${esc(m.account_email || m.account)}${m.attach ? ' · 📎' : ''}${m.unread ? ' · não lido' : ''}</div>`;
        row.appendChild(body);
        row.addEventListener('click', () => openMail(m, row));
        listBox.appendChild(row);
      }
      if (!MAIL_RES && items.length > shown.length) {
        const more = el('button', 'icon-btn', '＋ ' + (items.length - shown.length));
        more.style.width = 'auto'; more.style.marginTop = '10px';
        more.addEventListener('click', () => { MAIL_ALL = true; render(); });
        listBox.appendChild(more);
      }
      card.appendChild(bar);
      card.appendChild(listBox);
      bar.querySelector('.mail-all input').addEventListener('change', (ev) => {
        const on = ev.target.checked;
        listBox.querySelectorAll('.mail').forEach((row) => {
          const cb = row.querySelector('.mail-pick input');
          if (on) MAIL_PICK.add(row.dataset.k); else MAIL_PICK.delete(row.dataset.k);
          if (cb) cb.checked = on;
          row.classList.toggle('picked', on);
        });
        mailSyncBar();
      });
      bar.querySelector('.mail-clear').addEventListener('click', () => {
        MAIL_PICK.clear();
        listBox.querySelectorAll('.mail').forEach((row) => {
          row.classList.remove('picked');
          const cb = row.querySelector('.mail-pick input');
          if (cb) cb.checked = false;
        });
        mailSyncBar();
      });
      bar.querySelector('.mail-del').addEventListener('click', () => {
        mailDelete(shown.filter((m) => MAIL_PICK.has(mailKey(m))));
      });
      mailSyncBar();
      if ((mail.errors || []).length) card.appendChild(el('div', 'small', '⚠️ ' + esc(mail.errors.join(' · '))));
      if (MAIL_RES && (MAIL_RES.errors || []).length) {
        card.appendChild(el('div', 'small', '⚠️ ' + esc(MAIL_RES.errors.join(' · '))));
      }

      const split = el('div', 'mail-split');
      const left = el('div', 'mail-listwrap');
      left.appendChild(card);
      const pane = el('div', 'mail-pane');
      pane.id = 'mailPane';
      pane.innerHTML = '<div class="empty">escolhe um e-mail na lista →</div>';
      split.appendChild(left);
      split.appendChild(pane);
      main.appendChild(split);
      mailSyncBar();
      if (MAIL_SEL) {
        const m = items.find((x) => x.account === MAIL_SEL.account && x.id === MAIL_SEL.id);
        if (m) openMail(m, null, true);
      }
    } else {
      // WhatsApp: a mesma UI do antigo Zap (busca, filtros, conversa, mídia).
      // "No vácuo" = destaque nas conversas 1:1 cuja última mensagem é dela(e).
      const holder = el('div', 'zap-holder');
      main.appendChild(holder);
      renderZap(holder);
    }
  }

  // ---------------------------------------------------------------------- Zap
  // Leitor do log do bridge WhatsApp. Só leitura: o envio fica no Hermes.
  const ZAP = { q: '', days: 30, only: 'all', chats: [], total: 0, chatsTotal: 0,
                open: null, meta: null, msgs: [], hasMore: false, err: '',
                loaded: false, loading: false, mounted: false, busy: false };
  let ZAPDOM = null;

  const zapTz = { timeZone: 'America/Sao_Paulo' };

  function zapHm(ts) {
    return new Date(ts).toLocaleTimeString('pt-BR', Object.assign({ hour: '2-digit', minute: '2-digit' }, zapTz));
  }

  function zapDayLabel(ts) {
    const key = new Date(ts).toLocaleDateString('pt-BR', zapTz);
    const now = Date.now();
    if (key === new Date(now).toLocaleDateString('pt-BR', zapTz)) return 'hoje';
    if (key === new Date(now - 86400000).toLocaleDateString('pt-BR', zapTz)) return 'ontem';
    return key;
  }

  // WhatsApp usa *negrito*, _itálico_, ~riscado~ e ```mono```
  function zapFmt(text) {
    return esc(text)
      .replace(/```([^`]+)```/g, '<code>$1</code>')
      .replace(/\*([^*\n]+)\*/g, '<strong>$1</strong>')
      .replace(/~([^~\n]+)~/g, '<s>$1</s>')
      .replace(/(^|[\s(])_([^_\n]+)_(?=[\s).,;:!?]|$)/g, '$1<em>$2</em>');
  }

  // mídia do WhatsApp: o bridge grava o arquivo em media/<id>.<ext> e o servidor
  // serve em /api/zap/media?id=<id> (aceita ?t= porque <img>/<audio> não mandam header).
  function zapMediaUrl(url) {
    if (!url) return '';
    return url + (url.indexOf('?') >= 0 ? '&' : '?') + 't=' + encodeURIComponent(QG_TOKEN || '');
  }

  function zapMediaHtml(m) {
    const md = m.media;
    if (!md || !md.url) return '';
    const src = esc(zapMediaUrl(md.url));
    const mime = String(md.mime || '');
    if (mime.indexOf('audio/') === 0) {
      return `<audio class="zmedia-audio" controls preload="none" src="${src}"></audio>`;
    }
    if (mime.indexOf('video/') === 0) {
      return `<video class="zmedia-video" controls preload="metadata" playsinline src="${src}"></video>`;
    }
    if (mime.indexOf('image/') === 0) {
      const cls = m.kind === 'sticker' ? 'zmedia-img sticker' : 'zmedia-img';
      return `<a href="${src}" target="_blank" rel="noopener"><img class="${cls}" loading="lazy" src="${src}" alt=""></a>`;
    }
    const kb = md.bytes ? ' · ' + Math.max(1, Math.round(md.bytes / 1024)) + ' KB' : '';
    return `<a class="zmedia-doc" href="${src}" target="_blank" rel="noopener">📄 abrir arquivo${esc(kb)}</a>`;
  }

  function zapInitials(name) {
    const s = String(name || '?');
    if (/^\+/.test(s)) return s.replace(/\D/g, '').slice(-2);   // telefone: pega os 2 últimos dígitos
    const parts = s.replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/);
    return ((parts[0] || '?')[0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
  }

  async function zapApi(path) {
    const res = await fetch(API + '/zap' + path, { headers: { 'Accept': 'application/json' } });
    if (res.status === 401 || res.redirected) {
      if (await refreshToken()) return zapApi(path);
    }
    const data = await res.json().catch(() => null);
    return data || { ok: false, error: 'resposta inválida' };
  }

  async function zapLoadChats() {
    const qs = `?days=${ZAP.days}&only=${ZAP.only}&q=${encodeURIComponent(ZAP.q)}`;
    const d = await zapApi(qs);
    ZAP.chats = d.chats || [];
    ZAP.total = d.total || 0;
    ZAP.chatsTotal = d.chats_total || 0;
    ZAP.err = d.ok ? '' : (d.error || 'não consegui ler o log');
  }

  async function zapOpen(chat) {
    ZAP.open = chat; ZAP.meta = null; ZAP.msgs = []; ZAP.hasMore = false;
    ZAP.busy = true; zapDrawThread();
    const d = await zapApi('/chat?id=' + encodeURIComponent(chat.id) + '&limit=120');
    ZAP.busy = false;
    if (!d.ok) { ZAP.err = d.error || 'erro ao abrir a conversa'; }
    else { ZAP.msgs = d.messages || []; ZAP.meta = d.chat || null; ZAP.hasMore = !!d.has_more; }
    zapDrawThread();
  }

  async function zapMore() {
    if (!ZAP.open || !ZAP.msgs.length || ZAP.busy) return;
    const body = ZAPDOM && ZAPDOM.thread.querySelector('.zap-msgs');
    const oldH = body ? body.scrollHeight : 0;
    const oldTop = body ? body.scrollTop : 0;
    ZAP.busy = true;
    const d = await zapApi('/chat?id=' + encodeURIComponent(ZAP.open.id) +
      '&limit=120&before=' + ZAP.msgs[0].ts);
    ZAP.busy = false;
    if (d.ok) {
      ZAP.msgs = (d.messages || []).concat(ZAP.msgs);
      ZAP.hasMore = !!d.has_more;
      zapDrawThread();
      const nb = ZAPDOM && ZAPDOM.thread.querySelector('.zap-msgs');
      if (nb) nb.scrollTop = oldTop + (nb.scrollHeight - oldH);
    } else {
      ZAP.err = d.error || 'erro ao carregar anteriores';
      zapDrawThread();
    }
  }

  function zapFillList() {
    const l = ZAPDOM && ZAPDOM.list;
    if (!l) return;
    l.innerHTML = '';
    const head = el('div', 'zap-count',
      `${ZAP.chatsTotal} conversas · ${ZAP.total} msgs · ${ZAP.days ? 'últimos ' + ZAP.days + ' dias' : 'tudo'}`);
    l.appendChild(head);
    if (ZAP.err) l.appendChild(el('div', 'banner', '⚠️ ' + esc(ZAP.err)));
    if (!ZAP.chats.length) {
      l.appendChild(el('div', 'empty', ZAP.q ? 'Nada com “' + esc(ZAP.q) + '”.' : 'Sem conversas nessa janela.'));
      return;
    }
    for (const c of ZAP.chats) {
      const row = el('button', 'zap-row' + (ZAP.open && ZAP.open.id === c.id ? ' on' : ''));
      const vacuo = !c.group && c.waiting_h != null;
      const wait = vacuo
        ? `<span class="zap-wait" title="você deixou no vácuo — última mensagem foi dela(e)">${Math.round(c.waiting_h)}h</span>` : '';
      row.className += vacuo ? ' vacuo' : '';
      const who = (!c.from_me && c.group && c.sender) ? esc(c.sender.split(' ')[0]) + ': ' : '';
      const ava = c.kind === 'canal' ? '📢' : esc(zapInitials(c.name));
      const ico = c.group ? '👥 ' : (c.kind === 'canal' ? '📢 ' : '');
      row.innerHTML = `<div class="zap-ava ${c.group ? 'grp' : (c.kind === 'canal' ? 'news' : '')}">${ava}</div>
        <div class="zap-row-body">
          <div class="row spread"><span class="zap-name">${ico}${esc(c.name)}</span>
            <span class="zap-when">${esc(c.hm)}</span></div>
          <div class="zap-last">${c.from_me ? '<span class="dim">você: </span>' : who}${esc(c.last)}</div>
        </div>${wait}`;
      row.addEventListener('click', () => {
        zapOpen(c);
        zapFillList();
      });
      l.appendChild(row);
    }
  }

  function zapDrawThread() {
    const t = ZAPDOM && ZAPDOM.thread;
    if (!t) return;
    const wrap = t.closest('.zap-wrap');
    if (wrap) wrap.classList.toggle('zap-open', !!ZAP.open);
    t.innerHTML = '';
    if (!ZAP.open) {
      t.appendChild(el('div', 'zap-empty',
        '<div class="zap-empty-ico">💬</div><div>Escolhe uma conversa para ler as mensagens.</div>' +
        '<div class="tiny dim">o QG mostra o que já chegou no log do WhatsApp — não marca como lido lá</div>'));
      return;
    }
    const meta = ZAP.meta || ZAP.open;
    const head = el('div', 'zap-head');
    const ico = ZAP.open.group ? '👥 ' : (ZAP.open.kind === 'canal' ? '📢 ' : '');
    const ava = ZAP.open.kind === 'canal' ? '📢' : esc(zapInitials(meta.name));
    head.innerHTML = `<button class="zap-back" title="voltar para a lista">←</button>
      <div class="zap-ava ${ZAP.open.group ? 'grp' : (ZAP.open.kind === 'canal' ? 'news' : '')}">${ava}</div>
      <div style="min-width:0">
        <div class="zap-name">${ico}${esc(meta.name)}</div>
        <div class="tiny dim">${meta.n || 0} mensagens no histórico</div>
      </div>`;
    head.querySelector('.zap-back').addEventListener('click', () => {
      ZAP.open = null;
      zapFillList();
      zapDrawThread();
    });
    t.appendChild(head);

    const body = el('div', 'zap-msgs');
    if (ZAP.hasMore) {
      const more = el('button', 'btn-sm zap-more', ZAP.busy ? 'carregando…' : '↑ anteriores');
      more.addEventListener('click', zapMore);
      body.appendChild(more);
    }
    if (ZAP.busy && !ZAP.msgs.length) {
      body.appendChild(el('div', 'card', '<div class="skel" style="width:60%"></div>' +
        '<div class="skel" style="width:40%"></div><div class="skel" style="width:72%"></div>'));
    }
    let lastDay = '';
    for (const m of ZAP.msgs) {
      const day = zapDayLabel(m.ts);
      if (day !== lastDay) {
        lastDay = day;
        body.appendChild(el('div', 'zap-day', esc(day)));
      }
      const who = (!m.me && ZAP.open.group && m.sender) ? `<div class="zmsg-who">${esc(m.sender)}</div>` : '';
      const tag = m.label ? `<div class="zmsg-tag">${esc(m.label)}</div>` : '';
      const text = m.text ? `<div class="zmsg-text">${zapFmt(m.text)}</div>` : '';
      const mediaEl = zapMediaHtml(m);
      body.appendChild(el('div', 'zmsg' + (m.me ? ' me' : ''), `${who}${tag}<div class="zmsg-body">${mediaEl}${text}</div>` +
        `<div class="zmsg-hm">${zapHm(m.ts)}</div>`));
    }
    if (!ZAP.msgs.length && !ZAP.busy) body.appendChild(el('div', 'empty', 'Sem mensagens guardadas aqui.'));
    t.appendChild(body);
    body.scrollTop = body.scrollHeight;
  }

  function zapBuild(main) {
    main.innerHTML = '';
    const wrap = el('div', 'zap-wrap');
    const side = el('aside', 'zap-side');

    const sBox = el('div', 'zap-search');
    const inp = el('input');
    inp.type = 'search';
    inp.placeholder = 'buscar conversa ou mensagem…';
    inp.value = ZAP.q;
    sBox.appendChild(inp);
    side.appendChild(sBox);

    const segDays = el('div', 'seg zap-seg');
    segDays.innerHTML = [[7, '7d'], [30, '30d'], [90, '90d'], [0, 'tudo']]
      .map(([d, l]) => `<button class="${ZAP.days === d ? 'on' : ''}" data-d="${d}">${l}</button>`).join('');
    segDays.addEventListener('click', async (ev) => {
      const b = ev.target.closest('button');
      if (!b) return;
      ZAP.days = parseInt(b.dataset.d, 10);
      segDays.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
      await zapLoadChats();
      zapFillList();
    });
    side.appendChild(segDays);

    const segOnly = el('div', 'seg zap-seg');
    segOnly.innerHTML = [['all', 'todas'], ['esperando', 'esperando'], ['pessoas', '1:1'], ['grupos', 'grupos']]
      .map(([k, l]) => `<button class="${ZAP.only === k ? 'on' : ''}" data-k="${k}">${l}</button>`).join('');
    segOnly.addEventListener('click', async (ev) => {
      const b = ev.target.closest('button');
      if (!b) return;
      ZAP.only = b.dataset.k;
      segOnly.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
      await zapLoadChats();
      zapFillList();
    });
    side.appendChild(segOnly);

    const list = el('div', 'zap-chats');
    side.appendChild(list);
    const thread = el('section', 'zap-thread');
    wrap.appendChild(side);
    wrap.appendChild(thread);
    main.appendChild(wrap);
    ZAPDOM = { inp, list, thread };

    let timer = null;
    inp.addEventListener('input', () => {
      ZAP.q = inp.value.trim();
      clearTimeout(timer);
      timer = setTimeout(async () => {
        await zapLoadChats();
        zapFillList();
      }, 260);
    });

    zapFillList();
    zapDrawThread();
  }

  function renderZap(main) {
    ZAP.mounted = true;
    if (!ZAP.loaded && !ZAP.loading) {
      ZAP.loading = true;
      zapLoadChats()
        .then(() => { ZAP.loaded = true; ZAP.loading = false; zapBuild(main); })
        .catch((e) => {
          ZAP.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!ZAP.loaded) {
      if (!main.querySelector('.skel')) {
        main.appendChild(el('div', 'card', '<div class="skel" style="width:40%"></div>' +
          '<div class="skel" style="width:72%"></div><div class="skel" style="width:30%"></div>'));
      }
      return;
    }
    zapBuild(main);
  }

  // ------------------------------------------------------------------ Eventos
  const EV = { list: [], calendar: {}, tags: [], site: {}, open: null, chips: {},
               loaded: false, loading: false, mounted: false, busy: '', status: '',
               notesDirty: false };

  const EV_PLAT = { tidal: '🌊 Tidal', spotify: '🟢 Spotify', youtube: '▶️ YouTube',
                    soundcloud: '☁️ SoundCloud', bandcamp: '🎵 Bandcamp',
                    instagram: '📱 Instagram', link: '🔗 link' };

  async function evApi(path, payload) {
    const opts = payload === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    };
    const res = await fetch(API + '/events' + path, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    return data;
  }

  async function evLoad() {
    const data = await evApi('');
    EV.list = data.events || [];
    EV.calendar = data.calendar || {};
    EV.tags = data.content_tags || [];
    EV.site = data.site || {};
    if (EV.open) EV.open = EV.list.filter((e) => e.id === EV.open.id)[0] || null;
    if (EV.open) evSyncChips(EV.open);
  }

  function evSyncChips(ev) {
    EV.chips = {};
    const cur = (ev.site && ev.site.content) || [];
    EV.tags.forEach((t) => { EV.chips[t] = cur.indexOf(t) >= 0; });
  }

  function evSet(ev) {
    const i = EV.list.findIndex((e) => e.id === ev.id);
    if (i >= 0) EV.list[i] = ev; else EV.list.unshift(ev);
    if (EV.open && EV.open.id === ev.id) { EV.open = ev; evSyncChips(ev); }
  }

  function musicSubOn(key) {
    if (TAB !== 'musica') return false;
    if (key === 'tabs') return MUS === 'tabs';
    return MUS === 'dj' && MUS_DJ === key;
  }

  function evRender() {
    if (!musicSubOn('eventos')) return;
    FORCE_RENDER = true;
    render();
  }

  function evField(label, node, cls) {
    const w = el('label', 'field' + (cls ? ' ' + cls : ''));
    w.appendChild(el('span', 'field-label', esc(label)));
    w.appendChild(node);
    return w;
  }

  function evInput(type, value, ph, extra) {
    const i = document.createElement('input');
    i.type = type;
    i.value = value == null ? '' : value;
    if (ph) i.placeholder = ph;
    Object.keys(extra || {}).forEach((k) => { i[k] = extra[k]; });
    return i;
  }

  function evChip(text, cls) { return el('span', 'chip' + (cls ? ' ' + cls : ''), esc(text)); }

  function evMediaUrl(ev, filename) {
    return BASE + '/api/events/media/' + encodeURIComponent(ev.id) + '/' +
      encodeURIComponent(filename) + (QG_TOKEN ? '?t=' + encodeURIComponent(QG_TOKEN) : '');
  }

  function evWhen(ev) {
    const d = (ev.date || '').split('-');
    const dur = ev.duration_min ? (ev.duration_min >= 60
      ? (Math.floor(ev.duration_min / 60) + 'h' + (ev.duration_min % 60 ? String(ev.duration_min % 60).padStart(2, '0') : ''))
      : ev.duration_min + 'min') : '';
    return (d.length === 3 ? d[2] + '/' + d[1] : '') + ' · ' + (ev.time || '') +
      (dur ? ' · ' + dur : '');
  }

  function renderEventos(main) {
    EV.mounted = true;
    if (!EV.loaded && !EV.loading) {
      EV.loading = true;
      evLoad().then(() => { EV.loaded = true; EV.loading = false; evRender(); })
        .catch((e) => {
          EV.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!EV.loaded) {
      main.appendChild(el('div', 'card',
        '<div class="skel" style="width:40%"></div><div class="skel" style="width:72%"></div>' +
        '<div class="skel" style="width:30%"></div>'));
      return;
    }

    if (EV.status) {
      const s = el('div', 'banner ok', esc(EV.status));
      main.appendChild(s);
    }

    const cal = EV.calendar || {};
    if (!cal.connected) {
      const b = el('div', 'card tight');
      b.appendChild(el('h3', '', '📅 Agenda sem conexão'));
      b.appendChild(el('div', 'small muted',
        'O evento fica salvo no QG, mas não entra no Google Calendar enquanto o login ' +
        'com Google não estiver ativo (precisa de permissão de <b>escrita</b> na agenda).'));
      const a = el('a', 'btn-sm', 'Conectar Google →');
      a.href = BASE + '/auth/google';
      b.appendChild(a);
      main.appendChild(b);
    }

    main.appendChild(evNewForm());

    if (EV.open) main.appendChild(evDetail(EV.open));

    const listCard = el('div', 'card');
    listCard.appendChild(el('h3', '', 'Eventos (' + EV.list.length + ')'));
    if (!EV.list.length) {
      listCard.appendChild(el('div', 'empty', 'Nenhum evento ainda — cria o primeiro aí em cima.'));
    }
    const box = el('div', 'list');
    EV.list.forEach((ev) => box.appendChild(evRow(ev)));
    listCard.appendChild(box);

    const hint = el('div', 'tiny dim', 'Mídia fica no NAS em data/events/&lt;id&gt;/media · ' +
      'posts publicados por PR em ' + esc((EV.site && EV.site.repo) || 'anabastos/anabastos.github.io'));
    listCard.appendChild(hint);
    main.appendChild(listCard);
  }

  function evNewForm() {
    const card = el('div', 'card');
    card.appendChild(el('h3', '', '➕ Novo evento'));
    const form = el('div', 'ev-form');
    const t = evInput('text', '', 'ex.: Sirikutico · Edição 2');
    const d = evInput('date', (STATE && STATE.date) || '', null);
    const h = evInput('time', '22:00', null);
    const dur = evInput('number', 120, null, { min: 15, max: 1440, step: 15 });
    const loc = evInput('text', '', 'ex.: R Boraceia 176 — Barra Funda');
    form.appendChild(evField('Evento', t, 'wide'));
    form.appendChild(evField('Data', d));
    form.appendChild(evField('Hora', h));
    form.appendChild(evField('Duração (min)', dur));
    form.appendChild(evField('Local', loc, 'wide'));
    card.appendChild(form);

    const row = el('div', 'row wrap ev-actions');
    const btn = el('button', 'btn-neon', EV.busy === 'create' ? 'criando…' : 'Criar evento + agenda');
    btn.disabled = EV.busy === 'create';
    btn.addEventListener('click', async () => {
      if (EV.busy) return;
      if (!t.value.trim()) { EV.status = '⚠️ dá um nome pro evento'; evRender(); return; }
      EV.busy = 'create';
      try {
        const out = await evApi('/create', { title: t.value.trim(), date: d.value,
          time: h.value, duration_min: Number(dur.value) || 120, local: loc.value.trim() });
        evSet(out.event);
        EV.open = out.event;
        evSyncChips(out.event);
        EV.status = out.warning ? '⚠️ ' + out.warning
          : '✓ evento criado e lançado na agenda';
        await evLoad();
      } catch (e) {
        EV.status = '⚠️ ' + e.message;
      }
      EV.busy = '';
      evRender();
    });
    row.appendChild(btn);
    row.appendChild(el('span', 'tiny dim', 'entra no Calendar com hora e duração'));
    card.appendChild(row);
    return card;
  }

  function evRow(ev) {
    const item = el('div', 'item ev-item');
    item.appendChild(el('div', 'when', esc(evWhen(ev))));
    const what = el('div', 'what');
    what.appendChild(el('b', '', esc(ev.title)));
    const meta = el('div', 'meta');
    const bits = [];
    if (ev.local) bits.push(ev.local);
    const nm = (ev.media || []).length;
    if (nm) bits.push(nm + ' mídia' + (nm > 1 ? 's' : ''));
    if (ev.publish && ev.publish.pr) bits.push('PR aberto');
    if (ev.calendar && ev.calendar.status !== 'ok') bits.push('agenda pendente');
    meta.innerHTML = esc(bits.join(' · '));
    what.appendChild(meta);
    item.appendChild(what);
    const arrow = el('span', 'tiny dim', '›');
    item.appendChild(arrow);
    item.addEventListener('click', () => {
      EV.open = ev;
      EV.status = '';
      evSyncChips(ev);
      evRender();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    return item;
  }

  function evDetail(ev) {
    const card = el('div', 'card ev-detail');
    const head = el('div', 'row spread wrap');
    const h = el('h3', '', '🎛️ ' + esc(ev.title));
    head.appendChild(h);
    const close = el('button', 'btn-sm', 'fechar ×');
    close.addEventListener('click', () => { EV.open = null; EV.status = ''; evRender(); });
    head.appendChild(close);
    card.appendChild(head);

    const calRow = el('div', 'row wrap ev-meta');
    calRow.appendChild(evChip(ev.date + ' ' + ev.time + ' · ' + (ev.duration_min || 0) + 'min', 'neon'));
    if (ev.local) calRow.appendChild(evChip(ev.local, 'cyan'));
    const cst = (ev.calendar || {}).status || 'pendente';
    calRow.appendChild(evChip(cst === 'ok' ? 'na agenda' : 'agenda ' + cst,
      cst === 'ok' ? 'moss' : 'pink'));
    card.appendChild(calRow);
    if (cst !== 'ok') {
      const link = el('button', 'btn-sm', 'lançar na agenda agora');
      link.addEventListener('click', async () => {
        try {
          const out = await evApi('/calendar', { id: ev.id });
          evSet(out.event);
          EV.status = out.warning ? '⚠️ ' + out.warning : '✓ lançado na agenda';
        } catch (e) { EV.status = '⚠️ ' + e.message; }
        evRender();
      });
      card.appendChild(link);
    }

    // ---------------------------------------------------------------- editar
    const edit = el('div', 'ev-form');
    const eT = evInput('text', ev.title, null);
    const eD = evInput('date', ev.date, null);
    const eH = evInput('time', ev.time, null);
    const eDur = evInput('number', ev.duration_min || 120, null, { min: 15, step: 15 });
    const eL = evInput('text', ev.local, null);
    edit.appendChild(evField('Título', eT, 'wide'));
    edit.appendChild(evField('Data', eD));
    edit.appendChild(evField('Hora', eH));
    edit.appendChild(evField('Duração (min)', eDur));
    edit.appendChild(evField('Local', eL, 'wide'));
    card.appendChild(edit);
    const actions = el('div', 'row wrap ev-actions');
    const saveBtn = el('button', 'btn-sm', 'salvar dados');
    saveBtn.addEventListener('click', async () => {
      try {
        const out = await evApi('/update', { id: ev.id, title: eT.value, date: eD.value,
          time: eH.value, duration_min: Number(eDur.value) || 120, local: eL.value });
        evSet(out.event);
        EV.status = '✓ dados salvos (agenda não muda sozinha — use “lançar na agenda”)';
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      evRender();
    });
    actions.appendChild(saveBtn);
    card.appendChild(actions);

    // ----------------------------------------------------------------- mídia
    const sec = el('h3', 'ev-sec', '🖼️ Mídia (fica no NAS)');
    card.appendChild(sec);
    const up = document.createElement('input');
    up.type = 'file';
    up.multiple = true;
    up.className = 'ev-file';
    up.addEventListener('change', async () => {
      const files = Array.prototype.slice.call(up.files || []);
      if (!files.length) return;
      EV.status = 'enviando ' + files.length + ' arquivo(s)…';
      evRender();
      try {
        for (const f of files) {
          if (f.size > 60 * 1024 * 1024) { EV.status = '⚠️ ' + f.name + ' passa de 60 MB'; continue; }
          const dataUrl = await new Promise((res, rej) => {
            const r = new FileReader();
            r.onload = () => res(r.result);
            r.onerror = () => rej(new Error('falha lendo ' + f.name));
            r.readAsDataURL(f);
          });
          const out = await evApi('/media', { id: ev.id, filename: f.name, data: dataUrl });
          evSet(out.event);
        }
        EV.status = '✓ mídia salva no NAS';
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      evRender();
    });
    card.appendChild(up);

    const grid = el('div', 'ev-thumbs');
    (ev.media || []).forEach((m) => {
      const box = el('div', 'ev-thumb');
      const url = evMediaUrl(ev, m.filename);
      if (m.kind === 'image') {
        const img = document.createElement('img');
        img.src = url; img.alt = m.filename;
        box.appendChild(img);
      } else if (m.kind === 'video') {
        const v = document.createElement('video');
        v.src = url; v.controls = true; v.preload = 'metadata';
        box.appendChild(v);
      } else if (m.kind === 'audio') {
        const au = document.createElement('audio');
        au.src = url; au.controls = true;
        box.appendChild(au);
      } else {
        box.appendChild(el('div', 'ev-fileicon', '📄'));
      }
      const bar = el('div', 'ev-thumbbar');
      bar.appendChild(el('span', 'tiny dim', esc(m.filename)));
      const del = el('button', 'btn-x', '×');
      del.title = 'remover';
      del.addEventListener('click', async () => {
        try {
          const out = await evApi('/media/delete', { id: ev.id, filename: m.filename });
          evSet(out.event);
          EV.status = '✓ mídia removida';
        } catch (e) { EV.status = '⚠️ ' + e.message; }
        evRender();
      });
      bar.appendChild(del);
      box.appendChild(bar);
      grid.appendChild(box);
    });
    if (!(ev.media || []).length) grid.appendChild(el('div', 'empty', 'Sem mídia ainda.'));
    card.appendChild(grid);

    // ------------------------------------------------------------- post site
    card.appendChild(el('h3', 'ev-sec', '🚀 Post no site (anabastos.me/dj)'));
    const site = ev.site || {};
    const sf = el('div', 'ev-form');
    const sT = evInput('text', site.title || ev.title, null);
    const sD = evInput('text', site.date_text || '', 'ex.: 22 de Novembro, 2026');
    const sG = evInput('text', (site.genero || []).join(', '), 'ex.: Hardcore, Hardbass');
    const sL = evInput('text', site.local || ev.local || '', null);
    sf.appendChild(evField('Título no site', sT, 'wide'));
    sf.appendChild(evField('Data escrita', sD));
    sf.appendChild(evField('Gêneros (vírgula)', sG));
    sf.appendChild(evField('Local no site', sL));

    const imgs = (ev.media || []).filter((m) => m.kind === 'image');
    const sel = document.createElement('select');
    const none = document.createElement('option');
    none.value = ''; none.textContent = 'sem capa';
    sel.appendChild(none);
    imgs.forEach((m) => {
      const o = document.createElement('option');
      o.value = m.filename; o.textContent = m.filename;
      if ((site.image || '') === m.filename) o.selected = true;
      sel.appendChild(o);
    });
    sf.appendChild(evField('Imagem de capa', sel, 'wide'));
    const sI = evInput('text', site.instagram || '', 'https://instagram.com/p/…');
    const sY = evInput('text', site.youtube || '', 'https://youtu.be/…');
    const sS = evInput('text', site.soundcloud || '', 'https://soundcloud.com/djrambda/…');
    sf.appendChild(evField('Instagram', sI, 'wide'));
    sf.appendChild(evField('YouTube', sY, 'wide'));
    sf.appendChild(evField('SoundCloud', sS, 'wide'));
    card.appendChild(sf);

    const chipsRow = el('div', 'row wrap ev-chips');
    chipsRow.appendChild(el('span', 'field-label', 'conteúdo'));
    EV.tags.forEach((tag) => {
      const c = el('button', 'chip toggle' + (EV.chips[tag] ? ' on' : ''), esc(tag));
      c.type = 'button';
      c.addEventListener('click', () => {
        EV.chips[tag] = !EV.chips[tag];
        c.classList.toggle('on', EV.chips[tag]);
      });
      chipsRow.appendChild(c);
    });
    card.appendChild(chipsRow);

    function collectSite() {
      return {
        title: sT.value, date_text: sD.value, local: sL.value, genero: sG.value,
        content: EV.tags.filter((t) => EV.chips[t]), image: sel.value,
        instagram: sI.value, youtube: sY.value, soundcloud: sS.value,
      };
    }

    const pubRow = el('div', 'row wrap ev-actions');
    const saveSite = el('button', 'btn-sm', 'salvar parâmetros');
    saveSite.addEventListener('click', async () => {
      try {
        const out = await evApi('/update', { id: ev.id, site: collectSite() });
        evSet(out.event);
        EV.status = '✓ parâmetros salvos';
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      evRender();
    });
    const pub = el('button', 'btn-neon', EV.busy === 'publish' ? 'publicando…' : 'Publicar no site (PR)');
    pub.disabled = EV.busy === 'publish';
    pub.addEventListener('click', async () => {
      if (EV.busy) return;
      EV.busy = 'publish';
      EV.status = 'montando o PR…';
      try {
        await evApi('/update', { id: ev.id, site: collectSite() });
        const out = await evApi('/publish', { id: ev.id });
        evSet(out.event);
        const p = out.event.publish || {};
        EV.status = '✓ PR ' + (p.number ? '#' + p.number : '') +
          (p.action === 'atualizado' ? ' atualizado — ' : ' criado — ') + (p.pr || '');
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      EV.busy = '';
      evRender();
    });
    pubRow.appendChild(saveSite);
    pubRow.appendChild(pub);
    card.appendChild(pubRow);

    if (ev.publish && ev.publish.pr) {
      const p = ev.publish;
      const line = el('div', 'small');
      line.innerHTML = 'PR: <a href="' + esc(p.pr) + '" target="_blank" rel="noreferrer">' +
        esc(p.pr) + '</a> · ' + esc(p.action || '') + ' · ' + (p.files || 0) + ' arquivo(s)' +
        ((p.skipped || []).length ? ' · fora do PR (>20 MB): ' + esc(p.skipped.join(', ')) : '');
      card.appendChild(line);
    }

    // -------------------------------------------------------------- caderno
    card.appendChild(el('h3', 'ev-sec', '🧠 Caderno — conceito, músicas, ideias'));
    const ta = document.createElement('textarea');
    ta.className = 'ev-notes';
    ta.rows = 8;
    ta.placeholder = 'Pensa aqui: conceito do set, músicas que quer testar, ideia de flyer…';
    ta.value = ev.notes || '';
    card.appendChild(ta);
    const nStatus = el('div', 'tiny dim', 'salva sozinho');
    nStatus.id = 'evNotesStatus';
    card.appendChild(nStatus);
    let timer = null;
    ta.addEventListener('input', () => {
      EV.notesDirty = true;
      nStatus.textContent = 'escrevendo…';
      clearTimeout(timer);
      timer = setTimeout(async () => {
        try {
          await evApi('/notes', { id: ev.id, text: ta.value });
          ev.notes = ta.value;
          EV.notesDirty = false;
          const s = $('#evNotesStatus');
          if (s) s.textContent = 'salvo ' + new Date().toLocaleTimeString('pt-BR').slice(0, 5);
        } catch (e) {
          const s = $('#evNotesStatus');
          if (s) s.textContent = '⚠️ ' + e.message;
        }
      }, 1000);
    });

    // ----------------------------------------------------------- referências
    card.appendChild(el('h3', 'ev-sec', '🎧 Referências — Tidal, playlists, faixas'));
    const refs = (ev.refs || []).slice();
    const rBox = el('div', 'list');
    refs.forEach((r, i) => {
      const row = el('div', 'item ev-ref');
      const main2 = el('div', 'what');
      const title = (r.title || '(sem título)') + (r.artist ? ' — ' + r.artist : '');
      main2.appendChild(el('b', '', esc(title)));
      const meta2 = [EV_PLAT[r.platform] || EV_PLAT.link];
      if (r.note) meta2.push(r.note);
      main2.appendChild(el('div', 'meta', esc(meta2.join(' · '))));
      row.appendChild(main2);
      if (r.url) {
        const a = el('a', 'chip neon', 'abrir ↗');
        a.href = r.url; a.target = '_blank'; a.rel = 'noreferrer';
        row.appendChild(a);
      }
      const del = el('button', 'btn-x', '×');
      del.addEventListener('click', async () => {
        const next = refs.filter((x, j) => j !== i);
        try {
          const out = await evApi('/refs', { id: ev.id, refs: next });
          ev.refs = out.refs;
          EV.status = '✓ referência removida';
        } catch (e) { EV.status = '⚠️ ' + e.message; }
        evRender();
      });
      row.appendChild(del);
      rBox.appendChild(row);
    });
    if (!refs.length) rBox.appendChild(el('div', 'empty', 'Nenhuma referência ainda.'));
    card.appendChild(rBox);

    const rf = el('div', 'ev-form');
    const rT = evInput('text', '', 'faixa / playlist');
    const rA = evInput('text', '', 'artista');
    const rU = evInput('text', '', 'https://tidal.com/playlist/…');
    const rN = evInput('text', '', 'o que essa referência tem a ver');
    rf.appendChild(evField('Título', rT));
    rf.appendChild(evField('Artista', rA));
    rf.appendChild(evField('Link', rU, 'wide'));
    rf.appendChild(evField('Nota', rN, 'wide'));
    card.appendChild(rf);
    const addRef = el('button', 'btn-sm', '+ adicionar referência');
    addRef.addEventListener('click', async () => {
      if (!rT.value.trim() && !rU.value.trim()) return;
      const next = refs.concat([{ title: rT.value.trim(), artist: rA.value.trim(),
        url: rU.value.trim(), note: rN.value.trim() }]);
      try {
        const out = await evApi('/refs', { id: ev.id, refs: next });
        EV.open.refs = out.refs;
        EV.status = '✓ referência salva';
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      evRender();
    });
    card.appendChild(addRef);

    // ---------------------------------------------------------------- apagar
    const danger = el('div', 'row wrap ev-actions ev-danger');
    const delEv = el('button', 'btn-sm danger', 'apagar evento');
    delEv.addEventListener('click', async () => {
      if (!window.confirm('Apagar "' + ev.title + '"? (vai pra lixeira do QG)')) return;
      try {
        await evApi('/delete', { id: ev.id });
        EV.open = null;
        EV.status = '✓ evento apagado';
        await evLoad();
      } catch (e) { EV.status = '⚠️ ' + e.message; }
      evRender();
    });
    danger.appendChild(delEv);
    card.appendChild(danger);
    return card;
  }

  // -------------------------------------------------------------- Tabs/Sheets
  const SH = { entries: [], tags: {}, cats: ['instrumento', 'dificuldade', 'outras'],
               sel: {}, pending: [], edit: '', draft: { title: '', artist: '', url: '',
               note: '', pdf: '', pdfName: '' }, q: '', status: '',
               loaded: false, loading: false, mounted: false, busy: false };

  function shNorm(s) {
    return String(s == null ? '' : s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  async function shApi(path, payload) {
    const opts = payload === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    };
    const res = await fetch(API + '/sheets' + path, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    return data;
  }

  function shTake(data) {
    if (!data) return;
    if (data.entries) SH.entries = data.entries;
    if (data.tags) SH.tags = data.tags;
    if (data.categorias) SH.cats = data.categorias;
  }

  async function shLoad() { shTake(await shApi('')); }

  function shRender() {
    if (!musicSubOn('tabs')) return;
    FORCE_RENDER = true;
    render();
  }

  function shSelected() {
    const out = [];
    SH.cats.forEach((c) => { (SH.sel[c] || []).forEach((t) => out.push(shNorm(t))); });
    return out;
  }

  function shMatches(entry) {
    // OU dentro da categoria, E entre categorias
    for (const cat of SH.cats) {
      const picked = (SH.sel[cat] || []).map(shNorm);
      if (!picked.length) continue;
      const mine = (entry.tags || []).map(shNorm);
      if (!picked.some((t) => mine.indexOf(t) >= 0)) return false;
    }
    if (SH.q) {
      const hay = shNorm([entry.title, entry.artist, entry.note, (entry.tags || []).join(' ')].join(' '));
      if (hay.indexOf(shNorm(SH.q)) < 0) return false;
    }
    return true;
  }

  function renderTabs(main) {
    SH.mounted = true;
    if (!SH.loaded && !SH.loading) {
      SH.loading = true;
      shLoad().then(() => { SH.loaded = true; SH.loading = false; shRender(); })
        .catch((e) => {
          SH.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!SH.loaded) {
      main.appendChild(el('div', 'card',
        '<div class="skel" style="width:40%"></div><div class="skel" style="width:70%"></div>'));
      return;
    }
    if (SH.status) main.appendChild(el('div', 'banner ok', esc(SH.status)));
    main.appendChild(shFilterCard());
    main.appendChild(shNewCard());
    main.appendChild(shListCard());
  }

  function shFilterCard() {
    const card = el('div', 'card');
    const top = el('div', 'row spread wrap');
    top.appendChild(el('h3', '', '🔎 Filtros'));
    const has = shSelected().length > 0 || SH.q;
    if (has) {
      const clear = el('button', 'btn-sm', 'limpar');
      clear.addEventListener('click', () => {
        SH.sel = {}; SH.q = ''; SH.status = ''; shRender();
      });
      top.appendChild(clear);
    }
    card.appendChild(top);

    SH.cats.forEach((cat) => {
      const row = el('div', 'sh-tagrow');
      row.appendChild(el('span', 'field-label', cat));
      const chips = el('div', 'row wrap ev-chips');
      (SH.tags[cat] || []).forEach((tag) => {
        const on = (SH.sel[cat] || []).some((t) => shNorm(t) === shNorm(tag));
        const c = el('button', 'chip toggle' + (on ? ' on' : ''), esc(tag));
        c.type = 'button';
        c.addEventListener('click', () => {
          SH.sel[cat] = SH.sel[cat] || [];
          const k = shNorm(tag);
          if (on) SH.sel[cat] = SH.sel[cat].filter((t) => shNorm(t) !== k);
          else SH.sel[cat].push(tag);
          SH.status = '';
          shRender();
        });
        chips.appendChild(c);
      });
      if (!(SH.tags[cat] || []).length) chips.appendChild(el('span', 'tiny dim', 'sem tags ainda'));
      row.appendChild(chips);
      card.appendChild(row);
    });

    const search = evInput('text', SH.q, 'buscar por título, artista, nota…');
    search.className = 'sh-search';
    search.addEventListener('input', () => { SH.q = search.value; shRenderListOnly(); });
    card.appendChild(evField('Busca', search, 'wide'));
    return card;
  }

  function shRenderListOnly() {
    const box = $('#shList');
    if (!box) return;
    box.innerHTML = '';
    const list = SH.entries.filter(shMatches);
    if (!list.length) box.appendChild(el('div', 'empty', 'Nada com esses filtros.'));
    list.forEach((entry) => box.appendChild(shRow(entry)));
    const count = $('#shCount');
    if (count) count.textContent = list.length + ' de ' + SH.entries.length;
  }

  function shTogglePending(tag) {
    const k = shNorm(tag);
    if (SH.pending.some((t) => shNorm(t) === k)) SH.pending = SH.pending.filter((t) => shNorm(t) !== k);
    else SH.pending.push(tag);
  }

  function shNewCard() {
    const card = el('div', 'card');
    card.appendChild(el('h3', '', '➕ Nova tab / sheet'));
    const form = el('div', 'ev-form');
    const t = evInput('text', SH.draft.title, 'ex.: Creep');
    const a = evInput('text', SH.draft.artist, 'ex.: Radiohead');
    const u = evInput('text', SH.draft.url, 'https://… (cifra, songsterr, ultimate guitar)');
    const n = evInput('text', SH.draft.note, 'ex.: afinação meio tom abaixo');
    t.addEventListener('input', () => { SH.draft.title = t.value; });
    a.addEventListener('input', () => { SH.draft.artist = a.value; });
    u.addEventListener('input', () => { SH.draft.url = u.value; });
    n.addEventListener('input', () => { SH.draft.note = n.value; });
    form.appendChild(evField('Título', t));
    form.appendChild(evField('Artista', a));
    form.appendChild(evField('Link', u, 'wide'));
    form.appendChild(evField('Nota', n, 'wide'));
    card.appendChild(form);

    const pdfRow = el('div', 'row wrap');
    const file = document.createElement('input');
    file.type = 'file';
    file.accept = 'application/pdf,.pdf';
    file.className = 'ev-file';
    file.addEventListener('change', () => {
      const f = (file.files || [])[0];
      if (!f) { SH.draft.pdf = ''; SH.draft.pdfName = ''; return; }
      if (f.size > 60 * 1024 * 1024) { SH.status = '⚠️ PDF passa de 60 MB'; shRender(); return; }
      const r = new FileReader();
      r.onload = () => {
        SH.draft.pdf = r.result;
        SH.draft.pdfName = f.name;
        SH.status = '📄 ' + f.name + ' pronto pra anexar';
        shRender();
      };
      r.readAsDataURL(f);
    });
    pdfRow.appendChild(evField('ou anexar PDF', file, 'wide'));
    card.appendChild(pdfRow);
    if (SH.draft.pdfName) {
      card.appendChild(el('div', 'tiny', '📄 ' + esc(SH.draft.pdfName) +
        ' <a href="#" id="shDropPdf">remover</a>'));
      setTimeout(() => {
        const drop = $('#shDropPdf');
        if (drop) drop.addEventListener('click', (e) => {
          e.preventDefault();
          SH.draft.pdf = ''; SH.draft.pdfName = ''; shRender();
        });
      }, 0);
    }

    const tagRow = el('div', 'row wrap ev-chips');
    tagRow.appendChild(el('span', 'field-label', 'tags'));
    SH.cats.forEach((cat) => {
      (SH.tags[cat] || []).forEach((tag) => {
        const on = SH.pending.some((x) => shNorm(x) === shNorm(tag));
        const c = el('button', 'chip toggle' + (on ? ' on' : ''), esc(tag));
        c.type = 'button';
        c.addEventListener('click', () => { shTogglePending(tag); shRender(); });
        tagRow.appendChild(c);
      });
    });
    card.appendChild(tagRow);

    const addRow = el('div', 'row wrap ev-actions');
    const nt = evInput('text', '', 'nova tag');
    nt.className = 'sh-newtag';
    const ncat = document.createElement('select');
    ['outras', 'instrumento', 'dificuldade'].forEach((cat) => {
      const o = document.createElement('option');
      o.value = cat; o.textContent = cat;
      ncat.appendChild(o);
    });
    const addTag = el('button', 'btn-sm', '+ criar tag');
    addTag.addEventListener('click', async () => {
      if (!nt.value.trim()) return;
      try {
        const out = await shApi('/tag', { tag: nt.value.trim(), categoria: ncat.value });
        shTake(out);
        shTogglePending(out.tag);
        SH.status = '✓ tag "' + out.tag + '" criada';
      } catch (e) { SH.status = '⚠️ ' + e.message; }
      shRender();
    });
    addRow.appendChild(nt);
    addRow.appendChild(ncat);
    addRow.appendChild(addTag);
    card.appendChild(addRow);

    const submit = el('div', 'row wrap ev-actions');
    const btn = el('button', 'btn-neon', SH.busy ? 'salvando…' : 'Adicionar');
    btn.disabled = SH.busy;
    btn.addEventListener('click', async () => {
      if (SH.busy) return;
      if (!SH.draft.title.trim()) { SH.status = '⚠️ falta o título'; shRender(); return; }
      if (!SH.draft.url.trim() && !SH.draft.pdf) { SH.status = '⚠️ manda um link ou um PDF'; shRender(); return; }
      SH.busy = true;
      try {
        const out = await shApi('/create', {
          title: SH.draft.title.trim(), artist: SH.draft.artist.trim(),
          url: SH.draft.url.trim(), note: SH.draft.note.trim(),
          tags: SH.pending, data: SH.draft.pdf, filename: SH.draft.pdfName,
        });
        shTake(out);
        SH.draft = { title: '', artist: '', url: '', note: '', pdf: '', pdfName: '' };
        SH.pending = [];
        SH.status = '✓ adicionado';
      } catch (e) { SH.status = '⚠️ ' + e.message; }
      SH.busy = false;
      shRender();
    });
    submit.appendChild(btn);
    submit.appendChild(el('span', 'tiny dim', 'link ou PDF · tags opcionais'));
    card.appendChild(submit);
    return card;
  }

  function shRow(entry) {
    const wrap = el('div', 'item sh-item');
    const what = el('div', 'what');
    const title = (entry.title || '') + (entry.artist ? ' — ' + entry.artist : '');
    what.appendChild(el('b', '', esc(title)));
    const meta = [];
    if (entry.kind === 'pdf') meta.push('📄 PDF no NAS');
    if (entry.url) meta.push(entry.kind === 'pdf' ? '🔗 fonte' : '🔗 link');
    if (entry.note) meta.push(entry.note);
    what.appendChild(el('div', 'meta', esc(meta.join(' · '))));
    if ((entry.tags || []).length) {
      const trow = el('div', 'row wrap sh-tags');
      entry.tags.forEach((tag) => trow.appendChild(evChip(tag, 'moss')));
      what.appendChild(trow);
    }
    wrap.appendChild(what);

    const actions = el('div', 'row wrap sh-actions');
    if (entry.kind === 'pdf' || entry.file) {
      const p = el('a', 'btn-sm', 'abrir PDF');
      p.href = BASE + '/api/sheets/pdf/' + encodeURIComponent(entry.id) +
        (QG_TOKEN ? '?t=' + encodeURIComponent(QG_TOKEN) : '');
      p.target = '_blank'; p.rel = 'noreferrer';
      actions.appendChild(p);
    }
    if (entry.url) {
      const l = el('a', 'btn-sm', 'abrir link');
      l.href = entry.url; l.target = '_blank'; l.rel = 'noreferrer';
      actions.appendChild(l);
    }
    const ed = el('button', 'btn-sm', SH.edit === entry.id ? 'fechar' : 'editar');
    ed.addEventListener('click', () => { SH.edit = SH.edit === entry.id ? '' : entry.id; shRender(); });
    actions.appendChild(ed);
    const del = el('button', 'btn-x', '×');
    del.title = 'apagar';
    del.addEventListener('click', async () => {
      if (!(await askConfirm('Apagar', 'Apagar "' + entry.title + '" da lista?', 'apagar'))) return;
      try {
        const out = await shApi('/delete', { id: entry.id });
        shTake(out);
        SH.status = '✓ apagado';
      } catch (e) { SH.status = '⚠️ ' + e.message; }
      shRender();
    });
    actions.appendChild(del);
    wrap.appendChild(actions);

    if (SH.edit === entry.id) {
      const box = el('div', 'sh-edit');
      const f = el('div', 'ev-form');
      const t = evInput('text', entry.title, null);
      const a = evInput('text', entry.artist, null);
      const u = evInput('text', entry.url, null);
      const n = evInput('text', entry.note, null);
      f.appendChild(evField('Título', t));
      f.appendChild(evField('Artista', a));
      f.appendChild(evField('Link', u, 'wide'));
      f.appendChild(evField('Nota', n, 'wide'));
      box.appendChild(f);

      const tags = (entry.tags || []).slice();
      const row = el('div', 'row wrap ev-chips');
      row.appendChild(el('span', 'field-label', 'tags'));
      SH.cats.forEach((cat) => {
        (SH.tags[cat] || []).forEach((tag) => {
          const on = tags.some((x) => shNorm(x) === shNorm(tag));
          const c = el('button', 'chip toggle' + (on ? ' on' : ''), esc(tag));
          c.type = 'button';
          c.addEventListener('click', async () => {
            const k = shNorm(tag);
            const next = on ? tags.filter((x) => shNorm(x) !== k) : tags.concat([tag]);
            try {
              const out = await shApi('/update', { id: entry.id, tags: next });
              shTake(out); SH.status = '✓ tags salvas';
            } catch (e) { SH.status = '⚠️ ' + e.message; }
            shRender();
          });
          row.appendChild(c);
        });
      });
      box.appendChild(row);

      const save = el('button', 'btn-sm', 'salvar');
      save.addEventListener('click', async () => {
        try {
          const out = await shApi('/update', { id: entry.id, title: t.value,
            artist: a.value, url: u.value, note: n.value });
          shTake(out); SH.status = '✓ salvo'; SH.edit = '';
        } catch (e) { SH.status = '⚠️ ' + e.message; }
        shRender();
      });
      box.appendChild(save);
      wrap.appendChild(box);
    }
    return wrap;
  }

  function shListCard() {
    const card = el('div', 'card');
    const top = el('div', 'row spread wrap');
    top.appendChild(el('h3', '', '🎸 Tabs e sheets'));
    const count = el('span', 'tiny dim');
    count.id = 'shCount';
    top.appendChild(count);
    card.appendChild(top);

    const box = el('div', 'list');
    box.id = 'shList';
    const list = SH.entries.filter(shMatches);
    if (!list.length) {
      box.appendChild(el('div', 'empty', SH.entries.length
        ? 'Nada com esses filtros.' : 'Nada cadastrado ainda.'));
    }
    list.forEach((entry) => box.appendChild(shRow(entry)));
    count.textContent = list.length + ' de ' + SH.entries.length;
    card.appendChild(box);
    return card;
  }

  // ---------------------------------------------------------------- Roteiros
  const WR = { projects: [], kinds: [], open: null, model: '',
               draft: { name: '', kind: 'roteiro de vídeo', tone: '', audience: '', brief: '' },
               msg: '', loaded: false, loading: false, mounted: false,
               status: '', busy: false, editScript: false,
               briefEdit: false, dp: {}, refUrl: '', refLabel: '' };

  function wMd(text) {
    if (!text) return '';
    const lines = esc(text).split('\n');
    let out = [];
    let inList = false;
    const closeList = () => { if (inList) { out.push('</ul>'); inList = false; } };
    for (const raw of lines) {
      const line = raw.replace(/\s+$/, '');
      if (!line.trim()) { closeList(); continue; }
      if (/^[━─—-]{3,}$/.test(line.trim())) { closeList(); out.push('<hr>'); continue; }
      const h = line.match(/^(#{1,6})\s+(.*)$/);
      if (h) {
        closeList();
        const lvl = Math.min(4, h[1].length + 1);   // # -> h2, ## -> h3, ### -> h4
        out.push('<h' + lvl + '>' + inline(h[2]) + '</h' + lvl + '>');
        continue;
      }
      const quote = line.match(/^&gt;\s?(.*)$/);
      if (quote) { closeList(); out.push('<blockquote>' + inline(quote[1]) + '</blockquote>'); continue; }
      const m = line.match(/^\s*[•\-*]\s+(.*)$/);
      if (m) {
        if (!inList) { out.push('<ul>'); inList = true; }
        out.push('<li>' + inline(m[1]) + '</li>');
        continue;
      }
      closeList();
      out.push('<p>' + inline(line) + '</p>');
    }
    closeList();
    return out.join('');
  }

  async function wrApi(path, payload) {
    const opts = payload === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    };
    const res = await fetch(API + '/writer' + path, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    return data;
  }

  async function wrLoad() {
    const data = await wrApi('');
    WR.projects = data.projects || [];
    WR.kinds = data.kinds || [];
    WR.model = data.model || '';
  }

  function wrRender() {
    if (TAB !== 'roteiros') return;
    const main = $('#main');
    main.innerHTML = '';
    renderWriter(main);
    if (WR.open) {
      const box = $('#wrChat');
      if (box) box.scrollTop = box.scrollHeight;
    }
  }

  function renderWriter(main) {
    WR.mounted = true;
    if (!WR.loaded && !WR.loading) {
      WR.loading = true;
      wrLoad().then(() => { WR.loaded = true; WR.loading = false; wrRender(); })
        .catch((e) => {
          WR.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!WR.loaded) {
      main.appendChild(el('div', 'card',
        '<div class="skel" style="width:36%"></div><div class="skel" style="width:64%"></div>'));
      return;
    }
    if (WR.status) main.appendChild(el('div', 'banner ok', esc(WR.status)));

    if (WR.open) return wrProject(main);

    const newCard = el('div', 'card');
    newCard.appendChild(el('h3', '', '✍️ Novo projeto'));
    const f = el('div', 'ev-form');
    const n = evInput('text', WR.draft.name, 'ex.: Roteiro vídeo Sirikutico');
    const k = document.createElement('select');
    WR.kinds.forEach((kind) => {
      const o = document.createElement('option');
      o.value = kind; o.textContent = kind;
      if (WR.draft.kind === kind) o.selected = true;
      k.appendChild(o);
    });
    const tone = evInput('text', WR.draft.tone, 'ex.: cru, direto, sem hype');
    const aud = evInput('text', WR.draft.audience, 'ex.: público de dnb/hardcore em SP');
    const brief = document.createElement('textarea');
    brief.rows = 3;
    brief.value = WR.draft.brief || '';
    brief.placeholder = 'o que é, pra quem, o que não pode faltar';
    n.addEventListener('input', () => { WR.draft.name = n.value; });
    k.addEventListener('change', () => { WR.draft.kind = k.value; });
    tone.addEventListener('input', () => { WR.draft.tone = tone.value; });
    aud.addEventListener('input', () => { WR.draft.audience = aud.value; });
    brief.addEventListener('input', () => { WR.draft.brief = brief.value; });
    f.appendChild(evField('Nome', n));
    f.appendChild(evField('Tipo', k));
    f.appendChild(evField('Tom', tone));
    f.appendChild(evField('Público', aud));
    f.appendChild(evField('Briefing', brief, 'wide'));
    newCard.appendChild(f);
    const btn = el('button', 'btn-neon', 'Criar projeto');
    btn.addEventListener('click', async () => {
      if (!WR.draft.name.trim()) { WR.status = '⚠️ falta o nome'; wrRender(); return; }
      try {
        const out = await wrApi('/create', WR.draft);
        WR.projects = out.projects || WR.projects;
        WR.open = out.project;
        WR.draft = { name: '', kind: 'roteiro de vídeo', tone: '', audience: '', brief: '' };
        WR.status = '✓ projeto criado — manda a primeira informação no chat';
      } catch (e) { WR.status = '⚠️ ' + e.message; }
      wrRender();
    });
    const row = el('div', 'row wrap ev-actions');
    row.appendChild(btn);
    row.appendChild(el('span', 'tiny dim', 'modelo: ' + esc(WR.model || '—')));
    newCard.appendChild(row);
    main.appendChild(newCard);

    const listCard = el('div', 'card');
    listCard.appendChild(el('h3', '', '📚 Projetos (' + WR.projects.length + ')'));
    if (!WR.projects.length) {
      listCard.appendChild(el('div', 'empty', 'Nenhum projeto ainda.'));
    }
    const box = el('div', 'list');
    WR.projects.forEach((p) => {
      const item = el('div', 'item ev-item');
      const what = el('div', 'what');
      what.appendChild(el('b', '', esc(p.name)));
      what.appendChild(el('div', 'meta', esc((p.kind || '') +
        ' · ' + (p.messages || 0) + ' mensagens · ' + (p.script_chars || 0) + ' chars de roteiro')));
      item.appendChild(what);
      item.appendChild(el('span', 'tiny dim', '›'));
      item.addEventListener('click', async () => {
        try {
          const out = await wrApi('/' + p.id);
          WR.open = out.project;
          WR.status = '';
        } catch (e) { WR.status = '⚠️ ' + e.message; }
        wrRender();
      });
      box.appendChild(item);
    });
    listCard.appendChild(box);
    main.appendChild(listCard);
  }

  function wrProject(main) {
    const p = WR.open;
    const card = el('div', 'card');
    const top = el('div', 'row spread wrap');
    top.appendChild(el('h3', '', '✍️ ' + esc(p.name)));
    const close = el('button', 'btn-sm', 'fechar ×');
    close.addEventListener('click', () => { WR.open = null; WR.status = ''; WR.editScript = false; WR.briefEdit = false; WR.dp = {}; WR.refUrl = ''; WR.refLabel = ''; wrRender(); });
    top.appendChild(close);
    card.appendChild(top);

    const chips = el('div', 'row wrap ev-meta');
    chips.appendChild(evChip(p.kind || 'projeto', 'neon'));
    if (p.audience) chips.appendChild(evChip(p.audience, 'cyan'));
    if (p.tone) chips.appendChild(evChip(p.tone, 'orchid'));
    chips.appendChild(evChip((p.messages || []).length + ' mensagens', 'moss'));
    card.appendChild(chips);

    // -------------------------------------------------- briefing (visível e editável)
    if (!WR.dp || WR.dp.id !== p.id) {
      WR.dp = { id: p.id, kind: p.kind || '', tone: p.tone || '',
                audience: p.audience || '', brief: p.brief || '' };
      WR.briefEdit = false;
    }
    const bBox = el('div', 'wr-brief');
    const bHead = el('div', 'row spread wrap');
    bHead.appendChild(el('div', 'field-label', 'briefing'));
    const bBtn = el('button', 'btn-sm', WR.briefEdit ? 'fechar' : 'editar');
    bBtn.addEventListener('click', () => { WR.briefEdit = !WR.briefEdit; wrRender(); });
    bHead.appendChild(bBtn);
    bBox.appendChild(bHead);
    if (WR.briefEdit) {
      const bf = el('div', 'ev-form');
      const d = WR.dp;
      const kk = document.createElement('select');
      (WR.kinds.length ? WR.kinds : [p.kind || 'roteiro de vídeo']).forEach((kind) => {
        const o = document.createElement('option');
        o.value = kind; o.textContent = kind;
        if (d.kind === kind) o.selected = true;
        kk.appendChild(o);
      });
      const kt = evInput('text', d.tone, 'ex.: cru, direto, sem hype');
      const ka = evInput('text', d.audience, 'ex.: público de dnb/hardcore em SP');
      const kb = document.createElement('textarea');
      kb.rows = 3; kb.value = d.brief || '';
      kb.placeholder = 'o que é, pra quem, o que não pode faltar';
      kk.addEventListener('change', () => { d.kind = kk.value; });
      kt.addEventListener('input', () => { d.tone = kt.value; });
      ka.addEventListener('input', () => { d.audience = ka.value; });
      kb.addEventListener('input', () => { d.brief = kb.value; });
      bf.appendChild(evField('Tipo', kk));
      bf.appendChild(evField('Tom', kt));
      bf.appendChild(evField('Público', ka));
      bf.appendChild(evField('Briefing', kb, 'wide'));
      bBox.appendChild(bf);
      const bSave = el('button', 'btn-neon', 'salvar briefing');
      bSave.addEventListener('click', async () => {
        try {
          const out = await wrApi('/update', { id: p.id, kind: d.kind, tone: d.tone,
                                               audience: d.audience, brief: d.brief });
          WR.open = out.project;
          WR.status = '✓ briefing salvo';
          WR.briefEdit = false;
        } catch (e) { WR.status = '⚠️ ' + e.message; }
        wrRender();
      });
      bBox.appendChild(bSave);
    } else {
      const linhas = [];
      if (p.kind) linhas.push(['Tipo', p.kind]);
      if (p.tone) linhas.push(['Tom', p.tone]);
      if (p.audience) linhas.push(['Público', p.audience]);
      if (p.brief) linhas.push(['Brief', p.brief]);
      if (linhas.length) {
        const dl = el('div', 'wr-brief-list');
        linhas.forEach(([k, v]) => {
          const row = el('div', 'wr-brief-row');
          row.appendChild(el('span', 'wr-brief-k', esc(k)));
          row.appendChild(el('span', 'wr-brief-v', esc(v)));
          dl.appendChild(row);
        });
        bBox.appendChild(dl);
      } else {
        bBox.appendChild(el('div', 'tiny dim', 'sem briefing — clica em editar pra preencher'));
      }
    }
    card.appendChild(bBox);

    // -------------------------------------------------- referências (links)
    const rBox = el('div', 'wr-refs');
    const rHead = el('div', 'field-label', 'referências (links)');
    rBox.appendChild(rHead);
    const refs = p.refs || [];
    const rList = el('div', 'wr-ref-list');
    refs.forEach((r, i) => {
      const row = el('div', 'wr-ref-row');
      const a = document.createElement('a');
      a.href = r.url; a.target = '_blank'; a.rel = 'noopener';
      a.textContent = r.label ? r.label : r.url.replace(/^https?:\/\//, '');
      a.title = r.url;
      row.appendChild(a);
      const x = el('button', 'btn-sm', '×');
      x.title = 'remover referência';
      x.addEventListener('click', async () => {
        const novo = (WR.open.refs || []).filter((_, j) => j !== i);
        try {
          const out = await wrApi('/update', { id: p.id, refs: novo });
          WR.open = out.project;
          WR.status = '✓ referência removida';
        } catch (e) { WR.status = '⚠️ ' + e.message; }
        wrRender();
      });
      row.appendChild(x);
      rList.appendChild(row);
    });
    if (!refs.length) rList.appendChild(el('div', 'tiny dim', 'nenhuma referência ainda'));
    rBox.appendChild(rList);
    const rAdd = el('div', 'row wrap wr-ref-add');
    const rUrl = evInput('text', WR.refUrl, 'cola o link (vídeo, artigo, track…)');
    rUrl.className += ' wr-ref-input';
    const rLab = evInput('text', WR.refLabel, 'rótulo (opcional)');
    rUrl.addEventListener('input', () => { WR.refUrl = rUrl.value; });
    rLab.addEventListener('input', () => { WR.refLabel = rLab.value; });
    const rBtn = el('button', 'btn-sm', '+ adicionar');
    const addRef = async () => {
      const u = (rUrl.value || '').trim();
      if (!u) return;
      const novo = (WR.open.refs || []).concat([{ url: u, label: (rLab.value || '').trim() }]);
      try {
        const out = await wrApi('/update', { id: p.id, refs: novo });
        WR.open = out.project;
        WR.refUrl = ''; WR.refLabel = '';
        WR.status = '✓ referência adicionada';
      } catch (e) { WR.status = '⚠️ ' + e.message; }
      wrRender();
    };
    rBtn.addEventListener('click', addRef);
    rUrl.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); addRef(); } });
    rAdd.appendChild(rUrl); rAdd.appendChild(rLab); rAdd.appendChild(rBtn);
    rBox.appendChild(rAdd);
    card.appendChild(rBox);

    const grid = el('div', 'wr-grid');

    // ------------------------------------------------------------- chat
    const chatCol = el('div', 'wr-col');
    chatCol.appendChild(el('div', 'field-label', 'conversa'));
    const log = el('div', 'wr-log');
    log.id = 'wrChat';
    (p.messages || []).forEach((m) => {
      const bubble = el('div', 'wr-msg ' + (m.role === 'user' ? 'me' : 'it'));
      bubble.appendChild(el('div', 'wr-who', m.role === 'user' ? 'você' : 'roteirista'));
      const body = el('div', 'wr-text');
      body.textContent = m.content;
      bubble.appendChild(body);
      log.appendChild(bubble);
    });
    if (!(p.messages || []).length) {
      log.appendChild(el('div', 'empty', 'Joga a primeira informação aqui: o que é, pra quem, referência, correção.'));
    }
    chatCol.appendChild(log);

    const ta = document.createElement('textarea');
    ta.className = 'ev-notes wr-input';
    ta.rows = 3;
    ta.value = WR.msg || '';
    ta.placeholder = 'escreve aqui… (Ctrl+Enter envia)';
    ta.addEventListener('input', () => { WR.msg = ta.value; });
    const send = el('button', 'btn-neon', WR.busy ? 'escrevendo…' : 'Enviar');
    send.disabled = !!WR.busy;
    const doSend = async () => {
      if (WR.busy) return;
      const text = (ta.value || '').trim();
      if (!text) return;
      WR.busy = true;
      WR.msg = '';
      WR.status = '✍️ montando o roteiro…';
      wrRender();
      try {
        const out = await wrApi('/chat', { id: p.id, message: text });
        WR.open = out.project;
        WR.projects = out.projects || WR.projects;
        WR.status = '';
      } catch (e) {
        WR.msg = text;
        WR.status = '⚠️ ' + e.message + ' (a mensagem não foi enviada)';
      }
      WR.busy = false;
      wrRender();
    };
    send.addEventListener('click', doSend);
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); doSend(); }
    });
    const sendRow = el('div', 'row wrap ev-actions');
    sendRow.appendChild(send);
    sendRow.appendChild(el('span', 'tiny dim', 'o roteiro é reescrito inteiro a cada envio'));
    chatCol.appendChild(ta);
    chatCol.appendChild(sendRow);
    grid.appendChild(chatCol);

    // ----------------------------------------------------------- roteiro
    const scriptCol = el('div', 'wr-col');
    const sHead = el('div', 'row spread wrap');
    sHead.appendChild(el('div', 'field-label', 'roteiro'));
    const tools = el('div', 'row wrap');
    const copy = el('button', 'btn-sm', 'copiar');
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(p.script || '');
        WR.status = '✓ roteiro copiado';
      } catch (e) { WR.status = '⚠️ não deu pra copiar'; }
      wrRender();
    });
    const dl = el('button', 'btn-sm', 'baixar .md');
    dl.addEventListener('click', () => {
      const blob = new Blob([p.script || ''], { type: 'text/markdown;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = (p.id || 'roteiro') + '.md';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    });
    const edit = el('button', 'btn-sm', WR.editScript ? 'ver' : 'editar');
    edit.addEventListener('click', () => { WR.editScript = !WR.editScript; wrRender(); });
    tools.appendChild(copy); tools.appendChild(dl); tools.appendChild(edit);
    sHead.appendChild(tools);
    scriptCol.appendChild(sHead);

    if (WR.editScript) {
      const ed = document.createElement('textarea');
      ed.className = 'ev-notes wr-script-edit';
      ed.rows = 18;
      ed.value = p.script || '';
      scriptCol.appendChild(ed);
      const save = el('button', 'btn-neon', 'salvar roteiro');
      save.addEventListener('click', async () => {
        try {
          const out = await wrApi('/update', { id: p.id, script: ed.value });
          WR.open = out.project;
          WR.projects = out.projects || WR.projects;
          WR.status = '✓ roteiro salvo';
          WR.editScript = false;
        } catch (e) { WR.status = '⚠️ ' + e.message; }
        wrRender();
      });
      scriptCol.appendChild(save);
    } else if (p.script) {
      const doc = el('div', 'md wr-doc');
      doc.innerHTML = wMd(p.script);
      scriptCol.appendChild(doc);
    } else {
      scriptCol.appendChild(el('div', 'empty', 'O roteiro aparece aqui conforme você manda informação.'));
    }
    grid.appendChild(scriptCol);
    card.appendChild(grid);

    const danger = el('div', 'row wrap ev-actions ev-danger');
    const del = el('button', 'btn-sm danger', 'apagar projeto');
    del.addEventListener('click', async () => {
      if (!window.confirm('Apagar o projeto "' + p.name + '"?')) return;
      try {
        const out = await wrApi('/delete', { id: p.id });
        WR.projects = out.projects || [];
        WR.open = null;
        WR.status = '✓ projeto apagado';
      } catch (e) { WR.status = '⚠️ ' + e.message; }
      wrRender();
    });
    danger.appendChild(del);
    card.appendChild(danger);
    main.appendChild(card);
  }

  // -------------------------------------------------------- planetas (desenho)
  const PL_DECOR = {
    Lua: (u) => `<circle cx="28" cy="30" r="6" fill="#0b0d10" opacity=".16"/>
      <circle cx="45" cy="42" r="8" fill="#0b0d10" opacity=".13"/>
      <circle cx="34" cy="48" r="3.4" fill="#0b0d10" opacity=".18"/>`,
    Mercúrio: (u) => `<circle cx="30" cy="29" r="4" fill="#0b0d10" opacity=".22"/>
      <circle cx="44" cy="40" r="5.5" fill="#0b0d10" opacity=".16"/>
      <circle cx="32" cy="46" r="2.6" fill="#0b0d10" opacity=".24"/>`,
    Vênus: (u) => `<path d="M18 32 Q36 20 54 30" stroke="#fff" stroke-width="3" fill="none" opacity=".22"/>
      <path d="M20 44 Q36 34 52 42" stroke="#fff" stroke-width="2.4" fill="none" opacity=".16"/>`,
    Marte: (u) => `<ellipse cx="36" cy="17" rx="13" ry="5" fill="#fff" opacity=".35"/>
      <path d="M24 44 Q32 38 40 44 T54 46" stroke="#3a1207" stroke-width="4" fill="none" opacity=".25"/>
      <circle cx="46" cy="32" r="4" fill="#3a1207" opacity=".18"/>`,
    Júpiter: (u) => `<rect x="6" y="26" width="60" height="5" fill="#8a5124" opacity=".35"/>
      <rect x="6" y="36" width="60" height="4" fill="#fff0d0" opacity=".22"/>
      <rect x="6" y="44" width="60" height="6" fill="#8a5124" opacity=".28"/>
      <ellipse cx="47" cy="41" rx="7" ry="4" fill="#b03a2a" opacity=".55"/>`,
    Saturno: (u) => `<ellipse cx="36" cy="38" rx="33" ry="9" fill="none" stroke="#f0dcae"
      stroke-width="3.5" opacity=".75" transform="rotate(-16 36 36)"/>
      <ellipse cx="36" cy="38" rx="26" ry="6" fill="none" stroke="#8a7647"
      stroke-width="1.6" opacity=".5" transform="rotate(-16 36 36)"/>`,
    Urano: (u) => `<rect x="6" y="33" width="60" height="4" fill="#0e4f52" opacity=".2"/>`,
    Netuno: (u) => `<rect x="6" y="28" width="60" height="5" fill="#1b2a6b" opacity=".35"/>
      <ellipse cx="42" cy="42" rx="8" ry="5" fill="#1b2a6b" opacity=".4"/>`,
    Plutão: (u) => `<circle cx="28" cy="30" r="5" fill="#3a2450" opacity=".3"/>
      <circle cx="45" cy="44" r="6" fill="#3a2450" opacity=".25"/>`,
    Sol: (u) => `<circle cx="36" cy="36" r="24" fill="#fff3b0" opacity=".28"/>`,
  };

  function planetSvg(p) {
    const slug = 'pl-' + (p.name || '').toLowerCase().replace(/[^a-z]/g, '');
    const c = p.color || '#a3b0ad';
    const decor = (PL_DECOR[p.name] || (() => ''))(slug);
    return `<svg viewBox="0 0 72 72" width="72" height="72" role="img" aria-label="${esc(p.name || '')}">
      <defs>
        <radialGradient id="${slug}" cx="34%" cy="30%" r="78%">
          <stop offset="0%" stop-color="#ffffff" stop-opacity=".92"/>
          <stop offset="28%" stop-color="${c}"/>
          <stop offset="72%" stop-color="${c}"/>
          <stop offset="100%" stop-color="#000000" stop-opacity=".55"/>
        </radialGradient>
        <clipPath id="${slug}-c"><circle cx="36" cy="36" r="26"/></clipPath>
        <filter id="${slug}-g" x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="3.2" result="b"/>
          <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>
      <circle cx="36" cy="36" r="27" fill="${c}" opacity=".16"/>
      <g filter="url(#${slug}-g)">
        <circle cx="36" cy="36" r="26" fill="url(#${slug})"/>
        <g clip-path="url(#${slug}-c)">${decor}</g>
      </g>
    </svg>`;
  }

  function planetCard(p) {
    const card = el('div', 'pl-card');
    card.style.setProperty('--pl', p.color || 'var(--neon)');
    const orb = el('div', 'pl-orb');
    orb.innerHTML = planetSvg(p);
    card.appendChild(orb);

    const info = el('div', 'pl-info');
    const head = el('div', 'pl-head');
    head.innerHTML = `<span class="pl-glyph">${esc(p.glyph || '')}</span>
      <b>${esc(p.name || '')}</b>
      <span class="pl-pos">${esc(p.sign || '')} ${esc(p.deg_str || '')}</span>
      ${p.retro ? '<span class="chip pink rbadge">℞ retrógrado</span>' : ''}`;
    info.appendChild(head);
    info.appendChild(el('div', 'pl-mean', esc(p.meaning || '')));
    info.appendChild(el('div', 'pl-text', esc(p.text || '')));

    if ((p.all || []).length) {
      const det = document.createElement('details');
      det.className = 'pl-all';
      const sum = document.createElement('summary');
      sum.textContent = 'o que ' + (p.name || '') + ' faz em cada signo';
      det.appendChild(sum);
      const ul = el('ul', 'pl-list');
      for (const row of p.all) {
        const li = document.createElement('li');
        li.className = row.sign === p.sign ? 'on' : '';
        li.innerHTML = '<b>' + esc(row.sign) + '</b> ' + esc(row.text || '');
        ul.appendChild(li);
      }
      det.appendChild(ul);
      info.appendChild(det);
    }
    info.appendChild(el('div', 'tiny dim', 'passa ' + (p.cycle || '—') + ' em cada signo'));
    card.appendChild(info);
    return card;
  }

  function renderPlanetsCard(ast) {
    const planets = ast.planets || [];
    const card = el('div', 'card');
    card.style.marginTop = '12px';
    card.innerHTML = '<h2>O céu agora</h2>';
    if (!planets.length) {
      card.appendChild(el('div', 'empty', 'Posições dos planetas ainda não carregaram.'));
      return card;
    }
    card.appendChild(el('div', 'tiny dim',
      'Onde cada planeta está neste momento e o que ele pede ali. Toque em um pra ver os 12 signos.'));
    const grid = el('div', 'pl-grid');
    planets.forEach((p) => grid.appendChild(planetCard(p)));
    card.appendChild(grid);
    return card;
  }

  // --------------------------------------------- ciclo: gráfico e corrimento
  const HORMONE_COLORS = {
    'Progesterona': '#ff3d8b', 'Estrogênio': '#6dff3a',
    'Testosterona': '#5fe3ff', 'LH · FSH': '#d98bff',
  };

  function hormoneCurve(kind, day, n, ov) {
    const ovd = ov || Math.round(n * 0.45);
    if (kind === 'Progesterona') {
      if (day <= ovd) return 0.06 + 0.04 * (day / ovd);
      const t = (day - ovd) / Math.max(1, n - ovd);
      return 0.1 + 0.9 * Math.sin(Math.PI * Math.min(1, t));
    }
    if (kind === 'Estrogênio') {
      if (day <= ovd) return 0.12 + 0.78 * Math.pow(day / ovd, 1.7);
      const t = (day - ovd) / Math.max(1, n - ovd);
      const bump = 0.42 + 0.18 * Math.sin(Math.PI * Math.min(1, t * 1.3));
      return Math.max(0.06, bump - 0.34 * Math.pow(t, 2.2));
    }
    if (kind === 'Testosterona') {
      const spike = Math.exp(-Math.pow(day - ovd, 2) / 9);
      return 0.2 + 0.5 * spike;
    }
    // LH · FSH
    return 0.1 + 0.85 * Math.exp(-Math.pow(day - ovd, 2) / 1.1) + 0.05 * (day > n - 2 ? 1 : 0);
  }

  function hormoneChart(cy) {
    const n = Math.max(21, cy.cycle_len || 28);
    const ov = cy.ovulation_day || Math.round(n * 0.45);
    const W = 340, H = 132, padL = 8, padR = 8, padT = 10, padB = 18;
    const iw = W - padL - padR, ih = H - padT - padB;
    const x = (d) => padL + (d - 1) / Math.max(1, n - 1) * iw;
    const y = (v) => padT + (1 - Math.max(0, Math.min(1, v))) * ih;
    const names = ['Progesterona', 'Estrogênio', 'Testosterona', 'LH · FSH'];

    let paths = '';
    for (const name of names) {
      let d = '';
      for (let day = 1; day <= n; day += 0.5) {
        d += (d ? 'L' : 'M') + x(day).toFixed(1) + ' ' + y(hormoneCurve(name, day, n, ov)).toFixed(1) + ' ';
      }
      const col = HORMONE_COLORS[name];
      paths += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2.1" stroke-linecap="round" opacity=".95"/>`;
    }
    const dots = names.map((name) => {
      const cx = x(cy.day || 1), cyy = y(hormoneCurve(name, cy.day || 1, n, ov));
      return `<circle cx="${cx.toFixed(1)}" cy="${cyy.toFixed(1)}" r="3.4" fill="${HORMONE_COLORS[name]}"
        stroke="#0c0e11" stroke-width="1.4"/>`;
    }).join('');

    const todayX = x(cy.day || 1);
    return `<svg viewBox="0 0 ${W} ${H}" class="cy-chart" role="img"
        aria-label="curvas hormonais do ciclo com a posição de hoje">
      <line x1="${x(ov).toFixed(1)}" y1="${padT}" x2="${x(ov).toFixed(1)}" y2="${padT + ih}"
        stroke="#3a434f" stroke-dasharray="3 4" stroke-width="1"/>
      <text x="${x(ov).toFixed(1)}" y="${H - 5}" font-size="8.5" fill="#6a7573" text-anchor="middle">ovulação</text>
      <line x1="${todayX.toFixed(1)}" y1="${padT - 4}" x2="${todayX.toFixed(1)}" y2="${padT + ih}"
        stroke="#ecf3f0" stroke-opacity=".35" stroke-dasharray="2 3" stroke-width="1"/>
      ${paths}
      ${dots}
      <text x="${padL}" y="${H - 5}" font-size="8.5" fill="#6a7573">1</text>
      <text x="${W - padR}" y="${H - 5}" font-size="8.5" fill="#6a7573" text-anchor="end">${n}</text>
    </svg>`;
  }

  const MUCUS_SVG = {
    seco: `<g><circle cx="28" cy="28" r="17" fill="none" stroke="#3a434f" stroke-width="1.6"
        stroke-dasharray="3 4"/><circle cx="22" cy="24" r="1.6" fill="#6a7573"/>
        <circle cx="32" cy="31" r="1.3" fill="#6a7573"/></g>`,
    grudento: `<g><path d="M28 12 C36 22 34 30 28 34 C22 30 20 22 28 12 Z" fill="#d8c08a" opacity=".75"/>
        <path d="M28 34 C30 38 30 41 28 44" stroke="#d8c08a" stroke-width="3" fill="none" opacity=".6"/></g>`,
    cremoso: `<g><ellipse cx="28" cy="30" rx="16" ry="11" fill="#f3d9b1" opacity=".7"/>
        <path d="M16 30 Q22 23 28 29 Q34 35 40 28" stroke="#fff" stroke-width="1.6" fill="none" opacity=".5"/></g>`,
    elastico: `<g><path d="M20 12 C30 18 22 26 30 32 C38 38 30 44 34 46" stroke="#bfe9ff" stroke-width="3.4"
        fill="none" stroke-linecap="round"/><circle cx="35" cy="47" r="3.4" fill="#bfe9ff"/></g>`,
    sangue: `<g><path d="M28 10 C36 22 40 28 40 34 A12 12 0 0 1 16 34 C16 28 20 22 28 10 Z"
        fill="#ff3d8b" opacity=".8"/></g>`,
  };

  const MUCUS_TYPES = [
    ['seco', 'seco', 'nada ou quase nada; sensação seca'],
    ['grudento', 'grudento', 'pegajoso, opaco, gruda no dedo'],
    ['cremoso', 'cremoso', 'creme branco, liso, sem esticar'],
    ['elastico', 'clara de ovo', 'transparente, escorregadio, estica 2–5 cm'],
    ['sangue', 'sangue', 'muco mascarado pelo fluxo'],
  ];
  const SUBPHASE_MUCUS = {
    menstrual: ['sangue'], folicular_inicial: ['seco', 'grudento'],
    folicular_tardia: ['cremoso', 'elastico'], ovulatoria: ['elastico'],
    lutea_inicial: ['grudento', 'cremoso'], lutea_media: ['cremoso', 'seco'],
    lutea_final: ['seco', 'grudento'],
  };

  function cycleHormoneCard(cy) {
    const sp = cy.subphase || {};
    const card = el('div', 'card');
    card.style.marginTop = '12px';
    card.innerHTML = '<h2>Níveis esperados hoje</h2>';
    card.appendChild(el('div', 'tiny dim', esc(sp.nome ? 'subfase: ' + sp.nome : '') +
      ' · padrão da fase, não é medição'));

    const chartWrap = el('div', 'cy-chart-wrap');
    chartWrap.innerHTML = hormoneChart(cy);
    card.appendChild(chartWrap);

    const legend = el('div', 'row wrap cy-legend');
    ['Progesterona', 'Estrogênio', 'Testosterona', 'LH · FSH'].forEach((n) => {
      const item = el('span', 'cy-leg');
      item.innerHTML = `<i style="background:${HORMONE_COLORS[n]}"></i>${esc(n)}`;
      legend.appendChild(item);
    });
    card.appendChild(legend);

    const list = el('div', 'cy-horm');
    (sp.hormonios || []).forEach((h) => {
      const row = el('div', 'cy-horm-row');
      row.innerHTML = `<span class="cy-horm-name">${esc(h.name)}</span>
        <span class="cy-horm-lvl" style="color:${HORMONE_COLORS[h.name] || 'var(--ink)'}">${esc(h.level)}</span>
        <span class="cy-horm-note">${esc(h.note || '')}</span>`;
      list.appendChild(row);
    });
    card.appendChild(list);
    if (sp.corpo) card.appendChild(el('div', 'small muted cy-body', esc(sp.corpo)));
    return card;
  }

  function cycleMucusCard(cy) {
    const sp = cy.subphase || {};
    const active = SUBPHASE_MUCUS[sp.key] || [];
    const card = el('div', 'card');
    card.style.marginTop = '12px';
    card.innerHTML = '<h2>Corrimento esperado</h2>';

    const grid = el('div', 'mu-grid');
    for (const [key, label, desc] of MUCUS_TYPES) {
      const box = el('div', 'mu-card' + (active.indexOf(key) >= 0 ? ' on' : ''));
      box.innerHTML = `<svg viewBox="0 0 56 56" width="56" height="56">${MUCUS_SVG[key]}</svg>
        <div class="mu-name">${esc(label)}</div>
        <div class="mu-desc">${esc(desc)}</div>`;
      grid.appendChild(box);
    }
    card.appendChild(grid);
    card.appendChild(el('div', 'small muted cy-mucus', esc(sp.muco || '')));
    card.appendChild(el('div', 'tiny dim', 'os destacados são os esperados nesta fase'));
    return card;
  }

  function cycleSymptomsCard(cy) {
    const card = el('div', 'card');
    card.style.marginTop = '12px';
    card.innerHTML = '<h2>O que você costuma sentir nessa fase</h2>';
    card.appendChild(el('div', 'tiny dim',
      'só o que você registrou na fase ' + esc(cy.phase_label || '') + ' — nada de outras fases'));
    const rows = (cy.phase_symptoms || []).filter((s) => s.count > 0);
    if (!rows.length) {
      card.appendChild(el('div', 'empty', 'ainda sem registro suficiente nessa fase.'));
      return card;
    }
    const list = el('div', 'row wrap cy-syms');
    rows.forEach((s) => {
      const chip = el('span', 'chip moss', esc(s.tag) + ' · ' + s.count + 'x');
      chip.title = 'dia médio ' + s.avg_day + ' do ciclo';
      list.appendChild(chip);
    });
    card.appendChild(list);
    card.appendChild(el('div', 'tiny dim',
      'dia médio entre parênteses no hover · registre no Hermes: “cólica leve, energia 3”'));
    return card;
  }

  // --------------------------------------------------------------------- boot
  // ---------------------------------------------------------------- mídia kit
  // Fonte única das mídias do site anabastos.me/dj: /opt/data/mediakit (NAS).
  const MK = { cats: [], dir: '', updated: '', loaded: false, loading: false,
    status: '', busy: '', open: null };

  // SoundCloud is kept separate from the NAS media kit: uploads go directly to
  // SoundCloud while the existing media cards remain the source for the site.
  const SC = { loaded: false, loading: false, connected: false, profile: null,
    tracks: [], error: '', status: '', busy: false, configured: true };

  async function scLoad(force) {
    if (SC.loading || (SC.loaded && !force)) return;
    SC.loading = true;
    SC.error = '';
    try {
      const res = await fetch(API + '/soundcloud', { headers: { Accept: 'application/json' } });
      const status = await res.json().catch(() => null);
      if (!res.ok || !status || status.ok === false) {
        throw new Error((status && status.error) || ('HTTP ' + res.status));
      }
      SC.connected = !!status.connected;
      SC.configured = status.configured !== false;
      SC.profile = null; SC.tracks = [];
      if (SC.connected) {
        const detailRes = await fetch(API + '/soundcloud/data', { headers: { Accept: 'application/json' } });
        const data = await detailRes.json().catch(() => null);
        if (!detailRes.ok || !data || data.ok === false) {
          throw new Error((data && data.error) || ('HTTP ' + detailRes.status));
        }
        SC.connected = !!data.connected;
        SC.profile = data.profile || null;
        SC.tracks = Array.isArray(data.tracks) ? data.tracks : [];
      }
      SC.loaded = true;
    } catch (e) {
      SC.error = e.message || String(e);
      SC.loaded = true;
    } finally {
      SC.loading = false;
      scRender();
    }
  }

  async function scPost(path, body) {
    const res = await fetch(API + '/soundcloud/' + path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    return data;
  }

  const scCount = (n) => Number.isFinite(Number(n))
    ? Number(n).toLocaleString('pt-BR') : '—';

  function renderSoundCloud() {
    const section = el('section', 'sc-section');
    const head = el('div', 'row spread wrap');
    head.appendChild(el('h3', '', '☁️ SoundCloud'));
    section.appendChild(head);
    section.appendChild(el('div', 'tiny dim',
      'Conecte sua conta para enviar mixes e acompanhar os números que a API disponibiliza.'));

    if (!SC.loaded && !SC.loading) scLoad(false);
    if (SC.loading && !SC.loaded) {
      section.appendChild(el('div', 'card sc-inner', 'carregando SoundCloud…'));
      return section;
    }
    if (SC.error) {
      const error = el('div', 'banner', '⚠️ ' + esc(SC.error));
      const retry = el('button', 'btn-sm', 'tentar de novo');
      retry.addEventListener('click', () => { SC.loaded = false; scLoad(true); });
      error.appendChild(document.createTextNode(' ')); error.appendChild(retry);
      section.appendChild(error);
      return section;
    }
    if (!SC.connected) {
      const card = el('div', 'card sc-inner');
      card.appendChild(el('div', 'small muted', SC.configured
        ? 'Conecte o SoundCloud para ver sua conta e enviar um mix.'
        : 'SoundCloud ainda não está configurado no servidor.'));
      if (!SC.configured) { section.appendChild(card); return section; }
      const connect = el('a', 'btn-sm sc-connect', 'Conectar SoundCloud');
      connect.href = BASE + '/soundcloud/connect';
      card.appendChild(connect);
      section.appendChild(card);
      return section;
    }

    const profile = SC.profile || {};
    const account = el('div', 'card sc-inner');
    const accountRow = el('div', 'row spread wrap');
    accountRow.appendChild(el('b', '', esc(profile.username || profile.full_name || 'Conta conectada')));
    const disconnect = el('button', 'btn-sm', 'desconectar');
    disconnect.disabled = SC.busy;
    disconnect.addEventListener('click', async () => {
      if (!confirm('Desconectar o SoundCloud deste app?')) return;
      SC.busy = true; SC.status = 'desconectando…'; scRender();
      try {
        await scPost('disconnect', {});
        SC.connected = false; SC.profile = null; SC.tracks = [];
        SC.status = 'SoundCloud desconectado.';
      } catch (e) { SC.status = '⚠️ ' + e.message; }
      SC.busy = false; scRender();
    });
    accountRow.appendChild(disconnect); account.appendChild(accountRow);
    const stats = el('div', 'sc-stats');
    [['Seguidores', profile.followers_count], ['Faixas', profile.track_count],
      ['Curtidas', profile.likes_count != null ? profile.likes_count : profile.public_favorites_count],
      ['Reposts', profile.reposts_count]].forEach(([label, value]) => {
      const item = el('div', 'sc-stat');
      item.appendChild(el('span', 'tiny dim', label));
      item.appendChild(el('b', '', scCount(value)));
      stats.appendChild(item);
    });
    account.appendChild(stats);
    account.appendChild(el('div', 'tiny dim',
      'Contagens atuais da API; análises históricas detalhadas não estão disponíveis neste painel.'));
    section.appendChild(account);

    const upload = el('form', 'card sc-inner sc-upload');
    upload.appendChild(el('h4', '', 'Enviar mix'));
    const fields = el('div', 'sc-fields');
    const title = document.createElement('input'); title.required = true; title.maxLength = 100;
    title.placeholder = 'Título do mix'; title.setAttribute('aria-label', 'Título do mix');
    const genre = document.createElement('input'); genre.placeholder = 'Gênero (opcional)';
    genre.setAttribute('aria-label', 'Gênero');
    const tags = document.createElement('input'); tags.placeholder = 'Tags separadas por espaço';
    tags.setAttribute('aria-label', 'Tags');
    const sharing = document.createElement('select');
    [['public', 'Público'], ['private', 'Privado']].forEach(([value, label]) => {
      const opt = document.createElement('option'); opt.value = value; opt.textContent = label;
      sharing.appendChild(opt);
    });
    const description = document.createElement('textarea'); description.rows = 3;
    description.placeholder = 'Descrição (opcional)'; description.setAttribute('aria-label', 'Descrição');
    const file = document.createElement('input'); file.type = 'file';
    file.accept = 'audio/*,.mp3,.wav,.aiff,.flac,.ogg,.aac,.m4a'; file.required = true;
    fields.append(title, genre, tags, sharing, description, file);
    upload.appendChild(fields);
    const submit = el('button', 'btn-sm', SC.busy ? 'enviando…' : 'Enviar para o SoundCloud');
    submit.type = 'submit'; submit.disabled = SC.busy;
    upload.appendChild(submit);
    if (SC.status) upload.appendChild(el('div', 'banner ' + (SC.status.startsWith('✓') ? 'ok' : ''), esc(SC.status)));
    upload.addEventListener('submit', async (event) => {
      event.preventDefault();
      const selected = file.files && file.files[0];
      if (!selected) { SC.status = 'Escolha um arquivo de áudio.'; scRender(); return; }
      const uploadMeta = { title: title.value.trim(), description: description.value,
        genre: genre.value.trim(), tag_list: tags.value.trim(), sharing: sharing.value };
      SC.busy = true; SC.status = 'preparando ' + selected.name + '…'; scRender();
      try {
        SC.status = 'enviando para o SoundCloud…'; scRender();
        const params = new URLSearchParams({ ...uploadMeta, filename: selected.name });
        const response = await fetch(API + '/soundcloud/upload?' + params.toString(), {
          method: 'POST', headers: { 'Content-Type': selected.type || 'application/octet-stream' },
          body: selected,
        });
        const result = await response.json().catch(() => null);
        if (!response.ok || !result || result.ok === false) {
          throw new Error((result && result.error) || ('HTTP ' + response.status));
        }
        SC.status = '✓ Mix enviado. O SoundCloud está processando o áudio.';
        if (result.track) SC.tracks = [result.track].concat(SC.tracks.filter((t) =>
          String(t.urn || t.id) !== String(result.track.urn || result.track.id)));
        SC.loaded = true;
      } catch (e) { SC.status = '⚠️ ' + e.message; }
      SC.busy = false; scRender();
    });
    section.appendChild(upload);

    const tracksCard = el('div', 'card sc-inner');
    const tracksHead = el('div', 'row spread wrap');
    tracksHead.appendChild(el('h4', '', 'Seus mixes'));
    const refresh = el('button', 'btn-sm', '↻ atualizar');
    refresh.disabled = SC.busy;
    refresh.addEventListener('click', () => { SC.loaded = false; scLoad(true); });
    tracksHead.appendChild(refresh); tracksCard.appendChild(tracksHead);
    if (!SC.tracks.length) tracksCard.appendChild(el('div', 'empty', 'Nenhum mix listado ainda.'));
    SC.tracks.forEach((track) => {
      const row = el('div', 'sc-track');
      const details = el('div', 'sc-track-title');
      const name = el('a', '', esc(track.title || 'Mix sem título'));
      name.href = track.permalink_url || '#'; name.target = '_blank'; name.rel = 'noopener';
      details.appendChild(name);
      details.appendChild(el('div', 'tiny dim', esc(track.genre || track.created_at || '')));
      row.appendChild(details);
      [['▶', track.playback_count], ['♥', track.favoritings_count],
        ['↻', track.reposts_count], ['▤', track.comment_count]].forEach(([icon, value]) => {
        row.appendChild(el('span', 'sc-track-stat', icon + ' ' + scCount(value)));
      });
      tracksCard.appendChild(row);
    });
    section.appendChild(tracksCard);
    return section;
  }

  async function mkLoad() {
    const res = await fetch(API + '/mediakit', { headers: { Accept: 'application/json' } });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    MK.cats = data.categories || [];
    MK.dir = data.dir || '';
    MK.updated = data.updated || '';
  }

  async function mkPost(path, body) {
    const res = await fetch(API + '/mediakit' + path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    if (data.categories) { MK.cats = data.categories; MK.dir = data.dir || MK.dir; }
    return data;
  }

  function mkRender() {
    if (!musicSubOn('midia')) return;
    FORCE_RENDER = true;
    render();
  }

  // O SoundCloud saiu do mídia kit: cada um re-renderiza a própria aba.
  function scRender() {
    if (!musicSubOn('soundcloud')) return;
    FORCE_RENDER = true;
    render();
  }

  function renderSoundCloudTab(main) {
    SC.mounted = true;
    main.appendChild(renderSoundCloud());
  }

  const mkSize = (n) => {
    const b = Number(n) || 0;
    if (b > 1024 * 1024 * 1024) return (b / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
    if (b > 1024 * 1024) return (b / (1024 * 1024)).toFixed(1) + ' MB';
    if (b > 1024) return Math.round(b / 1024) + ' KB';
    return b + ' B';
  };

  const mkUrl = (item) => BASE + '/mediakit/file/' + encodeURIComponent(item.id);
  const mkThumbUrl = (item) => BASE + '/mediakit/thumb/' + encodeURIComponent(item.id);
  const mkSiteUrl = 'https://anabastos.me/dj/#midia';

  function renderMidiaKit(main) {
    MK.mounted = true;
    if (!MK.loaded && !MK.loading) {
      MK.loading = true;
      mkLoad().then(() => { MK.loaded = true; MK.loading = false; mkRender(); })
        .catch((e) => {
          MK.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!MK.loaded) {
      main.appendChild(el('div', 'card',
        '<div class="skel" style="width:38%"></div><div class="skel" style="width:66%"></div>' +
        '<div class="skel" style="width:28%"></div>'));
      return;
    }

    const total = MK.cats.reduce((s, c) => s + c.count, 0);
    const bytes = MK.cats.reduce((s, c) => s + (c.bytes || 0), 0);

    const head = el('div', 'card tight');
    const row = el('div', 'row spread wrap');
    row.appendChild(el('h3', '', '🎧 Mídia kit da Rambda'));
    const link = el('a', 'btn-sm', 'ver no site ↗');
    link.href = mkSiteUrl; link.target = '_blank'; link.rel = 'noopener';
    row.appendChild(link);
    head.appendChild(row);
    head.appendChild(el('div', 'small muted',
      '<b>' + total + '</b> arquivo(s) · ' + mkSize(bytes) +
      ' · no NAS em <code>' + esc(MK.dir || '/opt/data/mediakit') + '</code>'));
    head.appendChild(el('div', 'tiny dim',
      'O que está aqui é o que o site mostra na aba Mídia (logos, fotos, vídeos de festas). ' +
      'Duplicado é recusado pelo hash do arquivo.'));

    const acts = el('div', 'row wrap ev-actions');
    const scanBtn = el('button', 'btn-sm', MK.busy === 'scan' ? 'varrendo…' : '↻ escanear pasta do NAS');
    scanBtn.disabled = !!MK.busy;
    scanBtn.addEventListener('click', async () => {
      if (MK.busy) return;
      MK.busy = 'scan';
      try {
        const out = await mkPost('/scan', {});
        const nd = (out.duplicates || []).length;
        MK.status = '✓ varredura: ' + (out.added || []).length + ' novo(s)' +
          (nd ? ' · ' + nd + ' duplicado(s) ignorado(s)' : '');
      } catch (e) { MK.status = '⚠️ ' + e.message; }
      MK.busy = '';
      mkRender();
    });
    acts.appendChild(scanBtn);

    const reBtn = el('button', 'btn-sm', MK.busy === 'rethumbs' ? 'gerando…' : 'miniaturas ⟳');
    reBtn.disabled = !!MK.busy;
    reBtn.addEventListener('click', async () => {
      if (MK.busy) return;
      MK.busy = 'rethumbs';
      try {
        const out = await mkPost('/rethumbs', {});
        MK.status = '✓ miniaturas regeradas (' + (out.regenerated || 0) + ')';
      } catch (e) { MK.status = '⚠️ ' + e.message; }
      MK.busy = '';
      mkRender();
    });
    acts.appendChild(reBtn);
    const allOn = el('button', 'btn-sm', 'marcar tudo no site');
    allOn.addEventListener('click', async () => {
      try { mkTake(await mkPost('/site', { value: true }));
            MK.status = '✓ tudo marcado pra aparecer no site'; }
      catch (e) { MK.status = '⚠️ ' + e.message; }
      mkRender();
    });
    acts.appendChild(allOn);
    acts.appendChild(el('span', 'tiny dim',
      'também dá pra jogar arquivo direto na pasta do NAS e clicar em escanear'));
    head.appendChild(acts);

    if (MK.status) head.appendChild(el('div', 'banner ok', esc(MK.status)));
    main.appendChild(head);

    if (MK.open) main.appendChild(mkDetail(MK.open));
    MK.cats.forEach((cat) => main.appendChild(mkCatCard(cat)));

    main.appendChild(el('div', 'tiny dim',
      'Site: ' + mkSiteUrl.replace('https://', '') + ' · manifesto: /qg/mediakit/manifest.json'));
  }

  function mkCatCard(cat) {
    const card = el('div', 'card');
    const row = el('div', 'row spread wrap');
    row.appendChild(el('h3', '', esc(cat.label) + ' <span class="tiny dim">' + cat.count + '</span>'));
    card.appendChild(row);
    card.appendChild(el('div', 'tiny dim', esc(cat.hint || '')));

    if (cat.items && cat.items.length) {
      const bulk = el('div', 'row wrap ev-actions');
      const marc = el('button', 'btn-sm', 'marcar todas');
      marc.addEventListener('click', async () => {
        try { mkTake(await mkPost('/site', { category: cat.key, value: true }));
              MK.status = '✓ tudo de ' + cat.label + ' no site'; }
        catch (e) { MK.status = '⚠️ ' + e.message; }
        mkRender();
      });
      const desm = el('button', 'btn-sm', 'desmarcar todas');
      desm.addEventListener('click', async () => {
        try { mkTake(await mkPost('/site', { category: cat.key, value: false }));
              MK.status = '✓ nada de ' + cat.label + ' no site'; }
        catch (e) { MK.status = '⚠️ ' + e.message; }
        mkRender();
      });
      bulk.appendChild(marc);
      bulk.appendChild(desm);
      bulk.appendChild(el('span', 'tiny dim', 'marcado = aparece no site'));
      card.appendChild(bulk);
    }

    const up = document.createElement('input');
    up.type = 'file'; up.multiple = true; up.className = 'ev-file';
    up.accept = cat.key === 'videos' ? 'video/*' : cat.key === 'fotos' ? 'image/*'
      : cat.key === 'logo' ? 'image/*,.svg' : '.pdf,.docx,.txt,.md';
    up.addEventListener('change', async () => {
      const files = Array.prototype.slice.call(up.files || []);
      if (!files.length) return;
      MK.busy = 'upload';
      let ok = 0, dup = 0, err = 0;
      for (const f of files) {
        MK.status = 'enviando ' + f.name + '…';
        mkRender();
        try {
          const b64 = await new Promise((resolve, reject) => {
            const fr = new FileReader();
            fr.onload = () => resolve(String(fr.result).split(',')[1] || '');
            fr.onerror = reject;
            fr.readAsDataURL(f);
          });
          const out = await mkPost('/upload', { category: cat.key, filename: f.name, data: b64 });
          if (out.duplicate) dup += 1; else ok += 1;
        } catch (e) { err += 1; MK.status = '⚠️ ' + f.name + ': ' + e.message; }
      }
      MK.busy = '';
      MK.status = '✓ ' + ok + ' enviado(s)' + (dup ? ' · ' + dup + ' já existia(m)' : '') +
        (err ? ' · ' + err + ' falhou/falharam' : '');
      mkRender();
    });
    const upRow = el('div', 'row wrap ev-actions');
    upRow.appendChild(up);
    card.appendChild(upRow);

    if (!cat.items.length) {
      card.appendChild(el('div', 'empty', 'Nada em ' + esc(cat.label.toLowerCase()) + ' ainda.'));
      return card;
    }
    const grid = el('div', 'mk-grid');
    cat.items.forEach((item) => grid.appendChild(mkCard(item)));
    card.appendChild(grid);
    return card;
  }

  function mkCard(item) {
    const card = el('div', 'mk-item' + (item.site === false ? ' off' : ''));
    const media = el('div', 'mk-media');
    const isVideo = (item.mime || '').startsWith('video/');
    const isImage = (item.mime || '').startsWith('image/');
    if (isImage) {
      const img = document.createElement('img');
      img.src = mkThumbUrl(item); img.alt = item.title || item.id; img.loading = 'lazy';
      media.appendChild(img);
    } else if (isVideo) {
      if (item.thumb) {
        const img = document.createElement('img');
        img.src = mkThumbUrl(item); img.alt = item.title || item.id; img.loading = 'lazy';
        media.appendChild(img);
      }
      media.appendChild(el('span', 'mk-play', '▶'));
      if (item.duration_s) media.appendChild(el('span', 'mk-badge', Math.round(item.duration_s) + 's'));
    } else {
      media.appendChild(el('span', 'mk-doc', '📄'));
    }
    // checkbox "aparece no site" direto no card (não abre o detalhe)
    const chk = document.createElement('input');
    chk.type = 'checkbox';
    chk.className = 'mk-chk';
    chk.checked = item.site !== false;
    chk.title = chk.checked ? 'aparece no site (clica pra tirar)' : 'fora do site (clica pra publicar)';
    chk.addEventListener('click', (ev) => ev.stopPropagation());
    chk.addEventListener('change', async (ev) => {
      ev.stopPropagation();
      try {
        const out = await mkPost('/update', { id: item.id, site: chk.checked });
        item.site = chk.checked;
        MK.status = '✓ ' + (item.title || item.id) + (chk.checked ? ' no site' : ' fora do site');
      } catch (e) {
        chk.checked = !chk.checked;
        MK.status = '⚠️ ' + e.message;
      }
      mkRender();
    });
    media.appendChild(chk);
    card.appendChild(media);
    const info = el('div', 'mk-info');
    info.appendChild(el('b', '', esc(item.title || item.id)));
    const bits = [mkSize(item.bytes)];
    if (item.width && item.height) bits.push(item.width + '×' + item.height);
    if (!item.site) bits.push('fora do site');
    info.appendChild(el('div', 'tiny dim', bits.join(' · ')));
    card.appendChild(info);
    card.addEventListener('click', () => {
      MK.open = item;
      MK.status = '';
      mkRender();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    return card;
  }

  function mkDetail(item) {
    const card = el('div', 'card mk-detail');
    const head = el('div', 'row spread wrap');
    head.appendChild(el('h3', '', '🖼️ ' + esc(item.title || item.id)));
    const close = el('button', 'btn-sm', 'fechar ×');
    close.addEventListener('click', () => { MK.open = null; MK.status = ''; mkRender(); });
    head.appendChild(close);
    card.appendChild(head);

    const prev = el('div', 'mk-preview');
    const isVideo = (item.mime || '').startsWith('video/');
    if (isVideo) {
      const v = document.createElement('video');
      v.controls = true; v.preload = 'metadata'; v.src = mkUrl(item);
      if (item.thumb) v.poster = mkThumbUrl(item);
      prev.appendChild(v);
    } else if ((item.mime || '').startsWith('image/')) {
      const img = document.createElement('img');
      img.src = mkThumbUrl(item); img.alt = item.title || item.id;
      prev.appendChild(img);
    } else {
      prev.appendChild(el('div', 'small muted', 'documento · ' + esc(item.file || '')));
    }
    card.appendChild(prev);

    const form = el('div', 'ev-form');
    const t = evInput('text', item.title || '', 'nome que aparece no site');
    const cap = evInput('text', item.caption || '', 'legenda (opcional)');
    const credit = evInput('text', item.credit || '', 'crédito da foto/vídeo');
    const tags = evInput('text', (item.tags || []).join(', '), 'tags separadas por vírgula');
    form.appendChild(evField('Título', t, 'wide'));
    form.appendChild(evField('Legenda', cap, 'wide'));
    form.appendChild(evField('Crédito', credit, 'wide'));
    form.appendChild(evField('Tags', tags, 'wide'));
    card.appendChild(form);

    const siteRow = el('div', 'row wrap ev-chips');
    const chip = el('span', 'chip toggle' + (item.site !== false ? ' on' : ''),
      item.site !== false ? '✓ aparece no site' : 'fora do site');
    chip.addEventListener('click', async () => {
      try {
        const out = await mkPost('/update', { id: item.id, site: !(item.site !== false) });
        MK.open = out.item;
        MK.status = out.item.site ? '✓ publicado no site' : '✓ fora do site';
      } catch (e) { MK.status = '⚠️ ' + e.message; }
      mkRender();
    });
    siteRow.appendChild(chip);
    siteRow.appendChild(evChip(item.category, 'cyan'));
    card.appendChild(siteRow);

    const acts = el('div', 'row wrap ev-actions');
    const save = el('button', 'btn-sm', 'salvar textos');
    save.addEventListener('click', async () => {
      try {
        const out = await mkPost('/update', { id: item.id, title: t.value, caption: cap.value,
          credit: credit.value, tags: tags.value });
        MK.open = out.item;
        MK.status = '✓ salvo';
      } catch (e) { MK.status = '⚠️ ' + e.message; }
      mkRender();
    });
    acts.appendChild(save);

    const orderBtns = [['up', '↑ subir'], ['down', '↓ descer']];
    orderBtns.forEach(([mv, label]) => {
      const b = el('button', 'btn-sm', label);
      b.addEventListener('click', async () => {
        try {
          const out = await mkPost('/update', { id: item.id, move: mv });
          MK.open = out.item;
        } catch (e) { MK.status = '⚠️ ' + e.message; }
        mkRender();
      });
      acts.appendChild(b);
    });

    const open = el('a', 'btn-sm', 'abrir original ↗');
    open.href = mkUrl(item); open.target = '_blank'; open.rel = 'noopener';
    acts.appendChild(open);

    const copy = el('button', 'btn-sm', 'copiar link');
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(mkUrl(item));
        MK.status = '✓ link copiado';
      } catch (e) { MK.status = '⚠️ não deu pra copiar'; }
      mkRender();
    });
    acts.appendChild(copy);
    card.appendChild(acts);

    const danger = el('div', 'row wrap ev-danger');
    const del = el('button', 'btn-sm danger', 'remover do kit');
    del.addEventListener('click', async () => {
      if (MK.busy) return;
      if (!confirm('Remover “' + (item.title || item.id) + '” do mídia kit? Vai pra lixeira do NAS.')) return;
      MK.busy = 'delete';
      try {
        await mkPost('/delete', { id: item.id });
        MK.open = null;
        MK.status = '✓ removido (lixeira em .trash/)';
      } catch (e) { MK.status = '⚠️ ' + e.message; }
      MK.busy = '';
      mkRender();
    });
    danger.appendChild(del);
    card.appendChild(danger);
    return card;
  }

  // ------------------------------------------------------------- Guarda-roupa
  // Espelho do Whering: leitura vem do sync local (/opt/data/wardrobe/anapbastos),
  // escrita (apagar/adicionar) vai pela API deles depois do login Google — o token
  // do Firebase fica no servidor, nunca no navegador.
  const WH = { data: null, loaded: false, loading: false, mounted: false,
    q: '', cat: '', cor: '', fav: false, unused: false, open: null, busy: '',
    status: '', statusOk: true, formOpen: false,
    loginEmail: '', loginPass: '', loginBusy: false, file: null,
    form: { marca: '', preco: '', ocasiao: '', notas: '' } };

  async function whLoad() {
    const res = await fetch(API + '/whering', { headers: { Accept: 'application/json' } });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || ('HTTP ' + res.status));
    }
    WH.data = data;
  }

  async function whPost(path, body) {
    const res = await fetch(API + '/whering' + path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      const err = new Error((data && data.error) || ('HTTP ' + res.status));
      err.needsLogin = !!(data && data.needs_login);
      throw err;
    }
    return data;
  }

  function whRender() {
    if (TAB !== 'guardaroupa') return;
    const main = $('#main');
    main.innerHTML = '';
    renderGuardaRoupa(main);
  }

  const whTok = () => (QG_TOKEN ? '?t=' + encodeURIComponent(QG_TOKEN) : '');
  const whThumb = (id) => BASE + '/api/whering/thumb/' + encodeURIComponent(id) + whTok();
  const whFull = (id) => BASE + '/api/whering/img/' + encodeURIComponent(id) + whTok();
  const whPieceUrl = (id) => 'https://app.whering.co.uk/profile/anapbastos/pieces/' + encodeURIComponent(id);
  const whCor = (p) => (p.cores || []).map((c) => c.nome).filter(Boolean);

  function whFiltered() {
    const d = WH.data || { pieces: [] };
    const q = WH.q.trim().toLowerCase();
    return (d.pieces || []).filter((p) => {
      if (WH.cat && p.categoria !== WH.cat) return false;
      if (WH.cor && !(p.cores || []).some((c) => c.nome === WH.cor)) return false;
      if (WH.fav && !p.favorito) return false;
      if (WH.unused && p.vezes_usado !== 0) return false;
      if (!q) return true;
      const blob = [p.categoria, p.subcategoria, p.grupo, p.marca, p.ocasiao,
        (p.tags || []).join(' '), whCor(p).join(' ')].join(' ').toLowerCase();
      return blob.indexOf(q) >= 0;
    });
  }

  function whPill(label, on, onclick) {
    const b = el('button', 'chip toggle' + (on ? ' on' : ''), esc(label));
    b.type = 'button';
    b.addEventListener('click', onclick);
    return b;
  }

  function whDetail(p) {
    const card = el('div', 'card wh-detail');
    const row = el('div', 'row wrap');
    const img = el('img', 'wh-big');
    img.src = whFull(p.id);
    img.alt = p.categoria;
    img.loading = 'lazy';
    row.appendChild(img);
    const info = el('div', 'wh-info');
    info.innerHTML = `<div class="wh-cat">${esc(p.categoria || 'sem categoria')}</div>
      <div class="small muted">${esc(p.grupo || '')}${p.subcategoria ? ' · ' + esc(p.subcategoria) : ''}</div>
      <div class="row wrap" style="margin-top:8px">${(p.cores || []).map((c) =>
        `<span class="chip">${c.hex ? `<span class="wh-dot" style="background:${esc(c.hex)}"></span>` : ''}${esc(c.nome)}</span>`).join('')}</div>
      ${p.marca ? `<div class="small" style="margin-top:8px">marca: <b>${esc(p.marca)}</b></div>` : ''}
      ${(p.tags || []).length ? `<div class="row wrap" style="margin-top:8px">${p.tags.slice(0, 12)
        .map((t) => `<span class="chip">${esc(t)}</span>`).join('')}</div>` : ''}
      <div class="tiny dim" style="margin-top:8px">usada ${p.vezes_usado || 0}x${p.favorito ? ' · ⭐ favorita' : ''}</div>
      ${p.comentarios ? `<div class="small muted" style="margin-top:6px">${esc(p.comentarios)}</div>` : ''}`;
    row.appendChild(info);
    card.appendChild(row);

    const acts = el('div', 'row wrap ev-actions');
    const ext = el('a', 'btn-sm', 'abrir na Whering ↗');
    ext.href = whPieceUrl(p.id); ext.target = '_blank'; ext.rel = 'noopener';
    acts.appendChild(ext);
    const close = el('button', 'btn-sm', 'fechar');
    close.addEventListener('click', () => { WH.open = null; whRender(); });
    acts.appendChild(close);
    const del = el('button', 'btn-sm danger', WH.busy === 'del' ? 'apagando…' : 'apagar peça');
    del.disabled = !!WH.busy;
    del.addEventListener('click', async () => {
      if (WH.busy) return;
      if (!confirm('Apagar “' + (p.categoria || p.id) + '” da conta do Whering? Isso é definitivo.')) return;
      WH.busy = 'del';
      try {
        const out = await whPost('/delete', { id: p.id });
        WH.data.pieces = (WH.data.pieces || []).filter((x) => x.id !== p.id);
        WH.open = null;
        WH.status = '✓ peça apagada do Whering'; WH.statusOk = true;
        whLoad().catch(() => {});
        if (out.categorias) { WH.data.categorias = out.categorias; WH.data.cores = out.cores; }
      } catch (e) {
        WH.status = '⚠️ ' + e.message; WH.statusOk = false;
      }
      WH.busy = '';
      whRender();
    });
    acts.appendChild(del);
    card.appendChild(acts);
    return card;
  }

  function whCard(p) {
    const card = el('button', 'wh-piece' + (WH.open === p.id ? ' on' : ''));
    card.type = 'button';
    card.innerHTML = `<div class="wh-shot"><img src="${whThumb(p.id)}" alt="${esc(p.categoria)}" loading="lazy"></div>
      <div class="wh-meta">
        <div class="wh-name">${esc(p.categoria || '—')}</div>
        <div class="wh-sub">${esc(whCor(p).slice(0, 2).join(' · ')) || esc(p.grupo || '')}</div>
      </div>
      ${p.favorito ? '<span class="wh-star">★</span>' : ''}`;
    card.addEventListener('click', () => {
      WH.open = WH.open === p.id ? null : p.id;
      whRender();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    return card;
  }

  const WH_ERROS = {
    EMAIL_NOT_FOUND: 'esse e-mail não tem conta no Whering',
    INVALID_PASSWORD: 'senha errada',
    INVALID_LOGIN_CREDENTIALS: 'e-mail ou senha errados',
    INVALID_EMAIL: 'e-mail inválido',
    USER_DISABLED: 'conta desativada na Whering',
    TOO_MANY_ATTEMPTS_TRY_LATER: 'muitas tentativas — espere um pouco',
    MISSING_PASSWORD: 'digite a senha',
  };

  async function whLogin() {
    const d = WH.data || {};
    const email = (WH.loginEmail || '').trim();
    const pass = WH.loginPass || '';
    if (!email || !pass) {
      WH.status = '⚠️ preencha e-mail e senha da Whering'; WH.statusOk = false; whRender(); return;
    }
    WH.loginBusy = true; WH.status = ''; whRender();
    try {
      // login direto no Firebase da Whering: a senha NÃO passa pelo servidor do QG
      const res = await _rawFetch('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key='
        + encodeURIComponent(d.fb_key || ''), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password: pass, returnSecureToken: true }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) {
        const code = (out && out.error && out.error.message || '').split(' ')[0];
        throw new Error(WH_ERROS[code] || code || ('HTTP ' + res.status));
      }
      await whPost('/login', { refresh_token: out.refreshToken });
      WH.loginPass = '';
      WH.status = '✓ Whering conectado — agora dá pra apagar e adicionar';
      WH.statusOk = true;
      WH.loaded = false;
    } catch (e) {
      WH.status = '⚠️ ' + e.message; WH.statusOk = false;
    }
    WH.loginBusy = false;
    WH.loaded = false;
    whRender();
  }

  function whLoginCard() {
    const d = WH.data || {};
    const card = el('div', 'card');
    card.appendChild(el('h3', '', '🔑 entrar na Whering'));
    card.appendChild(el('div', 'small muted',
      'A Whering não tem login com Google — o app deles entra com <b>e-mail e senha</b>. ' +
      'A senha vai direto pro Firebase deles (aqui do navegador); o QG guarda só a sessão.'));
    const form = el('div', 'ev-form wh-form');
    const mkField = (label, type, value, ph) => {
      const f = el('label', 'field');
      f.innerHTML = '<span class="field-label">' + esc(label) + '</span>';
      const inp = el('input');
      inp.type = type; inp.placeholder = ph || ''; inp.value = value || '';
      inp.autocomplete = type === 'password' ? 'current-password' : 'username';
      inp.addEventListener('input', () => {
        if (type === 'password') WH.loginPass = inp.value; else WH.loginEmail = inp.value;
      });
      inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') whLogin(); });
      f.appendChild(inp);
      return f;
    };
    form.appendChild(mkField('e-mail da Whering', 'email', WH.loginEmail, 'voce@email.com'));
    form.appendChild(mkField('senha', 'password', WH.loginPass, '••••••••'));
    card.appendChild(form);
    const row = el('div', 'row wrap ev-actions');
    const go = el('button', 'btn-neon', WH.loginBusy ? 'entrando…' : 'entrar');
    go.disabled = WH.loginBusy;
    go.addEventListener('click', whLogin);
    row.appendChild(go);
    row.appendChild(el('span', 'tiny dim', 'esqueceu a senha? o "forgot password" da Whering resolve'));
    card.appendChild(row);
    return card;
  }

  const WH_OCASIOES = ['casual', 'dating', 'nightout', 'sport', 'semi-formal', 'formal', 'home-lounge'];

  async function whCreate() {
    if (!WH.file) {
      WH.status = '⚠️ escolha a foto da peça'; WH.statusOk = false; whRender(); return;
    }
    WH.busy = 'add'; WH.status = ''; whRender();
    try {
      const b64 = await new Promise((resolve, reject) => {
        const fr = new FileReader();
        fr.onload = () => resolve(String(fr.result || '').split(',')[1] || '');
        fr.onerror = reject;
        fr.readAsDataURL(WH.file);
      });
      const KEYMAP = { marca: 'brand', preco: 'price', ocasiao: 'piece_occasion', notas: 'comments' };
      const fields = {};
      Object.keys(WH.form).forEach((k) => {
        const v = (WH.form[k] || '').trim();
        if (v) fields[KEYMAP[k] || k] = v;
      });
      const out = await whPost('/create', { filename: WH.file.name, data: b64, fields });
      WH.status = '✓ peça criada na Whering (' + out.whering.id + '). O Whering tira o fundo e ' +
        'classifica em ~1 min — ela aparece sozinha no grid.';
      WH.statusOk = true;
      WH.file = null;
      WH.form = { marca: '', preco: '', ocasiao: '', notas: '' };
      setTimeout(() => { WH.loaded = false; whRender(); }, 70000);
    } catch (e) {
      WH.status = '⚠️ ' + e.message; WH.statusOk = false;
    }
    WH.busy = '';
    WH.loaded = false;
    whRender();
  }

  function whAddCard() {
    const auth = (WH.data || {}).auth || {};
    const card = el('div', 'card');
    card.appendChild(el('h3', '', '➕ adicionar peça'));
    if (!auth.connected) {
      card.appendChild(el('div', 'empty', 'Pra adicionar ou apagar de verdade na conta, entre na Whering aqui em cima.'));
      return card;
    }
    card.appendChild(el('div', 'small muted',
      'Manda a foto e pronto: o Whering tira o fundo e classifica sozinho. ' +
      'Os campos abaixo são opcionais (marca, preço, ocasião, notas).'));
    const form = el('div', 'ev-form wh-form');

    const fileField = el('label', 'field wide');
    fileField.innerHTML = '<span class="field-label">foto da peça</span>';
    const inp = el('input');
    inp.type = 'file'; inp.accept = 'image/png,image/jpeg,image/webp';
    inp.addEventListener('change', () => { WH.file = (inp.files || [])[0] || null; });
    fileField.appendChild(inp);
    form.appendChild(fileField);

    const textField = (label, key, ph) => {
      const f = el('label', 'field');
      f.innerHTML = '<span class="field-label">' + esc(label) + '</span>';
      const i2 = el('input');
      i2.type = 'text'; i2.placeholder = ph || ''; i2.value = WH.form[key] || '';
      i2.addEventListener('input', () => { WH.form[key] = i2.value; });
      f.appendChild(i2);
      return f;
    };
    form.appendChild(textField('marca', 'marca', 'ex.: Zara'));
    form.appendChild(textField('preço (R$)', 'preco', 'ex.: 120'));

    const selField = el('label', 'field');
    selField.innerHTML = '<span class="field-label">ocasião</span>';
    const sel = el('select', 'wh-select');
    sel.innerHTML = '<option value="">—</option>' + WH_OCASIOES.map((o) =>
      '<option value="' + o + '"' + (WH.form.ocasiao === o ? ' selected' : '') + '>' + o + '</option>').join('');
    sel.addEventListener('change', () => { WH.form.ocasiao = sel.value; });
    selField.appendChild(sel);
    form.appendChild(selField);

    const notes = el('label', 'field wide');
    notes.innerHTML = '<span class="field-label">notas</span>';
    const ta = el('textarea');
    ta.rows = 2; ta.value = WH.form.notas || '';
    ta.addEventListener('input', () => { WH.form.notas = ta.value; });
    notes.appendChild(ta);
    form.appendChild(notes);
    card.appendChild(form);

    const row = el('div', 'row wrap ev-actions');
    const go = el('button', 'btn-neon', WH.busy === 'add' ? 'enviando…' : 'adicionar na Whering');
    go.disabled = !!WH.busy;
    go.addEventListener('click', whCreate);
    row.appendChild(go);
    row.appendChild(el('span', 'tiny dim', 'a foto vai pro armazenamento da Whering, não fica no QG'));
    card.appendChild(row);
    return card;
  }

  function renderGuardaRoupa(main) {
    WH.mounted = true;
    if (!WH.loaded && !WH.loading) {
      WH.loading = true;
      whLoad().then(() => { WH.loaded = true; WH.loading = false; whRender(); })
        .catch((e) => {
          WH.loading = false;
          main.innerHTML = '';
          main.appendChild(el('div', 'banner', '⚠️ ' + esc(e.message || String(e))));
        });
    }
    if (!WH.loaded) {
      main.appendChild(el('div', 'card',
        '<div class="skel" style="width:40%"></div><div class="skel" style="width:72%"></div>' +
        '<div class="skel" style="width:30%"></div>'));
      return;
    }

    const d = WH.data || {};
    const auth = d.auth || {};
    const head = el('div', 'card tight');
    const row = el('div', 'row spread wrap');
    row.appendChild(el('h3', '', '👚 Guarda-roupa'));
    const link = el('a', 'btn-sm', 'Whering ↗');
    link.href = 'https://app.whering.co.uk/profile/anapbastos/pieces';
    link.target = '_blank'; link.rel = 'noopener';
    row.appendChild(link);
    head.appendChild(row);
    head.appendChild(el('div', 'small muted',
      `<b>${(d.total || 0)}</b> peça(s) · espelho de ${esc(d.atualizado || '').replace('T', ' ').slice(0, 16)}`));

    const acts = el('div', 'row wrap ev-actions');
    if (auth.connected) {
      acts.appendChild(el('span', 'chip neon', '✓ Whering conectado'));
      const off = el('button', 'btn-sm danger', 'sair da conta');
      off.addEventListener('click', async () => {
        if (!confirm('Desconectar a conta do Whering? Pra apagar/adicionar de novo vai precisar entrar de novo.')) return;
        try {
          await whPost('/logout', {});
          WH.status = '✓ conta desconectada'; WH.statusOk = true;
        } catch (e) { WH.status = '⚠️ ' + e.message; WH.statusOk = false; }
        WH.loaded = false; whRender();
      });
      acts.appendChild(off);
    }
    const syncBtn = el('button', 'btn-sm', WH.busy === 'sync' ? 'sincronizando…' : '↻ sincronizar Whering');
    syncBtn.disabled = !!WH.busy;
    syncBtn.addEventListener('click', async () => {
      if (WH.busy) return;
      WH.busy = 'sync';
      whRender();
      try {
        const out = await whPost('/sync', {});
        WH.data = Object.assign({}, WH.data, out);
        WH.status = '✓ sync: ' + (out.total || 0) + ' peça(s)'; WH.statusOk = true;
      } catch (e) { WH.status = '⚠️ ' + e.message; WH.statusOk = false; }
      WH.busy = '';
      whRender();
    });
    acts.appendChild(syncBtn);
    head.appendChild(acts);
    if (WH.status) head.appendChild(el('div', 'banner' + (WH.statusOk ? ' ok' : ''), esc(WH.status)));
    main.appendChild(head);
    if (!auth.connected) main.appendChild(whLoginCard());

    if (WH.open) {
      const p = (d.pieces || []).find((x) => x.id === WH.open);
      if (p) main.appendChild(whDetail(p));
    }
    main.appendChild(whAddCard());

    const bar = el('div', 'card tight wh-bar');
    const search = el('input', 'wh-search');
    search.type = 'search';
    search.placeholder = 'buscar por peça, cor, tag, marca…';
    search.value = WH.q;
    search.addEventListener('input', () => { WH.q = search.value; whGridRefresh(); });
    bar.appendChild(search);

    const selects = el('div', 'row wrap');
    const catSel = el('select', 'wh-select');
    catSel.innerHTML = '<option value="">todas as categorias</option>' +
      (d.categorias || []).map((c) =>
        `<option value="${esc(c.nome)}"${WH.cat === c.nome ? ' selected' : ''}>${esc(c.nome)} (${c.count})</option>`).join('');
    catSel.addEventListener('change', () => { WH.cat = catSel.value; WH.open = null; whRender(); });
    selects.appendChild(catSel);
    const corSel = el('select', 'wh-select');
    corSel.innerHTML = '<option value="">todas as cores</option>' +
      (d.cores || []).map((c) =>
        `<option value="${esc(c.nome)}"${WH.cor === c.nome ? ' selected' : ''}>${esc(c.nome)} (${c.count})</option>`).join('');
    corSel.addEventListener('change', () => { WH.cor = corSel.value; WH.open = null; whRender(); });
    selects.appendChild(corSel);
    bar.appendChild(selects);

    const toggles = el('div', 'row wrap');
    toggles.appendChild(whPill('⭐ favoritas', WH.fav, () => { WH.fav = !WH.fav; WH.open = null; whRender(); }));
    toggles.appendChild(whPill('nunca usadas', WH.unused, () => { WH.unused = !WH.unused; WH.open = null; whRender(); }));
    const clear = el('button', 'chip toggle', 'limpar filtros');
    clear.type = 'button';
    clear.addEventListener('click', () => {
      WH.q = ''; WH.cat = ''; WH.cor = ''; WH.fav = false; WH.unused = false; WH.open = null;
      whRender();
    });
    toggles.appendChild(clear);
    bar.appendChild(toggles);
    main.appendChild(bar);

    const gridWrap = el('div', '');
    gridWrap.id = 'whGridWrap';
    main.appendChild(gridWrap);
    whGridFill();
  }

  function whGridFill() {
    const wrap = $('#whGridWrap');
    if (!wrap) return;
    wrap.innerHTML = '';
    const list = whFiltered();
    const count = el('div', 'small muted wh-count', `<b>${list.length}</b> peça(s) na tela`);
    wrap.appendChild(count);
    if (!list.length) {
      wrap.appendChild(el('div', 'card', '<div class="empty">Nada com esse filtro.</div>'));
      return;
    }
    const grid = el('div', 'wh-grid');
    list.forEach((p) => grid.appendChild(whCard(p)));
    wrap.appendChild(grid);
  }

  function whGridRefresh() {
    whGridFill();
  }


  // ---------------------------------------------------------------- Música
  // Aba Música = SoundCloud, Mídia kit e Eventos (dentro de "DJ") + Tabs.
  // "Posts DJ" saiu: o Eventos já cobre publicar no site.
  const MUSIC_SUBS = [['dj', 'DJ'], ['tabs', 'Tabs']];
  const DJ_SUBS = [['soundcloud', 'SoundCloud'], ['midia', 'Mídia kit'], ['eventos', 'Eventos']];

  function subBar(items, active, onPick, activeCls) {
    const bar = el('div', 'subbar');
    for (const [key, label] of items) {
      const b = el('button', 'chip' + (key === active ? ' ' + (activeCls || 'neon') : ''), esc(label));
      b.dataset.sub = key;
      b.addEventListener('click', () => onPick(key));
      bar.appendChild(b);
    }
    return bar;
  }

  function resetTabState(t) {
    if (t !== 'roteiros') { WR.mounted = false; }
    else if (!WR.open) { WR.loaded = false; WR.loading = false; }
    if (t !== 'guardaroupa') { WH.mounted = false; } else { WH.loaded = false; WH.loading = false; }
    if (t === 'caixa' && CAIXA_VIEW === 'wa') { ZAP.loaded = false; ZAP.loading = false; }
    else { ZAP.mounted = false; ZAP.loaded = false; ZAP.loading = false; }
    if (t === 'musica') {
      if (MUS === 'tabs') { SH.loaded = false; SH.loading = false; return; }
      if (MUS === 'dj') {
        if (MUS_DJ === 'eventos') { EV.loaded = false; EV.loading = false; }
        if (MUS_DJ === 'midia') { MK.loaded = false; MK.loading = false; }
        if (MUS_DJ === 'soundcloud') { SC.loaded = false; SC.loading = false; }
      }
    }
  }

  function renderMusica(main) {
    const wrap = el('div', 'music');
    wrap.appendChild(subBar(MUSIC_SUBS, MUS, (key) => {
      MUS = key;
      FORCE_RENDER = true;
      resetTabState('musica');
      render();
    }));
    const body = el('div', 'music-body');
    wrap.appendChild(body);
    main.appendChild(wrap);
    if (MUS === 'tabs') { renderTabs(body); return; }
    body.appendChild(subBar(DJ_SUBS, MUS_DJ, (key) => {
      MUS_DJ = key;
      FORCE_RENDER = true;
      resetTabState('musica');
      render();
    }, 'cyan'));
    const pane = el('div', 'dj-pane');
    body.appendChild(pane);
    if (MUS_DJ === 'eventos') renderEventos(pane);
    else if (MUS_DJ === 'midia') renderMidiaKit(pane);
    else renderSoundCloudTab(pane);
  }

  $('#tabs').addEventListener('click', (ev) => {
    const b = ev.target.closest('.tab');
    if (!b) return;
    TAB = b.dataset.tab;
    FORCE_RENDER = true;
    resetTabState(TAB);
    document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('on', t === b));
    render();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  $('#refreshBtn').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.classList.add('spin');
    try {
      await fetch(API + '/refresh', { method: 'POST' });
      const data = await fetchState();
      if (data) { STATE = data; render(); }
    } finally {
      btn.classList.remove('spin');
    }
  });

  $('#logoutBtn').addEventListener('click', async () => {
    await fetch(BASE + '/logout', { method: 'POST' });
    location.href = BASE + '/login';
  });

  // Backspace / Delete com um e-mail aberto = excluir (só teclado).
  document.addEventListener('keydown', mailDeleteHotkey, true);

  boot();
  setInterval(async () => {
    if (document.hidden) return;
    const data = await fetchState();
    if (data) { STATE = data; render(); }
  }, 5 * 60 * 1000);
})();
