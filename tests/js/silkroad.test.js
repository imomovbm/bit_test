// Ipak Yoʻli (static/js/silkroad/rules.js) — sof yordamchilar birlik sinovlari: katak/ijara oldindan koʻrsatish,
// yaxshilash qatorlari, maslahat/navbat shartlari, hodisa -> jurnal matni, tanga farqlari, hisobot tartibi, kod normallashtirish.
//   node --test 'tests/js/*.test.js'        (qo'shimcha kutubxonasiz: Node'ning o'z sinov vositasi)
// Serverdagi ijara qoidalari bilan mosligi alohida tekshiriladi: tests/test_silkroad_rules_js.py (dvigatel bilan solishtirish).
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  CODE_RE, DICE_MS, NTILES, STEP_MS, accuracy, canHint, coinDeltas, describeEvent, formatCode, myResult, needsMyInput,
  normCode, ownsRegion, rentFor, rentIfBought, rollGateMs, rollOf, secondsLeft, standings, stepsBetween, tileName, upgradeRows,
  walkMs,
} from '../../static/js/silkroad/rules.js';
import { T } from '../../static/js/silkroad/text.js';

// ---- kichik taxta: serverdagi `board_payload()` bilan bir xil shakl
//   0 start | 1,2 — 1-hudud (2 shahar) | 3,4 — bekatlar | 5 — 2-hudud (1 shahar) | 6 zindon
const BOARD = {
  tiles: [
    { k: 'start' },
    { k: 'city', id: 'a', region: 'r1', price: 100, rent: 10, upg: 50, group: [1, 2] },
    { k: 'city', id: 'b', region: 'r1', price: 120, rent: 12, upg: 60, group: [1, 2] },
    { k: 'station', id: 's1', price: 200 },
    { k: 'station', id: 's2', price: 200 },
    { k: 'city', id: 'c', region: 'r2', price: 300, rent: 30, upg: 100, group: [5] },
    { k: 'jail' },
  ],
  rentMult: [1, 3, 7, 12],
  stationRent: [20, 40, 80, 160],
  monopolyMult: 2,
  maxLevel: 3,
};
const TT = { ...T, tiles: { ...T.tiles, a: 'Alfa', b: 'Beta', s1: 'Bekat 1', s2: 'Bekat 2', c: 'Gamma' }, kinds: { ...T.kinds, start: 'Boshlanish', jail: 'Zindon' } };
const state = (over = {}) => ({
  owner: Array(7).fill(null), level: Array(7).fill(0), turn: 0, phase: 'question', ctx: {}, q: null,
  players: [{ alive: true, hints: 1, coins: 500 }, { alive: true, hints: 1, coins: 500 }], you: 0, ...over,
});

// ============================================================ vaqt va hisob
describe('vaqt va hisob', () => {
  test('stepsBetween: aylana boʻylab oldinga qadamlar', () => {
    assert.equal(stepsBetween(0, 5), 5);
    assert.equal(stepsBetween(26, 2), 4);            // Boshlanishdan oʻtib
    assert.equal(stepsBetween(7, 7), 0);
    assert.equal(stepsBetween(3, 2), NTILES - 1);
    assert.equal(stepsBetween(1, 0, 6), 5);          // boshqa uzunlikdagi taxta
    assert.equal(stepsBetween(-1, 2, 6), 3);         // manfiy ham toʻgʻri
  });

  test('walkMs: eng kamida 300 ms, katak boshiga STEP_MS', () => {
    assert.equal(walkMs(0), 300);
    assert.equal(walkMs(1), 300);
    assert.equal(walkMs(2), 300);
    assert.equal(walkMs(12), 12 * STEP_MS);
  });

  test('rollGateMs: zar aylanishi + yurish + tanaffus; harakatni kamaytirish — kechiktirish yoʻq', () => {
    assert.equal(rollGateMs(5, true), 0);
    assert.equal(rollGateMs(5), DICE_MS + walkMs(5) + 120);
    assert.ok(rollGateMs(12) > rollGateMs(2));
  });

  test('secondsLeft: yuqoriga yaxlitlanadi, hech qachon manfiy emas, vaqt yoʻq boʻlsa 0', () => {
    assert.equal(secondsLeft(0, 1000), 0);
    assert.equal(secondsLeft(null, 1000), 0);
    assert.equal(secondsLeft(2500, 1000), 2);
    assert.equal(secondsLeft(2001, 1000), 2);
    assert.equal(secondsLeft(2000, 1000), 1);
    assert.equal(secondsLeft(900, 1000), 0);
  });

  test('accuracy: javob berilmagan boʻlsa 0 (NaN emas), qolgan holatda yaxlitlanadi', () => {
    assert.equal(accuracy(0, 0), 0);
    assert.equal(accuracy(3, 1), 75);
    assert.equal(accuracy(1, 2), 33);
    assert.equal(accuracy(2, 1), 67);
    assert.equal(accuracy(0, 4), 0);
    assert.equal(accuracy(5, 0), 100);
  });
});

