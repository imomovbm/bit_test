// «Ipak Yoʻli» (Silk Road) — brauzerda toʻliq tekshiruv (Playwright, 2–4 ta alohida brauzer konteksti).
//
// Ishga tushirish (loyiha ildizidan):  node e2e/silkroad.e2e.js
// Talab: Node.js va Playwright (npm i -D playwright && npx playwright install chromium). Ilovaning oʻziga kerak emas.
// Skript oʻzi vaqtinchalik baza bilan server ishga tushiradi (TD_SILKROAD_TEST_HOOKS=1 — faqat shu sinov uchun: xona egasi
// zarni belgilay oladi), akkauntlar va savollar yaratadi, soʻng quyidagi stsenariylarni ketma-ket bajaradi:
//   1. Toʻliq 3 kishilik oʻyin telefon oʻlchamida (360 px, sensorli): xona yaratish -> kod bilan va QR havolasi bilan (kirmagan
//      foydalanuvchi: kirish -> xonaga qaytish) qoʻshilish -> boshlash -> toʻgʻri/xato javoblar (xato -> zar yoʻq) -> sotib olish ->
//      ijara (qiyinchilik bilan yarmi) -> yaxshilash -> zindon -> oxirigacha va oʻquv hisoboti;
//   2. Zindon qoidalari: kirish, xato javoblar, toʻgʻri javob -> darhol zar, 3 ta xatodan keyin oʻquv lahzasi va avtomatik ozod;
//   3. Bankrotlik va yutuq; 4. Qayta ulanish (savol/zar/zindon paytida, eng yangi ulanish yutadi, server qayta ishga tushishi);
//   5. Bir vaqtda bir xil amal, navbatsiz/notoʻgʻri amallar, qalbaki maydonlar; 6. Tarmoq trafigi: javob/zar/keyingi savollar
//      oldindan oshkor boʻlmaydi; 7. 360, 375, 768, 1280 px: taxta, savol, sotib olish, zindon, yakuniy hisobot; gorizontal
//      siljish yoʻq, bosiladigan elementlar >= 48 px; 8. Rollar va qolgan boʻlimlar buzilmagan.
// Skrinshotlar: e2e/screenshots/ (yoki OUT muhit oʻzgaruvchisi).
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..');
const OUT = process.env.OUT || path.join(__dirname, 'screenshots');
const PORT = Number(process.env.PORT || 8768);
const BASE = `http://127.0.0.1:${PORT}`;
const WIDTHS = [360, 375, 768, 1280];
const ONLY = (process.env.ONLY || '').split(',').filter(Boolean);       // masalan: ONLY=rules,bankrupt
fs.mkdirSync(OUT, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const CLICK = { timeout: 5000 };       // haydovchi bosishlari: element topilmasa 30 s emas, 5 s kutadi, keyingi aylanishda qayta urinadi
let checks = 0;
function ok(cond, msg) {
  if (!cond) throw new Error(`FAIL: ${msg}`);
  checks += 1;
  console.log(`  ✓ ${msg}`);
}
const want = (name) => !ONLY.length || ONLY.includes(name);

// ------------------------------------------------------------------ savollar
// «Sinov savoli N: …» — toʻgʻri variant N ga qarab belgilanadi (test javobni biladi, brauzer esa — yoʻq).
const NAMES = ['Birinchi variant', 'Ikkinchi variant', 'Uchinchi variant', 'Toʻrtinchi variant'];
const RIGHT = (n) => NAMES[(n - 1) % 4];
const QUESTION_COUNT = 60;
const TOPIC_FILE = Array.from({ length: QUESTION_COUNT }, (_, i) => [
  `Sinov savoli ${i + 1}: Oʻzbekiston haqida eng toʻgʻri javobni tanlang?`,
  ...NAMES.map((o, k) => (k === i % 4 ? `#${o}` : o)),
].join('\n====\n')).join('\n++++\n');
const SMALL_TOPIC = ['A', 'B', 'C'].map((x) => `Kichik savol ${x}?\n====\n#Ha\n====\nYoʻq`).join('\n++++\n');
// Zararli matn (XSS sinovi): savol, variant va mavzu nomida HTML/skript — hammasi faqat matn sifatida koʻrinishi shart.
// Toʻgʻri variant «toʻgʻri» bilan tugaydi; <xss-tag> — ilovada boʻlmaydigan element (paydo boʻlsa, matn HTML sifatida oʻqilgan).
const EVIL = ['<xss-tag>qalin</xss-tag>', '<img src=x onerror="window.__xss=1">', '"><script>window.__xss=2</script>', "'; alert(1); //", '<svg onload="window.__xss=3"></svg>'];
const EVIL_NAME = '<xss-tag>Zararli</xss-tag> & "E2E"';
const EVIL_TOPIC = Array.from({ length: 10 }, (_, i) => [
  `Zararli savol ${i + 1}: ${EVIL[i % 5]} <xss-tag>matn</xss-tag>`,
  `#${EVIL[(i + 1) % 5]} toʻgʻri`, `${EVIL[(i + 2) % 5]} a`, `${EVIL[(i + 3) % 5]} b`, `${EVIL[(i + 4) % 5]} c`,
].join('\n====\n')).join('\n++++\n');

// ------------------------------------------------------------------ server
let server = null;
let dbPath = '';
async function startServer(env = {}) {
  if (!dbPath) dbPath = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'silkroad-e2e-')), 'e2e.db');
  const proc = spawn('python3', ['run.py', '--port', String(PORT), '--host', '127.0.0.1', '--db', dbPath], {
    cwd: ROOT,
    env: {
      ...process.env,
      TD_SUPERADMIN_PASSWORD: 'owner123',
      TD_PUBLIC_URL: BASE,                // QR va qoʻshilish havolasi shu manzilga olib boradi (aynan shuni ochamiz)
      TD_SILKROAD_TEST_HOOKS: '1',        // FAQAT SINOV: zarni belgilash. Ishlab chiqarishda yoqilmaydi!
      TD_SILKROAD_COINS_MIN: '50',
      TD_SILKROAD_QTIME_MIN: '3',
      TD_SILKROAD_AFK_GRACE: '6',
      TD_SILKROAD_REVEAL_SECS: '8',       // sahifani yangilash va skrinshot tekshiruvlari natija varagʻi vaqtiga sigʻishi uchun zaxira bilan
      TD_SILKROAD_ROLL_SECS: '20',        // (haydovchi hammasini darhol bosadi, shuning uchun sinov davomiyligi oʻzgarmaydi)
      ...env,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let log = '';
  proc.stdout.on('data', (d) => { log += d; });
  proc.stderr.on('data', (d) => { log += d; });
  for (let i = 0; i < 150; i++) {
    try {
      const r = await fetch(`${BASE}/api/auth/me`);
      if (r.ok) return { proc, log: () => log };
    } catch {
      /* hali ishga tushmagan */
    }
    await sleep(100);
  }
  proc.kill();
  throw new Error(`server ishga tushmadi:\n${log}`);
}
const oldLogs = [];               // qayta ishga tushirilgan serverlarning jurnallari (oxirida xato/traceback tekshiriladi)
async function stopServer(srv, signal = 'SIGTERM') {
  await new Promise((resolve) => {
    srv.proc.once('exit', resolve);
    srv.proc.kill(signal);
    setTimeout(resolve, 8000);
  });
  oldLogs.push(srv.log());
}

async function apiAs(cookie, method, url, body) {
  const r = await fetch(BASE + url, {
    method,
    headers: { 'Content-Type': 'application/json', Cookie: cookie },
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: r.status, data: await r.json().catch(() => null), cookie: (r.headers.get('set-cookie') || '').split(';')[0] };
}
const cookies = {};
async function cookieOf(login) {
  if (!cookies[login]) {
    const r = await apiAs('', 'POST', '/api/auth/login', { login, password: login === 'admin' ? 'owner123' : '1234' });
    if (r.status !== 200) throw new Error(`login ${login}: ${r.status}`);
    cookies[login] = r.cookie;
  }
  return cookies[login];
}
const ids = {};
async function seed() {
  const owner = await cookieOf('admin');
  const users = [['alisher'], ['bobur'], ['charos'], ['dilnoza'], ['eldor'], ['farhod'], ['ustoz', true], ['talaba']];
  for (const [login, teacher] of users) {
    const r = await apiAs(owner, 'POST', '/api/admin/users', { login, password: '1234', isTeacher: !!teacher });
    if (r.status !== 201) throw new Error(`user ${login}: ${r.status}`);
  }
  const t1 = await apiAs(owner, 'POST', '/api/admin/topics', { name: 'Tarix E2E', content: TOPIC_FILE, shuffle: false });
  if (t1.status !== 201) throw new Error(`topic: ${t1.status}`);
  ids.topic = t1.data.topic.id;
  const t2 = await apiAs(owner, 'POST', '/api/admin/topics', { name: 'Kichik E2E', content: SMALL_TOPIC, shuffle: false });
  ids.small = t2.data.topic.id;
  const t3 = await apiAs(owner, 'POST', '/api/admin/topics', { name: EVIL_NAME, content: EVIL_TOPIC, shuffle: false });
  if (t3.status !== 201) throw new Error(`zararli mavzu: ${t3.status} ${JSON.stringify(t3.data)}`);
  ids.evil = t3.data.topic.id;
}

/** REST orqali aniq sozlamali xona yaratadi (egasi — login). Birinchi stsenariy xonani oynadan yaratadi. */
const hosts = new Set();          // xona yaratgan foydalanuvchilar (regressiya: «egasi oʻz xonalari natijasini koʻradi» tekshiruvi uchun)
async function createRoom(login, settings = {}) {
  const r = await apiAs(await cookieOf(login), 'POST', '/api/silkroad/rooms', { topics: [ids.topic], ...settings });
  if (r.status !== 200 && r.status !== 201) throw new Error(`xona: ${r.status} ${JSON.stringify(r.data)}`);
  hosts.add(login);
  return r.data.room.code;
}

// ------------------------------------------------------------------ brauzer
const errors = [];
const allFrames = [];             // barcha oʻyinchilardan kelgan WebSocket kadrlari (tarmoq trafigi tekshiruvi uchun)
let downUntil = 0;                // server ataylab toʻxtatilgan oraliq: shu paytdagi «ulanib boʻlmadi» xabarlari kutilgan (xato emas)
function watch(page, tag) {
  page.on('console', (m) => {
    if (m.type() !== 'error' || /status of 40[134]/.test(m.text())) return;
    if (Date.now() < downUntil && /WebSocket connection to .* failed|ERR_CONNECTION_REFUSED/.test(m.text())) return;
    errors.push(`[${tag}] ${m.text()}`);
  });
  page.on('pageerror', (e) => errors.push(`[${tag}] pageerror ${e.message}`));
}

/** Bir oʻyinchining brauzer oynasi: holat kadrlarini kuzatadi, ekrandagi amallarni bajaradi. */
class Seat {
  constructor(login, page, width) {
    this.login = login;
    this.page = page;
    this.width = width;
    this.s = null;                // oxirgi holat xabari (d)
    this.events = [];             // hodisalar (har bir amaldan bitta marta)
    this.seq = -1;
    this.frames = [];
    this.errs = [];               // serverdan kelgan `e` xabarlari
    page.on('websocket', (ws) => {
      ws.on('framereceived', (f) => this.onFrame(String(f.payload)));
    });
  }

  static async open(browser, login, width, hash = '/silkroad', opts = {}) {
    const mobile = width < 700;
    const ctx = await browser.newContext({
      viewport: { width, height: opts.height || (mobile ? 740 : 900) }, isMobile: mobile, hasTouch: mobile,
      deviceScaleFactor: opts.scale || (width <= 375 ? 2 : 1), serviceWorkers: 'block',
      ...(opts.reducedMotion ? { reducedMotion: 'reduce' } : {}), ...(opts.colorScheme ? { colorScheme: opts.colorScheme } : {}),
    });
    await ctx.addInitScript(() => {          // sinov: sahifaning WebSocket larini ushlab turamiz (dev/qoʻl bilan yuborish uchun)
      window.__ws = [];
      const W = window.WebSocket;
      window.WebSocket = function WS(...a) {
        const s = new W(...a);
        window.__ws.push(s);
        return s;
      };
      window.WebSocket.prototype = W.prototype;
      for (const k of ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED']) window.WebSocket[k] = W[k];
    });
    const page = await ctx.newPage();
    const seat = new Seat(login, page, width);
    seat.ctx = ctx;
    watch(page, `${login}@${width}`);
    if (login) {
      await page.goto(`${BASE}/#/login`);
      const st = await page.evaluate(async (l) => (await fetch('/api/auth/login', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login: l, password: '1234' }),
      })).status, login);
      if (st !== 200) throw new Error(`${login}: login ${st}`);
      await page.goto(`${BASE}/?app#${hash}`);
    }
    return seat;
  }

  onFrame(raw) {
    this.frames.push(raw);
    allFrames.push({ who: this.login, raw });
    let m;
    try {
      m = JSON.parse(raw);
    } catch {
      return;
    }
    if (m.t === 's') {
      this.s = m.d;
      if (m.d.joinUrl) {
        this.joinUrl = m.d.joinUrl;
        this.qr = m.d.qr;
      }
      if (typeof m.d.seq === 'number' && m.d.seq > this.seq) {
        this.seq = m.d.seq;
        for (const e of m.d.ev || []) this.events.push(e);
      }
    } else if (m.t === 'e') {
      this.errs.push(m.d);
    }
  }

  get g() {
    return this.s ? this.s.game : null;
  }

  get seatNo() {
    return this.g && typeof this.g.you === 'number' ? this.g.you : null;
  }

  async waitFor(pred, what, timeout = 20000) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      if (await pred()) return;
      await sleep(80);
    }
    throw new Error(`FAIL: kutilgan holat boʻlmadi: ${what} (${this.login})`);
  }

  async shot(name) {
    await this.page.screenshot({ path: path.join(OUT, `silkroad-${name}.png`) });
  }

  /** Oynadagi hozirgi koʻrinish (DOM): qaysi varaq ochiq, zar tugmasi bormi. */
  view() {
    return this.page.evaluate(() => {
      const root = document.querySelector('.sr-game');
      if (!root) return { screen: document.querySelector('.sr-lobby') ? 'lobby' : 'other' };
      if (root.classList.contains('over')) return { screen: 'over' };
      const sheet = document.querySelector('.sr-sheet');
      const roll = document.querySelector('.sr-bar .sr-big');
      return {
        screen: 'game', phase: root.dataset.phase, mine: root.dataset.mine === '1',
        round: Number(root.dataset.round), turn: Number(root.dataset.turn),
        sheet: sheet ? sheet.dataset.phase : null, purpose: sheet ? sheet.dataset.purpose || null : null,
        roll: !!roll && !roll.disabled,
      };
    });
  }

  /** Savol varagʻi: savol raqami (matndan), variantlar. */
  question() {
    return this.page.evaluate(() => {
      const t = document.querySelector('.sr-sheet[data-phase="question"] .sr-q-text');
      if (!t) return null;
      const n = Number((t.textContent.match(/savoli (\d+)/) || [])[1]);
      const opts = [...document.querySelectorAll('.sr-sheet[data-phase="question"] .sr-opt')].map((b) => ({
        text: b.querySelector('.sr-opt-text').textContent, gone: b.classList.contains('gone'), off: b.disabled,
      }));
      return { n, opts, purpose: document.querySelector('.sr-sheet[data-phase="question"]').dataset.purpose };
    });
  }

  async answer(good) {
    const q = await this.question();
    if (!q) throw new Error('FAIL: savol varagʻi yoʻq');
    const right = RIGHT(q.n);
    const i = q.opts.findIndex((o) => !o.gone && !o.off && (good ? o.text === right : o.text !== right));
    if (i < 0) throw new Error(`FAIL: variant topilmadi (${JSON.stringify(q)})`);
    await this.page.click(`.sr-sheet[data-phase="question"] .sr-opt[data-i="${i}"]`, CLICK);
    return q;
  }
}

