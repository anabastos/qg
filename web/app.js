/* QG — front-end (vanilla, sem build). Todo dado vem de /qg/api/state. */
(() => {
  const BASE = document.querySelector('script[src$="app.js"]').src.replace(/\/static\/app\.js.*$/, '');
  const API = BASE + '/api';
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

  let STATE = null;
  let TAB = 'hoje';
  let CAIXA_VIEW = 'mail';
  let MAIL_ALL = false;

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
    const res = await fetch(API + '/state', { headers: { 'Accept': 'application/json' } });
    if (res.status === 401) { location.href = BASE + '/login'; return null; }
    const data = await res.json().catch(() => null);
    if (!data) return null;
    if (data.pending) return null;
    return data;
  }

  async function boot() {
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
  function render() {
    if (!STATE) return;
    $('#dateSub').textContent = STATE.date_short + ' · ' + STATE.clock;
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
    }[TAB];
    view(main);
    $('#footer').textContent = 'QG · dados de ' + (STATE.generated_at || '').slice(11, 16) +
      ' · atualiza sozinho a cada 15 min';
  }

  // --------------------------------------------------------------------- Hoje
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

    // próximo compromisso
    const next = ag.next;
    if (next) {
      const c = el('div', 'card');
      c.style.marginTop = '12px';
      const r = next.route;
      c.innerHTML = `<h2>Próximo</h2>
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
      main.appendChild(c);
    } else if (agendaOff) {
      main.appendChild(connectCalendarCard());
    } else {
      const c = el('div', 'card tight');
      c.style.marginTop = '12px';
      c.innerHTML = '<div class="small muted">Nada mais marcado hoje. 🎉</div>';
      main.appendChild(c);
    }

    // grid: agenda de hoje + ciclo
    const grid = el('div', 'grid two');
    grid.style.marginTop = '12px';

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
      grid.appendChild(todayCard);
    }

    const cyCard = el('div', 'card');
    cyCard.innerHTML = `<h2>Ciclo</h2>`;
    if (cy.ok) {
      cyCard.appendChild(el('div', 'row wrap', `
        <div class="ring" style="width:96px;height:96px">${ringSvg(cy.day, cy.cycle_len, 96)}</div>
        <div>
          <div style="font-size:17px;font-weight:600">${cy.phase_emoji} ${esc(cy.phase_label)}</div>
          <div class="small muted">dia ${cy.day} de ~${cy.cycle_len}</div>
          <div class="small" style="margin-top:6px">${cy.days_to_period >= 0
            ? `próxima menstruação <b style="color:var(--pink)">${esc(cy.next_period_label)}</b> · ${relDays(cy.days_to_period)}`
            : `menstruação atrasada ${Math.abs(cy.days_to_period)} dia(s)`}</div>
          ${cy.pms.active ? '<div class="chip orchid" style="margin-top:8px">🌙 janela de TPM ativa</div>' : ''}
          ${cy.fertile.active ? '<div class="chip neon" style="margin-top:8px">🌱 janela fértil</div>' : ''}
        </div>`));
    } else {
      cyCard.appendChild(el('div', 'empty', 'sem dados de ciclo'));
    }
    grid.appendChild(cyCard);
    main.appendChild(grid);

    // grid: tarefas + caixa
    const grid2 = el('div', 'grid two');
    grid2.style.marginTop = '12px';

    const tcard = el('div', 'card');
    const open = (todo.items || []).filter((t) => !t.done).slice(0, 5);
    tcard.innerHTML = `<h2>Tarefas · ${todo.open || 0} abertas</h2>`;
    if (!open.length) tcard.appendChild(el('div', 'empty', 'Tudo em ordem.'));
    else {
      const l = el('div', 'list');
      for (const t of open) l.appendChild(todoRow(t, true));
      tcard.appendChild(l);
    }
    grid2.appendChild(tcard);

    const box = el('div', 'card');
    box.innerHTML = `<h2>Caixa</h2>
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
    grid2.appendChild(box);
    main.appendChild(grid2);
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
  function renderAgenda(main) {
    const ag = STATE.agenda || {};
    const days = ag.days || [];
    if (!ag.ok || !days.length) {
      main.appendChild(ag.needs_login
        ? connectCalendarCard()
        : el('div', 'card', '<div class="empty">agenda indisponível agora</div>'));
      return;
    }
    const legend = el('div', 'row wrap');
    legend.style.marginBottom = '12px';
    legend.innerHTML = `<span class="chip pink">🩸 menstruação prevista</span>
      <span class="chip neon">🌱 janela fértil</span><span class="chip cyan">🥚 ovulação</span>
      <span class="chip orchid">🌙 TPM</span>`;
    main.appendChild(legend);

    for (const d of days) {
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

    // padrões
    if ((cy.patterns || []).length) {
      const pat = el('div', 'card');
      pat.style.marginTop = '12px';
      pat.innerHTML = '<h2>O que você costuma sentir</h2>';
      const l = el('div', 'list');
      for (const p of cy.patterns) l.appendChild(el('div', 'small muted', '• ' + esc(p)));
      pat.appendChild(l);
      main.appendChild(pat);
    }

    // relatório completo
    const rep = el('div', 'card');
    rep.style.marginTop = '12px';
    rep.innerHTML = '<h2>Leitura do ciclo</h2><div class="md">' + mdToHtml(cy.report_text || '') + '</div>';
    main.appendChild(rep);
  }

  // ------------------------------------------------------------------ Tarefas
  function todoRow(t, interactive) {
    const row = el('div', 'todo' + (t.done ? ' done' : '') + (t.pending ? ' pending' : ''));
    row.innerHTML = `<div class="box">✓</div><div class="txt">${esc(t.text)}</div>`;
    if (interactive) {
      row.addEventListener('click', async () => {
        if (t.pending) return;
        t.pending = true;
        row.classList.add('pending');
        try {
          const res = await fetch(API + '/todo/toggle', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: t.id, done: !t.done }),
          });
          const data = await res.json();
          if (data.ok) { STATE.todos = data.todos; render(); return; }
          alert(data.error || 'não deu');
        } catch (e) { alert('falha de rede'); }
        t.pending = false;
        row.classList.remove('pending');
      });
    }
    return row;
  }

  function renderTarefas(main) {
    const todo = STATE.todos || {};
    const open = (todo.items || []).filter((t) => !t.done);
    const done = (todo.items || []).filter((t) => t.done);
    const card = el('div', 'card');
    card.innerHTML = `<h2>${open.length} abertas · ${done.length} feitas</h2>`;
    if (!open.length) card.appendChild(el('div', 'empty', 'Nada pendente. 🎉'));
    else {
      const l = el('div', 'list');
      for (const t of open) l.appendChild(todoRow(t, true));
      card.appendChild(l);
    }
    main.appendChild(card);

    if (done.length) {
      const d = el('details', 'card');
      d.style.marginTop = '12px';
      d.innerHTML = `<summary style="cursor:pointer;color:var(--ink-dim);font-size:13px">✅ feitas (${done.length})</summary>`;
      const l = el('div', 'list');
      l.style.marginTop = '12px';
      for (const t of done) l.appendChild(todoRow(t, true));
      d.appendChild(l);
      main.appendChild(d);
    }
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
  function renderCaixa(main) {
    const seg = el('div', 'seg');
    seg.innerHTML = `<button class="${CAIXA_VIEW === 'mail' ? 'on' : ''}" data-v="mail">E-mails</button>
      <button class="${CAIXA_VIEW === 'wa' ? 'on' : ''}" data-v="wa">WhatsApp</button>`;
    seg.addEventListener('click', (ev) => {
      const b = ev.target.closest('button');
      if (!b) return;
      CAIXA_VIEW = b.dataset.v;
      render();
    });
    main.appendChild(seg);

    if (CAIXA_VIEW === 'mail') {
      const mail = STATE.email || {};
      const card = el('div', 'card');
      const accs = (mail.accounts || []).map((a) =>
        `<span class="chip ${a.priority ? 'neon' : ''}">${esc(a.name)} ${a.ok ? a.count : '—'}${a.unread ? ` · ${a.unread} novos` : ''}</span>`).join(' ');
      card.innerHTML = `<h2>${mail.total || 0} e-mails · últimas ${mail.hours || 24}h</h2><div class="row wrap" style="margin-bottom:14px">${accs}</div>`;
      const items = mail.items || [];
      const shown = MAIL_ALL ? items : items.slice(0, 18);
      if (!items.length) card.appendChild(el('div', 'empty', 'Nada novo.'));
      for (const m of shown) {
        const row = el('div', 'mail' + (m.unread ? ' unread' : ' dimmed'));
        row.innerHTML = `<div class="dot"></div>
          <div class="body">
            <div class="row spread"><span class="from">${esc(m.from)}</span><span class="time">${esc(m.hm)}</span></div>
            <div class="subj">${esc(m.subject)}</div>
            <div class="tiny dim">${esc(m.account)}${m.attach ? ' · 📎' : ''}${m.unread ? ' · não lido' : ''}</div>
          </div>`;
        card.appendChild(row);
      }
      if (items.length > shown.length) {
        const more = el('button', 'icon-btn', '＋ ' + (items.length - shown.length));
        more.style.width = 'auto';
        more.style.marginTop = '10px';
        more.addEventListener('click', () => { MAIL_ALL = true; render(); });
        card.appendChild(more);
      }
      if ((mail.errors || []).length) card.appendChild(el('div', 'small', '⚠️ ' + esc(mail.errors.join(' · '))));
      main.appendChild(card);
    } else {
      const wa = STATE.whatsapp || {};
      if ((wa.pending || []).length) {
        const p = el('div', 'card');
        p.innerHTML = '<h2>⏳ No vácuo (esperando você)</h2>';
        const l = el('div', 'list');
        for (const c of wa.pending) {
          l.appendChild(el('div', 'wa', `<div style="flex:1;min-width:0">
            <div class="row spread"><span class="who">${esc(c.name)}</span><span class="when">${esc(c.hm)} · ${c.waiting_h}h</span></div>
            <div class="msg">${esc(c.last)}</div></div>`));
        }
        p.appendChild(l);
        main.appendChild(p);
      }
      const card = el('div', 'card');
      card.style.marginTop = '12px';
      card.innerHTML = `<h2>${wa.total || 0} mensagens · ${wa.chats_total || 0} conversas · ${wa.hours || 24}h</h2>`;
      const l = el('div', 'list');
      for (const c of (wa.chats || [])) {
        l.appendChild(el('div', 'wa', `<div style="flex:1;min-width:0">
          <div class="row spread">
            <span class="who">${c.group ? '👥 ' : ''}${esc(c.name)}${c.count > 1 ? ` <span class="dim tiny">(${c.count})</span>` : ''}</span>
            <span class="when">${esc(c.hm)}</span>
          </div>
          <div class="msg">${c.from_me ? '<span class="dim">você:</span> ' : (c.group && c.sender ? esc(c.sender) + ': ' : '')}${esc(c.last)}</div>
        </div>`));
      }
      if (!(wa.chats || []).length) l.appendChild(el('div', 'empty', 'Sem mensagens na janela.'));
      card.appendChild(l);
      main.appendChild(card);
    }
  }

  // --------------------------------------------------------------------- boot
  $('#tabs').addEventListener('click', (ev) => {
    const b = ev.target.closest('.tab');
    if (!b) return;
    TAB = b.dataset.tab;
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

  boot();
  setInterval(async () => {
    if (document.hidden) return;
    const data = await fetchState();
    if (data) { STATE = data; render(); }
  }, 5 * 60 * 1000);
})();
