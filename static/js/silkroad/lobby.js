// Ipak Yoʻli: sozlamalar shakli (xona yaratishda va kutish xonasida ega uchun) va kutish xonasi (kod, QR, oʻyinchilar, belgi).
import { h, icon, toast, confirmDialog, copyText } from '../lib.js';
import { AVATARS, avatarEmoji } from '../octagon/common.js';
import { T } from './text.js';
import { formatCode } from './rules.js';

const ROUND_CHOICES = [8, 10, 15, 20, 25, 30, 40];
const AUTO = 'auto';   // oʻyin uzunligi oʻyin boshlanganda oʻtirganlar soniga qarab (server: silkroad_settings.auto_rounds)

/** Oʻyin uzunligi matni: «auto», 0 (oxirgi qolguncha) yoki raundlar soni. autoRounds — limits.autoRounds ({"2": 25, "3": 15, …}). */
function roundsText(rounds, autoRounds) {
  if (rounds === AUTO) return autoRounds ? T.roundsAutoN(autoRounds['2'], autoRounds['4']) : T.roundsAuto;
  return rounds ? T.roundsN(rounds) : T.roundsLast;
}

let uid = 0;
const nextId = (p) => `${p}${++uid}`;

function field(label, control, hint, id) {
  return h('div.sr-field', h('label.sr-label', { for: id }, label), control, hint ? h('div.sr-hint', hint) : null);
}

/**
 * Xona sozlamalari shakli. limits — serverdan ({players, qSecs, coins, maxRounds, topicsMax, jailFails, defaults, autoRounds});
 * topics — [{id, name, questionCount}]; values — joriy qiymatlar; onChange(kalit, qiymat, hammasi).
 * Qaytaradi {el, get(), set(values)}: set — DOM ni qayta qurmasdan qiymatlarni yangilaydi (kutish xonasida server yangilanishi).
 */
