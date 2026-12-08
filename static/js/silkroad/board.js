// Ipak Yoʻli taxtasi: inline SVG (kutubxonasiz) — 28 katakli halqa, markazda Oʻzbekiston xaritasi, zar, oʻyinchi belgilari
// (emoji avatarlar), kamera (bosish/chimdish bilan yaqinlashtirish, faol oʻyinchiga avtomatik qaratish).
// Hamma narsa serverdan kelgan taxta tavsifi (app/silkroad.board_payload) bilan chiziladi: raqamlar mijozda takrorlanmaydi.
// Rang yagona belgi emas: har bir hududda rang + shakl belgisi + nom/narx matni bor. Harakatlar qisqa (CSS/WAAPI), «harakatni
// kamaytirish» sozlamasida — yoʻq.
import { MAP, project } from './map.js';
import { avatarEmoji } from '../octagon/common.js';
import { NTILES, STEP_MS, DICE_MS, walkMs, stepsBetween } from './rules.js';

const NS = 'http://www.w3.org/2000/svg';
const C = 128;                 // burchak katak tomoni
const L = 104;                 // yon katak uzunligi (taxta tomoni boʻylab)
const SIDE = 2 * C + 6 * L;    // 880
const BAND = 24;               // hudud rangi lentasi qalinligi
const SLOTS = [[-26, 4], [26, 4], [-26, 44], [26, 44]];   // katak ichida oʻyinchi oʻrni (4 tagacha), kartochka pastki qismida
const MAX_ZOOM = 3;
const AUTO_ZOOM = 1.8;         // telefonda faol oʻyinchiga avtomatik yaqinlashish darajasi
const SMALL = 760;             // shu kenglikdan tor ekranda taxta kichik: yaqinlashtirib koʻrsatamiz

export function svg(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined && v !== false) el.setAttribute(k, String(v));
  for (const kid of kids.flat()) if (kid) el.append(kid);
  return el;
}

/** Katak i ning toʻgʻri toʻrtburchagi (soat strelkasi boʻyicha: pastki oʻng burchakdan chapga, yuqoriga, oʻngga, pastga). */
export function tileRect(i) {
  if (i === 0) return { x: SIDE - C, y: SIDE - C, w: C, h: C, side: 'corner' };
  if (i < 7) return { x: SIDE - C - i * L, y: SIDE - C, w: L, h: C, side: 'bottom' };
  if (i === 7) return { x: 0, y: SIDE - C, w: C, h: C, side: 'corner' };
  if (i < 14) return { x: 0, y: SIDE - C - (i - 7) * L, w: C, h: L, side: 'left' };
  if (i === 14) return { x: 0, y: 0, w: C, h: C, side: 'corner' };
  if (i < 21) return { x: C + (i - 15) * L, y: 0, w: L, h: C, side: 'top' };
  if (i === 21) return { x: SIDE - C, y: 0, w: C, h: C, side: 'corner' };
  return { x: SIDE - C, y: C + (i - 22) * L, w: C, h: L, side: 'right' };
}

export function tileCenter(i) {
  const r = tileRect(i);
  return [r.x + r.w / 2, r.y + r.h / 2];
}

/** Belgi oʻrni (oʻyinchi kartasining ichida, hudud lentasiga tegmasligi uchun markazdan pastroqda). */
export function slotPoint(i, seat) {
  const r = tileRect(i);
  const [cx, cy] = [r.x + r.w / 2, r.y + r.h / 2];
  const [dx, dy] = SLOTS[seat % SLOTS.length];
  const away = { bottom: [0, 6], top: [0, -6], left: [-6, 0], right: [6, 0], corner: [0, 0] }[r.side];   // lentadan uzoqroq
  return [cx + dx + away[0], cy + dy - 18 + away[1]];
}

