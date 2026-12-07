// Ilova: marshrutlar (router), umumiy qobiq (sarlavha, menyu) va global hodisalar.
import { h, icon, logoMark, avatar, toast, confirmDialog, closeAllModals, beep, initAudio, isSoundOn, setSoundOn, fmtClock, confetti, spinner, emptyState } from './lib.js';
import { api, setUnauthorizedHandler, setNewReleaseHandler } from './api.js';
import { reportErrors } from './report.js';
import { live } from './live.js';
import { authView } from './views/auth.js';
import { duelView } from './views/duel.js';
import { inviteView } from './views/invite.js';
import { practiceView } from './views/practice.js';
import { statsView } from './views/stats.js';

/**
 * Sahifa modulini faqat kerak bo'lganda yuklaydi (o'yinlar va boshqaruv paneli oddiy foydalanuvchilarga yuklanmaydi).
 */
function lazyView(load, name) {
  let mod = null;
  return (root, params, ctx, query) => {
    let cleanup = null;
    let dead = false;
    const run = (m) => {
      if (!dead) cleanup = m[name](root, params, ctx, query);
    };
    if (mod) {
      run(mod);
    } else {
      root.append(h('div.card', spinner()));
      load().then((m) => {
        mod = m;
        if (dead) return;
        root.replaceChildren();
        run(m);
      }).catch((e) => {
        console.error(e);
        if (!dead) root.replaceChildren(emptyState('wifiOff', 'Sahifani yuklab boʻlmadi', 'Internet aloqasini tekshirib, sahifani yangilang.'));
      });
    }
    return () => {
      dead = true;
      if (typeof cleanup === 'function') cleanup();
    };
  };
}

const gamesView = lazyView(() => import('./views/games.js'), 'gamesView');
const balloonView = lazyView(() => import('./views/balloon.js'), 'balloonView');
const octagonView = lazyView(() => import('./views/octagon.js'), 'octagonView');
const adminView = lazyView(() => import('./views/admin.js'), 'adminView');
const silkroadView = lazyView(() => import('./views/silkroad.js'), 'silkroadView');   // Ipak Yoʻli (Silk Road): butun marshrut kechiktirib yuklanadi

const ROUTES = [
  { path: '/login', view: authView('login'), public: true },
  { path: '/register', view: authView('register'), public: true },
  { path: '/duel', view: duelView, nav: 'duel' },
  { path: '/invite/:code', view: inviteView, nav: 'duel' },
  { path: '/practice', view: practiceView, nav: 'practice' },
  { path: '/practice/:id', view: practiceView, nav: 'practice' },
  // Ipak Yoʻli: hamma foydalanuvchilar (oʻquvchi va oʻqituvchi); kod/havola/QR — #/silkroad/KOD
  { path: '/silkroad', view: silkroadView, nav: 'silkroad' },
  { path: '/silkroad/:code', view: silkroadView, nav: 'silkroad' },
  // O'yinlar paneli — faqat o'qituvchilar va administratorlar (server ham 403 qaytaradi)
  { path: '/games', view: gamesView, nav: 'games', teacher: true },
  { path: '/games/balloon', view: balloonView, nav: 'games', teacher: true },
  { path: '/games/balloon/:id', view: balloonView, nav: 'games', teacher: true },
  { path: '/games/octagon', view: octagonView, nav: 'games', teacher: true },
  { path: '/games/octagon/:pin', view: octagonView, nav: 'games', teacher: true },
  { path: '/balloon', redirect: () => '/games/balloon' }, // eski havolalar
  { path: '/balloon/:id', redirect: (p) => `/games/balloon/${encodeURIComponent(p.id)}` },
  { path: '/stats', view: statsView, nav: 'stats' },
  { path: '/admin', view: adminView, nav: 'admin', admin: true },
  { path: '/admin/:section', view: adminView, nav: 'admin', admin: true },
  { path: '/admin/:section/:id', view: adminView, nav: 'admin', admin: true },
];

