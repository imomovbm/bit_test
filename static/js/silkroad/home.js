// Ipak Yoʻli bosh sahifasi: yangi xona, kod bilan qoʻshilish, tezkor oʻyin, ochiq xonalar (jonli roʻyxat), oʻyinlar tarixi.
import { h, icon, spinner, emptyState, fmtDate } from '../lib.js';
import { api } from '../api.js';
import { openSocket } from './net.js';
import { settingsForm } from './lobby.js';
import { T } from './text.js';
import { normCode, CODE_RE, formatCode, accuracy } from './rules.js';

/** root ga chizadi; ctx — ilova konteksti ({user, navigate}). Qaytaradi tozalash funksiyasi. */
export function homeScreen(root, ctx) {
  let alive = true;
  let sock = null;
  let info = null;
  let roomsBox = null;
  root.append(h('div.card', spinner(T.loading)));

  function fail(e) {
    root.replaceChildren(emptyState('wifiOff', T.loadError, e && e.message ? e.message : '', h('button.btn.primary', { type: 'button', onclick: load }, icon('refresh', 16), T.retry)));
  }

  async function load() {
    try {
      info = await api('/api/silkroad/info');
    } catch (e) {
      if (alive) fail(e);
      return;
    }
    if (!alive) return;
    build();
    connect();
    loadHistory();
  }

  // ---------------------------------------------------------------- qurish
  function build() {
    const name = info.nameUz || T.fallbackName;
    const usable = info.topics.filter((t) => t.questionCount >= 1);
    const sections = [h('div.page-head', h('div', h('h1', name), h('p.muted', T.tagline)))];

    if (info.myRoom) {
      sections.push(h('div.alert.info.sr-myroom', icon('zap', 18),
        h('div', h('b', T.myRoomTitle), h('div', T.myRoomLead(formatCode(info.myRoom.code)))),
        h('a.btn.primary', { href: `#/silkroad/${info.myRoom.code}` }, T.myRoomGo)));
    }

    // ---- kod bilan qoʻshilish
    const codeInput = h('input.sr-code-input', {
      type: 'text', id: 'sr-join-code', autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', maxlength: '12',
      placeholder: T.codePlaceholder, 'aria-label': T.codeLabel, inputmode: 'text',
    });
    const joinErr = h('div.field-error', { role: 'alert' });
    const joinBtn = h('button.btn.primary', { type: 'submit' }, T.join);
    const joinForm = h('form.sr-join', { novalidate: true }, h('div.input-row', codeInput, joinBtn), joinErr);
    joinForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const code = normCode(codeInput.value);
      joinErr.textContent = '';
      if (!CODE_RE.test(code)) {
        joinErr.textContent = T.err.code;
        codeInput.focus();
        return;
      }
      joinBtn.disabled = true;
      try {
        await api(`/api/silkroad/rooms/${encodeURIComponent(code)}`);       // xona bormi? (xatoni shu yerda koʻrsatamiz)
        ctx.navigate(`/silkroad/${code}`);
      } catch (err) {
        joinErr.textContent = err.message;
      } finally {
        joinBtn.disabled = false;
      }
    });
    const joinCard = h('div.card', h('h2.sr-h2', icon('link', 18), T.joinTitle), h('p.sr-hint', T.joinLead), joinForm);
    sections.push(joinCard);

    if (!usable.length) {
      sections.push(emptyState('book', T.noTopics));
      root.replaceChildren(h('section.screen.sr-home', ...sections));
      return;
    }

    // ---- yangi xona
    const firstValid = usable.find((t) => t.questionCount >= info.minQuestions);
    const form = settingsForm({
      limits: info.limits, topics: usable, minQuestions: info.minQuestions,
      values: { topics: firstValid ? [firstValid.id] : [] },
    });
    const createBtn = h('button.btn.primary.lg.block', { type: 'button' }, icon('plus', 18), T.create);
    const createErr = h('div.field-error', { role: 'alert' });
    const paintCreate = () => { createBtn.disabled = !form.valid(); };
    form.el.addEventListener('change', paintCreate);
    form.el.addEventListener('input', paintCreate);
    paintCreate();
    createBtn.addEventListener('click', async () => {
      createBtn.disabled = true;
      createErr.textContent = '';
      try {
        const res = await api('/api/silkroad/rooms', { method: 'POST', body: form.get() });
        ctx.navigate(`/silkroad/${res.room.code}`);
      } catch (e) {
        createErr.textContent = e.message;
        paintCreate();
      }
    });
    const createCard = h('div.card.sr-create', h('h2.sr-h2', icon('plus', 18), T.createTitle), h('p.sr-hint', T.createLead), form.el, createErr, createBtn);

    // ---- tezkor oʻyin
    const quickValid = usable.filter((t) => t.questionCount >= info.minQuestions);
    const quickSel = h('select.sr-select', { 'aria-label': T.topicsLabel }, quickValid.map((t) => h('option', { value: String(t.id) }, `${t.name} · ${T.topicQuestions(t.questionCount)}`)));
    const quickBtn = h('button.btn.accent', { type: 'button', disabled: !quickValid.length }, icon('zap', 16), T.quick);
    const quickErr = h('div.field-error', { role: 'alert' });
    quickBtn.addEventListener('click', async () => {
      quickBtn.disabled = true;
      quickErr.textContent = '';
      try {
        const res = await api('/api/silkroad/quick', { method: 'POST', body: { topicId: Number(quickSel.value) } });
        ctx.navigate(`/silkroad/${res.room.code}`);
      } catch (e) {
        quickErr.textContent = e.message;
        quickBtn.disabled = false;
      }
    });
    const quickCard = quickValid.length
      ? h('div.card', h('h2.sr-h2', icon('zap', 18), T.quickTitle), h('p.sr-hint', T.quickLead), h('div.input-row', quickSel, quickBtn), quickErr)
      : null;

    // ---- ochiq xonalar
    roomsBox = h('div.sr-rooms', { 'aria-live': 'polite' }, h('p.sr-hint', T.noOpen));
    const openCard = h('div.card', h('h2.sr-h2', icon('users', 18), T.openTitle), roomsBox);

    const rules = h('details.card.sr-rules-card', h('summary', icon('help', 18), T.rulesTitle), h('ol.sr-rules', T.rules.map((r) => h('li', r))));
    historyBox = h('div.sr-history');
    hostedBox = ctx.user && ctx.user.isTeacher ? h('div.sr-history') : null;

    root.replaceChildren(h('section.screen.sr-home', ...sections,
      h('div.sr-home-grid',
        h('div.sr-col', createCard),
        h('div.sr-col', quickCard, openCard, rules,
          h('div.card', h('h2.sr-h2', icon('history', 18), T.historyTitle), historyBox),
          hostedBox ? h('div.card', h('h2.sr-h2', icon('teacher', 18), T.hostedTitle), h('p.sr-hint', T.hostedLead), hostedBox) : null))));
    renderRooms(null);
  }

  let historyBox = null;
  let hostedBox = null;

  // ---------------------------------------------------------------- jonli ochiq xonalar
  function renderRooms(list) {
    if (!roomsBox) return;
    if (!list || !list.length) {
      roomsBox.replaceChildren(h('p.sr-hint', T.noOpen));
      return;
    }
    roomsBox.replaceChildren(...list.map((r) => h('div.sr-room',
      h('div.sr-room-main', h('b', r.topics.join(', ')), h('span.sr-hint', T.openMeta(r.host, r.players, r.max)),
        h('span.sr-hint', T.openSettings(r.qSecs, r.rounds, r.coins))),
      h('a.btn.primary', { href: `#/silkroad/${r.code}` }, T.join))));
  }

  function connect() {
    sock = openSocket({
      hello: null,
      onOpen: (raw) => raw('rooms:sub'),
      onMessage: (t, d) => {
        if (t === 'rooms' && Array.isArray(d)) renderRooms(d);
      },
      onStatus: () => {},
    });
  }

  // ---------------------------------------------------------------- tarix
  async function loadHistory() {
    try {
      const mine = await api('/api/silkroad/history');
      if (alive && historyBox) paintHistory(historyBox, mine.games, true);
      if (hostedBox) {
        const hosted = await api('/api/silkroad/hosted');
        if (alive) paintHistory(hostedBox, hosted.games, false);
      }
    } catch (e) {
      if (alive && historyBox) historyBox.replaceChildren(h('p.sr-hint', e.message || T.loadError));
    }
  }

  function paintHistory(box, games, personal) {
    if (!games.length) {
      box.replaceChildren(h('p.sr-hint', T.historyEmpty));
      return;
    }
    const uid = ctx.user && ctx.user.id;
    box.replaceChildren(h('ul.sr-hist', games.map((g) => {
      const mineRow = g.results.find((r) => r.userId === uid);
      const head = personal && mineRow
        ? h('b', T.historyRow(mineRow.place, g.players))
        : h('b', T.hostedRow(g.code, g.players));
      const meta = personal && mineRow
        ? T.historyMeta(mineRow.nw, accuracy(mineRow.correct, mineRow.wrong))
        : g.results.map((r) => `${r.place}. ${r.login || '—'} (${accuracy(r.correct, r.wrong)}%)`).join(' · ');
      return h('li', h('div.sr-hist-top', head, h('span.sr-hint', fmtDate(g.ended_at))), h('div.sr-hint', g.topics.join(', ')), h('div.sr-hint', meta));
    })));
  }

  load();
  return () => {
    alive = false;
    if (sock) sock.close();
  };
}