// ------------------------------------------------------------------ oʻyin haydovchisi
/** Xonani (seats: Seat[]) navbat bilan oʻynatadi: har bir oynada koʻringan amalni siyosat (policy) boʻyicha bajaradi. */
class Driver {
  constructor(seats, policy, host) {
    this.seats = seats;
    this.policy = policy;
    this.host = host || seats[0];
    this.log = [];
    this.stopAt = Infinity;          // shu navbat raqamidan boshlab hech narsa qilmaydi (playTo)
  }

  /**
   * Navbat raqami (0 dan): oynadagi (DOM) raund va navbatdan hisoblanadi — varaq, tugma va raqam bir lahzadagi
   * suratdan olinadi. Tarmoq kadrlari (CDP) DOM dan kechikishi mumkin: ulardan olingan raqam bilan ekrandagi
   * amal mos kelmay, toʻxtash chegarasidan oʻtib ketardi.
   */
  turnNo(seat, v) {
    return (v.round - 1) * seat.g.players.length + v.turn;
  }

  async rig(dice) {
    await this.host.page.evaluate((d) => {
      const ws = window.__ws.filter((s) => s.readyState === 1 && s.url.includes('/ws/silkroad')).pop();
      ws.send(JSON.stringify({ t: 'dev', d: { dice: d } }));
    }, dice);
    await sleep(160);
  }