const NAV = [
  { id: 'duel', href: '#/duel', icon: 'swords', label: 'Duel' },
  { id: 'practice', href: '#/practice', icon: 'book', label: 'Oʻrganish' },
  { id: 'silkroad', href: '#/silkroad', icon: 'route', label: 'Ipak Yoʻli' },   // yozuv serverdan (TD_SILKROAD_NAME_UZ)
  { id: 'games', href: '#/games', icon: 'gamepad', label: 'Oʻyinlar', teacher: true },
  { id: 'stats', href: '#/stats', icon: 'trophy', label: 'Reyting' },
  { id: 'admin', href: '#/admin', icon: 'sliders', label: 'Boshqaruv', admin: true },
];

const state = { user: null, registrationOpen: true };
const rootEl = document.getElementById('app');
let shell = null;
let current = null;
let bannerTimer = null;
const baseTitle = document.title;

const ctx = {
  get user() {
    return state.user;
  },
  get registrationOpen() {
    return state.registrationOpen;
  },
  navigate,
  onLogin,
  logout,
};

// ---------------------------------------------------------------- router
function parseHash() {
  const raw = location.hash.replace(/^#/, '') || '/';
  const qi = raw.indexOf('?');
  return {
    path: (qi >= 0 ? raw.slice(0, qi) : raw) || '/',
    query: new URLSearchParams(qi >= 0 ? raw.slice(qi + 1) : ''),
  };
}

function matchRoute(path) {
  for (const route of ROUTES) {
    const keys = [];
    const re = new RegExp(`^${route.path.replace(/:(\w+)/g, (_, k) => {
      keys.push(k);
      return '([^/]+)';
    })}/?$`);
    const m = path.match(re);
    if (m) {
      const params = {};
      keys.forEach((k, i) => {
        params[k] = decodeURIComponent(m[i + 1]);
      });
      return { route, params };
    }
  }
  return null;
}

function navigate(path) {
  if (location.hash === `#${path}`) render();
  else location.hash = `#${path}`;
}

function redirect(path) {
  history.replaceState(null, '', `#${path}`);
  render();
}

function render() {
  const { path, query } = parseHash();
  const m = matchRoute(path);
  if (!state.user) {
    if (!m || !m.route.public) {
      if (m && m.route.path === '/invite/:code') sessionStorage.setItem('td-invite', m.params.code);
      if (m && m.route.path === '/silkroad/:code') sessionStorage.setItem('td-next', path);   // kirgandan keyin shu xonaga qaytamiz
      return redirect('/login');
    }
  } else if (m && m.route.redirect) {
    return redirect(m.route.redirect(m.params));
  } else if (!m || m.route.public || !allowed(m.route)) {
    return redirect('/duel');
  }
  mount(m, path, query);
}

function allowed(route) {
  return !((route.admin && !state.user.isAdmin) || (route.teacher && !state.user.isTeacher));
}

function mount(m, path, query) {
  if (current && current.cleanup) {
    try {
      current.cleanup();
    } catch (e) {
      console.error(e);
    }
  }
  closeAllModals();
  const container = m.route.public ? authLayout() : appLayout();
  container.replaceChildren();
  let cleanup = null;
  try {
    cleanup = m.route.view(container, m.params, ctx, query);
  } catch (e) {
    console.error(e);
    container.append(h('div.alert.error', `Sahifani ochishda xatolik: ${e.message}`));
  }
  current = { path, route: m.route, cleanup: typeof cleanup === 'function' ? cleanup : null };
  setActiveNav(m.route.nav);
  updateBanner();
  window.scrollTo({ top: 0 });
}

function inActiveDuel() {
  return !!live.duel && live.duel.phase !== 'done';
}

function confirmLeave() {
  return confirmDialog({
    title: 'Duelni tark etasizmi?',
    message: 'Agar hozir chiqib ketsangiz, duelda magʻlub deb topilasiz va raqibingiz gʻolib boʻladi.',
    okText: 'Ha, chiqaman',
    cancelText: 'Duelni davom ettirish',
    danger: true,
  });
}

let guardOpen = false;
async function onHashChange() {
  const { path } = parseHash();
  if (state.user && current && current.path === '/duel' && path !== '/duel' && inActiveDuel()) {
    const target = location.hash;
    history.replaceState(null, '', '#/duel');
    if (guardOpen) return;
    guardOpen = true;
    const ok = await confirmLeave();
    guardOpen = false;
    if (!ok) return;
    if (inActiveDuel()) live.leaveDuel();
    history.replaceState(null, '', target);
  }
  render();
}

// ----------------------------------------------------------------- qobiq
function authLayout() {
  shell = null;
  clearInterval(bannerTimer);
  const main = h('main.auth-main');
  rootEl.replaceChildren(main);
  return main;
}

function appLayout() {
  if (!shell) shell = buildShell();
  return shell.main;
}

function buildShell() {
  const main = h('main.app-main');
  const banner = h('div.queue-banner', { hidden: true });
  const s = { main, banner };
  buildNav(s);
  rootEl.replaceChildren(s.header, main, banner, s.bottom);
  fitHeader(s);
  return s;
}

/** Sarlavha sig'masa (kengroq tizim shrifti, uzun login, «Ulanmoqda…» belgisi) — kenglik chegaralariga emas, o'lchovga
 * qarab: avval foydalanuvchi nomi va rol belgisi, so'ng menyu yozuvlari yashiriladi (gorizontal siljish bo'lmasin). */
function fitHeader(s = shell) {
  if (!s || !s.header.isConnected) return;
  const inner = s.header.firstElementChild;
  s.header.classList.remove('fit-1', 'fit-2');
  for (const level of ['fit-1', 'fit-2']) {
    if (inner.scrollWidth <= inner.clientWidth + 1) return;
    s.header.classList.add(level);
  }
}
let fitFrame = 0;
window.addEventListener('resize', () => {
  cancelAnimationFrame(fitFrame);
  fitFrame = requestAnimationFrame(() => fitHeader());
});
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitHeader());

