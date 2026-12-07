// DOM yordamchisi. `replaceChildren(null)` brauzerda «null» matnini chizadi (h() esa null/false ni tashlab ketadi) —
// shu sababli shartli bolalar bor joyda replaceChildren oʻrniga fill() ishlatiladi.

/** el ning ichini kids bilan almashtiradi; null, undefined, false, true va ichma-ich massivlar hisobga olinadi. */
export function fill(el, ...kids) {
  const out = [];
  const add = (k) => {
    if (k === null || k === undefined || k === false || k === true) return;
    if (Array.isArray(k)) k.forEach(add);
    else out.push(k);
  };
  kids.forEach(add);
  el.replaceChildren(...out);
}
