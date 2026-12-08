// Ipak Yoʻli: sof (DOM va tarmoqsiz) yordamchilar — serverdan kelgan holatdan koʻrsatiladigan narsalarni hisoblaydi.
// Qoidalar (ijara, daraja, toʻlov) serverda; bu yerdagi raqamlar faqat oldindan koʻrsatish uchun (taxta tavsifidan olinadi,
// raqamlar mijozda takrorlanmaydi). node bilan sinanadi: tests/js/silkroad.test.js.

export const NTILES = 28;
export const STEP_MS = 150;        // belgi bitta katakdan oʻtish vaqti
export const DICE_MS = 500;        // zar aylanishi: belgi shundan keyin yura boshlaydi
const GATE_PAD = 120;              // animatsiya tugagach qisqa tanaffus

export function stepsBetween(from, to, n = NTILES) {
  return (((to - from) % n) + n) % n;
}

/** Belgi yurish vaqti (ms). */
export function walkMs(steps) {
  return Math.max(300, steps * STEP_MS);
}

/** Zar tashlangach interfeys (savol/dialog) yangilanishi kechiktiriladigan vaqt: zar aylanadi, belgi yuradi. */
export function rollGateMs(steps, reduced = false) {
  return reduced ? 0 : DICE_MS + walkMs(steps) + GATE_PAD;
}

export function secondsLeft(endMs, nowMs) {
  return endMs ? Math.max(0, Math.ceil((endMs - nowMs) / 1000)) : 0;
}

export function accuracy(correct, wrong) {
  const asked = correct + wrong;
  return asked ? Math.round((100 * correct) / asked) : 0;
}

// ------------------------------------------------------------------ katak va ijara (oldindan koʻrsatish)
export function tileName(board, i, T) {
  const t = board.tiles[i];
  return t.id ? T.tiles[t.id] : T.kinds[t.k];
}

/** Egasi `owner` boʻlsa ijara qancha boʻladi (egalar/darajalar `game` dan; `override` — taxminiy oʻzgarishlar). */
export function rentFor(board, game, tile, owner, level = game.level[tile], override = {}) {
  const t = board.tiles[tile];
  const ownerOf = (i) => (i in override ? override[i] : game.owner[i]);
  if (t.k === 'station') {
    const count = board.tiles.reduce((n, x, i) => n + (x.k === 'station' && ownerOf(i) === owner ? 1 : 0), 0);
    return board.stationRent[Math.max(0, count - 1)] || 0;
  }
  if (t.k !== 'city') return 0;
  let base = t.rent;
  if (t.group.every((i) => ownerOf(i) === owner)) base *= board.monopolyMult;
  return base * board.rentMult[level];
}

/** Sotib olish oynasi uchun: shu katak bu oʻyinchiga tegsa ijara qancha boʻladi. */
export function rentIfBought(board, game, tile, seat) {
  return rentFor(board, game, tile, seat, 0, { [tile]: seat });
}

/** Yaxshilash oynasi: har bir yaxshilanadigan shahar uchun hozirgi/keyingi daraja, narx va yangi ijara. */
export function upgradeRows(board, game, seat) {
  const list = (game.ctx && game.ctx.upgradable) || [];
  return list.map((tile) => {
    const level = game.level[tile];
    return { tile, level, next: level + 1, cost: board.tiles[tile].upg, rent: rentFor(board, game, tile, seat, level),
      nextRent: rentFor(board, game, tile, seat, level + 1) };
  });
}

/** Hudud (rang guruhi) toʻliq `seat` ga tegishlimi. */
export function ownsRegion(board, game, tile, seat) {
  const t = board.tiles[tile];
  return t.k === 'city' && t.group.every((i) => game.owner[i] === seat);
}

// ------------------------------------------------------------------ savol va vaqt
export function canHint(game, seat) {
  const q = game.q;
  if (!q || seat == null || game.turn !== seat || game.phase !== 'question') return false;
  const me = game.players[seat];
  return !!me && me.hints > 0 && q.opts.length - q.gone.length > 2;
}

