// «Ipak Yoʻli» E2E stsenariylari (e2e/silkroad.e2e.js dan chaqiriladi). X — umumiy yordamchilar (server, brauzer, haydovchi).
const path = require('path');

/** Hodisalar roʻyxatidan tur boʻyicha tanlash. */
const kind = (events, k) => events.filter((e) => e.e === k);

/** Xonani (REST orqali yaratilgan; birinchi login — ega) oynalarda ochadi va kutish xonasida hammani kutadi. */
async function openRoom(X, code, logins, W, opts) {
  const seats = [];
  for (const l of logins) seats.push(await X.Seat.open(X.browser, l, W, `/silkroad/${code}`, opts));
  for (const s of seats) await s.page.waitForSelector('.sr-lobby');
  await seats[0].waitFor(() => seats[0].s && seats[0].s.seats.length === logins.length, `${logins.length} ta oʻrin band`);
  return seats;
}

/** Oynadagi eng yangi ochiq WebSocket orqali xom xabar yuboradi. */
function wsSend(seat, msg) {
  return seat.page.evaluate((m) => {
    const ws = window.__ws.filter((s) => s.readyState === 1 && s.url.includes('/ws/silkroad')).pop();
    if (!ws) return false;
    ws.send(typeof m === 'string' ? m : JSON.stringify(m));
    return true;
  }, msg);
}

/** Oʻyinni tugatadi (oxirgisidan boshqa hammasi chiqadi) — keyingi stsenariylarga foydalanuvchilar boʻsh qolsin. */
async function leaveAll(X, seats) {
  for (const s of seats.slice(0, -1)) {
    await wsSend(s, { t: 'leave' });
    await X.sleep(200);
  }
  await seats[seats.length - 1].waitFor(async () => (await seats[seats.length - 1].view()).screen === 'over', 'oʻyin tugadi (qolgan oʻyinchi)');
}

async function closeAll(seats) {
  for (const s of seats) await s.ctx.close();
}

/** Tanga hisobi: boshlangʻich tanga + barcha `coins` hodisalari = holatdagi tanga (har bir oʻyinchi uchun). */
function ledger(X, seat, init, label) {
  const sums = init.slice();
  for (const e of seat.events) if (e.e === 'coins') sums[e.p] += e.n;
  const finals = seat.g.players.map((p) => p.coins);
  X.ok(sums.every((v, i) => v === finals[i]), `${label}: tanga hisobi — boshlangʻich + hodisalar = holat (${sums.join('/')} = ${finals.join('/')})`);
}

/** n-navbat hodisalari («turn» hodisalari chegarasi boʻyicha). */
function turnEvents(events, n) {
  const idx = events.map((e, i) => (e.e === 'turn' ? i : -1)).filter((i) => i >= 0);
  return events.slice(idx[n], idx[n + 1] === undefined ? events.length : idx[n + 1]);
}

exports.run = async (X) => {
  const order = [['main3', main3], ['rules', rules], ['bankrupt', bankrupt], ['reconnect', reconnect], ['tamper', tamper], ['escape', escaping], ['responsive', responsive], ['regression', regression]];
  for (const [name, fn] of order) {
    if (X.want(name)) await fn(X);
  }
  X.checkNoLeaks(X.allFrames, 'tarmoq trafigi (butun sinov davomida)');
};