// ============================================================ katak nomlari
describe('tileName', () => {
  test('mulk katagi — id boʻyicha nom; maxsus katak — turi boʻyicha nom', () => {
    assert.equal(tileName(BOARD, 1, TT), 'Alfa');
    assert.equal(tileName(BOARD, 3, TT), 'Bekat 1');
    assert.equal(tileName(BOARD, 0, TT), 'Boshlanish');
    assert.equal(tileName(BOARD, 6, TT), 'Zindon');
  });
});

// ============================================================ ijara (oldindan koʻrsatish)
describe('rentFor / rentIfBought / upgradeRows / ownsRegion', () => {
  test('shahar ijarasi: asosiy × daraja koeffitsiyenti', () => {
    const g = state({ owner: [null, 0, 1, null, null, null, null], level: [0, 0, 0, 0, 0, 0, 0] });
    assert.equal(rentFor(BOARD, g, 1, 0), 10);                 // hudud toʻliq emas -> ×1
    g.level[1] = 2;
    assert.equal(rentFor(BOARD, g, 1, 0), 10 * 7);
    assert.equal(rentFor(BOARD, g, 1, 0, 3), 10 * 12);         // aniq daraja berilsa
  });

  test('hudud toʻliq bir egada boʻlsa asosiy ijara ×2 (darajadan oldin)', () => {
    const g = state({ owner: [null, 0, 0, null, null, null, null] });
    assert.equal(rentFor(BOARD, g, 1, 0), 20);
    g.level[2] = 1;
    assert.equal(rentFor(BOARD, g, 2, 0), 12 * 2 * 3);
    assert.equal(ownsRegion(BOARD, g, 1, 0), true);
    assert.equal(ownsRegion(BOARD, g, 1, 1), false);
  });

  test('bir shaharli hudud: shaharning oʻzi egasi boʻlsa darhol monopoliya', () => {
    const g = state({ owner: [null, null, null, null, null, 1, null] });
    assert.equal(rentFor(BOARD, g, 5, 1), 60);
    assert.equal(ownsRegion(BOARD, g, 5, 1), true);
  });

  test('bekat ijarasi: ega boʻlingan bekatlar soniga qarab', () => {
    const one = state({ owner: [null, null, null, 0, null, null, null] });
    assert.equal(rentFor(BOARD, one, 3, 0), 20);
    const two = state({ owner: [null, null, null, 0, 0, null, null] });
    assert.equal(rentFor(BOARD, two, 3, 0), 40);
    assert.equal(rentFor(BOARD, two, 4, 0), 40);
    const split = state({ owner: [null, null, null, 0, 1, null, null] });
    assert.equal(rentFor(BOARD, split, 3, 0), 20);
    assert.equal(rentFor(BOARD, split, 4, 1), 20);
  });

  test('mulk boʻlmagan katak ijarasi 0', () => {
    const g = state();
    assert.equal(rentFor(BOARD, g, 0, 0), 0);
    assert.equal(rentFor(BOARD, g, 6, 0), 0);
    assert.equal(ownsRegion(BOARD, g, 0, 0), false);
    assert.equal(ownsRegion(BOARD, g, 3, 0), false);
  });

  test('rentIfBought: sotib olingandagi ijara (oʻzgarish taxminiy, holatga yozilmaydi)', () => {
    const g = state({ owner: [null, 0, null, null, null, null, null] });
    assert.equal(rentIfBought(BOARD, g, 2, 0), 12 * 2);        // 2-shahar olinsa hudud toʻliq: ×2
    assert.equal(g.owner[2], null);                              // holat oʻzgarmagan
    assert.equal(rentIfBought(BOARD, g, 2, 1), 12);              // boshqa oʻyinchi uchun monopoliya yoʻq
    assert.equal(rentIfBought(BOARD, g, 3, 0), 20);              // birinchi bekat
    const st = state({ owner: [null, null, null, null, 0, null, null] });
    assert.equal(rentIfBought(BOARD, st, 3, 0), 40);             // ikkinchi bekat -> 2 ta
  });

  test('upgradeRows: server bergan roʻyxat boʻyicha hozirgi/keyingi daraja, narx va ijara', () => {
    const g = state({ owner: [null, 0, 0, null, null, null, null], level: [0, 1, 0, 0, 0, 0, 0], ctx: { upgradable: [1, 2] } });
    const rows = upgradeRows(BOARD, g, 0);
    assert.deepEqual(rows, [
      { tile: 1, level: 1, next: 2, cost: 50, rent: 20 * 3, nextRent: 20 * 7 },
      { tile: 2, level: 0, next: 1, cost: 60, rent: 24, nextRent: 24 * 3 },
    ]);
    assert.deepEqual(upgradeRows(BOARD, state(), 0), []);        // roʻyxat yoʻq -> boʻsh
  });
});

