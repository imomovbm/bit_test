// Ipak Yoʻli: oʻyin ekrani. Server yuborgan holat (faqat ochiq maʼlumot) boʻyicha chizadi; hech qanday qoida mijozda hal qilinmaydi.
// Tuzilma: yuqori panel (kod, raund, kimning navbati, taymer) · oʻyinchilar · taxta · kontekst (savol/zar/sotib olish/ijara/…) ·
// jurnal · pastki amal paneli. Faol oʻyinchiga savol va qarorlar toʻliq ekran varaqda; qolganlar ixcham «kontekst» satrini koʻradi.
import { h, icon, toast, confirmDialog, openModal } from '../lib.js';
import { avatarEmoji, shapeIcon } from '../octagon/common.js';
import { createBoard } from './board.js';
import { renderReport } from './report.js';
import { PROTOCOL_VERSION } from './net.js';
import { ico } from './icons.js';
import { fill } from './dom.js';
import { T } from './text.js';
import * as R from './rules.js';

const LOG_KEEP = 80;
const LOG_SHOWN = 5;
const BUSY_MS = 4000;          // amal yuborilgach javob kelmasa (aloqa), tugmalar yana ochiladi

/** env: {send(t, d) -> bool, clock, board (taxta tavsifi), name, reduced(), onLeave(), onHome(), onAgain()}. */
export function createGame(env) {
  const reduced = env.reduced || (() => false);
  const data = env.board;
  let msg = null;
  let g = null;
  let seat = null;
  let busy = false;
  let busyTimer = 0;
  let gateUntil = 0;
  let gateTimer = 0;
  let hudKey = '';
  let first = true;
  const log = [];
  const timers = new Set();

  // ---------------------------------------------------------------- taxta
  const tileLabel = (info) => (info.id ? T.tiles[info.id] : T.kinds[info.k]);
  const sub = (info) => {
    if (info.k === 'city') return T.citySub(T.regions[info.region], info.price);
    if (info.k === 'station') return T.stationSub(info.price);
    const s = T.kindSub[info.k];
    return typeof s === 'function' ? s(info.n) : s || '';
  };
  const board = createBoard(data, {
    boardLabel: T.boardLabel, zoomIn: T.zoomIn, focusMe: T.focusMe, zoomAll: T.zoomAll, gameName: env.name,
    tileName: (id) => T.tiles[id], kindName: (k) => T.kinds[k],
    tileAmount: (tile) => (tile.k === 'tax' ? `−${tile.n}` : `+${tile.n}`),
    tileLabel, tileSub: sub,
  }, { reduced });

  // ---------------------------------------------------------------- tuzilma
  const topCode = h('span.sr-top-code');
  const topRound = h('span.sr-top-round');
  const topTurn = h('span.sr-top-turn', { role: 'status' });
  const topTimer = newTimer();
  const menuBtn = h('button.sr-top-btn', { type: 'button', 'aria-label': T.menu, title: T.menu, onclick: openMenu }, ico('menu', 22));
  const top = h('header.sr-top', menuBtn, h('div.sr-top-mid', h('div.sr-top-row', topRound, topCode), topTurn), topTimer.el);

  const chipsEl = h('div.sr-players', { role: 'list' });
  let chips = [];
  const strip = h('div.sr-strip', { 'aria-live': 'polite' });
  const logEl = h('ol.sr-log', { 'aria-label': T.logTitle });
  const logBtn = h('button.sr-link', { type: 'button', onclick: openLog }, ico('scroll', 16), T.logBtn);
  const side = h('div.sr-side', strip, h('div.sr-log-box', h('div.sr-log-head', h('span', T.logTitle), logBtn), logEl));
  const bar = h('footer.sr-bar');
  const sheetHost = h('div.sr-sheet-host');
  const reportHost = h('div.sr-report-host');
  const main = h('div.sr-main', chipsEl, board.el, side);
  const el = h('section.sr-game', top, main, bar, sheetHost, reportHost);

  // ---------------------------------------------------------------- taymer
  function newTimer() {
    const num = h('b.sr-tnum');
    const fill = h('i');
    const box = h('div.sr-timer', { role: 'timer', 'aria-label': T.secsLeft(0) }, h('span.sr-tclock', ico('clock', 15), num), h('span.sr-tbar', fill));
    return { el: box, num, fill, end: 0, total: 1 };
  }
  function bindTimer(t) {
    t.end = msg.end || 0;
    t.total = Math.max(1000, (g.timer ? g.timer.secs : 1) * 1000);
    timers.add(t);
    t.el.hidden = !t.end;
    paintTimer(t);
    return t;
  }
  function paintTimer(t) {
    const left = Math.max(0, t.end - env.clock.now());
    const secs = R.secondsLeft(t.end, env.clock.now());
    const text = String(Math.min(secs, Math.ceil(t.total / 1000)));
    if (t.num.textContent !== text) {
      t.num.textContent = text;
      t.el.setAttribute('aria-label', T.secsLeft(Number(text)));
    }
    t.fill.style.transform = `scaleX(${Math.min(1, left / t.total)})`;
    t.el.classList.toggle('low', secs <= 5 && secs > 0);
  }
  const ticker = setInterval(() => { for (const t of timers) paintTimer(t); }, 250);

  // ---------------------------------------------------------------- amallar
  function act(a, extra = {}) {
    if (busy || !msg) return;
    if (!env.send('act', { v: PROTOCOL_VERSION, seq: msg.seq, a, ...extra })) {
      toast(T.reconnecting, 'warning');
      return;
    }
    busy = true;
    clearTimeout(busyTimer);
    busyTimer = setTimeout(() => { busy = false; renderHud(true); }, BUSY_MS);
    for (const b of el.querySelectorAll('.sr-sheet button, .sr-bar button')) b.disabled = true;
    el.classList.add('busy');
  }

  // ---------------------------------------------------------------- yangilash
  function update(next) {
    const prev = msg;
    msg = next;
    g = next.game;
    seat = typeof g.you === 'number' ? g.you : null;
    const events = next.ev || [];
    if (!prev || prev.game.step !== g.step || prev.game.phase !== g.phase) {
      busy = false;
      clearTimeout(busyTimer);
    }
    for (const e of events) board.onEvent(e, g);
    board.update(g, seat);
    if (first) {
      first = false;
      const p = g.players[g.turn];
      if (p) board.landed(p.pos, g);
      if (g.ctx.dice) board.showDice(g.ctx.dice, false);
    }
    addLog(events);
    for (const d of R.coinDeltas(events)) pop(d.p, d.n);
    const roll = R.rollOf(events);
    if (roll) gateUntil = Date.now() + R.rollGateMs(R.stepsBetween(roll.from, roll.to), reduced());
    clearTimeout(gateTimer);
    const wait = gateUntil - Date.now();
    if (wait > 0) gateTimer = setTimeout(() => renderHud(), wait);
    else renderHud();
  }

  const nick = (p) => (g.players[p] ? g.players[p].nick : '?');
  function addLog(events) {
    const ctx = { T, board: data, nick };
    for (const e of events) {
      const text = R.describeEvent(e, ctx);
      if (text) log.push({ text, e: e.e, p: e.p });
    }
    if (log.length > LOG_KEEP) log.splice(0, log.length - LOG_KEEP);
    logEl.replaceChildren(...log.slice(-LOG_SHOWN).map((l) => h('li', { class: `ev-${l.e}` }, l.text)));
  }

  function pop(p, n) {
    const chip = chips[p];
    if (!chip || reduced()) return;
    const s = h('span', { class: `sr-pop ${n > 0 ? 'up' : 'down'}`, 'aria-hidden': 'true' }, `${n > 0 ? '+' : '−'}${Math.abs(n)}`);
    chip.el.append(s);
    setTimeout(() => s.remove(), 1700);
  }

  // ---------------------------------------------------------------- HUD
  function renderHud(force = false) {
    if (!g) return;
    const key = `${msg.rev}:${g.step}:${g.phase}:${busy}`;
    if (!force && key === hudKey) {
      paintTop();
      paintChips();
      return;
    }
    hudKey = key;
    timers.clear();
    timers.add(topTimer);
    el.classList.remove('busy');
    el.dataset.phase = g.phase;
    el.dataset.mine = mine() ? '1' : '0';
    el.dataset.round = String(g.round);                 // sinov uchun: ekrandagi raund/navbat (DOM) holat bilan bir lahzada yangilanadi
    el.dataset.turn = String(g.turn);
    if (g.phase === 'over') {
      el.classList.add('over');
      reportHost.replaceChildren(renderReport({ msg, onHome: env.onHome, onAgain: env.onAgain }));
      sheetHost.replaceChildren();
      return;
    }
    el.classList.remove('over');
    paintTop();
    paintChips();
    paintStrip();
    paintBar();
    paintSheet();
  }

  function mine() {
    return seat !== null && g.turn === seat;
  }

  function paintTop() {
    topCode.textContent = msg.code;
    topRound.textContent = T.roundOf(g.round, g.rounds);
    const a = g.players[g.turn];
    fill(topTurn, h('span.sr-top-av', { 'aria-hidden': 'true' }, avatarEmoji(a.av)), mine() ? T.yourTurn : T.turnOf(a.nick));
    topTurn.classList.toggle('mine', mine());
    bindTimer(topTimer);
    topTimer.el.hidden = !msg.end || g.phase === 'over';
  }

  function paintChips() {
    if (chips.length !== g.players.length) {
      chips = g.players.map((p, i) => {
        const av = h('span.sr-chip-av', { 'aria-hidden': 'true' });
        const name = h('span.sr-chip-name');
        const coins = h('span.sr-chip-coins', ico('coin', 14), h('b'));
        const state = h('span.sr-chip-state');
        const el1 = h('button', { type: 'button', class: `sr-chip p${i}`, role: 'listitem', onclick: () => board.focusSeat(i, 2) }, av, h('span.sr-chip-main', name, coins), state);
        return { el: el1, av, name, coins, state };
      });
      chipsEl.className = `sr-players n${chips.length}`;
      fill(chipsEl, chips.map((c) => c.el));
    }
    g.players.forEach((p, i) => {
      const c = chips[i];
      const s = msg.seats.find((x) => x.id === p.id);
      c.av.textContent = avatarEmoji(p.av);
      fill(c.name, h('span.sr-nick', p.nick), i === seat ? h('span.sr-tag', T.you) : null);
      c.coins.lastChild.textContent = String(p.coins);
      const label = !p.alive ? (p.out === 'bankrupt' ? T.outBankrupt : T.outLeft) : p.jail ? T.kinds.jail : s && !s.on ? T.offline : '';
      const mark = !label ? null : !p.alive ? null : p.jail ? ico('lock', 14) : ico('wifiOff', 14);
      fill(c.state, mark, label ? h('span.sr-chip-state-text', label) : null);
      c.el.classList.toggle('active', i === g.turn && p.alive);
      c.el.classList.toggle('me', i === seat);
      c.el.classList.toggle('out', !p.alive);
      c.el.classList.toggle('off', p.alive && !!s && !s.on);
      c.el.classList.toggle('jailed', p.alive && p.jail);
      const full = `${p.nick}: ${T.coins} ${p.coins}, ${T.worth} ${p.nw}${label ? `, ${label}` : ''}`;
      c.el.setAttribute('aria-label', full);
      c.el.title = full;
    });
  }

  // ---------------------------------------------------------------- kontekst satri (hamma koʻradi)
  function tname(i) {
    return R.tileName(data, i, T);
  }

  function recap() {
    const r = g.reveal;
    if (!r || !r.ok || g.phase === 'question') return null;
    return h('div.sr-recap', ico('tick', 16), h('span', h('b', `${T.revealOk} `), `${T.rightAnswer}: ${r.opts[r.correct]}`));
  }

  function qCompact(q) {
    return h('div.sr-ctx.q',
      h('div.sr-ctx-head', h('b', T.questionOf(nick(g.turn)))),
      h('p.sr-ctx-text', q.text),
      h('ul.sr-ctx-opts', q.opts.map((o, i) => h('li', { class: `oc-c${i % 4}${q.gone.includes(i) ? ' gone' : ''}` }, h('span.sr-opt-shape', shapeIcon(i % 4, 18)), o))));
  }

  function revealCompact(r) {
    return h('div.sr-ctx.reveal',
      h('div.sr-ctx-head', h('b', T.revealWho(nick(g.turn), r.ok, r.to))),
      h('p.sr-ctx-text', r.text),
      h('p.sr-ctx-ans', ico('tick', 16), h('b', `${T.rightAnswer}: `), r.opts[r.correct]));
  }

  function infoCompact(info) {
    return h('div.sr-ctx.info', h('div.sr-ctx-head', h('b', info.kind === 'fact' ? T.infoFact : T.infoLuck)), ...infoBody(info));
  }

  function paintStrip() {
    const a = nick(g.turn);
    let body;
    switch (g.phase) {
      case 'question': body = mine() ? h('div.sr-ctx', h('b', T.purpose[g.q.purpose])) : qCompact(g.q); break;
      case 'reveal': body = mine() ? h('div.sr-ctx', h('b', g.reveal.ok ? T.revealOk : g.reveal.to ? T.revealTimeout : T.revealWrong)) : revealCompact(g.reveal); break;
      case 'roll': body = h('div.sr-ctx', h('b', mine() ? T.rollReady : T.rollWait(a))); break;
      case 'buy': body = h('div.sr-ctx', h('b', mine() ? T.buyTitle : T.buyWait(a, tname(g.ctx.offer.tile)))); break;
      case 'rent': body = h('div.sr-ctx', h('b', mine() ? T.rentTitle : T.rentWait(a, nick(g.ctx.rent.owner)))); break;
      case 'manage': body = h('div.sr-ctx', h('b', mine() ? T.manageTitle : T.manageWait(a))); break;
      case 'info': body = mine() ? h('div.sr-ctx', h('b', g.ctx.info.kind === 'fact' ? T.infoFact : T.infoLuck)) : infoCompact(g.ctx.info); break;
      default: body = h('div.sr-ctx');
    }
    fill(strip, body, recap());
  }

  // ---------------------------------------------------------------- pastki panel
  function paintBar() {
    const me = seat !== null ? g.players[seat] : null;
    const left = me
      ? h('div.sr-bar-coins', h('span.sr-bar-main', ico('coin', 20), h('b', String(me.coins))), h('span.sr-hint', `${T.worth}: ${me.nw}`))
      : h('div.sr-bar-coins', h('span.sr-hint', T.spectating));
    const right = mine() && g.phase === 'roll'
      ? h('button.btn.primary.lg.sr-big', { type: 'button', disabled: busy, onclick: () => act('roll') }, icon('dice', 22), T.rollBtn)
      : null;
    fill(bar, left, right);
  }

  // ---------------------------------------------------------------- varaqlar (faqat faol oʻyinchi)
  const sheetKey = () => `${g.step}:${g.phase}:${busy}`;
  let shownSheet = '';
  let currentKeys = null;        // ochiq savol varagʻining klaviatura ishlovchisi (1–4)

  function paintSheet() {
    let sheet = null;
    if (mine() && g.players[seat].alive) {
      if (g.phase === 'question') sheet = questionSheet();
      else if (g.phase === 'reveal') sheet = revealSheet();
      else if (g.phase === 'buy') sheet = buySheet();
      else if (g.phase === 'rent') sheet = rentSheet();
      else if (g.phase === 'manage') sheet = manageSheet();
      else if (g.phase === 'info') sheet = infoSheet();
    }
    const key = sheet ? sheetKey() : '';
    currentKeys = sheet && sheet.keys ? sheet.keys : null;
    if (sheet && key !== shownSheet) {
      sheetHost.replaceChildren(sheet.el);
      sheet.el.focus({ preventScroll: true });
    } else if (!sheet) {
      sheetHost.replaceChildren();
    }
    shownSheet = key;
    el.classList.toggle('sheet-open', !!sheet);
  }

  function sheetBox(cls, label, ...kids) {
    const box = h('div', { class: `sr-sheet ${cls}`, role: 'dialog', 'aria-modal': 'true', 'aria-label': label, tabindex: '-1', 'data-phase': g.phase, 'data-purpose': g.phase === 'question' ? g.q.purpose : null }, ...kids);
    return { el: h('div.sr-sheet-bg', box), box };
  }

  function purposeLine(q) {
    const set = T.purposeHint;
    const me = g.players[seat];
    switch (q.purpose) {
      case 'jail': return set.jail(me.jfails + 1, msg.settings.jail_fails);
      case 'rent': return set.rent(g.ctx.rent ? g.ctx.rent.half : '');
      case 'upgrade': return set.upgrade(data.tiles[q.tile].upg);
      case 'review': return set.review(q.bonus);
      default: return set.turn;
    }
  }

  function questionSheet() {
    const q = g.q;
    const me = g.players[seat];
    const t = bindTimer(newTimer());
    const opts = q.opts.map((text, i) => {
      const gone = q.gone.includes(i);
      return h('button', {
        type: 'button', class: `sr-opt oc-c${i % 4}${gone ? ' gone' : ''}`, disabled: gone || busy, 'aria-label': T.optionLabel(i, text),
        'data-i': i, onclick: (e) => { e.currentTarget.classList.add('picked'); act('answer', { choice: i }); },
      }, h('span.sr-opt-shape', shapeIcon(i % 4, 28)), h('span.sr-opt-text', text), h('span.sr-opt-key', { 'aria-hidden': 'true' }, String(i + 1)),
      gone ? h('span.oc-sr', T.optionGone) : null);
    });
    const hintOk = R.canHint(g, seat);
    const sheet = sheetBox('q', T.purpose[q.purpose],
      h('div.sr-q-head', h('span.sr-q-purpose', q.purpose === 'jail' ? ico('lock', 16) : null, T.purpose[q.purpose],
        q.tile !== undefined ? h('span.sr-q-tile', tname(q.tile)) : null), t.el),
      h('p.sr-q-hint', purposeLine(q)),
      h('p.sr-q-text', q.text),
      h('div.sr-q-opts', { role: 'group', 'aria-label': q.text }, opts),
      h('div.sr-q-foot',
        h('button.btn.ghost.sr-hint-btn', { type: 'button', disabled: !hintOk || busy, onclick: () => act('hint') }, ico('bulb', 18), me.hints > 0 ? T.hintBtn(me.hints) : T.hintNone),
        q.mercy ? h('span.sr-note', T.mercy) : q.hinted ? h('span.sr-note', T.hinted) : null));
    sheet.keys = (e) => {
      const i = Number(e.key) - 1;
      if (Number.isInteger(i) && i >= 0 && i < q.opts.length && !q.gone.includes(i) && !busy) {
        e.preventDefault();
        opts[i].click();
      }
    };
    return sheet;
  }

  function revealSheet() {
    const r = g.reveal;
    const t = bindTimer(newTimer());
    const title = r.ok ? T.revealOk : r.to ? T.revealTimeout : T.revealWrong;
    const items = r.opts.map((text, i) => h('li', { class: `sr-ro oc-c${i % 4}${i === r.correct ? ' right' : i === r.picked ? ' wrong' : ''}` },
      h('span.sr-opt-shape', shapeIcon(i % 4, 22)), h('span.sr-opt-text', text),
      i === r.correct ? h('span.sr-ro-tag', ico('tick', 14), T.rightAnswer) : i === r.picked ? h('span.sr-ro-tag', ico('cross', 14), T.yourAnswer) : null));
    return sheetBox('reveal', title,
      h('div.sr-q-head', h('span.sr-q-purpose', h('span', { class: `sr-verdict ${r.ok ? 'ok' : 'bad'}` }, r.ok ? ico('tick', 18) : ico('cross', 18), title)), t.el),
      h('p.sr-q-text', r.text),
      h('ul.sr-ro-list', items),
      r.to ? h('p.sr-note', T.noAnswer) : null,
      r.expl ? h('p.sr-expl', h('b', `${T.explanation}: `), r.expl) : null,
      r.study ? h('div.sr-study-box', h('p.sr-q-hint', T.studyTitle), h('ol.sr-missed', r.study.map((s) => h('li', h('div.sr-missed-q', s.text), h('div.sr-missed-a', ico('tick', 15), h('span', s.ans)))))) : null,
      r.ok ? null : h('p.sr-hint', T.nobodyRoll),
      h('button.btn.primary.lg.block', { type: 'button', disabled: busy, onclick: () => act('continue') }, T.continueBtn));
  }

  function buySheet() {
    const offer = g.ctx.offer;
    const me = g.players[seat];
    const info = data.tiles[offer.tile];
    const t = bindTimer(newTimer());
    const rent = R.rentIfBought(data, g, offer.tile, seat);
    return sheetBox('compact', T.buyTitle,
      h('div.sr-q-head', h('span.sr-q-purpose', T.buyTitle), t.el),
      h('div.sr-deal', h('h2', tname(offer.tile)), h('p.sr-hint', sub(info))),
      h('dl.sr-facts', h('div', h('dt', T.buyPrice), h('dd', String(offer.price))),
        h('div', h('dt', T.buyRent), h('dd', String(rent))),
        h('div', h('dt', T.buyAfter), h('dd', String(me.coins - offer.price)))),
      info.k === 'city' && data.tiles[offer.tile].group.length > 1 ? h('p.sr-hint', T.monopoly) : null,
      h('div.sr-btns',
        h('button.btn.primary.lg', { type: 'button', disabled: busy || me.coins < offer.price, onclick: () => act('buy') }, T.buyBtn),
        h('button.btn.ghost.lg', { type: 'button', disabled: busy, onclick: () => act('decline') }, T.declineBtn)));
  }

  function rentSheet() {
    const rent = g.ctx.rent;
    const t = bindTimer(newTimer());
    return sheetBox('compact', T.rentTitle,
      h('div.sr-q-head', h('span.sr-q-purpose', T.rentTitle), t.el),
      h('div.sr-deal', h('h2', tname(rent.tile)), h('p', T.rentText(nick(rent.owner), rent.amount))),
      h('p.sr-hint', T.rentHalf(rent.half)),
      h('p.sr-hint', T.sellNote),
      h('div.sr-btns',
        h('button.btn.ghost.lg', { type: 'button', disabled: busy, onclick: () => act('pay') }, T.payBtn(rent.amount)),
        h('button.btn.primary.lg', { type: 'button', disabled: busy, onclick: () => act('challenge') }, T.challengeBtn(rent.half))));
  }

  function manageSheet() {
    const t = bindTimer(newTimer());
    const rows = R.upgradeRows(data, g, seat).map((u) => h('li.sr-up',
      h('div.sr-up-main', h('b', tname(u.tile)), h('span.sr-hint', T.manageRow(T.levelNames[u.level] || T.level(u.level), T.levelNames[u.next] || T.level(u.next), u.cost)),
        h('span.sr-hint', T.rentChange(u.rent, u.nextRent))),
      h('button.btn.primary', { type: 'button', disabled: busy, onclick: () => act('upgrade', { tile: u.tile }) }, T.upgradeBtn)));
    return sheetBox('compact', T.manageTitle,
      h('div.sr-q-head', h('span.sr-q-purpose', T.manageTitle), t.el),
      h('p.sr-hint', T.manageLead(g.ctx.upgrades_left)),
      h('ul.sr-ups', rows),
      h('button.btn.ghost.lg.block', { type: 'button', disabled: busy, onclick: () => act('end_turn') }, T.endTurnBtn));
  }

  function infoBody(info) {
    if (info.kind === 'fact') {
      return [h('p.sr-ctx-text', info.text), h('p.sr-ctx-ans', ico('bulb', 16), h('b', `${T.infoAnswer}: `), info.ans),
        info.expl ? h('p.sr-hint', `${T.explanation}: ${info.expl}`) : null];
    }
    let text = T.cards[info.id] || info.id;
    if (info.id === 'usta' && info.tile !== undefined) text = `${text} (${tname(info.tile)})`;
    if (info.id === 'usta' && info.n) text = `${T.cardNoCity}: +${info.n}`;
    const amount = info.n && info.id !== 'usta' && info.id !== 'kutubxona' ? h('b.sr-amount', `${info.n > 0 ? '+' : '−'}${Math.abs(info.n)}`) : null;
    return [h('p.sr-ctx-text', text), amount];
  }

  function infoSheet() {
    const info = g.ctx.info;
    const t = bindTimer(newTimer());
    return sheetBox('compact info', info.kind === 'fact' ? T.infoFact : T.infoLuck,
      h('div.sr-q-head', h('span.sr-q-purpose', ico(info.kind === 'fact' ? 'bulb' : 'card', 18), info.kind === 'fact' ? T.infoFact : T.infoLuck), t.el),
      h('div.sr-deal', ...infoBody(info)),
      h('button.btn.primary.lg.block', { type: 'button', disabled: busy, onclick: () => act('continue') }, T.continueBtn));
  }

  // klaviatura: 1–4 — javob variantlari (kompyuterda)
  const onKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector('.modal-overlay')) return;
    if (currentKeys) currentKeys(e);
  };
  document.addEventListener('keydown', onKey);

  // ---------------------------------------------------------------- menyu va jurnal
  function openLog() {
    openModal({
      title: T.logTitle,
      body: log.length ? h('ol.sr-log.full', log.map((l) => h('li', { class: `ev-${l.e}` }, l.text)).reverse()) : h('p.sr-hint', T.logEmpty),
      actions: [{ text: T.close }],
    });
  }

  function openRules() {
    openModal({ title: T.rulesTitle, body: h('ol.sr-rules', T.rules.map((r) => h('li', r))), actions: [{ text: T.close }] });
  }

  async function openMenu() {
    const m = openModal({
      title: T.menu,
      body: h('div.sr-menu',
        h('button.btn.ghost.lg.block', { type: 'button', onclick: () => { m.close(); openLog(); } }, ico('scroll', 18), T.logBtn),
        h('button.btn.ghost.lg.block', { type: 'button', onclick: () => { m.close(); openRules(); } }, icon('help', 18), T.rulesBtn),
        h('button.btn.danger.lg.block', {
          type: 'button',
          onclick: async () => {
            m.close();
            if (await confirmDialog({ title: T.leaveConfirmTitle, message: T.leaveGameText, okText: T.leaveYes, cancelText: T.leaveNo, danger: true })) env.onLeave();
          },
        }, icon('logout', 18), T.leave)),
      actions: [{ text: T.close }],
    });
  }

  return {
    el,
    update,
    refresh: () => renderHud(true),
    destroy() {
      clearInterval(ticker);
      clearTimeout(busyTimer);
      clearTimeout(gateTimer);
      document.removeEventListener('keydown', onKey);
      board.destroy();
    },
  };
}