// ---------------------------------------------------------------- kichik belgilar (original, 24 x 24 chiziqli)
const ICON = {
  start: '<path d="M4 12h13"/><path d="M12 6l6 6-6 6"/>',
  jail: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9 5v14M15 5v14"/>',
  gojail: '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
  rest: '<path d="M5 9h11v4a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5z"/><path d="M16 10h2a2 2 0 0 1 0 4h-2"/><path d="M8 3c0 1.5 1 1.5 1 3M12 3c0 1.5 1 1.5 1 3"/>',
  luck: '<rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M10 9a2 2 0 1 1 3 1.7c-.8.5-1 .9-1 1.6M12 16h.01"/>',
  review: '<path d="M4 12a8 8 0 0 1 14-5.3L20 9"/><path d="M20 4v5h-5"/><path d="M20 12a8 8 0 0 1-14 5.3L4 15"/><path d="M4 20v-5h5"/>',
  fact: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  tax: '<circle cx="12" cy="12" r="8"/><path d="M8.5 12h7"/>',
  station: '<path d="M3 20V11l9-6 9 6v9"/><path d="M9 20v-6a3 3 0 0 1 6 0v6"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
};

function iconEl(name, x, y, size, cls = '') {
  const g = svg('g', { class: `sr-ico ${cls}`, transform: `translate(${x} ${y}) scale(${size / 24})` });
  g.innerHTML = ICON[name];
  return g;
}

// hudud belgilari (rang yagona belgi emas): doira, uchburchak, kvadrat, romb, yulduz, plyus, olti burchak
const GLYPH = [
  (cx, cy) => `<circle cx="${cx}" cy="${cy}" r="5"/>`,
  (cx, cy) => `<path d="M${cx} ${cy - 6}L${cx + 6} ${cy + 5}H${cx - 6}z"/>`,
  (cx, cy) => `<rect x="${cx - 5}" y="${cy - 5}" width="10" height="10"/>`,
  (cx, cy) => `<path d="M${cx} ${cy - 7}L${cx + 6} ${cy}L${cx} ${cy + 7}L${cx - 6} ${cy}z"/>`,
  (cx, cy) => `<path d="M${cx} ${cy - 7}l2 4.7 5 .4-3.8 3.3 1.2 5-4.4-2.7-4.4 2.7 1.2-5L${cx - 7} ${cy - 1.9}l5-.4z"/>`,
  (cx, cy) => `<path d="M${cx - 2} ${cy - 6}h4v4h4v4h-4v4h-4v-4h-4v-4h4z"/>`,
  (cx, cy) => `<path d="M${cx - 3} ${cy - 6}h6l3 6-3 6h-6l-3-6z"/>`,
];

function splitName(name) {
  const words = name.split(' ');
  if (words.length > 1 && name.length > 9) return [words[0], words.slice(1).join(' ')];
  return [name];
}

