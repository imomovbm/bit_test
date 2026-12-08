// Ipak Yoʻli: faqat shu oʻyinda ishlatiladigan kichik chiziqli belgilar (asosiy lib.js hajmini oshirmaslik uchun alohida).
const PATHS = {
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  coin: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/>',
  bulb: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  scroll: '<path d="M8 4h10a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H8"/><path d="M8 4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2M10 9h6M10 13h6"/>',
  card: '<rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M10 9a2 2 0 1 1 3 1.7c-.8.5-1 .9-1 1.6M12 16h.01"/>',
  tick: '<path d="M20 6 9 17l-5-5"/>',
  cross: '<path d="M18 6 6 18M6 6l12 12"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  house: '<path d="M4 20V10l8-6 8 6v10z"/><path d="M10 20v-5h4v5"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  wifiOff: '<path d="M2 2l20 20"/><path d="M8.5 16.5a5 5 0 0 1 7 0"/><path d="M5 13a10 10 0 0 1 5.2-2.7M16.8 11.3A10 10 0 0 1 19 13"/><path d="M12 20h.01"/>',
};

/** Belgi (inline SVG, rangi — currentColor). */
export function ico(name, size = 18) {
  const span = document.createElement('span');
  span.className = 'sr-i';
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" focusable="false">${PATHS[name] || ''}</svg>`;
  return span;
}