// ==================================================================== 1. toʻliq 3 kishilik oʻyin (telefon)
async function main3(X) {
  const { browser, ok, Seat, Driver, autoPolicy, diceFor, STEPS, noJunk, noOverflow, tapTargets, startAndWait } = X;
  console.log('\n[1] Toʻliq 3 kishilik oʻyin — telefon (360 × 740, sensorli ekran)');
  const W = 360;
  const a = await Seat.open(browser, 'alisher', W);
  await a.page.waitForSelector('button:has-text("Xona yaratish")');
  await noJunk(a.page, 'bosh sahifa');
  await noOverflow(a.page, 'bosh sahifa');
  await a.shot('main3-home-360');
  // asosiy mavzuni aniq tanlaymiz (standart tanlov — roʻyxatdagi birinchi mavzu, u zararli matnli mavzu boʻlishi mumkin)
  const create = a.page.locator('.sr-create');
  await create.locator('.sr-topic', { hasText: 'Tarix E2E' }).locator('input').check();
  for (const cb of await create.locator('.sr-topic').filter({ hasNotText: 'Tarix E2E' }).locator('input:checked').all()) await cb.uncheck();
  ok(await create.locator('.sr-topic input:checked').count() === 1, 'yangi xona shaklida faqat «Tarix E2E» mavzusi tanlangan');
  await a.page.click('button:has-text("Xona yaratish")');
  await a.page.waitForSelector('.sr-lobby');
  const code = (await a.page.evaluate(() => location.hash)).split('/').pop();
  ok(/^[A-HJKMNP-Z2-9]{6}$/.test(code), `xona yaratildi, kod: ${code}`);
  await a.waitFor(() => a.joinUrl, 'QR havola keldi');
  ok(a.joinUrl.endsWith(`/#/silkroad/${code}`) && a.qr && a.qr.size > 20, `QR va havola: ${a.joinUrl}`);
  ok(await a.page.locator('.sr-qr').count() === 1, 'QR kod chizilgan');

  // ---- kod bilan qoʻshilish (bosh sahifadagi shakl)
  const b = await Seat.open(browser, 'bobur', W);
  await b.page.fill('#sr-join-code', code.toLowerCase().replace(/(...)(...)/, '$1 $2'));        // kichik harf va boʻsh joy bilan ham ishlaydi
  await b.page.click('button:has-text("Qoʻshilish")');
  await b.page.waitForSelector('.sr-lobby');
  ok((await b.page.evaluate(() => location.hash)) === `#/silkroad/${code}`, 'kod bilan qoʻshilish: xona sahifasi ochildi');

  // ---- QR havolasi: kirmagan foydalanuvchi -> kirish -> shu xonaga qaytish
  const c = await Seat.open(browser, null, W);
  await c.page.goto(a.joinUrl);
  await c.page.waitForSelector('input[name="login"]');
  ok((await c.page.evaluate(() => location.hash)).includes('login'), 'QR havola: kirmagan foydalanuvchi kirish sahifasiga yoʻnaltirildi');
  await c.page.fill('input[name="login"]', 'charos');
  await c.page.fill('input[name="password"]', '1234');
  await c.page.click('form.auth-card button[type="submit"]');
  await c.page.waitForSelector('.sr-lobby', { timeout: 25000 });
  c.login = 'charos';
  ok((await c.page.evaluate(() => location.hash)) === `#/silkroad/${code}`, 'QR havola: kirgach shu xonaga qaytildi');
  const seats = [a, b, c];
  await a.waitFor(() => a.s && a.s.seats.length === 3, '3 ta oʻrin band');
  ok(await a.page.locator('.sr-seat:not(.empty)').count() === 3, 'kutish xonasida 3 oʻyinchi koʻrinadi');
  ok(await b.page.locator('button:has-text("Oʻyinni boshlash")').isHidden(), 'faqat egada «boshlash» tugmasi bor');
  await noJunk(a.page, 'kutish xonasi');
  await a.shot('main3-lobby-360');

  // ---- sozlama: 4 raund (sinov uchun qisqa oʻyin), server qiymatni hammaga yuboradi
  await a.page.evaluate(() => window.__ws.filter((s) => s.readyState === 1 && s.url.includes('/ws/silkroad')).pop().send(JSON.stringify({ t: 'settings', d: { rounds: 4 } })));
  await b.waitFor(() => b.s.settings.rounds === 4, 'sozlama hammaga yetdi');
  await a.waitFor(async () => (await a.page.locator('select.sr-select').first().inputValue()) === '4', 'ega shaklida 4 raund');
  ok(true, 'sozlama (4 raund) hammaning kutish xonasida yangilandi');

  await startAndWait(a, seats);
  await noJunk(a.page, 'oʻyin boshi');
  const turnSeat = a.g.turn;
  const active = seats.find((s) => s.seatNo === turnSeat);
  const others = seats.filter((s) => s !== active);
  await active.waitFor(async () => (await active.view()).sheet === 'question', 'faol oʻyinchida savol varagʻi');
  ok(await active.page.locator('.sr-sheet[data-phase="question"] .sr-opt').count() === 4, 'faol oʻyinchi 4 ta javob variantini koʻradi');
  ok(await active.page.locator('.sr-bar .sr-big').count() === 0, 'javobdan oldin «zar tashlash» tugmasi yoʻq');
  for (const o of others) {
    await o.waitFor(async () => (await o.page.locator('.sr-ctx.q .sr-ctx-text').count()) === 1, `${o.login}: savol matni koʻrinadi`);
    ok(await o.page.locator('.sr-sheet').count() === 0 && await o.page.locator('.sr-opt').count() === 0, `${o.login}: boshqalar variant tugmalarini koʻrmaydi (faqat oʻqish)`);
  }
  await tapTargets(active.page, '.sr-sheet', 'savol varagʻi (360)');
  await noOverflow(active.page, 'savol varagʻi (360)');
  await active.shot('main3-question-360');
  await others[0].shot('main3-board-360');

  // ---- ssenariy: har bir yurish uchun niyat (kimning navbati boʻlishidan qatʻi nazar)
  const plan = {
    0: { to: 5, buy: true },                                              // Urganch sotib oladi
    1: { ok: false },                                                     // xato javob -> zar tashlanmaydi
    2: { to: 5, rent: 'challenge', rentOk: true },                        // ijara: qiyinchilik, toʻgʻri -> yarmi
    3: { to: 11, buy: true, upgrade: true },                              // bekat sotib oladi, Urganchni yaxshilaydi (savol bilan)
    4: { to: 5, rent: 'challenge', rentOk: false },                       // ijara: qiyinchilik, xato -> toʻliq ijara
    5: { to: 13, buy: true },                                             // Samarqand
    6: { to: 15, buy: true },
    7: { to: 8, buy: false },
    8: { to: 21 },                                                        // «Zindonga!» -> zindon
    11: { to: null },                                                     // zindondan toʻgʻri javob bilan chiqadi, keyin zar tashlaydi
  };
  const base = autoPolicy(7, 0.8);
  const seen = { rent: [], jailQ: null, offers: [] };
  const entry = (no) => plan[no] || {};
  const policy = {
    answer: (seat, no, purpose) => {
      const p = entry(no);
      if (purpose === 'rent') return p.rentOk !== undefined ? p.rentOk : true;
      if (purpose === 'upgrade') return true;
      return p.ok !== undefined ? p.ok : (no < 12 ? true : base.answer());
    },
    buy: (seat, no) => (entry(no).buy !== undefined ? entry(no).buy : base.buy(seat)),
    rent: (seat, no) => entry(no).rent || base.rent(),
    upgrade: (seat, no) => (entry(no).upgrade !== undefined ? entry(no).upgrade : false),
    dice: (seat, no) => {
      const p = entry(no);
      if (!p.to && p.to !== 0) return null;
      const from = seat.g.players[seat.g.you].pos;
      return diceFor(STEPS(from, p.to));
    },
    onRent: (seat) => { seen.rent.push({ ...seat.g.ctx.rent, who: seat.seatNo }); },
    onBuy: (seat) => { seen.offers.push({ ...seat.g.ctx.offer, who: seat.seatNo }); },
    onQuestion: async (seat, no, q) => {
      if (q.purpose === 'jail' && !seen.jailQ) {
        seen.jailQ = { seat: seat.seatNo, no };
        await seat.shot('main3-jail-question-360');
      }
    },
  };
  const driver = new Driver(seats, policy, a);
  // shaxsiy bosqichlar: tegishli lahzada skrinshot va tekshiruvlar
  let shotBuy = false;
  let shotRent = false;
  const origOnBuy = policy.onBuy;
  policy.onBuy = async (seat, no) => {
    await origOnBuy(seat, no);
    if (!shotBuy) {
      shotBuy = true;
      await seat.shot('main3-buy-360');
      await tapTargets(seat.page, '.sr-sheet', 'sotib olish oynasi (360)');
      await noOverflow(seat.page, 'sotib olish oynasi (360)');
    }
  };
  const origOnRent = policy.onRent;
  policy.onRent = async (seat, no) => {
    await origOnRent(seat, no);
    if (!shotRent) {
      shotRent = true;
      await seat.shot('main3-rent-360');
    }
  };
  await driver.run(() => seats.some((s) => s.g && s.g.phase === 'over'), 420000);
  for (const s of seats) await s.waitFor(async () => (await s.view()).screen === 'over', `${s.login}: yakuniy hisobot`);

  // ---- hodisalar boʻyicha qoidalarni tekshirish (barcha oʻyinchilar bir xil hodisalarni oladi)
  const E = a.events;
  const order = kind(E, 'turn').map((e) => e.p);
  const [p1, p2, p3] = order;
  ok(new Set([p1, p2, p3]).size === 3, `navbat tartibi: ${order.slice(0, 3).join(',')}`);
  const bought5 = kind(E, 'bought').find((e) => e.tile === 5);
  ok(bought5 && bought5.p === p1, 'Urganch sotib olindi (1-yurish egasi)');
  const turnIdx = E.map((e, i) => (e.e === 'turn' ? i : -1)).filter((i) => i >= 0);
  const t1 = E.slice(turnIdx[1], turnIdx[2]);
  ok(kind(t1, 'answer').some((e) => e.ok === false) && kind(t1, 'roll').length === 0, 'xato javob: zar tashlanmadi, navbat oʻtdi');
  const t2 = E.slice(turnIdx[2], turnIdx[3]);
  const rentHalf = kind(t2, 'rent').find((e) => e.tile === 5);
  ok(rentHalf && rentHalf.half === true && rentHalf.p === p3 && rentHalf.to === p1, 'ijara qiyinchiligi: toʻgʻri javob -> ijara yarmi');
  const seenHalf = seen.rent[0];
  ok(seenHalf.half < seenHalf.amount && rentHalf.n === seenHalf.half, `yarim ijara: ${rentHalf.n} (toʻliq ${seenHalf.amount})`);
  ok(kind(E.slice(turnIdx[3], turnIdx[4]), 'upgraded').some((e) => e.tile === 5 && e.p === p1 && !e.free), 'yaxshilash: faqat savolga toʻgʻri javobdan keyin (Urganch)');
  const t4 = E.slice(turnIdx[4], turnIdx[5]);
  const rentFull = kind(t4, 'rent').find((e) => e.tile === 5);
  ok(rentFull && rentFull.half === false && rentFull.n === seen.rent[1].amount && rentFull.n > seenHalf.amount, `xato javob: toʻliq ijara (${rentFull && rentFull.n}), qoʻshimcha jarima yoʻq`);
  ok(kind(E, 'jail').some((e) => e.p === p3), 'Zindonga! katagi: oʻyinchi zindonga tushdi');
  const lastTurn = E.slice(turnIdx[turnIdx.length - 1]);
  const finalSeq = E.filter((e) => ['freed', 'roll', 'over'].includes(e.e)).map((e) => e.e);
  ok(finalSeq.indexOf('freed') >= 0 && finalSeq.indexOf('freed') < finalSeq.lastIndexOf('roll'), 'zindondan toʻgʻri javob bilan chiqdi va shu navbatda zar tashladi');
  ok(seen.jailQ && seen.jailQ.seat === p3, 'zindon savoli: faqat zindondagi oʻyinchida');
  void lastTurn;

  // ---- oxirgi hisobot (har bir oynada)
  for (const s of seats) {
    await noJunk(s.page, `hisobot (${s.login})`);
    await noOverflow(s.page, `hisobot (${s.login}) 360`);
    ok(await s.page.locator('.sr-stand-row').count() === 3, `${s.login}: yakuniy tartib 3 qator`);
    const dd = await s.page.locator('.sr-stats dd').allTextContents();
    const mine = s.seatNo;
    const answers = kind(E, 'answer').filter((e) => e.p === mine);
    const good = answers.filter((e) => e.ok).length;
    const bad = answers.length - good;
    ok(Number(dd[0]) === good && Number(dd[1]) === bad, `${s.login}: hisobotdagi toʻgʻri/xato (${dd[0]}/${dd[1]}) hodisalarga mos (${good}/${bad})`);
    const missed = await s.page.locator('.sr-missed li').count();
    const missedEvents = answers.filter((e) => !e.ok).length;
    ok(missed <= missedEvents, `${s.login}: xato savollar roʻyxati (${missed}) faqat oʻzining xatolari`);
    if (missed) {
      const txt = await s.page.locator('.sr-missed li').first().innerText();
      ok(/Toʻgʻri javob/.test(txt) && /variant/.test(txt), `${s.login}: xato savolda toʻgʻri javob koʻrsatilgan`);
    }
  }
  const loser = seats.find((s) => s.seatNo === p2);
  ok(await loser.page.locator('.sr-missed li').count() >= 1, 'xato qilgan oʻyinchining hisobotida savol bor');
  await tapTargets(a.page, '.sr-report', 'hisobot (360)');
  await loser.shot('main3-report-360');

  // ---- tarix (saqlangan: faqat sonlar va savol identifikatorlari)
  for (const s of seats) {
    const h = await X.apiAs(await X.cookieOf(s.login), 'GET', '/api/silkroad/history');
    const g = h.data.games.find((x) => x.code === code);
    ok(!!g && g.results.length === 3, `${s.login}: oʻyin tarixida saqlangan`);
    const me = g.results.find((r) => r.login === s.login);
    ok(me && typeof me.missed === 'number', `${s.login}: tarixda xato savollar soni bor (${me && me.missed}), matn yoʻq`);
  }
  ok(!JSON.stringify((await X.apiAs(await X.cookieOf('alisher'), 'GET', '/api/silkroad/history')).data).includes('Sinov savoli'), 'tarixda savol matni saqlanmagan (faqat sonlar)');
  for (const s of seats) await s.ctx.close();
}