function diceFace(n) {
  const P = { 1: [[0, 0]], 2: [[-1, -1], [1, 1]], 3: [[-1, -1], [0, 0], [1, 1]], 4: [[-1, -1], [1, -1], [-1, 1], [1, 1]],
    5: [[-1, -1], [1, -1], [0, 0], [-1, 1], [1, 1]], 6: [[-1, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [1, 1]] }[n] || [];
  const g = svg('g', { class: 'sr-die' }, svg('rect', { x: -30, y: -30, width: 60, height: 60, rx: 12, class: 'sr-die-face' }));
  for (const [dx, dy] of P) g.append(svg('circle', { cx: dx * 15, cy: dy * 15, r: 5.2, class: 'sr-pip' }));
  return g;
}

// ================================================================ taxta
/**
 * data — serverdagi taxta tavsifi {tiles, regions, rentMult, stationRent, monopolyMult, maxLevel}; t — matnlar (tilesNames: id -> nom);
 * opts: {reduced(): boolean, onZoom(zoomed)}.
 */
export function createBoard(data, t, opts = {}) {
  const reduced = opts.reduced || (() => false);
  const tiles = [];
  const root = svg('svg', { viewBox: `0 0 ${SIDE} ${SIDE}`, class: 'sr-svg', role: 'img', 'aria-label': t.boardLabel, focusable: 'false' });
  const cam = svg('g', { class: 'sr-cam' });
  const center = buildCenter(t);
  const tileLayer = svg('g', { class: 'sr-tiles' });
  const tokenLayer = svg('g', { class: 'sr-tokens' });
  root.append(svg('defs', {}, ...patterns()), cam);
  cam.append(svg('rect', { class: 'sr-bg', x: 0, y: 0, width: SIDE, height: SIDE, rx: 26 }), center.el, tileLayer, tokenLayer);

  data.tiles.forEach((tile, i) => {
    const node = buildTile(i, tile, data, t);
    tileLayer.append(node.el);
    tiles.push(node);
  });

  const wrap = document.createElement('div');
  wrap.className = 'sr-board';
  const controls = document.createElement('div');
  controls.className = 'sr-zoom';
  const btn = (cls, label, svgPath, onclick) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `sr-zbtn ${cls}`;
    b.title = label;
    b.setAttribute('aria-label', label);
    b.innerHTML = `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${svgPath}</svg>`;
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      onclick();
    });
    return b;
  };
  let mySeat = null;
  let lastGame = null;
  let inited = false;
  let overview = false;                 // foydalanuvchi butun taxtani koʻrishni tanladi — avtomatik yaqinlashtirish oʻchadi
  let pinched = false;
  const autoOn = () => opts.autoFocus !== false && !overview && window.innerWidth < SMALL;   // telefon: faol oʻyinchiga yaqinlashish
  const autoScale = () => (state.s > 1.05 ? state.s : AUTO_ZOOM);
  const zin = btn('in', t.zoomIn, '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6"/>', () => { overview = false; zoomBy(1.5); });
  const me = btn('me', t.focusMe, '<circle cx="12" cy="12" r="3"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4"/>', () => { overview = false; focusSeat(mySeat ?? (lastGame ? lastGame.turn : 0), 2); });
  const all = btn('all', t.zoomAll, '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', () => { overview = true; setCam(SIDE / 2, SIDE / 2, 1); });
  controls.append(me, zin, all);
  wrap.append(root, controls);

  // ---------------------------------------------------------- kamera
  const state = { s: 1, x: SIDE / 2, y: SIDE / 2, drag: false };
  function applyCam() {
    const s = state.s;
    // markaz taxta chetidan chiqib ketishi mumkin (koʻrinish tomonining 30 % igacha): burchakdagi belgi ham markazga yaqin turadi,
    // chetdagi tugmalar uni yopmaydi
    const lo = Math.max(C / 2, (0.2 * SIDE) / s);
    const hi = SIDE - lo;
    state.x = s <= 1 ? SIDE / 2 : Math.min(Math.max(state.x, lo), hi);
    state.y = s <= 1 ? SIDE / 2 : Math.min(Math.max(state.y, lo), hi);
    cam.style.transform = `translate(${SIDE / 2 - state.x * s}px, ${SIDE / 2 - state.y * s}px) scale(${s})`;
    wrap.classList.toggle('zoomed', s > 1.05);
    if (opts.onZoom) opts.onZoom(s > 1.05);
  }
  function setCam(x, y, s) {
    state.x = x;
    state.y = y;
    state.s = Math.min(MAX_ZOOM, Math.max(1, s));
    cam.classList.toggle('still', reduced());
    applyCam();
  }
  function zoomBy(k) {
    setCam(state.x, state.y, state.s * k);
  }
  function focusTile(i, scale = 2) {
    const [x, y] = tileCenter(i);
    setCam(x, y, scale);
  }
  function focusSeat(seat, scale = 2) {
    const g = lastGame;
    if (!g) return;
    const p = g.players[seat];
    if (p) focusTile(p.pos, scale);
  }
  // sichqoncha/barmoq: bosish — yaqinlashtirish/uzoqlashtirish; zoom paytida surish; ikki barmoq — chimdish
  const pts = new Map();
  let pinch0 = 0;
  let moved = 0;
  wrap.addEventListener('pointerdown', (e) => {
    if (e.target.closest('.sr-zoom')) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved = 0;
    if (pts.size === 2) {
      const [a, b] = [...pts.values()];
      pinch0 = Math.hypot(a.x - b.x, a.y - b.y) / state.s;
    }
    if (state.s > 1.05) wrap.setPointerCapture(e.pointerId);
  });
  wrap.addEventListener('pointermove', (e) => {
    const p = pts.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.x;
    const dy = e.clientY - p.y;
    p.x = e.clientX;
    p.y = e.clientY;
    moved += Math.abs(dx) + Math.abs(dy);
    const rect = root.getBoundingClientRect();
    const k = SIDE / rect.width;                  // ekran pikseli -> taxta birligi
    if (pts.size === 2) {
      const [a, b] = [...pts.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      cam.classList.add('still');
      state.s = Math.min(MAX_ZOOM, Math.max(1, d / (pinch0 || d)));
      pinched = true;
      applyCam();
    } else if (state.s > 1.05 && moved > 6) {
      cam.classList.add('still');
      state.x -= (dx * k) / state.s;
      state.y -= (dy * k) / state.s;
      applyCam();
    }
  });
  const end = (e) => {
    const had = pts.delete(e.pointerId);
    if (pts.size < 2) pinch0 = 0;
    cam.classList.toggle('still', reduced());
    if (pts.size === 0 && pinched) {
      pinched = false;
      overview = state.s <= 1.05;                  // chimdib butun taxtani koʻrgan boʻlsa — avtomatik yaqinlashtirmaymiz
    }
    if (had && pts.size === 0 && moved < 8 && e.type === 'pointerup' && !e.target.closest('.sr-zoom')) {   // oddiy bosish
      if (state.s > 1.05) {
        overview = true;
        setCam(SIDE / 2, SIDE / 2, 1);
      } else {
        overview = false;
        focusSeat(lastGame ? lastGame.turn : 0, 2);
      }
    }
  };
  wrap.addEventListener('pointerup', end);
  wrap.addEventListener('pointercancel', end);
  wrap.addEventListener('wheel', (e) => {
    if (!e.ctrlKey && state.s <= 1.05) return;       // oddiy aylantirish sahifani suradi
    e.preventDefault();
    zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15);
  }, { passive: false });

  // ---------------------------------------------------------- belgilar
  const tokens = new Map();      // o'rin -> {el, anim, at}
  function ensureToken(seat, p) {
    let tk = tokens.get(seat);
    if (!tk) {
      const el = svg('g', { class: `sr-token s${seat}` },
        svg('circle', { r: 23, class: 'sr-token-ring' }),
        svg('text', { class: 'sr-token-emoji', 'text-anchor': 'middle', 'dominant-baseline': 'central', y: 1 }, avatarEmoji(p.av)));
      tokenLayer.append(el);
      tk = { el, anim: null, at: null };
      tokens.set(seat, tk);
    }
    return tk;
  }
  function place(tk, i, seat) {
    const [x, y] = slotPoint(i, seat);
    tk.el.style.transform = `translate(${x}px, ${y}px)`;
    tk.at = i;
  }
  /** Belgini katakma-katak yurgizadi (soat strelkasi boʻyicha); `done` — tugagach chaqiriladi. */
  function walk(seat, from, to, done) {
    const tk = tokens.get(seat);
    if (!tk) return done && done();
    if (tk.anim) tk.anim.cancel();
    const n = stepsBetween(from, to);
    if (reduced() || n === 0 || typeof tk.el.animate !== 'function') {
      place(tk, to, seat);
      return done && done();
    }
    const frames = [];
    for (let k = 0; k <= n; k++) {
      const [x, y] = slotPoint((from + k) % NTILES, seat);
      frames.push({ transform: `translate(${x}px, ${y}px)` });
    }
    tk.el.classList.add('moving');
    tk.anim = tk.el.animate(frames, { duration: walkMs(n), easing: 'linear', fill: 'forwards' });
    tk.anim.onfinish = () => {
      tk.anim = null;
      tk.el.classList.remove('moving');
      place(tk, to, seat);
      if (done) done();
    };
    // kamera belgini kuzatadi (kichik ekranda)
    if (state.s > 1.05) followSteps(from, n);
    return null;
  }
  function followSteps(from, n) {
    for (let k = 1; k <= n; k++) {
      setTimeout(() => {
        if (state.s > 1.05) focusTile((from + k) % NTILES, state.s);
      }, k * STEP_MS);
    }
  }
  function jump(seat, to) {
    const tk = tokens.get(seat);
    if (!tk) return;
    if (tk.anim) tk.anim.cancel();
    place(tk, to, seat);
    if (state.s > 1.05) focusTile(to, state.s);
    if (!reduced() && typeof tk.el.animate === 'function') {
      tk.el.animate([{ opacity: 0.2 }, { opacity: 1 }], { duration: 400 });
    }
  }

  // ---------------------------------------------------------- yangilash
  const moving = new Set();
  function update(game, seat) {
    lastGame = game;
    mySeat = seat;
    if (!inited) {
      inited = true;
      if (autoOn()) focusSeat(game.turn, AUTO_ZOOM);
    }
    game.players.forEach((p, i) => {
      const tk = ensureToken(i, p);
      tk.el.classList.toggle('out', !p.alive);
      tk.el.classList.toggle('me', i === seat);
      tk.el.classList.toggle('active', i === game.turn);
      if (!moving.has(i) && tk.at !== p.pos && !tk.anim) place(tk, p.pos, i);
    });
    tiles.forEach((node, i) => {
      if (!node.prop) return;
      const o = game.owner[i];
      const lvl = game.level[i];
      const sig = `${o}:${lvl}`;
      if (node.sig === sig) return;
      node.sig = sig;
      node.owner.setAttribute('class', `sr-owner ${o === null ? 'none' : `s${o}`}`);
      node.ownerEmoji.textContent = o === null ? '' : avatarEmoji(game.players[o].av);
      node.pips.replaceChildren(...Array.from({ length: lvl }, (_, k) => svg('path', {
        class: 'sr-pip-house', d: `M${k * 17} 9l8-8 8 8v8h-16z`,
      })));
      node.el.classList.toggle('owned', o !== null);
    });
    // hudud toʻliq bir egada boʻlsa (ijara ×2) — lentada belgi
    data.tiles.forEach((tile, i) => {
      if (tile.k !== 'city') return;
      const owner = game.owner[i];
      const full = owner !== null && tile.group.every((j) => game.owner[j] === owner);
      tiles[i].el.classList.toggle('set', full);
    });
  }

  /** Hodisalar: zar tashlash (belgi yuradi), joyga tushish (viloyat yoritiladi). */
  function onEvent(e, game) {
    if (e.e === 'roll') {
      moving.add(e.p);
      const finish = () => moving.delete(e.p);
      showDice(e.dice, true);
      setTimeout(() => walk(e.p, e.from, e.to, finish), reduced() ? 0 : DICE_MS);
      if (autoOn()) setTimeout(() => focusTile(e.from, autoScale()), 0);
    } else if (e.e === 'land') {
      landed(e.tile, game);
    } else if (e.e === 'turn' && game && autoOn()) {
      focusSeat(e.p, autoScale());
    } else if (e.e === 'jail' || e.e === 'salary') {
      const p = game && game.players[e.p];
      if (p && e.e === 'jail') jump(e.p, p.pos);
    }
  }

  function landed(tile, game) {
    center.land(tile, tiles[tile].tile, t);
    tiles.forEach((n, i) => n.el.classList.toggle('here', i === tile));
    if (game) void game;
  }

  function showDice(dice, tumble) {
    center.dice(dice, tumble && !reduced());
  }

  function destroy() {
    for (const tk of tokens.values()) if (tk.anim) tk.anim.cancel();
  }

  return {
    el: wrap, update, onEvent, showDice, landed, focusTile, focusSeat, destroy, camera: () => ({ ...state }),
    reset: () => setCam(SIDE / 2, SIDE / 2, 1), tileNames: tiles.map((n) => n.label),
  };
}