/** Hozirgi bosqichda `seat` dan amal kutilyaptimi (savol, zar, sotib olish, ijara, yaxshilash, davom etish). */
export function needsMyInput(game, seat) {
  return seat != null && game.phase !== 'over' && game.turn === seat && game.players[seat].alive;
}

// ------------------------------------------------------------------ hodisalar -> jurnal matni
/**
 * Hodisani jurnal qatoriga aylantiradi. ctx: {T, board, nick(seat)}; null — jurnalga yozilmaydi.
 * (`coins`, `ask`, `luck_skip` — hisob/ichki hodisalar: matn yoʻq.)
 */
export function describeEvent(e, ctx) {
  const { T, board } = ctx;
  const who = (p) => ctx.nick(p);
  const tile = (i) => tileName(board, i, T);
  const E = T.ev;
  switch (e.e) {
    case 'start': return E.start;
    case 'turn': return E.turn(who(e.p));
    case 'answer': return E.answer(who(e.p), e.ok, e.to);
    case 'streak': return E.streak(who(e.p), e.n, e.bonus);
    case 'freed': return E.freed(who(e.p));
    case 'released': return E.released(who(e.p));
    case 'roll': return E.roll(who(e.p), e.dice[0], e.dice[1]);
    case 'salary': return E.salary(who(e.p), e.n);
    case 'land': return E.land(who(e.p), tile(e.tile));
    case 'bought': return E.bought(who(e.p), tile(e.tile), e.n);
    case 'declined': return E.declined(who(e.p), tile(e.tile));
    case 'broke': return E.broke(who(e.p), tile(e.tile));
    case 'rent': return E.rent(who(e.p), who(e.to), e.n, e.half);
    case 'card': return E.card(who(e.p), T.cards[e.card] || e.card);
    case 'fact': return E.fact(who(e.p), e.n);
    case 'tax': return E.tax(who(e.p), e.n);
    case 'rest': return E.rest(who(e.p), e.n);
    case 'jail': return E.jail(who(e.p));
    case 'review': return E.review(who(e.p), e.n);
    case 'upgraded': return E.upgraded(who(e.p), tile(e.tile), e.free);
    case 'sold': return E.sold(who(e.p), tile(e.tile), e.n);
    case 'out': return e.how === 'bankrupt' ? E.bankrupt(who(e.p)) : E.left(who(e.p));
    case 'skip': return E.skip(who(e.p));
    case 'hint': return E.hint(who(e.p));
    case 'over': return E.over;
    default: return null;
  }
}

/** Bitta amaldagi tanga oʻzgarishlari oʻyinchi boʻyicha yigʻiladi: [{p, n}] (suzuvchi «+50» belgilari uchun). */
export function coinDeltas(events) {
  const sum = new Map();
  for (const e of events || []) if (e.e === 'coins' && e.n) sum.set(e.p, (sum.get(e.p) || 0) + e.n);
  return [...sum].filter(([, n]) => n).map(([p, n]) => ({ p, n }));
}

/** Zar tashlash hodisasi bormi (boʻlsa — animatsiya tugaguncha interfeys kechiktiriladi). */
export function rollOf(events) {
  return (events || []).find((e) => e.e === 'roll') || null;
}

// ------------------------------------------------------------------ hisobot
/** Yakuniy tartib: [{seat, place, ...statistika, player}] — oʻrin boʻyicha. */
export function standings(game) {
  const res = game.result;
  if (!res) return [];
  return [...res.players].sort((a, b) => a.place - b.place).map((r) => ({ ...r, player: game.players[r.seat] }));
}

export function myResult(game) {
  const res = game.result;
  return res && game.you != null ? res.players.find((r) => r.seat === game.you) || null : null;
}

/** Kod kiritish maydoni: boʻshliq va chiziqchalarni olib tashlaydi, katta harf (server ham shunday normallashtiradi). */
export function normCode(value) {
  return String(value || '').replace(/[\s-]+/g, '').toUpperCase().slice(0, 12);
}

export const CODE_RE = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/;

/** Kodni oʻqish oson boʻlishi uchun: ABC DEF. */
export function formatCode(code) {
  const c = String(code || '');
  return c.length === 6 ? `${c.slice(0, 3)} ${c.slice(3)}` : c;
}