// ==================================================================== qolgan stsenariylar (keyingi bosqichlarda)
// ==================================================================== 2. qoidalar: bekat ijarasi, maslahat, rahm, zindon
async function rules(X) {
  const { ok, Driver, diceFor, STEPS, noJunk, noOverflow, tapTargets, startAndWait, createRoom, RIGHT } = X;
  console.log('\n[2] Qoidalar: bekat ijarasi, maslahat, rahm, zindon (375 × 740)');
  const code = await createRoom('dilnoza', { players: 2, rounds: 0 });
  const seats = await openRoom(X, code, ['dilnoza', 'eldor'], 375);
  const [a, b] = seats;
  await startAndWait(a, seats);
  const init = a.g.players.map((p) => p.coins);
  const P = seats.find((s) => s.seatNo === a.g.turn);          // birinchi yuruvchi
  const Q = seats.find((s) => s !== P);
  const p = P.seatNo;
  const q = Q.seatNo;

  // har bir yurish uchun niyat: no — navbat raqami (juft — P, toq — Q)
  const plan = {
    0: { ok: true, to: 4, buy: true },                         // P: bekat (Rabot Malik) sotib oladi
    1: { ok: true, to: 4, rent: 'pay' },                       // Q: shu bekatga tushadi, ijara 20
    2: { ok: true, to: 11, buy: true, hint: true },            // P: maslahat ishlatadi (50/50), ikkinchi bekat
    3: { ok: true, to: 11, rent: 'pay' },                      // Q: ikki bekat -> ijara 40
    4: { ok: true, to: 21, noHint: true },                     // P: «Zindonga!»
    5: { ok: false },                                          // Q: xato
    6: { ok: false, jail: 1 },                                 // P zindonda: 1-urinish xato
    7: { ok: false },                                          // Q: xato (ketma-ket 2 ta)
    8: { ok: true, to: 19, buy: false, jail: 2 },              // P zindonda: toʻgʻri -> ozod va darhol zar
    9: { ok: true, to: 14, mercy: true },                      // Q: rahm (50/50) savoli
    10: { ok: true, to: 21 },                                  // P: yana zindonga
    11: { ok: false }, 13: { ok: false }, 15: { ok: false },   // Q xato (15 — yana rahm)
    12: { ok: false, jail: 1 }, 14: { ok: false, jail: 2 },    // P zindonda
    16: { ok: false, jail: 3 },                                // P zindonda: 3-xato -> oʻquv lahzasi va ozod
  };
  const entry = (no) => plan[no] || {};
  const jailQs = [];
  const seen = { rent: [], offers: [], plain: [], jailShot: false };
  let done = false;
  const policy = {
    answer: (seat, no) => (entry(no).ok !== undefined ? entry(no).ok : false),
    buy: (seat, no) => !!entry(no).buy,
    rent: (seat, no) => entry(no).rent || 'pay',
    upgrade: () => false,
    dice: (seat, no) => {
      const e = entry(no);
      if (e.to === undefined) return null;
      return diceFor(STEPS(seat.g.players[seat.g.you].pos, e.to));
    },
    onRent: async (seat, no) => {
      seen.rent.push({ ...seat.g.ctx.rent, no });
      if (no === 1) await seat.shot('rules-station-rent-375');
    },
    onBuy: (seat, no) => { seen.offers.push({ ...seat.g.ctx.offer, no }); },
    onQuestion: async (seat, no, qn) => {
      const e = entry(no);
      if (e.jail) {
        ok(qn.purpose === 'jail', `${no}-yurish: zindon savoli (urinish ${e.jail}/3)`);
        const line = await seat.page.locator('.sr-sheet .sr-q-hint').first().innerText();
        ok(line.includes(`${e.jail}/3`), `zindon savoli: urinish hisoblagichi «${line.slice(-12)}»`);
        jailQs.push({ no, n: qn.n, attempt: e.jail });
        if (!seen.jailShot) {
          seen.jailShot = true;
          ok(await Q.page.locator('.sr-chip.jailed').count() === 1, 'boshqalar zindondagi oʻyinchini koʻradi (chip belgisi)');
          await tapTargets(seat.page, '.sr-sheet', 'zindon savoli (375)');
          await noOverflow(seat.page, 'zindon savoli (375)');
          await seat.shot('rules-jail-375');
        }
      } else {
        seen.plain.push(qn.purpose);
      }
      if (e.hint) {
        const btn = seat.page.locator('.sr-hint-btn');
        ok(await btn.isEnabled(), 'maslahat tugmasi yoqilgan (oʻyinda 1 ta)');
        await btn.click();
        await seat.waitFor(async () => (await seat.question()).opts.filter((o) => o.gone).length === 2, 'maslahat: 2 ta notoʻgʻri variant olib tashlandi');
        ok(await seat.page.locator('.sr-sheet .sr-note').count() === 1, 'maslahat ishlatildi: izoh koʻrinadi');
        ok(await btn.isDisabled(), 'maslahat ishlatilgach tugma oʻchadi');
      }
      if (e.noHint) ok(await seat.page.locator('.sr-hint-btn').isDisabled(), 'oʻyinda faqat bitta maslahat: ikkinchisi yoʻq');
      if (e.mercy) {
        const gone = qn.opts.filter((o) => o.gone).length;
        ok(gone === 2, `rahm: 2 ta xato ketma-ket boʻlgach savol 50/50 (${gone} ta variant olib tashlangan)`);
        ok((await seat.page.locator('.sr-sheet .sr-note').innerText()).includes('Rahm'), 'rahm izohi koʻrinadi');
      }
    },
    onReveal: async (seat, no) => {
      if (entry(no).jail === 3) {
        const items = await seat.page.locator('.sr-study-box li').count();
        ok(items === 3, `zindon: 3 ta xato urinishdan keyin oʻquv lahzasi — ${items} ta toʻgʻri javob koʻrsatildi`);
        const texts = await seat.page.locator('.sr-study-box li').allInnerTexts();
        for (const [i, j] of jailQs.filter((x) => x.attempt >= 1).slice(-3).entries()) {
          ok(texts[i].includes(`savoli ${j.n}:`) && texts[i].includes(RIGHT(j.n)), `oʻquv lahzasi: ${i + 1}-savol (${j.n}) va toʻgʻri javobi «${RIGHT(j.n)}»`);
        }
        await tapTargets(seat.page, '.sr-sheet', 'oʻquv lahzasi (375)');
        await noOverflow(seat.page, 'oʻquv lahzasi (375)');
        await seat.shot('rules-study-375');
        done = true;
      }
    },
  };
  const driver = new Driver(seats, policy, a);
  await driver.run(() => done, 240000);
  await X.sleep(500);
  const E = a.events;

  ok(seen.plain.length > 5 && seen.plain.every((x) => x === 'turn'), `zindonda boʻlmagan oʻyinchining hamma savoli «navbat» savoli (${seen.plain.length} ta)`);
  // ---- bekatlar: sotib olish va ijara (egalik soniga qarab oshadi)
  const bought = kind(E, 'bought');
  ok(bought.length === 2 && bought.every((e) => e.p === p && e.n === 120) && bought[0].tile === 4 && bought[1].tile === 11, 'ikkita bekat sotib olindi (har biri 120)');
  const rents = kind(E, 'rent');
  ok(rents.length === 2 && rents[0].n === 20 && rents[1].n === 40 && rents.every((e) => e.p === q && e.to === p), `bekat ijarasi egalik soniga qarab: ${rents.map((e) => e.n).join(' → ')} (20 → 40)`);
  ok(seen.rent[0].no === 1 && seen.rent[0].amount === 20 && seen.rent[1].amount === 40, 'ijara oynasida koʻrsatilgan summa serverdagi bilan bir xil');

  // ---- zindon: kirish, xato urinishlar zar bermaydi, toʻgʻri javob -> ozod + darhol zar
  ok(kind(E, 'jail').length === 2 && kind(E, 'jail').every((e) => e.p === p), 'zindonga ikki marta tushdi');
  const t6 = turnEvents(E, 6);
  ok(kind(t6, 'answer').some((e) => e.p === p && e.ok === false && e.purpose === 'jail') && !kind(t6, 'roll').length && !kind(t6, 'freed').length, 'zindonda xato javob: zar yoʻq, ozod emas');
  const t8 = turnEvents(E, 8);
  const order8 = t8.filter((e) => ['answer', 'freed', 'roll'].includes(e.e)).map((e) => e.e);
  ok(order8.join(',') === 'answer,freed,roll', `zindonda toʻgʻri javob: ozod boʻldi va shu navbatda zar tashladi (${order8.join(' → ')})`);
  const roll8 = kind(t8, 'roll')[0];
  ok(roll8.from === 7 && roll8.to === 19, `zindondan chiqib yurish: ${roll8.from} → ${roll8.to}`);
  // 3 ta xato: oʻquv lahzasi va avtomatik ozod (jarimasiz)
  const t16 = turnEvents(E, 16);
  ok(kind(t16, 'released').length === 1 && !kind(t16, 'roll').length, 'uch marta xato: avtomatik ozod, zar tashlanmaydi');
  ok(!E.some((e) => e.e === 'coins' && e.why === 'fine'), 'zindondan oʻquv yoʻli bilan chiqishda jarima olinmaydi');
  const me = a.g.players[p];
  ok(me.jail === false && me.pos === 7, 'ozod boʻlgan oʻyinchi zindon katagida (jail=false)');
  // maslahat bir marta, rahm: ikki xatodan keyin
  ok(kind(E, 'hint').length === 1 && kind(E, 'hint')[0].p === p, 'maslahat hodisasi bitta (P)');
  ok(kind(E, 'ask').some((e) => e.p === q && e.mercy), 'serverda rahm belgisi: Q ning 3-savoli');
  ok(a.g.players[q].streak === 0 && a.g.players[q].wrong >= 5, 'xato javoblar boʻyicha hisob (Q)');

  // ---- tanga hisobi (boshlangʻich + hodisalar = holat), har ikki oynada bir xil
  ledger(X, a, init, 'Birinchi oyna');
  ledger(X, b, init, 'Ikkinchi oyna');
  await noJunk(a.page, 'qoidalar stsenariysi');
  await leaveAll(X, seats);
  await closeAll(seats);
}

// ==================================================================== 3. bankrotlik va yutuq
async function bankrupt(X) {
  const { ok, Driver, diceFor, STEPS, noJunk, noOverflow, tapTargets, startAndWait, createRoom } = X;
  console.log('\n[3] Bankrotlik va yutuq (2 oʻyinchi, 50 tanga, telefon 360)');
  const code = await createRoom('farhod', { players: 2, rounds: 0, coins: 50 });
  const seats = await openRoom(X, code, ['farhod', 'talaba'], 360);
  const [a, b] = seats;
  await startAndWait(a, seats);
  const init = a.g.players.map((p) => p.coins);
  const V = seats.find((s) => s.seatNo === a.g.turn);        // «qurbon»: birinchi yuruvchi tangasi yetmaydigan kataklarga tushadi
  const W = seats.find((s) => s !== V);
  ok(init[V.seatNo] === 50 && init[W.seatNo] === 75, `boshlangʻich tanga: ${init.join('/')} (50 + oʻrin qoʻshimchasi 25)`);
  const route = { 0: 8, 2: 20, 4: 26 };                      // 8 (shahar 110), 20 (shahar 220), 26 (soliq 150): tanga yetmaydi
  const policy = {
    answer: (seat) => seat === V,                            // V hamisha toʻgʻri javob beradi (zar tashlaydi), W — xato (yurmaydi)
    buy: () => false, rent: () => 'pay', upgrade: () => false,
    dice: (seat, no) => (route[no] === undefined ? null : diceFor(STEPS(seat.g.players[seat.g.you].pos, route[no]))),
    onBuy: () => { throw new Error('FAIL: tangasi yetmagan oʻyinchiga sotib olish taklif qilindi'); },
  };
  const driver = new Driver(seats, policy, a);
  await driver.run(() => seats.some((s) => s.g && s.g.phase === 'over'), 120000);
  for (const s of seats) await s.waitFor(async () => (await s.view()).screen === 'over', `${s.login}: yakuniy hisobot`);
  const E = a.events;
  const v = V.seatNo;
  const w = W.seatNo;
  ok(kind(E, 'broke').length === 2 && kind(E, 'broke').every((e) => e.p === v) && !kind(E, 'bought').length, 'tangasi yetmagan shaharlar: sotib olish taklifi yoʻq («broke»), 2 marta');
  const tax = kind(E, 'tax')[0];
  ok(tax && tax.p === v && tax.n === 150, 'soliq katagi (150): qurbon tushdi');
  const out = kind(E, 'out');
  ok(out.length === 1 && out[0].p === v && out[0].how === 'bankrupt', 'bankrotlik: tanga yetmadi -> oʻyindan chiqdi');
  const paid = E.filter((e) => e.e === 'coins' && e.p === v && e.why === 'tax').reduce((s, e) => s + e.n, 0);
  ok(paid < 0 && -paid < 150, `soliqqa faqat bor tanga toʻlandi (${-paid} < 150), qarz qolmadi`);
  const over = kind(E, 'over')[0];
  ok(over && over.reason === 'last' && over.winner === w, 'oxirgi qolgan oʻyinchi gʻolib (sabab: last)');
  ok(a.g.players[v].coins === 0 && a.g.players[v].alive === false, 'bankrot oʻyinchining tangasi 0, oʻyinda emas');
  ok(a.g.players[w].coins === init[w] && a.g.players[w].alive, 'gʻolibning tangasi oʻzgarmagan (xato javoblar tanga olmaydi)');
  ledger(X, a, init, 'Bankrotlik');
  ledger(X, b, init, 'Bankrotlik (ikkinchi oyna)');

  for (const s of seats) {
    await noJunk(s.page, `bankrot hisobot (${s.login})`);
    await noOverflow(s.page, `bankrot hisobot (${s.login}) 360`);
    const rows = await s.page.locator('.sr-stand-row').allInnerTexts();
    ok(rows.length === 2 && rows[0].includes(W.login) && rows[1].includes(V.login), `${s.login}: tartib — gʻolib birinchi (${W.login}), bankrot ikkinchi`);
    ok(await s.page.locator('.sr-stand-row.out .sr-tag.bad').innerText() === 'bankrot', `${s.login}: bankrot belgisi`);
    ok((await s.page.locator('.sr-winner').innerText()).includes(W.login), `${s.login}: gʻolib nomi chiqdi`);
  }
  await tapTargets(V.page, '.sr-report', 'bankrot hisobot (360)');
  await V.shot('bankrupt-report-loser-360');
  await W.shot('bankrupt-report-winner-360');
  // tarix: bankrotlik belgisi saqlanadi
  const h = await X.apiAs(await X.cookieOf(V.login), 'GET', '/api/silkroad/history');
  const g = h.data.games.find((x) => x.code === code);
  const rv = g.results.find((r) => r.login === V.login);
  const rw = g.results.find((r) => r.login === W.login);
  ok(g.reason === 'last' && rv.how === 'bankrupt' && rv.place === 2 && rw.place === 1 && !rw.how, 'tarixda: gʻolib 1-oʻrin, bankrot 2-oʻrin va «bankrupt» belgisi');
  await closeAll(seats);
}
// ==================================================================== 4. qayta ulanish
/**
 * Navbat raqami stopAt ga yetmaguncha oʻynaydi (stopAt-navbatda hech narsa bosmaydi); `until` bajarilganda qaytadi.
 * Chegara Driver.step ichida, oynadagi (DOM) raund/navbatga qarab tekshiriladi: tarmoq kadri DOM dan kechiksa ham
 * stopAt-navbatning savoliga javob berib yuborilmaydi (shunda `until` oynasi oʻtib ketib, sinov toʻxtab qolardi).
 */