// ================================================================ yordamchi quruvchilar
function patterns() {
  // markaz fonidagi yengil geometrik naqsh (suzani/ikat ruhida, original): romblar torÿ
  return [svg('pattern', { id: 'sr-diamonds', width: 44, height: 44, patternUnits: 'userSpaceOnUse' },
    svg('path', { d: 'M22 4L40 22L22 40L4 22z', class: 'sr-pat' }), svg('path', { d: 'M22 14L30 22L22 30L14 22z', class: 'sr-pat2' }))];
}

function buildCenter(t) {
  const x0 = C;
  const el = svg('g', { class: 'sr-center' });
  el.append(svg('rect', { x: x0, y: x0, width: SIDE - 2 * C, height: SIDE - 2 * C, class: 'sr-center-bg' }),
    svg('rect', { x: x0, y: x0, width: SIDE - 2 * C, height: SIDE - 2 * C, fill: 'url(#sr-diamonds)', class: 'sr-center-pat' }));
  const title = svg('text', { class: 'sr-title', x: SIDE / 2, y: C + 56, 'text-anchor': 'middle' }, t.gameName);
  const k = (SIDE - 2 * C - 70) / MAP.w;                       // xarita sigʻadigan masshtab
  const mw = MAP.w * k;
  const mx = SIDE / 2 - mw / 2;
  const my = C + 88;
  const map = svg('g', { class: 'sr-map', transform: `translate(${mx} ${my}) scale(${k})` });
  const back = svg('g', { class: 'sr-map-back' });
  const front = svg('g', { class: 'sr-map-front' });
  const hl = svg('g', { class: 'sr-map-hl' });
  const provs = {};
  for (const [id, d] of Object.entries(MAP.provinces)) {
    back.append(svg('path', { d, class: 'sr-prov-back' }));
    front.append(svg('path', { d, class: 'sr-prov' }));
    provs[id] = svg('path', { d, class: 'sr-prov-hl', 'data-prov': id });
    hl.append(provs[id]);
  }
  const dot = svg('g', { class: 'sr-dot' }, svg('circle', { r: 15, class: 'sr-dot-ring' }), svg('circle', { r: 7, class: 'sr-dot-core' }));
  dot.style.display = 'none';            // CSP: `style` atributi emas, CSSOM
  map.append(back, front, hl, dot);
  const where = svg('text', { class: 'sr-where', x: SIDE / 2, y: my + (MAP.h * k) + 52, 'text-anchor': 'middle' }, '');
  const sub = svg('text', { class: 'sr-where-sub', x: SIDE / 2, y: my + (MAP.h * k) + 80, 'text-anchor': 'middle' }, '');
  const diceG = svg('g', { class: 'sr-dice', transform: `translate(${SIDE / 2} ${SIDE - C - 62})` });
  const d1 = svg('g', { transform: 'translate(-44 0)' });
  const d2 = svg('g', { transform: 'translate(44 0)' });
  diceG.append(d1, d2);
  el.append(title, map, where, sub, diceG);
  let shown = null;
  return {
    el,
    land(tile, info) {
      if (shown) for (const id of shown) provs[id].classList.remove('on');
      shown = info.prov || [];
      for (const id of shown) provs[id].classList.add('on');
      if (info.ll) {
        const [px, py] = project(info.ll[0], info.ll[1]);
        dot.setAttribute('transform', `translate(${px} ${py})`);
        dot.style.display = '';
      } else {
        dot.style.display = 'none';
      }
      where.textContent = t.tileLabel(info, tile);
      sub.textContent = t.tileSub(info, tile);
    },
    dice(values, tumble) {
      d1.replaceChildren(diceFace(values[0]));
      d2.replaceChildren(diceFace(values[1]));
      if (tumble && typeof diceG.animate === 'function') {
        for (const [g, dir] of [[d1, -1], [d2, 1]]) {
          g.animate([{ transform: `translate(${dir * 44}px, 0) rotate(${dir * -180}deg) scale(.4)`, opacity: 0.2 },
            { transform: `translate(${dir * 44}px, -14px) rotate(${dir * 90}deg) scale(1.15)`, opacity: 1, offset: 0.6 },
            { transform: `translate(${dir * 44}px, 0) rotate(0deg) scale(1)`, opacity: 1 }], { duration: 520, easing: 'ease-out' });
        }
      }
    },
  };
}

