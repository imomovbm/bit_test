// Ipak Yoʻli (Silk Road) marshruti: #/silkroad — bosh sahifa; #/silkroad/KOD — xona (kutish -> oʻyin -> hisobot).
// Butun modul kechiktirib yuklanadi (app.js dagi lazyView): oddiy sahifalar bu kodni yuklamaydi. Uslublar ham shu yerda yuklanadi.
import { h, icon, toast, emptyState, spinner } from '../lib.js';
import { api } from '../api.js';
import { homeScreen } from '../silkroad/home.js';
import { createLobby } from '../silkroad/lobby.js';
import { createGame } from '../silkroad/game.js';
import { openSocket, PROTOCOL_VERSION } from '../silkroad/net.js';
import { T } from '../silkroad/text.js';
import { normCode, CODE_RE } from '../silkroad/rules.js';

// ---------------------------------------------------------------- uslublar (bir marta, kechiktirib)
let cssReady = null;
function loadStyles() {
  if (cssReady) return cssReady;
  const href = new URL('../../css/silkroad.css', import.meta.url).href;
  cssReady = new Promise((resolve) => {
    if ([...document.querySelectorAll('link[rel="stylesheet"]')].some((l) => l.href === href)) {
      resolve();
      return;
    }
    const link = h('link', { rel: 'stylesheet', href });
    link.addEventListener('load', resolve);
    link.addEventListener('error', resolve);        // uslubsiz ham ishlaydi (xunukroq): sahifa qotib qolmasin
    document.head.append(link);
    setTimeout(resolve, 3000);
  });
  return cssReady;
}

const reducedMotion = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

export function silkroadView(root, params, ctx) {
  let dead = false;
  let stop = null;
  root.append(h('div.card', spinner(T.loading)));
  loadStyles().then(() => {
    if (dead) return;
    root.replaceChildren();
    stop = params.code ? roomScreen(root, params.code, ctx) : homeScreen(root, ctx);
  });
  return () => {
    dead = true;
    if (stop) stop();
    document.body.classList.remove('sr-immersive');
  };
}