  /** Bitta oynadagi kutilayotgan amalni bajaradi; bajarsa true. */
  async step(seat) {
    const v = await seat.view();
    if (v.screen !== 'game' || !seat.g) return false;
    const P = this.policy;
    const no = this.turnNo(seat, v);
    if (no >= this.stopAt) return false;
    if (v.sheet === 'question') {
      const q = await seat.question();
      if (!q || q.opts.every((o) => o.off || o.gone)) return false;
      const good = P.answer(seat, no, q.purpose);
      this.log.push({ no, purpose: q.purpose, good, who: seat.login });
      if (P.onQuestion) await P.onQuestion(seat, no, q);
      await seat.answer(good);
      return true;
    }
    if (v.sheet === 'reveal') {
      if (P.onReveal) await P.onReveal(seat, no);
      const b = seat.page.locator('.sr-sheet[data-phase="reveal"] .btn.primary:not([disabled])');
      if (!(await b.count())) return false;
      await b.click(CLICK);
      return true;
    }
    if (v.sheet === 'buy') {
      if (P.onBuy) await P.onBuy(seat, no);
      const yes = P.buy(seat, no);
      const b = seat.page.locator(`.sr-sheet[data-phase="buy"] .sr-btns .btn.${yes ? 'primary' : 'ghost'}:not([disabled])`);
      if (!(await b.count())) {
        const decline = seat.page.locator('.sr-sheet[data-phase="buy"] .sr-btns .btn.ghost:not([disabled])');
        if (!(await decline.count())) return false;
        await decline.click(CLICK);
        return true;
      }
      await b.click(CLICK);
      return true;
    }
    if (v.sheet === 'rent') {
      if (P.onRent) await P.onRent(seat, no);
      const how = P.rent(seat, no);
      const b = seat.page.locator(`.sr-sheet[data-phase="rent"] .sr-btns .btn.${how === 'challenge' ? 'primary' : 'ghost'}:not([disabled])`);
      if (!(await b.count())) return false;
      await b.click(CLICK);
      return true;
    }
    if (v.sheet === 'manage') {
      if (P.onManage) await P.onManage(seat, no);
      const up = seat.page.locator('.sr-sheet[data-phase="manage"] .sr-up .btn.primary:not([disabled])');
      if (P.upgrade(seat, no) && (await up.count())) {
        await up.first().click(CLICK);
        return true;
      }
      const end = seat.page.locator('.sr-sheet[data-phase="manage"] .btn.ghost.block:not([disabled])');
      if (!(await end.count())) return false;
      await end.click(CLICK);
      return true;
    }
    if (v.sheet === 'info') {
      if (P.onInfo) await P.onInfo(seat, no);
      const b = seat.page.locator('.sr-sheet[data-phase="info"] .btn.primary:not([disabled])');
      if (!(await b.count())) return false;
      await b.click(CLICK);
      return true;
    }
    if (v.roll && !v.sheet) {
      const dice = P.dice(seat, no);
      if (P.onRoll) await P.onRoll(seat, no);
      if (dice) await this.rig(dice);
      await seat.page.click('.sr-bar .sr-big', CLICK);
      return true;
    }
    return false;
  }