// ============================================================ maslahat va navbat
describe('canHint / needsMyInput', () => {
  const q = { text: 'x', opts: ['a', 'b', 'c', 'd'], gone: [] };

  test('maslahat: mening navbatim, savol bosqichi, maslahat qolgan, 2 tadan koʻp variant qolgan', () => {
    assert.equal(canHint(state({ q }), 0), true);
    assert.equal(canHint(state({ q }), 1), false);                                                    // boshqaning navbati
    assert.equal(canHint(state({ q, phase: 'roll' }), 0), false);                                    // savol bosqichi emas
    assert.equal(canHint(state({ q: null }), 0), false);                                              // savol yoʻq
    assert.equal(canHint(state({ q }), null), false);                                                 // kuzatuvchi
    assert.equal(canHint(state({ q, players: [{ hints: 0 }, { hints: 1 }] }), 0), false);             // maslahat tugagan
    assert.equal(canHint(state({ q: { ...q, gone: [1, 2] } }), 0), false);                            // allaqachon 2 ta qolgan
    assert.equal(canHint(state({ q: { ...q, opts: ['a', 'b'] } }), 0), false);                        // ikki variantli savol
    assert.equal(canHint(state({ q: { ...q, gone: [3] } }), 0), true);                                // 3 ta variant qolgan
  });

  test('needsMyInput: faqat oʻyin davom etayotganda, tirik va navbati kelgan oʻyinchi uchun', () => {
    assert.equal(needsMyInput(state(), 0), true);
    assert.equal(needsMyInput(state(), 1), false);
    assert.equal(needsMyInput(state(), null), false);
    assert.equal(needsMyInput(state({ phase: 'over' }), 0), false);
    assert.equal(needsMyInput(state({ players: [{ alive: false }, { alive: true }] }), 0), false);
  });
});