/** Sarlavha va pastki menyu (foydalanuvchi huquqlari o'zgarganda sahifani qayta yuklamasdan yangilanadi). */
function buildNav(s) {
  const user = state.user;
  const items = NAV.filter((n) => (!n.admin || user.isAdmin) && (!n.teacher || user.isTeacher));
  const label = (n) => (n.id === 'silkroad' && user.silkroad) || n.label;
  const topLinks = items.map((n) => h('a.nav-link', { href: n.href, title: label(n), 'aria-label': label(n), dataset: { nav: n.id } }, icon(n.icon, 18), h('span', label(n))));
  const bottomLinks = items.map((n) => h('a.bnav-link', { href: n.href, dataset: { nav: n.id } }, icon(n.icon, 22), h('span', label(n))));
  const onlineCount = h('b', '0');
  const onlinePill = h('a.pill.online-pill', { href: '#/duel', title: 'Hozir onlayn foydalanuvchilar' }, h('span.live-dot'), onlineCount, h('span.hide-sm', ' onlayn'));
  const connPill = h('span.pill.conn-pill', { hidden: true }, icon('wifiOff', 14), h('span.hide-sm', 'Ulanmoqda…'));
  const soundBtn = h('button.icon-btn', { type: 'button', title: 'Ovozni yoqish/oʻchirish', 'aria-label': 'Ovoz', onclick: toggleSound });
  const themeBtn = h('button.icon-btn', { type: 'button', title: 'Yorugʻ/qorongʻi rejim', 'aria-label': 'Mavzu rangi', onclick: toggleTheme });
  const role = user.isSuperadmin ? h('span.badge.owner.hide-sm', 'bosh admin')
    : user.isAdmin ? h('span.badge.admin.hide-sm', 'admin')
      : user.isTeacher ? h('span.badge.teacher.hide-sm', 'oʻqituvchi') : null;
  const userBox = h('div.user-box', { title: user.login }, avatar(user.login, 'sm'), h('span.user-name.hide-sm', user.login), role);
  const logoutBtn = h('button.icon-btn', { type: 'button', title: 'Chiqish', 'aria-label': 'Chiqish', onclick: logout }, icon('logout', 18));
  const header = h('header.app-header',
    h('div.header-inner',
      h('a.brand', { href: '#/duel' }, logoMark(30), h('span.brand-text', 'Test', h('b', 'Duel'))),
      h('nav.top-nav', topLinks),
      h('div.header-right', connPill, onlinePill, soundBtn, themeBtn, userBox, logoutBtn)));
  const bottom = h('nav.bottom-nav', bottomLinks);
  Object.assign(s, { header, bottom, onlineCount, connPill, soundBtn, themeBtn });
  paintSound(s);
  paintTheme(s);
  paintHeader(s);
}