  /** Shart bajarilguncha (yoki oʻyin tugaguncha) oʻynaydi. */
  async run(until, timeout = 240000) {
    const t0 = Date.now();
    const trace = [];                // birinchi oynadagi (raund/navbat/bosqich/qadam) oʻzgarishlari — toʻxtab qolganda tashxis uchun
    const slow = [];                 // 3 soniyadan uzoq davom etgan qadamlar (CI da sekin oynalarni koʻrish uchun)
    const note = () => {
      const g = this.seats[0].g;
      const sig = g ? `${g.round}/${g.turn}/${g.phase}/${g.step}` : '-';
      if (!trace.length || trace[trace.length - 1].sig !== sig) trace.push({ sig, at: Math.round((Date.now() - t0) / 1000) });
    };
    while (Date.now() - t0 < timeout) {
      note();
      if (until()) return;
      let acted = false;
      for (const seat of this.seats) {
        if (until()) return;
        const t1 = Date.now();
        try {
          if (await this.step(seat)) acted = true;
        } catch (e) {
          if (!/Target (page|closed)|detached|Execution context|not attached|intercepts pointer|not stable|Timeout/.test(String(e))) throw e;
        }
        if (Date.now() - t1 > 3000) slow.push(`${Math.round((t1 - t0) / 1000)}s ${seat.login} ${Date.now() - t1}ms`);
      }
      await sleep(acted ? 140 : 260);
    }
    // tashxis: har oynada raund/navbat/bosqich/qadam, oxirgi javoblar va hodisalar (CI da bir marta toʻxtab qolganda sababini koʻrish uchun)
    const state = this.seats.map((s) => `${s.login}:${s.g ? `${s.g.round}/${s.g.turn}/${s.g.phase}/${s.g.step}` : '-'}`).join(' ');
    const last = this.log.slice(-6).map((x) => `${x.no}:${x.who}:${x.purpose}:${x.good ? 'toʻgʻri' : 'xato'}`).join(', ');
    const evs = this.seats[0].events.slice(-16).map((e) => `${e.e}${e.p !== undefined ? `#${e.p}` : ''}`).join(' ');
    const path = trace.slice(-24).map((x) => `${x.at}s ${x.sig}`).join(' > ');
    throw new Error(`FAIL: oʻyin vaqtida tugamadi (${state}) | oxirgi javoblar: ${last || '-'} | oxirgi hodisalar: ${evs || '-'} | sekin qadamlar: ${slow.slice(-6).join(', ') || '-'} | yoʻl: ${path}`);
  }
}

/** Tasodifiy, lekin takrorlanadigan tanlovlar (seed). */
function rng(seed) {
  let x = seed >>> 0;
  return () => {
    x = (Math.imul(x, 1664525) + 1013904223) >>> 0;
    return x / 4294967296;
  };
}

/** Standart siyosat: ehtimol bilan toʻgʻri javob, imkon boʻlsa sotib oladi, ijarani toʻlaydi, yaxshilaydi, zar — haqiqiy. */
function autoPolicy(seed = 1, acc = 0.75, over = {}) {
  const r = rng(seed);
  return {
    answer: () => r() < acc,
    buy: (seat) => {
      const g = seat.g;
      return !!g.ctx.offer && g.players[g.you].coins > g.ctx.offer.price + 200;
    },
    rent: () => (r() < 0.5 ? 'challenge' : 'pay'),
    upgrade: () => true,
    dice: () => null,
    ...over,
  };
}

/** Berilgan kataklarga tushish uchun zar: from -> to (2..12 qadam). */
function diceFor(steps) {
  if (steps < 2 || steps > 12) throw new Error(`zar: ${steps} qadam mumkin emas`);
  const a = Math.max(1, steps - 6);
  return [a, steps - a];
}
const STEPS = (from, to) => ((to - from) % 28 + 28) % 28;

// ------------------------------------------------------------------ umumiy tekshiruvlar
async function settle(page) {
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((a) => a.effect && a.effect.getTiming().iterations !== Infinity)
    .map((a) => a.finished.catch(() => null))));
}

