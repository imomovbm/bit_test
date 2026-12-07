// Ipak Yoʻli: oʻyin yakuni — yakuniy tartib va shaxsiy oʻquv hisoboti (aniqlik, eng uzun seriya, xato savollar toʻgʻri javobi bilan).
import { h, icon } from '../lib.js';
import { avatarEmoji } from '../octagon/common.js';
import { T } from './text.js';
import { standings, myResult } from './rules.js';

function ring(percent) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('class', 'sr-ring');
  svg.setAttribute('aria-hidden', 'true');
  for (const cls of ['track', 'bar']) {
    const c = document.createElementNS(ns, 'circle');
    c.setAttribute('cx', '50');
    c.setAttribute('cy', '50');
    c.setAttribute('r', '42');
    c.setAttribute('pathLength', '100');
    c.setAttribute('class', cls);
    if (cls === 'bar') {
      c.setAttribute('stroke-dasharray', `${Math.max(0, Math.min(100, percent))} 100`);
      c.setAttribute('transform', 'rotate(-90 50 50)');
    }
    svg.append(c);
  }
  return svg;
}

function placeBadge(place) {
  const b = h('span', { class: `sr-place p${Math.min(place, 4)}` }, place === 1 ? icon('crown', 16) : null, h('b', String(place)));
  b.append(h('span.oc-sr', T.placeN(place)));
  return b;
}

/** msg — oxirgi holat xabari (game.result, report), onHome/onAgain — tugmalar. Qaytaradi element. */
export function renderReport({ msg, onHome, onAgain }) {
  const g = msg.game;
  const res = g.result;
  const me = myResult(g);
  const winner = g.players[res.winner];
  const mine = msg.report || { missed: [] };

  const rows = standings(g).map((r) => {
    const p = r.player;
    const mineRow = g.you === r.seat;
    const out = r.out === 'bankrupt' ? T.outBankrupt : r.out === 'left' ? T.outLeft : null;
    return h('li', { class: `sr-stand-row${mineRow ? ' me' : ''}${out ? ' out' : ''}` },
      placeBadge(r.place),
      h('span.sr-seat-av', { 'aria-hidden': 'true' }, avatarEmoji(p.av)),
      h('span.sr-stand-name', h('b', p.nick), mineRow ? h('span.sr-tag', T.you) : null, out ? h('span.sr-tag.bad', out) : null,
        h('span.sr-stand-sub', `${T.colCoins}: ${r.coins} · ${T.colProps}: ${r.props} · ${T.colAcc}: ${r.acc}% · ${T.colStreak}: ${r.best}`)),
      h('span.sr-stand-worth', h('b', String(r.nw)), h('span.sr-hint', T.colWorth)));
  });

  const personal = me
    ? h('div.card.sr-study',
      h('h2.sr-h2', icon('book', 18), T.studyReport),
      h('div.sr-study-top',
        h('div.sr-acc', ring(me.acc), h('div.sr-acc-n', h('b', `${me.acc}%`), h('span.sr-hint', T.accuracy))),
        h('dl.sr-stats',
          h('div', h('dt', T.correctN), h('dd', String(me.correct))),
          h('div', h('dt', T.wrongN), h('dd', String(me.wrong))),
          h('div', h('dt', T.bestStreak), h('dd', String(me.best))),
          h('div', h('dt', T.fixedN), h('dd', String(me.fixed))))),
      h('h3.sr-h3', T.missedTitle),
      mine.missed.length
        ? h('div', h('p.sr-hint', T.missedLead),
          h('ol.sr-missed', mine.missed.map((q) => h('li', h('div.sr-missed-q', q.text),
            h('div.sr-missed-a', icon('check', 15), h('span', h('b', `${T.rightAnswer}: `), q.ans)),
            q.expl ? h('div.sr-hint', `${T.explanation}: ${q.expl}`) : null))))
        : h('p.sr-empty-ok', icon('sparkles', 18), T.missedEmpty),
      h('p.sr-hint.sr-saved', T.savedNote))
    : h('div.card', h('p.sr-hint', T.spectatorReport));

  return h('section.sr-report', { 'aria-labelledby': 'sr-report-h' },
    h('div.sr-report-head',
      h('div.sr-trophy', icon('trophy', 34)),
      h('h1', { id: 'sr-report-h' }, T.reportTitle),
      h('p.sr-hint', T.reportReason[res.reason] || ''),
      h('p.sr-winner', icon('crown', 18), T.winner(winner.nick))),
    h('div.card', h('h2.sr-h2', T.standings), h('ol.sr-stand', rows)),
    personal,
    h('div.sr-foot.center',
      h('button.btn.primary.lg', { type: 'button', onclick: onAgain }, icon('dice', 18), T.playAgain),
      h('button.btn.ghost.lg', { type: 'button', onclick: onHome }, icon('left', 18), T.goHome)));
}