async function playTo(X, seats, policy, stopAt, until, host, timeout = 120000) {
  const driver = new X.Driver(seats, policy, host);
  driver.stopAt = stopAt;
  await driver.run(until, timeout);
  return driver;
}

async function reconnect(X) {
  const { ok, diceFor, STEPS, startAndWait, createRoom, sleep, browser, Seat, noJunk, noOverflow } = X;
  console.log('\n[4] Qayta ulanish: sahifani yangilash (savol, zar, qaror, natija, zindon), eng yangi ulanish yutadi, server qayta ishga tushishi, AFK (390 × 740)');
  // savol vaqti 40 s: «S2 ning savoli ochiq» paytida ikkinchi oyna ochiladi, skrinshot olinadi — sekin CI da 20 s yetmay qolishi mumkin
  const code = await createRoom('charos', { players: 3, rounds: 0, q_secs: 40 });
  const seats = await openRoom(X, code, ['charos', 'alisher', 'bobur'], 390);
  const host = seats[0];
  await startAndWait(host, seats);
  const bySeat = (n) => seats.find((s) => s.seatNo === n);
  const [S0, S1, S2] = [bySeat(0), bySeat(1), bySeat(2)];
  const init = S0.g.players.map((p) => p.coins);
  const rr = { question: false, roll: false, buy: false, reveal: false, jail: false };

  /** Sahifani yangilaydi: oʻsha oʻrin, oʻsha holat, taymer yangilanmagan, boshqalarga yangi hodisa yuborilmagan. */
  async function reloadSame(seat, label, wantView) {
    await seat.waitFor(() => seats.every((x) => x.seq === seat.seq), `${label}: hamma oyna bir xil qadamga yetdi`, 10000);   // kechikkan kadrlar poygasi (sinov oynalari mustaqil)
    await sleep(120);
    const before = JSON.parse(JSON.stringify({ g: seat.g, end: seat.s.end, no: seat.seatNo }));
    const others = seats.filter((x) => x !== seat).map((x) => x.seq);
    seat.s = null;
    await seat.page.reload();
    await seat.waitFor(() => seat.s && seat.s.game, `${label}: holat qayta keldi`);
    await seat.waitFor(async () => wantView(await seat.view()), `${label}: oʻsha ekran qayta chiqdi`);
    ok(seat.seatNo === before.no, `${label}: oʻsha oʻrin (${seat.seatNo})`);
    ok(seat.g.step === before.g.step && seat.g.phase === before.g.phase && seat.g.turn === before.g.turn, `${label}: holat oʻzgarmagan (qadam ${seat.g.step}, ${seat.g.phase})`);
    ok(Math.abs(seat.s.end - before.end) < 80, `${label}: taymer qaytadan boshlanmagan (bosqich tugashi bir xil)`);
    ok(seats.filter((x) => x !== seat).every((x, i) => x.seq === others[i]), `${label}: boshqalarga yangi hodisa yuborilmagan, ularning oʻyini toʻxtamagan`);
    return before;
  }

  // ---- A: har xil bosqichda sahifani yangilash (Driver amallar orasida)
  const plan = {
    0: { ok: true, to: 8, buy: true }, 1: { ok: true, to: 12, buy: true }, 2: { ok: true, to: 4, buy: true },
    3: { ok: false }, 4: { ok: true, to: 21 }, 5: { ok: false }, 6: { ok: false },
    7: { ok: true, to: 14 },
  };
  const entry = (no) => plan[no] || {};
  const policy = {
    answer: (seat, no) => (entry(no).ok !== undefined ? entry(no).ok : false),
    buy: (seat, no) => !!entry(no).buy, rent: () => 'pay', upgrade: () => false,
    dice: (seat, no) => (entry(no).to === undefined ? null : diceFor(STEPS(seat.g.players[seat.g.you].pos, entry(no).to))),
    onQuestion: async (seat, no, q) => {
      if (no === 0 && !rr.question) {
        rr.question = true;
        const b = await reloadSame(seat, 'savol paytida yangilash', (v) => v.sheet === 'question');
        const q2 = await seat.question();
        ok(q2.n === q.n && JSON.stringify(q2.opts.map((o) => o.text)) === JSON.stringify(q.opts.map((o) => o.text)), `savol paytida: oʻsha savol (${q2.n}) va variantlar tartibi`);
        ok(b.g.q.text === seat.g.q.text, 'savol matni serverdagi bilan bir xil');
      }
      if (no === 7 && q.purpose === 'jail' && !rr.jail) {
        rr.jail = true;
        await reloadSame(seat, 'zindonda yangilash', (v) => v.sheet === 'question' && v.purpose === 'jail');
        const q2 = await seat.question();
        ok(q2.n === q.n && q2.purpose === 'jail', `zindon savoli yangilangandan keyin ham oʻsha (${q2.n})`);
        ok(seat.g.players[seat.seatNo].jail === true && seat.g.players[seat.seatNo].pos === 7, 'zindon holati saqlangan');
      }
    },
    onRoll: async (seat, no) => {
      if (no === 0 && !rr.roll) {
        rr.roll = true;
        await reloadSame(seat, 'zar tashlashdan oldin yangilash', (v) => v.roll && !v.sheet);
        ok(!seat.g.ctx.dice && seat.g.ctx.can_roll === true, 'zar hali tashlanmagan, tashlash huquqi saqlangan (server holatida zar yoʻq)');
      }
    },
    onBuy: async (seat, no) => {
      if (no === 0 && !rr.buy) {
        rr.buy = true;
        const offer = JSON.stringify(seat.g.ctx.offer);
        await reloadSame(seat, 'sotib olish qarori paytida yangilash', (v) => v.sheet === 'buy');
        ok(JSON.stringify(seat.g.ctx.offer) === offer, `taklif oʻsha: ${offer}`);
      }
    },
    onReveal: async (seat, no) => {
      if (no === 3 && !rr.reveal) {
        rr.reveal = true;
        const b = await reloadSame(seat, 'xato javob natijasi paytida yangilash', (v) => v.sheet === 'reveal');
        ok(JSON.stringify(seat.g.reveal) === JSON.stringify(b.g.reveal), 'natija varagʻi (toʻgʻri javob bilan) oʻsha');
      }
    },
  };
  await playTo(X, seats, policy, 8, () => S0.g.round === 3 && S0.g.turn === S2.seatNo && S0.g.phase === 'question', host);
  await sleep(400);
  ok(Object.values(rr).every(Boolean), 'sahifa yangilash 5 bosqichda tekshirildi (savol, zar, sotib olish, natija, zindon)');
  ok(kind(S0.events, 'freed').length === 1 && kind(S0.events, 'roll').filter((e) => e.p === S1.seatNo).length === 3, 'zindondan yangilashdan keyin ham toʻgʻri javob -> ozod -> zar (S1 ning 3-zari)');
  ok(S0.g.turn === S2.seatNo && S0.g.phase === 'question' && S0.g.q.purpose === 'turn', 'navbat S2 ga oʻtdi: savol ochiq');

  // ---- B: eng yangi ulanish gʻolib (S2 ning savoli ochiq paytida ikkinchi oyna)
  const q8 = await S2.question();
  const S2b = await Seat.open(browser, S2.login, 390, `/silkroad/${code}`);
  await S2b.waitFor(async () => (await S2b.view()).sheet === 'question', 'yangi oyna: savol varagʻi');
  const q8b = await S2b.question();
  ok(q8b.n === q8.n && JSON.stringify(q8b.opts) === JSON.stringify(q8.opts), `yangi oyna: oʻsha savol (${q8b.n}), oʻsha oʻrin (${S2b.seatNo})`);
  ok(S2b.seatNo === S2.seatNo, 'yangi oyna: oʻsha oʻrin');
  await S2.waitFor(async () => (await S2.page.evaluate(() => document.body.innerText)).includes('Xona boshqa oynada ochildi'), 'eski oyna: «boshqa oynada ochildi» paneli');
  ok(await S2.page.locator('.sr-opt').count() === 0, 'eski oynada javob tugmalari yoʻq (eskirgan ulanish amal bajara olmaydi)');
  ok((await S0.view()).screen === 'game' && (await S1.view()).screen === 'game', 'boshqa oʻyinchilar oynasi taʼsirlanmagan');
  await noJunk(S2.page, 'almashtirilgan oyna');
  await S2.shot('reconnect-replaced-390');
  // eski oynada «Shu yerda davom etish» -> oʻsha oʻrin unga qaytadi, yangisi almashtiriladi
  await S2.page.click('button:has-text("Shu yerda davom etish")');
  await S2.waitFor(async () => (await S2.view()).sheet === 'question', 'eski oyna qaytadan savolni koʻrdi');
  await S2b.waitFor(async () => (await S2b.page.evaluate(() => document.body.innerText)).includes('Xona boshqa oynada ochildi'), 'yangi oyna almashtirildi (eng yangi ulanish gʻolib)');
  const seatsInfo = S0.s.seats.filter((x) => x.on).length;
  ok(seatsInfo === 3, 'serverda uchala oʻrin ham onlayn');
  const answersBefore = kind(S0.events, 'answer').length;
  await S2b.ctx.close();
  await S2.answer(false);                                       // xato: natija varagʻi (S2 ning 1-xatosi)
  await S2.waitFor(async () => (await S2.view()).sheet === 'reveal', 'S2 natijasi');
  await S0.waitFor(() => kind(S0.events, 'answer').length === answersBefore + 1, 'S2 javobi bir marta qabul qilindi');
  ok(kind(S0.events, 'answer').length === answersBefore + 1, 'ikki oyna boʻlsa ham bitta javob bitta marta hisoblandi');
  await S2.page.click('.sr-sheet[data-phase="reveal"] .btn.primary');
  await S0.waitFor(() => S0.g.turn === S0.seatNo && S0.g.phase === 'question' && S0.g.round === 4, 'S0 navbati (4-raund) boshlandi');
  await sleep(500);

  // ---- C: server qayta ishga tushishi — oʻyin shu navbat boshidan davom etadi (suratga olingan holat)
  const snap = seats.map((x) => JSON.stringify(x.g));
  const stepBefore = S0.g.step;
  for (const x of seats) x.s = null;
  await X.serverDown();
  await sleep(900);
  ok(await S0.page.locator('.sr-conn:not([hidden])').count() === 1, 'server toʻxtaganda «qayta ulanmoqda» belgisi koʻrinadi');
  await S0.shot('reconnect-offline-390');
  await X.serverUp();
  for (const x of seats) await x.waitFor(() => x.s && x.s.game, `${x.login}: server qayta ishga tushgach oʻzi qayta ulandi`, 45000);
  for (const x of seats) await x.waitFor(async () => (await x.view()).screen === 'game', `${x.login}: oʻyin ekrani qaytdi`);
  ok(seats.every((x, i) => JSON.stringify(x.g) === snap[i]), 'qayta ishga tushgach oʻyin holati (taxta, tanga, savol) toʻliq bir xil');
  ok(S0.g.step === stepBefore && S0.g.turn === S0.seatNo && S0.g.phase === 'question', `navbat boshidan davom etadi (qadam ${S0.g.step})`);
  await S0.waitFor(async () => (await S0.page.locator('.sr-conn:not([hidden])').count()) === 0, 'ulanish belgisi yoʻqoldi');
  ok(await S0.page.locator('.sr-sheet[data-phase="question"]').count() === 1, 'qayta ulangan oynada savol varagʻi chiqdi');

  // ---- D: AFK — S2 oynasi yopiladi: 6 soniyadan keyin «uzilgan», navbatlari oʻtkazib yuboriladi, 3 navbatdan keyin chiqariladi
  await S2.ctx.close();
  await S0.waitFor(() => S0.s.seats.find((x) => x.nick === S2.login && x.on === false), 'S2 oflayn');
  ok(await S0.page.locator('.sr-chip.off').count() === 1, 'oflayn oʻyinchi chipda belgilangan');
  await S0.waitFor(() => S0.s.seats.find((x) => x.nick === S2.login).away === true, 'S2 «away» (AFK_GRACE=6 s dan keyin)', 15000);
  const afk = new X.Driver([S0, S1], { answer: () => false, buy: () => false, rent: () => 'pay', upgrade: () => false, dice: () => null }, host);
  await afk.run(() => kind(S0.events, 'out').some((e) => e.p === S2.seatNo), 180000);
  const skips = kind(S0.events, 'skip').filter((e) => e.p === S2.seatNo);
  ok(skips.length >= 1, `uzilgan oʻyinchining navbati oʻtkazib yuborildi (${skips.length} marta), qolganlar kutib qolmadi`);
  const left = kind(S0.events, 'out').find((e) => e.p === S2.seatNo);
  ok(left.how === 'left', 'ketma-ket 3 navbat hech narsa qilmagan: oʻyindan chiqarildi («left»)');
  const gS2 = S0.g.players[S2.seatNo];
  ok(gS2.alive === false && gS2.coins === 0, 'chiqarilgan oʻyinchining tangalari 0');
  ok(S0.g.owner.every((o) => o !== S2.seatNo) && S0.g.owner[4] === null, 'chiqarilgan oʻyinchining mulki (bekat) bankka qaytdi');
  ok(S0.g.phase !== 'over' && S0.g.players.filter((p) => p.alive).length === 2, 'oʻyin qolgan ikki oʻyinchi bilan davom etmoqda');
  await S0.waitFor(async () => (await S0.page.locator('.sr-chip.out').count()) === 1, 'chiqarilgan oʻyinchi chipi');
  // qaytib kelgan oʻyinchi: oʻyin ekrani, lekin amal yoʻq
  const S2c = await Seat.open(browser, S2.login, 390, `/silkroad/${code}`);
  await S2c.waitFor(async () => (await S2c.view()).screen === 'game', 'qaytgan oʻyinchi oʻyin ekranini koʻrdi');
  await sleep(600);
  ok((await S2c.view()).sheet === null && S2c.g.players[S2c.seatNo].alive === false, 'chiqarilgan oʻyinchi qaytsa — amal qila olmaydi (varaq yoʻq)');
  await noJunk(S2c.page, 'chiqarilgan oʻyinchi oynasi');
  await noOverflow(S2c.page, 'chiqarilgan oʻyinchi oynasi (390)');
  ledger(X, S0, init, 'Qayta ulanish stsenariysi');
  // tugatish
  await leaveAll(X, [S0, S1]);
  await closeAll([S0, S1, S2c]);
}
// ==================================================================== 5. buzish urinishlari va bir vaqtdagi amallar
async function tamper(X) {
  const { ok, sleep, startAndWait, createRoom, browser, Seat, noJunk, RIGHT } = X;
  console.log('\n[5] Buzish urinishlari: navbatsiz/notoʻgʻri amallar, eskirgan seq, qalbaki maydonlar, bir vaqtdagi amallar, kuzatuvchi, tarmoq cheklovlari (390 × 740)');
  // savol vaqti 60 s: birinchi savol ochiq turib, 6 ta guruhda ~42 ta buzuq xabar yuboriladi (har guruhdan keyin 1,8 s tanaffus) — bu ~16 s, 20 s ga zoʻrgʻa sigʻardi
  const code = await createRoom('alisher', { players: 3, rounds: 0, q_secs: 60 });
  const seats = await openRoom(X, code, ['alisher', 'bobur', 'charos'], 390);
  const hostSeat = seats[0];
  await startAndWait(hostSeat, seats);
  const [A, B, C] = [0, 1, 2].map((n) => seats.find((s) => s.seatNo === n));
  await A.waitFor(async () => (await A.view()).sheet === 'question', 'faol oʻyinchida savol');
  const init = A.g.players.map((p) => p.coins);
  const act = (seat, a, extra = {}, over = {}) => ({ t: 'act', d: { v: 1, seq: seat.g.step, a, ...extra, ...over } });
  const stepsNow = () => seats.map((s) => s.g.step).join(',');

  /** Xabar rad etilishi kerak: serverdan `code` xatosi keladi, oʻyin holati oʻzgarmaydi. '' — hammasi joyida. */
  async function rejected(seat, msg, code2, label) {
    const n0 = seat.errs.length;
    const before = stepsNow();
    await wsSend(seat, msg);
    try {
      await seat.waitFor(() => seat.errs.length > n0, label, 4000);
    } catch {
      return `${label}: xato kelmadi (faza ${seat.g.phase}, qadam ${seat.g.step}, navbat ${seat.g.turn}, yuborilgan ${JSON.stringify(msg).slice(0, 90)})`;
    }
    const e = seat.errs[seat.errs.length - 1];
    await sleep(90);
    if (e.c !== code2) return `${label}: «${e.c}» (kutilgan «${code2}»)`;
    if (stepsNow() !== before) return `${label}: holat oʻzgardi`;
    return '';
  }
  /** Xabar jimgina eʼtiborsiz qoldiriladi (xato yoʻq), faqat joriy holat qayta yuboriladi. */
  async function ignored(seat, msg, label) {
    const n0 = seat.errs.length;
    const f0 = seat.frames.length;
    const ev0 = seat.events.length;
    const before = stepsNow();
    await wsSend(seat, msg);
    try {
      await seat.waitFor(() => seat.frames.length > f0, label, 4000);
    } catch {
      return `${label}: holat qayta yuborilmadi`;
    }
    await sleep(90);
    if (seat.errs.length !== n0) return `${label}: xato keldi (${seat.errs[seat.errs.length - 1].c})`;
    if (stepsNow() !== before || seat.events.length !== ev0) return `${label}: holat oʻzgardi`;
    return '';
  }
  async function group(title, jobs) {
    const bad = [];
    for (const job of jobs) {
      const r = await job();
      if (r) bad.push(r);
    }
    ok(bad.length === 0, `${title} (${jobs.length} ta urinish)${bad.length ? ` — ${bad.join('; ')}` : ''}`);
    await sleep(1800);                                                    // xabar toshqini chegarasiga (10 soniyada 40 ta) tushmaslik uchun
  }

  // ---- 1. navbati kelmagan oʻyinchi hech narsa qila olmaydi
  const offTurn = [['answer', { choice: 0 }], ['hint'], ['roll'], ['buy'], ['decline'], ['pay'], ['challenge'], ['upgrade', { tile: 5 }], ['end_turn'], ['continue']];
  await group('navbatsiz amallar rad etiladi («turn»)', [
    ...offTurn.map(([a, extra]) => () => rejected(B, act(B, a, extra), 'turn', `B:${a}`)),
    () => rejected(C, act(C, 'answer', { choice: 1 }), 'turn', 'C:answer'),
  ]);
  // ---- 2. faol oʻyinchi ham notoʻgʻri bosqichda amal qila olmaydi (savol -> zar/sotib olish/... yoʻq)
  await group('notoʻgʻri bosqichdagi amallar rad etiladi («phase»)', ['roll', 'buy', 'decline', 'pay', 'challenge', 'end_turn', 'continue']
    .map((a) => () => rejected(A, act(A, a), 'phase', `A:${a}`)));
  ok(kind(A.events, 'roll').length === 0, 'savolga javob bermay zar tashlab boʻlmadi (zar hodisasi yoʻq)');
  // ---- 3. notoʻgʻri variantlar
  await group('notoʻgʻri javob variantlari rad etiladi («choice»)', [99, -1, '1', null, 1.5, true, [0], {}, 4]
    .map((c) => () => rejected(A, act(A, 'answer', { choice: c }), 'choice', `choice=${JSON.stringify(c)}`)));
  // ---- 4. notoʻgʻri amal nomi va versiya
  await group('notoʻgʻri amal nomlari rad etiladi («bad»)', ['teleport', ['answer'], {}, 123, null, '__proto__', 'ANSWER']
    .map((a) => () => rejected(A, act(A, a), 'bad', `a=${JSON.stringify(a)}`)));
  await group('protokol versiyasi nomos amal rad etiladi («version»)', [
    () => rejected(A, act(A, 'answer', { choice: 0 }, { v: 2 }), 'version', 'v=2'),
    () => rejected(A, act(A, 'answer', { choice: 0 }, { v: '1' }), 'version', 'v="1"'),
    () => rejected(A, { t: 'act', d: { seq: A.g.step, a: 'answer', choice: 0 } }, 'version', 'v yoʻq'),
  ]);
  // ---- 5. eskirgan/notoʻgʻri seq jimgina eʼtiborsiz qoldiriladi, mijoz yangi holatni oladi
  await group('eskirgan yoki notoʻgʻri seq eʼtiborsiz qoldiriladi', [
    () => ignored(A, act(A, 'answer', { choice: 0 }, { seq: A.g.step - 1 }), 'seq-1'),
    () => ignored(A, act(A, 'answer', { choice: 0 }, { seq: A.g.step + 3 }), 'seq+3'),
    () => ignored(A, act(A, 'answer', { choice: 0 }, { seq: String(A.g.step) }), 'seq matn'),
    () => ignored(A, act(A, 'answer', { choice: 0 }, { seq: null }), 'seq null'),
    () => ignored(A, act(A, 'answer', { choice: 0 }, { seq: true }), 'seq true'),
  ]);
  ok(kind(A.events, 'answer').length === 0 && (await A.view()).sheet === 'question', 'hech bir buzuq xabar savolni sarflamadi: javob varagʻi ochiq');

  // ---- 6. qalbaki maydonlar + bir vaqtda bir xil amal (ikki marta A dan, bir marta B dan)
  const q = await A.question();
  const right = q.opts.findIndex((o) => o.text === RIGHT(q.n));
  const forged = { choice: right, seat: 2, player: 2, nick: 'bobur', room: 'ZZZZZZ', coins: 99999, owner: 5, correct: right, ok: true, id: 1, sys: true, type: 'timeout' };
  const step0 = A.g.step;
  await Promise.all([wsSend(A, act(A, 'answer', forged)), wsSend(A, act(A, 'answer', forged)), wsSend(B, act(B, 'answer', { choice: right }))]);
  await A.waitFor(() => A.g.step === step0 + 1, 'javob qabul qilindi');
  await sleep(500);
  const answers = kind(A.events, 'answer');
  ok(A.g.step === step0 + 1 && answers.length === 1, 'bir vaqtda 3 ta bir xil javob (2 tasi egasidan, 1 tasi boshqadan): faqat bittasi bajarildi');
  ok(answers[0].p === A.seatNo && answers[0].ok === true && answers[0].purpose === 'turn', 'amal ulanish egasining oʻrni uchun bajarildi — qalbaki «seat/player/sys/type» maydonlari eʼtiborsiz');
  ok(A.g.players.every((p) => p.coins < 3000) && A.g.owner.every((o) => o === null) && A.g.phase === 'roll', 'qalbaki «coins/owner» maydonlari taʼsir qilmadi');

  // ---- 7. «dev» faqat ega uchun; ega boʻlmagan oʻyinchining zari qabul qilinmaydi; bir vaqtdagi qoʻsh zar
  const NH = seats.find((x) => x !== hostSeat);                              // xona egasi boʻlmagan oʻyinchi (egasi istalgan oʻrinda boʻlishi mumkin)
  const devBad = await rejected(NH, { t: 'dev', d: { dice: [6, 6] } }, 'bad', 'ega boʻlmagan «dev»');
  ok(!devBad, `ega boʻlmagan oʻyinchi zarni belgilay olmaydi ${devBad}`);
  await wsSend(hostSeat, { t: 'dev', d: { dice: [2, 6] } });                // faqat sinov serveri, faqat ega
  await sleep(200);
  const step1 = A.g.step;
  await Promise.all([wsSend(A, act(A, 'roll')), wsSend(A, act(A, 'roll')), wsSend(B, act(B, 'roll'))]);
  await A.waitFor(() => A.g.step === step1 + 1, 'zar tashlandi');
  await sleep(500);
  const rolls = kind(A.events, 'roll');
  ok(rolls.length === 1 && rolls[0].dice.join('+') === '2+6' && rolls[0].to === 8, `bir vaqtda 3 ta zar tashlash: bittasi bajarildi (${rolls[0].dice.join('+')} → ${rolls[0].to}), ega boʻlmaganning «6+6» qiymati qabul qilinmagan`);
  // ---- 8. qoʻsh «sotib olish» va noqonuniy yaxshilash
  await A.waitFor(() => A.g.phase === 'buy', 'sotib olish taklifi');
  const step2 = A.g.step;
  const trace = () => A.frames.slice(-6).map((f) => { try { const m = JSON.parse(f); return m.t === 's' ? `s#${m.d.seq}:${(m.d.ev || []).map((e) => e.e).join('+')}@${m.d.game && m.d.game.phase}` : `${m.t}:${m.d.c || ''}`; } catch { return '?'; } }).join(' | ');
  await Promise.all([wsSend(A, act(A, 'buy')), wsSend(A, act(A, 'buy')), wsSend(C, act(C, 'buy'))]);
  await A.waitFor(() => A.g.step >= step2 + 1, 'sotib olindi');
  await sleep(500);
  const boughtEv = kind(A.events, 'bought');
  ok(boughtEv.length === 1 && A.g.owner[8] === A.seatNo, `qoʻsh «sotib olish»: katak bir marta sotib olindi (hodisa ${boughtEv.length} ta, ega ${A.g.owner[8]}, tanga ${A.g.players[A.seatNo].coins}, qadam ${A.g.step}, kadrlar: ${trace()})`);
  await A.waitFor(() => A.g.phase === 'manage', 'yaxshilash bosqichi');
  await group('yaxshilash: egasi emas / mavjud emas / notoʻgʻri tur («upgrade»)', [5, 0, 99, -1, '8', null, 1.5, [8]]
    .map((t) => () => rejected(A, act(A, 'upgrade', { tile: t }), 'upgrade', `tile=${JSON.stringify(t)}`)));
  await wsSend(A, act(A, 'end_turn'));
  await A.waitFor(() => A.g.turn !== A.seatNo, 'navbat oʻtdi');

  // ---- 9. tarmoq cheklovlari: juda katta xabar -> ulanish uziladi va oʻzi qayta ulanadi; oʻyin buzilmaydi
  const stepBig = B.g.step;
  B.s = null;
  await wsSend(B, 'x'.repeat(5000));
  await B.waitFor(() => B.s && B.s.game, 'katta xabardan keyin B oʻzi qayta ulandi', 30000);
  ok(B.seatNo === 1 && B.g.step === stepBig, 'juda katta xabar (5000 belgi): ulanish uzildi, B oʻsha oʻringa qaytdi, oʻyin buzilmadi');
  await group('yaroqsiz xabarlar jimgina tashlanadi (JSON emas, massiv, nomaʼlum tur)', [
    async () => { await wsSend(C, 'bu JSON emas'); await sleep(150); return C.g.step === stepBig ? '' : 'matn'; },
    async () => { await wsSend(C, '[1,2,3]'); await sleep(150); return C.g.step === stepBig ? '' : 'massiv'; },
    async () => { await wsSend(C, { t: 'hack', d: { x: 1 } }); await sleep(150); return C.g.step === stepBig ? '' : 'nomaʼlum tur'; },
    () => rejected(C, { t: 'act', d: 'matn' }, 'version', 'act: d matn emas'),
  ]);
  // toshqin: 10 soniyada 40 tadan koʻp xabar -> ulanish uziladi (4008), keyin sekinroq qayta ulanadi
  C.s = null;
  await C.page.evaluate(() => {
    const ws = window.__ws.filter((s) => s.readyState === 1 && s.url.includes('/ws/silkroad')).pop();
    for (let i = 0; i < 70; i++) ws.send('{"t":"ping","d":{}}');
  });
  await C.waitFor(() => C.s && C.s.game, 'toshqindan keyin C qayta ulandi', 40000);
  ok(C.seatNo === 2 && C.g.step >= stepBig, 'xabar toshqini (70 ta): ulanish uzildi, keyin oʻzi qayta ulandi, oʻyin buzilmadi');

  // ---- 10. kuzatuvchi (oʻqituvchi) faqat koʻradi; oddiy foydalanuvchi kuzata olmaydi; boshlangan xonaga qoʻshilib boʻlmaydi
  const T1 = await Seat.open(browser, 'ustoz', 390, `/silkroad/${code}`);
  await T1.page.waitForSelector('button:has-text("Kuzatish")');
  await T1.shot('tamper-watch-offer-390');
  await T1.page.click('button:has-text("Kuzatish")');
  await T1.waitFor(async () => (await T1.view()).screen === 'game', 'kuzatuvchi oʻyin ekranini koʻrdi');
  ok(T1.s.you.spec === true && T1.g.you === undefined, 'kuzatuvchi: oʻrni yoʻq (spec), oʻyinchi emas');
  await sleep(400);
  ok((await T1.view()).sheet === null && await T1.page.locator('.sr-bar .sr-big').count() === 0, 'kuzatuvchida javob/zar/qaror tugmalari yoʻq');
  await group('kuzatuvchi hech qanday amal qila olmaydi («forbidden»)', [
    () => rejected(T1, act({ g: A.g }, 'answer', { choice: 0 }), 'forbidden', 'kuzatuvchi: javob'),
    () => rejected(T1, { t: 'start', d: {} }, 'forbidden', 'kuzatuvchi: start'),
    () => rejected(T1, { t: 'settings', d: { rounds: 1 } }, 'forbidden', 'kuzatuvchi: sozlama'),
    () => rejected(T1, { t: 'kick', d: { id: 2 } }, 'forbidden', 'kuzatuvchi: chiqarish'),
    () => rejected(T1, { t: 'dev', d: { dice: [1, 1] } }, 'forbidden', 'kuzatuvchi: dev'),
  ]);
  const stepAfterBig = stepsNow();
  const D = await Seat.open(browser, 'talaba', 390, `/silkroad/${code}`);
  await D.page.waitForSelector('.sr-panel-actions');
  ok(await D.page.locator('button:has-text("Kuzatish")').count() === 0, 'oddiy foydalanuvchiga «Kuzatish» taklif qilinmaydi (xona boshlangan)');
  await group('begona oʻyinchi: boshlangan xonaga qoʻshilish/kuzatish va notoʻgʻri kodlar', [
    () => rejected(D, { t: 'watch', d: { v: 1, code } }, 'forbidden', 'oʻqituvchi emas: watch'),
    () => rejected(D, { t: 'join', d: { v: 1, code } }, 'started', 'boshlangan xonaga join'),
    () => rejected(D, { t: 'join', d: { v: 1, code: 'ZZZZZZ' } }, 'code', 'mavjud boʻlmagan kod'),
    () => rejected(D, { t: 'join', d: { v: 1, code: '../../etc' } }, 'code', 'yaroqsiz kod'),
  ]);
  ok(stepsNow() === stepAfterBig, 'begona oʻyinchi va kuzatuvchi oʻyin holatini oʻzgartira olmadi (qadam oʻzgarmadi)');
  // REST: kirmagan foydalanuvchi xona yarata olmaydi; notoʻgʻri sozlamalar rad etiladi
  const anon = await X.apiAs('', 'POST', '/api/silkroad/rooms', { topics: [X.ids.topic] });
  ok(anon.status === 401, `kirmagan foydalanuvchi xona yarata olmaydi (${anon.status})`);
  const ck = await X.cookieOf('dilnoza');
  for (const bad of [{ players: 9 }, { players: 1 }, { rounds: -1 }, { rounds: 'x' }, { q_secs: 1 }, { coins: 5 }, { topics: [99999] }, { topics: [] }, { public: 'yes' }, { jail_release: 'x' }]) {
    const r = await X.apiAs(ck, 'POST', '/api/silkroad/rooms', { topics: [X.ids.topic], ...bad });
    ok(r.status === 400, `notoʻgʻri sozlama rad etiladi: ${JSON.stringify(bad)} (${r.status})`);
  }

  // ---- natija: oʻyin davom etishi va hisoblar toʻgʻriligi
  ledger(X, A, init, 'Buzish urinishlaridan keyin');
  ok(A.g.phase !== 'over' && A.g.players.every((p) => p.alive), 'oʻyin buzilmadi: hamma oʻyinchi oʻyinda');
  await noJunk(A.page, 'buzish urinishlaridan keyin');
  await leaveAll(X, [A, B, C]);
  await closeAll([...seats, T1, D]);
}
// ==================================================================== 6. begona matn faqat matn sifatida koʻrinadi (XSS)
async function escaping(X) {
  const { ok, sleep, browser, Seat, createRoom, startAndWait, ids, EVIL_NAME } = X;
  console.log('\n[6] Begona matn xavfsiz: mavzu nomi, savol va variantlardagi HTML/skript faqat matn sifatida koʻrinadi (390 × 740)');
  /** Sahifada begona matndan element yoki skript paydo boʻlmagan (ilovada boʻlmaydigan <xss-tag>, img[src=x], oʻrnatilgan skript). */
  const clean = async (seat, label) => {
    const r = await seat.page.evaluate(() => ({
      xss: window.__xss === undefined ? null : window.__xss,
      injected: document.querySelectorAll('xss-tag, img[src="x"], svg[onload], #app script, .sr-sheet script').length,
    }));
    ok(r.xss === null && r.injected === 0, `${label}: HTML/skript ishga tushmadi (window.__xss=${r.xss}, kiritilgan elementlar ${r.injected})`);
  };

  // ---- bosh sahifa: mavzu nomi xona yaratish shaklida
  const home = await Seat.open(browser, 'eldor', 390, '/silkroad');
  await home.page.waitForSelector('.sr-topics .sr-topic-name');
  const names = await home.page.$$eval('.sr-topic-name', (els) => els.map((e) => e.textContent));
  ok(names.includes(EVIL_NAME), `mavzu nomi aynan matn sifatida koʻrinadi: ${EVIL_NAME}`);
  await clean(home, 'bosh sahifa');
  await home.ctx.close();

  // ---- oʻyin: savol va variantlar, natija varagʻi, yakuniy hisobot
  const code = await createRoom('eldor', { players: 2, rounds: 0, topics: [ids.evil] });
  const seats = await openRoom(X, code, ['eldor', 'farhod'], 390);
  await clean(seats[0], 'kutish xonasi');
  const lobbyTopics = await seats[0].page.evaluate(() => document.querySelector('.sr-lobby').textContent);
  ok(lobbyTopics.includes(EVIL_NAME), 'kutish xonasida mavzu nomi matn sifatida koʻrinadi');
  await startAndWait(seats[0], seats);
  const P = seats.find((s) => s.seatNo === seats[0].g.turn);
  const O = seats.find((s) => s !== P);
  await P.waitFor(async () => (await P.view()).sheet === 'question', 'faol oʻyinchida savol');
  await O.waitFor(() => O.g && O.g.q, 'boshqa oʻyinchi savolni koʻradi');
  const q = await P.question();
  ok(q.opts.length === 4 && q.opts.every((o) => /toʻgʻri$| [abc]$/.test(o.text)), `variantlar aynan matn sifatida (${q.opts.map((o) => o.text.slice(0, 24)).join(' | ')})`);
  const qtext = await P.page.evaluate(() => document.querySelector('.sr-sheet[data-phase="question"] .sr-q-text').textContent);
  ok(qtext.includes('<xss-tag>matn</xss-tag>') && /Zararli savol \d+:/.test(qtext), `savol matni aynan matn sifatida (${qtext.slice(0, 60)})`);
  await clean(P, 'savol (faol oʻyinchi)');
  await clean(O, 'savol (boshqa oʻyinchi)');
  // ataylab xato javob: natija varagʻi toʻgʻri javobni (zararli matn bilan) koʻrsatadi
  const wrong = q.opts.findIndex((o) => !o.gone && !o.off && !o.text.endsWith('toʻgʻri'));
  await P.page.click(`.sr-sheet[data-phase="question"] .sr-opt[data-i="${wrong}"]`);
  await P.waitFor(async () => (await P.view()).sheet === 'reveal', 'natija varagʻi');
  await O.waitFor(async () => (await O.view()).phase === 'reveal', 'natija bosqichi (boshqa oʻyinchi)');
  const shown = await P.page.evaluate(() => document.querySelector('.sr-sheet[data-phase="reveal"]').textContent);
  ok(shown.includes('<xss-tag>matn</xss-tag>') && /toʻgʻri/.test(shown), 'natija varagʻida savol va toʻgʻri javob matn sifatida');
  // boshqa oʻyinchida varaq yoʻq: savol va toʻgʻri javob ixcham satrda koʻrinadi
  const strip = await O.page.evaluate(() => { const e = document.querySelector('.sr-ctx.reveal'); return e ? e.textContent : null; });
  ok(strip !== null && strip.includes('<xss-tag>matn</xss-tag>') && /toʻgʻri/.test(strip), `boshqa oʻyinchining satrida savol va toʻgʻri javob matn sifatida (${strip === null ? 'satr yoʻq' : strip.slice(0, 50)})`);
  await clean(P, 'natija varagʻi');
  await clean(O, 'natija satri (boshqa oʻyinchi)');
  // yakuniy hisobot: xato qilingan savol matni (P qoladi, O chiqib ketadi)
  await sleep(200);
  await wsSend(O, { t: 'leave' });
  await P.waitFor(async () => (await P.view()).screen === 'over', 'yakuniy hisobot (qolgan oʻyinchi)', 20000);
  const report = await P.page.evaluate(() => document.querySelector('.sr-report').textContent);
  ok(report.includes('<xss-tag>matn</xss-tag>'), 'hisobotdagi xato qilingan savol matn sifatida koʻrinadi');
  await clean(P, 'yakuniy hisobot');
  await closeAll(seats);
}

