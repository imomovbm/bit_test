// Ipak Yoʻli: WebSocket (/ws/silkroad) mijozi — ulanish, kechikish bilan avtomatik qayta ulanish, ping, server soati.
// Tarmoq uzilsa oʻyin buzilmaydi: qayta ulangach `hello()` (join) yuboriladi va server oʻsha oʻringa qaytaradi.
import { serverClock } from '../octagon/common.js';

export const PROTOCOL_VERSION = 1;   // app/silkroad.PROTOCOL_VERSION bilan bir xil

// Server yopgan kodlar: qayta ulanilmaydi (4000 chiqdi, 4001 boshqa oynada ochildi, 4002 chiqarildi, 4003 xona yopildi, 4401 sessiya)
const TERMINAL = new Set([4000, 4001, 4002, 4003, 4401]);

/**
 * hello(): ulanganda yuboriladigan {t, d} (yoki null); onOpen(send): ulanganda qoʻshimcha xabarlar uchun;
 * onMessage(t, d); onStatus('online' | 'offline' | 'restarting' | 'closed', kod).
 */
export function openSocket({ hello, onOpen, onMessage, onStatus }) {
  const clock = serverClock();
  let ws = null;
  let retry = 0;
  let timer = 0;
  let stopped = false;

  function open() {
    clearTimeout(timer);
    if (ws || stopped) return;
    const sock = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/silkroad`);
    ws = sock;
    const raw = (t, d = {}) => {
      if (sock.readyState === WebSocket.OPEN && ws === sock) sock.send(JSON.stringify({ t, d }));
    };
    sock.onopen = () => {
      retry = 0;
      onStatus('online', 0);
      clock.request(raw);
      const first = hello ? hello() : null;
      if (first) raw(first.t, first.d);
      if (onOpen) onOpen(raw);
    };
    sock.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (!msg || typeof msg.t !== 'string') return;
      if (msg.t === 'sync') clock.onSync(msg.d);
      else onMessage(msg.t, msg.d || {});
    };
    sock.onclose = (ev) => {
      if (ws !== sock) return;
      ws = null;
      if (stopped) return;
      if (TERMINAL.has(ev.code)) {
        stopped = true;
        onStatus('closed', ev.code);
        return;
      }
      onStatus(ev.code === 1012 ? 'restarting' : 'offline', ev.code);
      const base = ev.code === 4008 ? 8000 : Math.min(5000, 400 * 2 ** retry);   // 4008: juda koʻp ulanish/xabar — sekinroq
      timer = setTimeout(open, base + Math.random() * 300);
      retry = Math.min(retry + 1, 6);
    };
  }

  const wake = () => {
    if (!document.hidden && !ws && !stopped) {
      retry = 0;
      open();
    }
  };
  const pingTimer = setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send('{"t":"ping","d":{}}');
  }, 20000);
  document.addEventListener('visibilitychange', wake);
  window.addEventListener('online', wake);
  open();

  return {
    clock,
    /** Xabar yuboradi; ulanish yoʻq boʻlsa — false (chaqiruvchi foydalanuvchiga aytadi). */
    send(t, d = {}) {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ t, d }));
        return true;
      }
      return false;
    },
    get online() {
      return !!ws && ws.readyState === WebSocket.OPEN;
    },
    /** «Shu yerda davom etish»: toʻxtatilgan ulanishni qayta ochadi. */
    restart() {
      stopped = false;
      retry = 0;
      open();
    },
    close() {
      stopped = true;
      clearTimeout(timer);
      clearInterval(pingTimer);
      document.removeEventListener('visibilitychange', wake);
      window.removeEventListener('online', wake);
      if (ws) {
        const sock = ws;
        ws = null;
        sock.close();
      }
    },
  };
}