async function noOverflow(page, label) {
  await settle(page);
  const { extra, wide } = await page.evaluate(() => {
    const out = [];
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect();
      if (r.width && r.right > window.innerWidth + 0.5 && getComputedStyle(el).position !== 'fixed' && !el.closest('.sr-svg')) {
        out.push(`${el.tagName.toLowerCase()}.${[...el.classList].join('.')} right=${Math.round(r.right)}`);
      }
    }
    return { extra: document.documentElement.scrollWidth - window.innerWidth, wide: out.slice(0, 5) };
  });
  ok(extra <= 0, `${label}: gorizontal siljish yoʻq (${extra}px)${extra > 0 ? ` — ${wide.join(', ')}` : ''}`);
}

/** Koʻrinib turgan bosiladigan elementlar kamida 48 px (telefon). */
async function tapTargets(page, scopeSel, label) {
  await settle(page);
  const small = await page.evaluate((sel) => {
    const out = [];
    for (const root of document.querySelectorAll(sel)) {
      for (const el of root.querySelectorAll('button, a[href], select, summary, input:not([type=checkbox]):not([type=radio]):not([type=range])')) {
        const r = el.getBoundingClientRect();
        const st = getComputedStyle(el);
        if (!r.width || st.visibility === 'hidden' || st.display === 'none' || el.closest('[hidden]')) continue;
        if (r.height < 47.5 || r.width < 47.5) out.push(`${el.tagName.toLowerCase()}.${[...el.classList].join('.')} ${Math.round(r.width)}x${Math.round(r.height)} «${el.textContent.trim().slice(0, 18)}»`);
      }
    }
    return out;
  }, scopeSel);
  ok(small.length === 0, `${label}: bosiladigan elementlar >= 48px${small.length ? ` — ${small.slice(0, 10).join('; ')}` : ''}`);
}