function buildTile(i, tile, data, t) {
  const r = tileRect(i);
  const name = tile.id ? t.tileName(tile.id) : t.kindName(tile.k);
  const el = svg('g', { class: `sr-tile k-${tile.k}`, transform: `translate(${r.x} ${r.y})`, 'data-i': i });
  el.append(svg('title', {}, name), svg('rect', { width: r.w, height: r.h, class: 'sr-tile-bg' }));
  const prop = tile.k === 'city' || tile.k === 'station';
  let body = { x: 0, y: 0, w: r.w, h: r.h };
  if (tile.k === 'city') {
    const color = data.regions[tile.region];
    const band = { bottom: [0, 0, r.w, BAND], top: [0, r.h - BAND, r.w, BAND], left: [r.w - BAND, 0, BAND, r.h], right: [0, 0, BAND, r.h] }[r.side];
    el.append(svg('rect', { x: band[0], y: band[1], width: band[2], height: band[3], class: `sr-band r${color}` }));
    const gx = band[0] + band[2] / 2;
    const gy = band[1] + band[3] / 2;
    const glyph = svg('g', { class: 'sr-glyph' });
    glyph.innerHTML = GLYPH[color % GLYPH.length](gx, gy);
    el.append(glyph);
    body = r.side === 'bottom' ? { x: 0, y: BAND, w: r.w, h: r.h - BAND } : r.side === 'top' ? { x: 0, y: 0, w: r.w, h: r.h - BAND }
      : r.side === 'left' ? { x: 0, y: 0, w: r.w - BAND, h: r.h } : { x: BAND, y: 0, w: r.w - BAND, h: r.h };
  }
  const cx = body.x + body.w / 2;
  const cy = body.y + body.h / 2;
  const lines = splitName(name);
  const fs = lines.some((x) => x.length > 8) ? 14.5 : 16;
  const label = svg('text', { class: 'sr-name', x: cx, 'text-anchor': 'middle', 'font-size': fs });
  const top = tile.k === 'station' ? body.y + 54 : prop ? cy - 26 - (lines.length - 1) * 9 : cy + 24;     // bekat: belgi tepada, nom pastroqda
  lines.forEach((line, k) => label.append(svg('tspan', { x: cx, y: top + k * (fs + 2) }, line)));
  if (tile.k !== 'city' && tile.k !== 'station') {
    const big = tile.k === 'start' || tile.k === 'jail' || tile.k === 'rest' || tile.k === 'gojail';
    el.append(iconEl(tile.k, cx - (big ? 17 : 14), cy - (big ? 42 : 36), big ? 34 : 28, 'sr-kind'));
  } else if (tile.k === 'station') {
    el.append(iconEl('station', cx - 12, body.y + 7, 24, 'sr-kind'));
  }
  el.append(label);
  if (prop) {
    el.append(svg('text', { class: 'sr-price', x: cx, y: body.y + body.h - 10, 'text-anchor': 'middle' }, String(tile.price)));
  } else if (tile.n) {
    el.append(svg('text', { class: 'sr-price', x: cx, y: body.y + body.h - 10, 'text-anchor': 'middle' }, t.tileAmount(tile)));
  }
  // egasi belgisi (avatar) va yaxshilash darajalari
  const owner = svg('g', { class: 'sr-owner none', transform: `translate(${r.side === 'left' ? 17 : r.w - 17} ${r.side === 'top' ? r.h - 40 : r.side === 'bottom' ? BAND + 22 : 22})` },
    svg('circle', { r: 15, class: 'sr-owner-ring' }));
  const ownerEmoji = svg('text', { class: 'sr-owner-emoji', 'text-anchor': 'middle', 'dominant-baseline': 'central', y: 1 }, '');
  owner.append(ownerEmoji);
  const pips = svg('g', { class: 'sr-pips', transform: `translate(${cx - 25} ${body.y + body.h - 38})` });
  if (prop) el.append(owner, pips);
  return { el, tile, prop, owner, ownerEmoji, pips, sig: '', label: name };
}