function refreshNav() {
  if (!shell) return;
  const { header, bottom } = shell;
  buildNav(shell);
  header.replaceWith(shell.header);
  bottom.replaceWith(shell.bottom);
  if (current) setActiveNav(current.route.nav);
  fitHeader();
}

function setActiveNav(id) {
  if (!shell) return;
  for (const a of rootEl.querySelectorAll('[data-nav]')) a.classList.toggle('active', a.dataset.nav === id);
}

function paintHeader(s = shell) {
  if (!s) return;
  s.onlineCount.textContent = String(live.presence.online || 0);
  s.connPill.hidden = live.status === 'online';
  fitHeader(s);
}

function updateBanner() {
  if (!shell) return;
  const q = live.queue;
  const onDuelPage = current && current.path === '/duel';
  clearInterval(bannerTimer);
  if (!q || onDuelPage) {
    shell.banner.hidden = true;
    return;
  }
  const time = h('span.mono');
  const tick = () => {
    time.textContent = fmtClock((Date.now() - (q.localSince || Date.now())) / 1000);
  };
  tick();
  bannerTimer = setInterval(tick, 1000);
  shell.banner.replaceChildren(
    h('span.spinner.sm'),
    h('div.qb-text', h('b', 'Raqib kutilmoqda'), h('span.muted', ` · ${q.topicName || 'istalgan mavzu'} · `), time),
    h('a.btn.primary.sm', { href: '#/duel' }, 'Ochish'),
    h('button.icon-btn', { type: 'button', title: 'Bekor qilish', 'aria-label': 'Kutishni bekor qilish', onclick: () => live.leaveQueue() }, icon('x', 16)));
  shell.banner.hidden = false;
}

function currentTheme() {
  return document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}

function toggleTheme() {
  const next = currentTheme() === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem('td-theme', next);
  } catch {
    /* e'tiborsiz */
  }
  paintTheme(shell);
}

function paintTheme(s) {
  if (s) s.themeBtn.replaceChildren(icon(currentTheme() === 'dark' ? 'sun' : 'moon', 18));
}

function toggleSound() {
  setSoundOn(!isSoundOn());
  paintSound(shell);
  if (isSoundOn()) beep('correct');
}

function paintSound(s) {
  if (s) s.soundBtn.replaceChildren(icon(isSoundOn() ? 'volume' : 'mute', 18));
}

let titleTimer = null;
function flashTitle(text) {
  if (!document.hidden) return;
  clearInterval(titleTimer);
  let on = false;
  titleTimer = setInterval(() => {
    on = !on;
    document.title = on ? text : baseTitle;
  }, 900);
  const stop = () => {
    clearInterval(titleTimer);
    document.title = baseTitle;
    document.removeEventListener('visibilitychange', stop);
  };
  document.addEventListener('visibilitychange', stop);
}

// ------------------------------------------------------------ kirish/chiqish
function onLogin(user) {
  state.user = user;
  shell = null;
  live.connect();
  const invite = sessionStorage.getItem('td-invite');
  sessionStorage.removeItem('td-invite');
  const next = sessionStorage.getItem('td-next');
  sessionStorage.removeItem('td-next');
  navigate(invite ? `/invite/${encodeURIComponent(invite)}` : next && /^\/silkroad\/[A-Z0-9]{1,12}$/.test(next) ? next : '/duel');
}

/** Foydalanuvchiga xos, qurilmada qolgan ma'lumotlar (umumiy kompyuterda keyingi foydalanuvchiga qolmasin).
 * Mavzu/ovoz kabi interfeys sozlamalari shaxsiy emas — ular qoldiriladi. */
function clearUserData() {
  try {
    sessionStorage.removeItem('td-practice'); // tugallanmagan mashq: savollar va berilgan javoblar
  } catch {
    /* saqlash imkoni yo'q — e'tiborsiz */
  }
}

async function logout() {
  if (inActiveDuel()) {
    if (!(await confirmLeave())) return;
    live.leaveDuel();
  } else if (live.queue) {
    live.leaveQueue();
  }
  await new Promise((r) => setTimeout(r, 80));
  try {
    await api('/api/auth/logout', { method: 'POST' });
  } catch {
    /* baribir chiqamiz */
  }
  live.disconnect();
  clearUserData();
  state.user = null;
  shell = null;
  navigate('/login');
}