export function settingsForm({ limits, topics, minQuestions, values, onChange }) {
  const cur = { ...limits.defaults, ...values };
  const emit = (key) => onChange && onChange(key, cur[key], { ...cur });
  const qOf = (ids) => ids.reduce((n, id) => n + ((topics.find((t) => t.id === id) || {}).questionCount || 0), 0);

  // ---- mavzular
  const sum = h('div.sr-hint.sr-topic-sum', { role: 'status' });
  const checks = new Map();
  const rows = topics.map((t) => {
    const cb = h('input', { type: 'checkbox', value: String(t.id), checked: cur.topics.includes(t.id) });
    checks.set(t.id, cb);
    cb.addEventListener('change', () => {
      const set = new Set(cur.topics);
      if (cb.checked) set.add(t.id);
      else set.delete(t.id);
      cur.topics = topics.map((x) => x.id).filter((id) => set.has(id));
      paintTopics();
      emit('topics');
    });
    return { t, el: h('label.sr-topic', cb, h('span.sr-topic-name', t.name), h('span.sr-topic-n', T.topicQuestions(t.questionCount))) };
  });
  function paintTopics() {
    const full = cur.topics.length >= limits.topicsMax;
    for (const [id, cb] of checks) {
      cb.checked = cur.topics.includes(id);
      cb.disabled = full && !cb.checked;
    }
    const q = qOf(cur.topics);
    sum.textContent = `${T.topicsCount(cur.topics.length, q)}. ${T.topicsHint(minQuestions)}`;
    sum.classList.toggle('bad', cur.topics.length > 0 && q < minQuestions);
  }
  const search = topics.length > 8
    ? h('input.sr-search', { type: 'search', placeholder: T.topicSearch, 'aria-label': T.topicSearch, autocomplete: 'off' })
    : null;
  if (search) {
    search.addEventListener('input', () => {
      const needle = search.value.trim().toLowerCase();
      for (const r of rows) r.el.hidden = !!needle && !r.t.name.toLowerCase().includes(needle);
    });
  }
  const topicList = h('div.sr-topics', { role: 'group', 'aria-label': T.topicsLabel }, rows.map((r) => r.el));

  // ---- oʻyinchilar soni
  const segBtns = [];
  const [pMin, pMax] = limits.players;
  const seg = h('div.sr-seg', { role: 'radiogroup', 'aria-label': T.playersLabel });
  for (let n = pMin; n <= pMax; n++) {
    const b = h('button.sr-seg-btn', { type: 'button', role: 'radio', onclick: () => { cur.players = n; paintPlayers(); emit('players'); } }, String(n));
    segBtns.push([n, b]);
    seg.append(b);
  }
  function paintPlayers() {
    for (const [n, b] of segBtns) {
      b.setAttribute('aria-checked', String(n === cur.players));
      b.classList.toggle('on', n === cur.players);
    }
  }

  // ---- slayderlar
  const slider = (key, [min, max], step, fmt) => {
    const id = nextId('sr-r');
    const out = h('output.sr-out', { for: id });
    const input = h('input', { type: 'range', id, min: String(min), max: String(max), step: String(step), value: String(cur[key]) });
    input.addEventListener('input', () => { out.textContent = fmt(Number(input.value)); });
    input.addEventListener('change', () => { cur[key] = Number(input.value); emit(key); });
    const paint = () => { input.value = String(cur[key]); out.textContent = fmt(cur[key]); };
    paint();
    return { id, paint, el: h('div.sr-range', input, out) };
  };
  const qSecs = slider('q_secs', limits.qSecs, 5, (n) => T.secondsShort(n));
  const coins = slider('coins', limits.coins, 100, (n) => String(n));

  // ---- tanlovlar
  const select = (key, options, id) => {
    const el = h('select.sr-select', { id });
    for (const [value, label] of options) el.append(h('option', { value: String(value) }, label));
    el.addEventListener('change', () => {
      const raw = el.value;
      cur[key] = key === 'jail_release' || raw === AUTO ? raw : Number(raw);
      emit(key);
    });
    return el;
  };
  const roundsId = nextId('sr-s');
  const roundOptions = () => {
    const list = [0, ...new Set([...ROUND_CHOICES, cur.rounds].filter((n) => n > 0 && n <= limits.maxRounds))].sort((a, b) => a - b);
    return [AUTO, ...list].map((n) => [n, roundsText(n, limits.autoRounds)]);
  };
  const rounds = select('rounds', roundOptions(), roundsId);
  const jfId = nextId('sr-s');
  const jailFails = select('jail_fails', Array.from({ length: limits.jailFails[1] - limits.jailFails[0] + 1 }, (_, i) => [limits.jailFails[0] + i, String(limits.jailFails[0] + i)]), jfId);
  const jrId = nextId('sr-s');
  const jailRelease = select('jail_release', [['study', T.jailStudy], ['fine', T.jailFine]], jrId);
  const pub = h('input', { type: 'checkbox', checked: !!cur.public });
  pub.addEventListener('change', () => { cur.public = pub.checked; emit('public'); });
  const pubId = nextId('sr-c');
  pub.id = pubId;

  function paintAll() {
    paintTopics();
    paintPlayers();
    qSecs.paint();
    coins.paint();
    if (![...rounds.options].some((o) => o.value === String(cur.rounds))) rounds.replaceChildren(...roundOptions().map(([v, l]) => h('option', { value: String(v) }, l)));
    rounds.value = String(cur.rounds);
    jailFails.value = String(cur.jail_fails);
    jailRelease.value = cur.jail_release;
    pub.checked = !!cur.public;
  }
  paintAll();

  const el = h('div.sr-form',
    h('div.sr-field', h('div.sr-label', T.topicsLabel), search, topicList, sum),
    h('div.sr-field', h('div.sr-label', T.playersLabel), seg),
    field(T.qSecsLabel, qSecs.el, null, qSecs.id),
    field(T.coinsLabel, coins.el, null, coins.id),
    field(T.roundsLabel, rounds, T.roundsHint, roundsId),
    h('div.sr-two',
      field(T.jailFailsLabel, jailFails, null, jfId),
      field(T.jailReleaseLabel, jailRelease, null, jrId)),
    h('div.sr-field', h('label.switch', { for: pubId }, pub, h('span.slider'), h('span', T.publicLabel))));

  return {
    el,
    get: () => ({ ...cur, topics: [...cur.topics] }),
    set(values) {
      Object.assign(cur, values);
      paintAll();
    },
    valid: () => cur.topics.length > 0 && qOf(cur.topics) >= minQuestions,
  };
}