/** Sahifa matnida «null», «undefined», «NaN», «[object» yoʻq. */
async function noJunk(page, label) {
  const bad = await page.evaluate(() => document.body.innerText.split('\n').filter((l) => /\b(null|undefined|NaN)\b|\[object/.test(l)));
  ok(bad.length === 0, `${label}: sahifada «null/undefined/NaN» matni yoʻq${bad.length ? ` — ${bad.join(' | ')}` : ''}`);
}

/** Barcha holat kadrlari boʻyicha: javob, zar yoki keyingi savollar oldindan oshkor boʻlmasligi (haqiqiy tarmoq trafigi). */
function checkNoLeaks(frames, label) {
  const ALLOWED_Q = ['text', 'opts', 'gone', 'purpose', 'mercy', 'hinted', 'tile', 'bonus'];
  const parsed = [];
  for (const { who, raw } of frames) {
    try {
      const m = JSON.parse(raw);
      if (m.t === 's' && m.d && m.d.game) parsed.push({ who, raw, d: m.d, g: m.d.game });
    } catch {
      /* JSON emas — oʻtkazib yuboramiz */
    }
  }
  // oʻyinda tashlangan zarlar: seq -> qiymat (hamma oʻyinchilar uchun bir xil), xona kodi boʻyicha
  const rolls = {};
  for (const f of parsed) {
    for (const e of f.d.ev || []) if (e.e === 'roll') (rolls[f.d.code] ||= []).push({ seq: f.d.seq, dice: e.dice.join('+') });
  }
  const bad = { extra: [], key: [], reveal: [], texts: [], dice: [] };
  let qFrames = 0;
  let preRoll = 0;
  for (const { who, raw, d, g } of parsed) {
    if (g.phase === 'question' && g.q) {
      qFrames += 1;
      const extra = Object.keys(g.q).filter((k) => !ALLOWED_Q.includes(k));
      if (extra.length) bad.extra.push(`${who}: ${extra.join(',')}`);
      if (/"(correct|answer|ans|right|key|idx)"/i.test(JSON.stringify({ q: g.q }))) bad.key.push(who);
      if (g.reveal && g.reveal.text === g.q.text) bad.reveal.push(who);
      const texts = new Set(raw.match(/savoli \d+/g) || []);
      if (texts.size > 2) bad.texts.push(`${who}: ${[...texts].join(',')}`);
    }
    if (g.phase === 'question' || g.phase === 'roll') {
      preRoll += 1;
      // zar qiymati faqat oxirgi tashlangan zar boʻlishi mumkin (qayta ulanganda koʻrsatish uchun); kelajakdagi zar — hech qachon
      const upto = (rolls[d.code] || []).filter((r) => r.seq <= d.seq);
      const last = upto.length ? upto[upto.length - 1].dice : null;
      if (g.ctx && g.ctx.dice && g.ctx.dice.join('+') !== last) bad.dice.push(`${who} seq=${d.seq} dice=${g.ctx.dice} oxirgi=${last}`);
    }
  }
  console.log(`    (${label}: ${parsed.length} ta holat kadri, ${qFrames} ta savol kadri, ${preRoll} ta zar-oldi kadri tekshirildi)`);
  // toʻliq yurishda koʻp kadr yigʻiladi; ONLY bilan bitta stsenariy ishlatilganda kamida bittadan (tekshiruv boʻsh oʻtib ketmasin)
  const [minState, minQ] = ONLY.length ? [1, 1] : [51, 11];
  ok(parsed.length >= minState && qFrames >= minQ, `${label}: yetarli kadr yigʻildi`);
  ok(!bad.extra.length, `${label}: savol obyektida faqat ruxsat etilgan maydonlar${bad.extra.length ? ` — ${bad.extra.slice(0, 3).join('; ')}` : ''}`);
  ok(!bad.key.length, `${label}: savol kadrlarida javob kaliti (correct/answer/ans…) yoʻq${bad.key.length ? ` — ${bad.key.slice(0, 3)}` : ''}`);
  ok(!bad.reveal.length, `${label}: joriy savolning javobi oldindan oshkor qilinmagan`);
  ok(!bad.texts.length, `${label}: kadrda faqat joriy (va oldingi) savol matni bor — keyingi savollar yuborilmaydi${bad.texts.length ? ` — ${bad.texts.slice(0, 3).join('; ')}` : ''}`);
  ok(!bad.dice.length, `${label}: zar tashlanmasdan oldin kelajakdagi zar qiymati yuborilmagan${bad.dice.length ? ` — ${bad.dice.slice(0, 3).join('; ')}` : ''}`);
  return parsed.length;
}

// ================================================================== stsenariylar
/** Xonaning boshlanishini kutadi va hamma oynalarda oʻyin ekrani chiqishini tekshiradi. */
async function startAndWait(host, seats) {
  await host.page.click('button:has-text("Oʻyinni boshlash")');
  for (const s of seats) await s.waitFor(async () => (await s.view()).screen === 'game', `${s.login}: oʻyin ekrani`);
  for (const s of seats) await s.waitFor(() => s.g && s.g.round === 1, `${s.login}: holat keldi`);
}

// ------------------------------------------------------------------ bosh oqim (stsenariylar keyingi qismlarda)
async function main() {
  const t0 = Date.now();
  server = await startServer();
  console.log(`server: ${BASE}`);
  await seed();
  const browser = await chromium.launch();
  try {
    const scenarios = require('./silkroad.scenarios.js');
    await scenarios.run({
      browser, ok, sleep, want, createRoom, hosts, cookieOf, EVIL_NAME, apiAs, ids, Seat, Driver, autoPolicy, diceFor, STEPS, startAndWait,
      noOverflow, tapTargets, noJunk, checkNoLeaks, allFrames, errors, WIDTHS, OUT, BASE, RIGHT, NAMES,
      restartServer: async (env) => { await stopServer(server); server = await startServer(env); },
      serverDown: async () => { downUntil = Infinity; await stopServer(server); },
      serverUp: async (env) => { server = await startServer(env); downUntil = Date.now() + 8000; },
      serverLog: () => [...oldLogs, server.log()].join('\n'),
    });
    ok(errors.length === 0, `brauzer konsolida xato yoʻq${errors.length ? `: ${errors.slice(0, 5).join(' | ')}` : ''}`);
    const log = [...oldLogs, server.log()].join('\n');
    ok(!/Traceback|ERROR|Exception/.test(log), `server jurnalida xato/traceback yoʻq${/Traceback|ERROR|Exception/.test(log) ? `:\n${log.split('\n').filter((l) => /Traceback|ERROR|Exception/.test(l)).slice(0, 5).join('\n')}` : ''}`);
    console.log(`\nHAMMASI JOYIDA: ${checks} ta tekshiruv, ${Math.round((Date.now() - t0) / 1000)} soniya`);
  } finally {
    await browser.close();
    if (server) await stopServer(server);
  }
}

if (require.main === module) {
  main().catch((e) => {
    console.error(e);
    if (server) {
      console.error('--- server jurnali (oxiri) ---');
      console.error(server.log().split('\n').slice(-30).join('\n'));
      server.proc.kill();
    }
    process.exit(1);
  });
}