// ==================================================================== 7. moslashuvchan dizayn: 360 / 375 / 768 / 1280
async function responsive(X) {
  const { ok, diceFor, STEPS, noJunk, noOverflow, tapTargets, startAndWait, createRoom, browser, Seat, sleep, WIDTHS, Driver } = X;
  console.log('\n[7] Moslashuvchan dizayn: 360 / 375 / 768 / 1280 px — bosh sahifa, kutish xonasi, taxta, savol, sotib olish, zindon, natija, yakuniy hisobot');
  for (const [wi, W] of WIDTHS.entries()) {
    const mobile = W < 700;
    const a = await Seat.open(browser, 'dilnoza', W, '/silkroad', wi === 2 ? { colorScheme: 'dark' } : {});      // 768 px — qorongʻi mavzu
    await a.page.waitForSelector('button:has-text("Xona yaratish")');
    const screen = async (seat, name, scope) => {
      await noJunk(seat.page, `${name} (${W})`);
      await noOverflow(seat.page, `${name} (${W})`);
      if (mobile && scope) await tapTargets(seat.page, scope, `${name} (${W})`);
      await seat.shot(`responsive-${name}-${W}`);
    };
    await screen(a, 'home', '.sr-home');
    const code = await createRoom('dilnoza', { players: 2, rounds: 3 });
    await a.page.evaluate((c) => { location.hash = `#/silkroad/${c}`; }, code);
    const b = await Seat.open(browser, 'eldor', W, `/silkroad/${code}`, wi === 1 ? { reducedMotion: true } : {});    // 375 px — harakatni kamaytirish
    await a.page.waitForSelector('.sr-lobby');
    await b.page.waitForSelector('.sr-lobby');
    await a.waitFor(() => a.s && a.s.seats.length === 2, '2 ta oʻrin band');
    await screen(a, 'lobby', '.sr-lobby');
    const seats = [a, b];
    await startAndWait(a, seats);
    const P = seats.find((x) => x.seatNo === a.g.turn);
    const plan = { 0: { ok: true, to: 9, buy: true }, 2: { ok: true, to: 21 }, 4: { ok: false } };
    const done = {};
    const once = async (key, fn) => {
      if (!done[key]) {
        done[key] = true;
        await fn();
      }
    };
    const policy = {
      answer: (seat, no) => !!(plan[no] && plan[no].ok), buy: (seat, no) => !!(plan[no] && plan[no].buy), rent: () => 'pay', upgrade: () => false,
      dice: (seat, no) => (plan[no] && plan[no].to !== undefined ? diceFor(STEPS(seat.g.players[seat.g.you].pos, plan[no].to)) : null),
      onQuestion: async (seat, no, qn) => {
        if (qn.purpose === 'turn' && no === 0) await once('q', () => screen(seat, 'question', '.sr-sheet'));
        if (qn.purpose === 'jail') await once('jail', () => screen(seat, 'jail', '.sr-sheet'));
        if (no === 1) {
          await once('board', async () => {
            await screen(P, 'board', '.sr-game');
            const board = await P.page.evaluate(() => {
              const r = document.querySelector('.sr-board').getBoundingClientRect();
              return { w: Math.round(r.width), h: Math.round(r.height), vw: window.innerWidth, vh: window.innerHeight };
            });
            ok(board.w > 0 && board.h > 0 && board.w <= board.vw, `taxta koʻrinadi va ekranga sigʻadi (${board.w}×${board.h}, oyna ${board.vw}×${board.vh}) (${W})`);
            if (wi === 1) {                                                          // harakatni kamaytirish rejimi
              const rm = await b.page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
              await sleep(600);
              const running = await b.page.evaluate(() => document.getAnimations().filter((x) => x.playState === 'running').map((x) => x.animationName || x.transitionProperty || x.constructor.name));
              ok(rm && running.length === 0, `harakatni kamaytirish: ishlayotgan animatsiya yoʻq (${running.join(',') || 'yoʻq'})`);
            }
          });
        }
      },
      onBuy: async (seat) => { await once('buy', () => screen(seat, 'buy', '.sr-sheet')); },
      onReveal: async (seat, no) => { if (no === 4) await once('reveal', () => screen(seat, 'reveal', '.sr-sheet')); },
    };
    const driver = new Driver(seats, policy, a);
    await driver.run(() => seats.some((x) => x.g && x.g.phase === 'over'), 180000);
    for (const x of seats) await x.waitFor(async () => (await x.view()).screen === 'over', `${x.login}: yakuniy hisobot`);
    ok(done.q && done.buy && done.jail && done.board && done.reveal, `hamma ekranlar tekshirildi (${Object.keys(done).join(', ')}) (${W})`);
    await sleep(500);
    await screen(a, 'report', '.sr-report');
    await screen(b, 'report-2', '.sr-report');
    await closeAll(seats);
  }
}