// ================================================================ xona
function roomScreen(root, rawCode, ctx) {
  const code = normCode(rawCode);
  const stage = h('div.sr-stage');
  const conn = h('div.sr-conn', { role: 'status', hidden: true });
  root.append(conn, stage);
  if (!CODE_RE.test(code)) {
    panel('alert', T.errTitle, T.err.code, [homeBtn()]);
    return () => {};
  }

  let info = null;            // /api/silkroad/info: sozlamalar chegaralari, mavzular, oʻyin nomi
  let last = null;            // oxirgi holat xabari
  let lobby = null;
  let game = null;
  let dead = false;
  let spectate = false;
  let leaving = 0;
  const assets = { board: null, qr: null, joinUrl: '' };

  const sock = openSocket({
    hello: () => ({ t: spectate ? 'watch' : 'join', d: { v: PROTOCOL_VERSION, code } }),
    onMessage,
    onStatus,
  });

  async function loadInfo(tries = 0) {
    try {
      info = await api('/api/silkroad/info');
      if (!dead && last) render(last);
    } catch (e) {
      if (!dead && tries < 3) setTimeout(() => loadInfo(tries + 1), 1500 * (tries + 1));
    }
  }
  loadInfo();

  const name = () => (info && info.nameUz) || T.fallbackName;

  function homeBtn() {
    return h('button.btn.primary', { type: 'button', onclick: () => ctx.navigate('/silkroad') }, icon('left', 16), T.goHome);
  }

  function dispose() {
    if (lobby) lobby.destroy();
    if (game) game.destroy();
    lobby = null;
    game = null;
    document.body.classList.remove('sr-immersive');
  }

  function panel(ic, title, text, actions) {
    dispose();
    stage.replaceChildren(emptyState(ic, title, text, h('div.sr-panel-actions', actions)));
  }

  // ---------------------------------------------------------------- holat
  function render(msg) {
    if (dead) return;
    if (msg.status === 'lobby') {
      if (game) dispose();
      if (!lobby) {
        lobby = createLobby({
          send: (t, d) => sock.send(t, d), assets: () => assets, leave, name: name(),
          get info() {
            return info || fallbackInfo();                  // keyinroq kelsa, kutish xonasi uni oʻzi oladi
          },
        });
        stage.replaceChildren(lobby.el);
      }
      lobby.update(msg);
      return;
    }
    if (!game) {
      if (lobby) {
        lobby.destroy();
        lobby = null;
      }
      game = createGame({
        send: (t, d) => sock.send(t, d), clock: sock.clock, board: assets.board, name: name(), reduced: reducedMotion,
        onLeave: leave, onHome: home, onAgain: home,
      });
      stage.replaceChildren(game.el);
      document.body.classList.add('sr-immersive');
    }
    game.update(msg);
  }

  /** Server maʼlumoti kelmagan boʻlsa — ega sozlamalarni tahrirlay olmaydi, lekin kutish xonasi va oʻyin ishlayveradi. */
  function fallbackInfo() {
    return { limits: null, topics: [], minQuestions: 8, nameUz: T.fallbackName };
  }

  function onMessage(t, d) {
    if (dead) return;
    if (t === 's') {
      if (d.board) assets.board = d.board;
      if (d.qr) assets.qr = d.qr;
      if (d.joinUrl) assets.joinUrl = d.joinUrl;
      last = d;
      render(d);
    } else if (t === 'e') {
      onError(d);
    } else if (t === 'k') {
      onKicked(d.r);
    } else if (t === 'reload') {
      panel('refresh', T.reloadTitle, T.reloadText, [h('button.btn.primary', { type: 'button', onclick: () => location.reload() }, icon('refresh', 16), T.reload)]);
    }
  }

  async function onError(d) {
    const text = T.err[d.c] || d.m || T.errTitle;
    if (last) {
      toast(text, 'error', 4500);
      return;
    }
    const actions = [homeBtn()];
    if (d.c === 'started' && ctx.user && ctx.user.isTeacher) {
      actions.unshift(h('button.btn.accent', { type: 'button', onclick: () => { spectate = true; sock.send('watch', { v: PROTOCOL_VERSION, code }); } }, icon('eye', 16), T.watch));
      panel('eye', T.watchTitle, `${text}. ${T.watchText}`, actions);
      return;
    }
    if (d.c === 'busy') {
      try {
        const i = await api('/api/silkroad/info');
        if (i.myRoom && !dead) actions.unshift(h('a.btn.accent', { href: `#/silkroad/${i.myRoom.code}` }, T.goMyRoom));
      } catch {
        /* bosh sahifa tugmasi yetarli */
      }
    }
    if (!dead) panel('alert', T.errTitle, text, actions);
  }

  function onKicked(reason) {
    if (reason === 'left') {
      home();
    } else if (reason === 'replaced') {
      panel('users', T.replacedTitle, T.replacedText, [h('button.btn.primary', { type: 'button', onclick: () => { last = null; stage.replaceChildren(spinner(T.loading)); sock.restart(); } }, T.replacedGo), homeBtn()]);
    } else if (reason === 'kicked') {
      panel('x', T.kickedTitle, '', [homeBtn()]);
    } else if (reason !== 'restart') {
      panel('flag', T.closedTitle, T.closedText, [homeBtn()]);
    }
  }

  function onStatus(status, closeCode) {
    if (dead) return;
    if (status === 'online') {
      conn.hidden = true;
      return;
    }
    if (status === 'offline' || status === 'restarting') {
      conn.replaceChildren(icon('wifiOff', 16), h('span', status === 'restarting' ? T.restarting : T.reconnecting));
      conn.hidden = false;
      return;
    }
    if (closeCode === 4401) {
      toast(T.sessionEnded, 'warning');
      api('/api/silkroad/info').catch(() => {});         // sessiya haqiqatan tugagan boʻlsa — ilova «kirish» sahifasiga oʻtkazadi
    }
  }

  // ---------------------------------------------------------------- chiqish
  function leave() {
    if (!sock.send('leave')) {
      home();
      return;
    }
    clearTimeout(leaving);
    leaving = setTimeout(home, 1500);                 // server `k: left` yuborishi kerak; yuborilmasa ham chiqamiz
  }

  function home() {
    ctx.navigate('/silkroad');
  }

  return () => {
    dead = true;
    clearTimeout(leaving);
    sock.close();
    dispose();
  };
}