// ============================================================ hodisalar -> jurnal
describe('describeEvent', () => {
  const nicks = ['Ali', 'Vali', 'Guli'];
  const ctx = { T: TT, board: BOARD, nick: (p) => nicks[p] };
  const d = (e) => describeEvent(e, ctx);

  test('har bir koʻrinadigan hodisa matn qaytaradi va oʻyinchi nomini oʻz ichiga oladi', () => {
    const shown = [
      { e: 'turn', p: 0 }, { e: 'answer', p: 0, ok: true }, { e: 'answer', p: 0, ok: false }, { e: 'answer', p: 0, ok: false, to: true },
      { e: 'streak', p: 0, n: 3, bonus: 10 }, { e: 'freed', p: 0 }, { e: 'released', p: 0 }, { e: 'roll', p: 0, dice: [3, 4] },
      { e: 'salary', p: 0, n: 200 }, { e: 'land', p: 0, tile: 1 }, { e: 'bought', p: 0, tile: 1, n: 100 }, { e: 'declined', p: 0, tile: 1 },
      { e: 'broke', p: 0, tile: 1 }, { e: 'rent', p: 0, to: 1, n: 30, half: false }, { e: 'card', p: 0, card: 'no-such-card' },
      { e: 'fact', p: 0, n: 40 }, { e: 'tax', p: 0, n: 50 }, { e: 'rest', p: 0, n: 30 }, { e: 'jail', p: 0 }, { e: 'review', p: 0, n: 20 },
      { e: 'upgraded', p: 0, tile: 1, free: false }, { e: 'sold', p: 0, tile: 1, n: 25 }, { e: 'out', p: 0, how: 'bankrupt' },
      { e: 'out', p: 0, how: 'left' }, { e: 'skip', p: 0 }, { e: 'hint', p: 0 },
    ];
    for (const e of shown) {
      const text = d(e);
      assert.equal(typeof text, 'string', JSON.stringify(e));
      assert.ok(text.length > 3, JSON.stringify(e));
      assert.ok(text.includes('Ali'), `${JSON.stringify(e)} -> ${text}`);
      assert.ok(!/undefined|null|NaN|\[object/.test(text), `${JSON.stringify(e)} -> ${text}`);
    }
  });

  test('oʻyin boshlanishi va tugashi — oʻyinchisiz matnlar', () => {
    assert.equal(d({ e: 'start' }), T.ev.start);
    assert.equal(d({ e: 'over' }), T.ev.over);
  });

  test('hisob-kitob va ichki hodisalar jurnalga yozilmaydi (null)', () => {
    for (const e of [{ e: 'coins', p: 0, n: 5, why: 'rent' }, { e: 'ask', p: 0 }, { e: 'luck_skip', p: 0 }, { e: 'no-such-event' }]) {
      assert.equal(d(e), null, e.e);
    }
  });

  test('roll: ikkita zar yigʻindisi; rent: yarim ijara va ijarasiz holat; upgraded: bepul belgisi; out: bankrot yoki chiqib ketgan', () => {
    assert.match(d({ e: 'roll', p: 1, dice: [2, 5] }), /Vali.*2 \+ 5 = 7/);
    assert.match(d({ e: 'rent', p: 0, to: 2, n: 30, half: true }), /Ali.*Guli.*30.*yarmi/);
    assert.ok(!/yarmi/.test(d({ e: 'rent', p: 0, to: 2, n: 30, half: false })));
    assert.match(d({ e: 'rent', p: 0, to: 2, n: 0, half: false }), /ijara yoʻq/);
    assert.match(d({ e: 'upgraded', p: 0, tile: 2, free: true }), /Beta.*bepul/);
    assert.ok(!/bepul/.test(d({ e: 'upgraded', p: 0, tile: 2, free: false })));
    assert.equal(d({ e: 'out', p: 2, how: 'bankrupt' }), T.ev.bankrupt('Guli'));
    assert.equal(d({ e: 'out', p: 2, how: 'left' }), T.ev.left('Guli'));
  });

  test('javob: vaqt tugashi alohida matn; maxsus katak nomi turi boʻyicha', () => {
    assert.match(d({ e: 'answer', p: 0, ok: false, to: true }), /vaqt tugadi/);
    assert.match(d({ e: 'answer', p: 0, ok: true }), /toʻgʻri/);
    assert.match(d({ e: 'answer', p: 0, ok: false }), /notoʻgʻri/);
    assert.match(d({ e: 'land', p: 0, tile: 6 }), /Zindon/);
  });
});

describe('coinDeltas / rollOf', () => {
  test('coinDeltas: oʻyinchi boʻyicha yigʻiladi, nolga teng yigʻindi tushirib qoldiriladi', () => {
    const ev = [
      { e: 'coins', p: 0, n: 50 }, { e: 'coins', p: 1, n: -30 }, { e: 'coins', p: 0, n: -20 }, { e: 'coins', p: 2, n: 10 },
      { e: 'coins', p: 2, n: -10 }, { e: 'coins', p: 3, n: 0 }, { e: 'roll', p: 0, dice: [1, 2] },
    ];
    assert.deepEqual(coinDeltas(ev), [{ p: 0, n: 30 }, { p: 1, n: -30 }]);
    assert.deepEqual(coinDeltas([]), []);
    assert.deepEqual(coinDeltas(undefined), []);
  });

  test('rollOf: zar hodisasini topadi, boʻlmasa null', () => {
    const roll = { e: 'roll', p: 1, dice: [6, 6] };
    assert.equal(rollOf([{ e: 'turn', p: 1 }, roll, { e: 'land', p: 1, tile: 4 }]), roll);
    assert.equal(rollOf([{ e: 'turn', p: 1 }]), null);
    assert.equal(rollOf(undefined), null);
  });
});

// ============================================================ hisobot
describe('standings / myResult', () => {
  const game = {
    you: 1,
    players: [{ nick: 'Ali' }, { nick: 'Vali' }, { nick: 'Guli' }],
    result: { players: [{ seat: 0, place: 2, worth: 900 }, { seat: 1, place: 1, worth: 1200 }, { seat: 2, place: 3, worth: 100 }] },
  };

  test('standings: oʻrin boʻyicha tartiblanadi va oʻyinchi maʼlumoti biriktiriladi (manba oʻzgarmaydi)', () => {
    const rows = standings(game);
    assert.deepEqual(rows.map((r) => [r.place, r.seat, r.player.nick]), [[1, 1, 'Vali'], [2, 0, 'Ali'], [3, 2, 'Guli']]);
    assert.equal(game.result.players[0].place, 2);               // asl massiv aralashmagan
    assert.deepEqual(standings({ ...game, result: null }), []);
  });

  test('myResult: oʻz qatorim; kuzatuvchi yoki natija yoʻq boʻlsa null', () => {
    assert.equal(myResult(game).worth, 1200);
    assert.equal(myResult({ ...game, you: null }), null);
    assert.equal(myResult({ ...game, you: 7 }), null);
    assert.equal(myResult({ ...game, result: null }), null);
  });
});

// ============================================================ xona kodi
describe('normCode / formatCode / CODE_RE', () => {
  test('normCode: boʻshliq va chiziqchalarsiz, katta harf, 12 belgigacha', () => {
    assert.equal(normCode(' ab-c d e f '), 'ABCDEF');
    assert.equal(normCode('abc def'), 'ABCDEF');
    assert.equal(normCode(null), '');
    assert.equal(normCode(undefined), '');
    assert.equal(normCode(123456), '123456');
    assert.equal(normCode('a'.repeat(40)).length, 12);
  });

  test('CODE_RE: 6 belgi, oʻxshash belgilarsiz alifbo (0/O, 1/I/L)', () => {
    assert.ok(CODE_RE.test('ABC234'));
    assert.ok(CODE_RE.test('WP4N6Y'));
    for (const bad of ['ABC23', 'ABC2345', 'abc234', 'ABCDE0', 'ABCDEO', 'ABCDE1', 'ABCDEI', 'ABCDEL', 'ABC-23', '']) {
      assert.equal(CODE_RE.test(bad), false, bad);
    }
  });

  test('formatCode: 6 belgilik kod ABC DEF koʻrinishida, boshqa uzunlik oʻzgarmaydi', () => {
    assert.equal(formatCode('ABCDEF'), 'ABC DEF');
    assert.equal(formatCode('ABC'), 'ABC');
    assert.equal(formatCode(''), '');
    assert.equal(formatCode(null), '');
  });
});