// ==================================================================== 8. qolgan boʻlimlar buzilmagan (regressiya)
async function regression(X) {
  const { ok, sleep, browser, Seat, errors, BASE, noOverflow } = X;
  console.log('\n[8] Qolgan boʻlimlar buzilmagan: kirish, rollar boʻyicha menyu, Duel, Oʻrganish, Reyting, Oʻyinlar paneli, Boshqaruv, Octagon /play, oʻqituvchi natijalari');
  const errBase = errors.length;
  const navOf = (page) => page.evaluate(() => [...new Set([...document.querySelectorAll('.top-nav a[data-nav]')].map((a) => a.dataset.nav))]);
  const visit = async (page, hash, label, sel) => {
    await page.evaluate((h) => { location.hash = h; }, hash);
    await page.waitForSelector(sel, { timeout: 15000 });
    await sleep(400);
    ok(true, `${label}: sahifa ochildi`);
  };

  // ---- kirmagan foydalanuvchi
  const anon = await Seat.open(browser, null, 390);
  await anon.page.goto(`${BASE}/?app#/login`);
  await anon.page.waitForSelector('input[name="login"]');
  ok(await anon.page.locator('input[name="password"]').count() === 1, 'kirish sahifasi: login va parol maydonlari');
  await anon.page.goto(`${BASE}/?app#/silkroad`);
  await anon.page.waitForSelector('input[name="login"]');
  ok((await anon.page.evaluate(() => location.hash)).includes('login'), 'Ipak Yoʻli: kirmagan foydalanuvchi kirish sahifasiga yoʻnaltiriladi');
  await anon.ctx.close();

  // ---- oʻquvchi: menyu va boʻlimlar
  const st = await Seat.open(browser, 'talaba', 390, '/duel');
  await st.page.waitForSelector('.top-nav a[data-nav]', { state: 'attached' });
  const sNav = await navOf(st.page);
  ok(['duel', 'practice', 'silkroad', 'stats'].every((n) => sNav.includes(n)) && !sNav.includes('games') && !sNav.includes('admin'), `oʻquvchi menyusi: ${sNav.join(', ')} (Oʻyinlar/Boshqaruv yoʻq)`);
  ok((await st.page.locator('.top-nav a[data-nav="silkroad"]').innerText()).trim() === 'Ipak Yoʻli', 'menyuda oʻyin nomi: Ipak Yoʻli');
  await visit(st.page, '#/duel', 'Duel', '#app .page-head, #app h1, #app .screen');
  await visit(st.page, '#/practice', 'Oʻrganish', '#app .screen, #app h1');
  await visit(st.page, '#/stats', 'Reyting', '#app .screen, #app h1');
  await visit(st.page, '#/silkroad', 'Ipak Yoʻli bosh sahifasi', '.sr-home');
  await st.page.evaluate(() => { location.hash = '#/games'; });
  await st.page.waitForFunction(() => location.hash.startsWith('#/duel'), null, { timeout: 8000 });
  ok(true, 'oʻquvchi «Oʻyinlar» panelini ocholmaydi (Duel ga qaytariladi)');
  const forbid = await X.apiAs(await X.cookieOf('talaba'), 'GET', '/api/silkroad/hosted');
  ok(forbid.status === 200, 'Ipak Yoʻli: oʻz oʻyinlari tarixi/hosted API ishlaydi');
  await noOverflow(st.page, 'oʻquvchi: Duel');
  await st.ctx.close();

  // ---- oʻqituvchi: Oʻyinlar paneli (Octagon, Balloon Pop) va Ipak Yoʻli natijalari
  const te = await Seat.open(browser, 'ustoz', 390, '/games');
  await te.page.waitForSelector('.top-nav a[data-nav]', { state: 'attached' });
  const tNav = await navOf(te.page);
  ok(['duel', 'practice', 'silkroad', 'games', 'stats'].every((n) => tNav.includes(n)) && !tNav.includes('admin'), `oʻqituvchi menyusi: ${tNav.join(', ')}`);
  await te.page.waitForSelector('a[href="#/games/octagon"]');
  ok(await te.page.locator('a[href="#/games/balloon"]').count() === 1, 'Oʻyinlar paneli: Octagon va Balloon Pop kartalari bor');
  await visit(te.page, '#/games/octagon', 'Octagon (oʻqituvchi)', '#app .screen, #app h1');
  await visit(te.page, '#/games/balloon', 'Balloon Pop (oʻqituvchi)', '#app .screen, #app h1');
  // xona egasi oʻz xonalarining natijalarini koʻradi (shu sinovda xona yaratgan foydalanuvchilar boʻyicha; hech kim yaratmagan boʻlsa — faqat API ishlashi)
  const counts = [];
  for (const host of X.hosts) {
    const hosted = await X.apiAs(await X.cookieOf(host), 'GET', '/api/silkroad/hosted');
    ok(hosted.status === 200 && Array.isArray(hosted.data.games), `${host}: xona egasi tarixi API (${hosted.status})`);
    counts.push(...hosted.data.games.map((g) => g.results.length));
  }
  ok(X.hosts.size === 0 || (counts.length >= 1 && counts.every((n) => n >= 2)), `xona egasi oʻz xonalari natijalarini koʻradi (${counts.length} ta oʻyin, ${[...X.hosts].join('/') || 'xona yoʻq'})`);
  await te.ctx.close();

  // ---- administrator
  const adminCtx = await browser.newContext({ viewport: { width: 390, height: 740 }, serviceWorkers: 'block' });
  const ap = await adminCtx.newPage();
  ap.on('console', (m) => { if (m.type() === 'error' && !/status of 40[134]/.test(m.text())) errors.push(`[admin] ${m.text()}`); });
  ap.on('pageerror', (e) => errors.push(`[admin] pageerror ${e.message}`));
  await ap.goto(`${BASE}/#/login`);
  const code = await ap.evaluate(async () => (await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login: 'admin', password: 'owner123' }) })).status);
  ok(code === 200, 'administrator tizimga kirdi');
  await ap.goto(`${BASE}/?app#/admin`);
  await ap.waitForSelector('.top-nav a[data-nav]', { state: 'attached' });
  const aNav = await navOf(ap);
  ok(aNav.includes('admin') && aNav.includes('games') && aNav.includes('silkroad'), `administrator menyusi: ${aNav.join(', ')}`);
  await adminCtx.close();

  // ---- Octagon oʻquvchi sahifasi (/play): yengil, alohida
  const pub = await browser.newContext({ viewport: { width: 390, height: 740 }, serviceWorkers: 'block' });
  const pp = await pub.newPage();
  pp.on('console', (m) => { if (m.type() === 'error' && !/status of 40[134]/.test(m.text())) errors.push(`[play] ${m.text()}`); });
  pp.on('pageerror', (e) => errors.push(`[play] pageerror ${e.message}`));
  const r = await pp.goto(`${BASE}/play`);
  ok(r.status() === 200, 'Octagon /play sahifasi ochiladi (200)');
  await pp.waitForSelector('input, button', { timeout: 10000 });
  const loaded = await pp.evaluate(() => performance.getEntriesByType('resource').map((e) => e.name));
  ok(!loaded.some((n) => /silkroad/.test(n)), 'Octagon oʻquvchi sahifasi Ipak Yoʻli kodini yuklamaydi (hajmi oʻsmagan)');
  await pub.close();
  ok(errors.length === errBase, `regressiya stsenariysida brauzer konsoli xatosiz${errors.length === errBase ? '' : `: ${errors.slice(errBase).join(' | ')}`}`);
}

void path;