// ------------------------------------------------------ global hodisalar
live.on('change', (kind) => {
  paintHeader();
  if (['queue', 'hello', 'duel:start', 'duel:end', 'duel:cancel', 'status'].includes(kind)) updateBanner();
});

live.on('duel:start', () => {
  beep('match');
  flashTitle('⚔ Raqib topildi!');
  if (!current || current.path !== '/duel') navigate('/duel');
});

live.on('duel:feedback', (fb) => beep(fb.correct ? 'correct' : 'wrong'));

live.on('duel:end', (r) => {
  beep(r.result === 'win' ? 'win' : r.result === 'draw' ? 'draw' : 'lose');
  if (r.result === 'win') confetti();
  if (!current || current.path !== '/duel') {
    const label = { win: 'Gʻalaba! 🏆', lose: 'Magʻlubiyat', draw: 'Durang' }[r.result];
    toast(`Duel yakunlandi: ${label} (${r.me.correct}:${r.opp.correct})`, r.result === 'win' ? 'success' : 'info', 7000);
  }
});

const SIGNED_OUT = {
  blocked: 'Akkauntingiz administrator tomonidan bloklandi',
  deleted: 'Akkauntingiz oʻchirildi',
  password: 'Parolingiz administrator tomonidan oʻzgartirildi — yangi parol bilan kiring',
};

live.on('unauthorized', (reason) => {
  if (!state.user) return;
  state.user = null;
  shell = null;
  live.disconnect();
  clearUserData();
  toast(SIGNED_OUT[reason] || 'Sessiya muddati tugagan. Qaytadan kiring', reason === 'blocked' || reason === 'deleted' ? 'error' : 'warning', 7000);
  navigate('/login');
});

// Administrator foydalanuvchi huquqlarini o'zgartirdi — menyuni darhol yangilaymiz.
live.on('account', (d) => {
  if (!state.user || !d) return;
  const next = { ...state.user };
  if (typeof d.isAdmin === 'boolean') next.isAdmin = d.isAdmin;
  if (typeof d.isTeacher === 'boolean') next.isTeacher = d.isTeacher;
  const adminChanged = next.isAdmin !== state.user.isAdmin;
  const teacherChanged = next.isTeacher !== state.user.isTeacher;
  if (!adminChanged && !teacherChanged) return;
  state.user = next;
  refreshNav();
  if (adminChanged) {
    toast(next.isAdmin ? 'Sizga administrator huquqi berildi — «Boshqaruv» boʻlimi ochildi' : 'Administrator huquqingiz olib qoʻyildi', 'info', 6000);
  } else {
    toast(next.isTeacher ? 'Sizga oʻqituvchi huquqi berildi — «Oʻyinlar» boʻlimi ochildi' : 'Oʻqituvchi huquqingiz olib qoʻyildi', 'info', 6000);
  }
  if (current && !allowed(current.route)) navigate('/duel');
});
setUnauthorizedHandler(() => live.emit('unauthorized'));
reportErrors('app');

// Sayt yangilandi (server boshqa versiyani aytdi): pastda doimiy, xalaqit bermaydigan eslatma — foydalanuvchi o'zi
// qulay paytda yangilaydi (o'qituvchi o'yin o'rtasida bo'lishi mumkin; yangilansa, o'yin ekrani qayta ulanadi).
setNewReleaseHandler(() => {
  if (document.querySelector('.update-banner')) return;
  document.body.append(h('div.update-banner', { role: 'status' },
    icon('zap', 18),
    h('span', 'Sayt yangilandi — yangi versiyani yuklash uchun sahifani yangilang'),
    h('button.btn.primary.sm', { type: 'button', onclick: () => location.reload() }, 'Yangilash')));
});

window.addEventListener('beforeunload', (e) => {
  if (inActiveDuel()) {
    e.preventDefault();
    e.returnValue = '';
  }
});

// ------------------------------------------------------------------ start
async function boot() {
  initAudio();
  try {
    const r = await api('/api/auth/me');
    state.user = r.user || null;
    state.registrationOpen = r.registrationOpen !== false;
  } catch (e) {
    toast(e.message, 'error');
  }
  if (state.user) live.connect();
  window.addEventListener('hashchange', onHashChange);
  render();
}

boot();