/** Oʻqish uchun xulosa (ega boʻlmagan oʻyinchilar kutish xonasida koʻradi). */
export function settingsSummary(settings, topicNames, autoRounds) {
  const row = (k, v) => h('div.sr-sum-row', h('dt', k), h('dd', v));
  return h('dl.sr-sum',
    row(T.topicsLabel, topicNames.join(', ') || T.none),
    row(T.playersLabel, String(settings.players)),
    row(T.qSecsLabel, T.secondsShort(settings.q_secs)),
    row(T.coinsLabel, String(settings.coins)),
    row(T.roundsLabel, roundsText(settings.rounds, autoRounds)),
    row(T.jailFailsLabel, String(settings.jail_fails)),
    row(T.jailReleaseLabel, settings.jail_release === 'fine' ? T.jailFine : T.jailStudy));
}

function qrSvg(qr, url) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${qr.size} ${qr.size}`);
  svg.setAttribute('shape-rendering', 'crispEdges');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', T.qrAlt(url));
  svg.setAttribute('class', 'sr-qr');
  const bg = document.createElementNS(ns, 'rect');
  bg.setAttribute('width', String(qr.size));
  bg.setAttribute('height', String(qr.size));
  bg.setAttribute('class', 'sr-qr-bg');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', qr.path);
  path.setAttribute('class', 'sr-qr-dots');
  svg.append(bg, path);
  return svg;
}

/**
 * Kutish xonasi. env: {send(t, d), info: {limits, topics, minQuestions}, assets(): {qr, joinUrl}, leave(), name}.
 * Qaytaradi {el, update(msg), destroy()}.
 */
export function createLobby(env) {
  const send = (t, d) => env.send(t, d);
  let form = null;
  let formKey = '';
  let saveTimer = 0;
  let dirty = false;                  // eganing oʻzgarishi hali yuborilmagan: server holati uni bosib ketmasin
  let last = null;

  const codeEl = h('div.sr-code', { 'aria-label': T.codeTitle });
  const qrBox = h('div.sr-qr-box');
  const seatsEl = h('ul.sr-seats');
  const avatarsEl = h('div.sr-avatars', { role: 'group', 'aria-label': T.avatarTitle });
  const settingsBox = h('div.sr-settings');
  const startBtn = h('button.btn.primary.lg.block', { type: 'button', onclick: () => { startBtn.disabled = true; send('start'); } }, icon('play', 18), T.start);
  const note = h('div.sr-hint.sr-start-note', { role: 'status' });
  const seatsTitle = h('h2.sr-h2');

  async function copy(text) {
    toast((await copyText(text)) ? T.copied : T.loadError, 'info', 1800);
  }
  const copyCodeBtn = h('button.btn.ghost', { type: 'button', onclick: () => copy(last ? last.code : '') }, icon('copy', 16), T.codeCopy);
  const copyLinkBtn = h('button.btn.ghost', { type: 'button', onclick: () => copy(env.assets().joinUrl || '') }, icon('link', 16), T.linkCopy);
  const shareBtn = typeof navigator.share === 'function'
    ? h('button.btn.ghost', { type: 'button', onclick: () => navigator.share({ title: env.name, text: `${env.name}: ${T.codeTitle} ${last ? formatCode(last.code) : ''}`, url: env.assets().joinUrl }).catch(() => {}) }, icon('share', 16), T.share)
    : null;
  const leaveBtn = h('button.btn.ghost', { type: 'button', onclick: () => env.leave() }, icon('left', 16), T.leave);

  const el = h('section.sr-lobby',
    h('div.sr-lobby-grid',
      h('div.card.sr-code-card',
        h('div.sr-label', T.codeTitle), codeEl,
        h('div.sr-actions', copyCodeBtn, copyLinkBtn, shareBtn),
        qrBox),
      h('div.card.sr-players-card',
        seatsTitle, seatsEl,
        h('div.sr-start', startBtn, note),
        h('div.sr-label.sr-av-title', T.avatarTitle), avatarsEl)),
    h('div.card.sr-settings-card', h('h2.sr-h2', icon('sliders', 18), T.settingsTitle), settingsBox),
    h('div.sr-foot', leaveBtn));

  function avatarPicker(msg) {
    const me = msg.seats.find((s) => s.id === msg.you.id);
    const taken = new Set(msg.seats.filter((s) => s.id !== msg.you.id).map((s) => s.av));
    avatarsEl.replaceChildren(...AVATARS.map((_, i) => {
      const mine = !!me && me.av === i;
      const b = h('button.sr-av-btn', {
        type: 'button', 'aria-pressed': String(mine), disabled: taken.has(i), title: taken.has(i) ? T.avatarTaken : T.avatarPick(avatarEmoji(i)),
        'aria-label': taken.has(i) ? `${avatarEmoji(i)} — ${T.avatarTaken}` : T.avatarPick(avatarEmoji(i)),
        onclick: () => send('av', { i }),
      }, avatarEmoji(i));
      b.classList.toggle('on', mine);
      return b;
    }));
  }

  function seats(msg) {
    const isHost = msg.you.host;
    const items = msg.seats.map((s) => {
      const mine = s.id === msg.you.id;
      const status = s.on ? T.online : T.offline;
      return h('li', { class: `sr-seat${mine ? ' me' : ''}${s.on ? '' : ' off'}` },
        h('span.sr-seat-av', { 'aria-hidden': 'true' }, avatarEmoji(s.av)),
        h('span.sr-seat-name', h('b', s.nick), mine ? h('span.sr-tag', T.you) : null,
          s.id === msg.host ? h('span.sr-tag.host', icon('crown', 12), T.hostBadge) : null),
        h('span', { class: `sr-dot-st${s.on ? ' on' : ''}`, title: status, role: 'img', 'aria-label': status }),
        isHost && !mine ? h('button.icon-btn.danger', {
          type: 'button', title: T.kick, 'aria-label': `${T.kick}: ${s.nick}`,
          onclick: async () => {
            if (await confirmDialog({ title: T.kick, message: T.kickConfirm(s.nick), okText: T.kick, danger: true })) send('kick', { id: s.id });
          },
        }, icon('x', 18)) : null);
    });
    for (let i = msg.seats.length; i < msg.settings.players; i++) {
      items.push(h('li.sr-seat.empty', h('span.sr-seat-av', { 'aria-hidden': 'true' }, '＋'), h('span.sr-seat-name', T.waitingMore)));
    }
    seatsEl.replaceChildren(...items);
    seatsTitle.textContent = T.seatsTitle(msg.seats.length, msg.settings.players);
  }

  function settings(msg) {
    const editable = msg.you.host && !!env.info.limits;    // server maʼlumoti kelmagan boʻlsa — faqat oʻqish
    const key = String(editable);
    if (key !== formKey) {                              // ega oʻzgardi (yoki birinchi holat): koʻrinish qayta quriladi
      formKey = key;
      form = null;
      settingsBox.replaceChildren();
    }
    if (editable) {
      if (!form) {
        form = settingsForm({
          limits: env.info.limits, topics: env.info.topics, minQuestions: env.info.minQuestions, values: msg.settings,
          onChange: () => {
            dirty = true;
            clearTimeout(saveTimer);
            saveTimer = setTimeout(() => {
              dirty = false;
              send('settings', form.get());
            }, 250);
          },
        });
        settingsBox.replaceChildren(form.el);
      } else {
        const a = document.activeElement;
        const dragging = !!a && a.type === 'range' && settingsBox.contains(a);
        if (!dirty && !dragging) form.set(msg.settings);   // server qiymatlari (ega tahrirlamayotgan boʻlsa)
      }
    } else {
      settingsBox.replaceChildren(settingsSummary(msg.settings, msg.topics, env.info.limits && env.info.limits.autoRounds));
    }
  }

  function update(msg) {
    last = msg;
    codeEl.textContent = formatCode(msg.code);
    const { qr, joinUrl } = env.assets();
    if (qr && !qrBox.firstChild) {
      qrBox.append(qrSvg(qr, joinUrl), h('div.sr-hint', T.qrLead));
    }
    seats(msg);
    avatarPicker(msg);
    settings(msg);
    const host = msg.you.host;
    startBtn.hidden = !host;
    startBtn.disabled = !host || msg.seats.length < 2 || (form ? !form.valid() : false);
    note.textContent = host ? (msg.seats.length < 2 ? T.needTwo : '') : T.hostOnlyStart;
  }

  return { el, update, destroy: () => clearTimeout(saveTimer) };
}
