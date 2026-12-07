"""JS/CSS hajmi byudjeti (gzip): oshib ketsa — CI yiqiladi.

    python3 scripts/bundle_budget.py            # jadval va tekshiruv (0 — hammasi byudjet ichida, 1 — oshgan)

Har bir sahifa uchun birinchi yuklanishdagi JS (kirish moduli + uning statik importlari, app/assets.py bilan bir xil
hisob) va CSS, kechiktirib yuklanadigan har bir ko'rinish moduli alohida. Bundan tashqari o'quvchi sahifasi hech qachon
o'qituvchi/administrator kodini yuklamasligi tekshiriladi. Byudjetlar joriy hajmdan ~25% ortiq; spetsifikatsiyadagi
qat'iy chegara: o'quvchi sahifasi JS ≤ 100 KB (gzip). Byudjetni oshirish — ongli qaror (bu faylda, sabab bilan).

Ipak Yo'li («Silk Road») — kechiktirib yuklanadigan butun marshrut: kirish moduli + hamma statik importlar + CSS, spetsifikatsiya
bo'yicha ≤ 150 KB (gzip) — oshsa CI yiqiladi. Qo'shimcha kafolat (bayt emas, bog'liqlik bo'yicha — mashinaga bog'liq emas):
asosiy ilova, o'quvchi sahifasi (/play) va Octagon ko'rinishlari Ipak Yo'li kodini hech qachon statik import qilmaydi, ya'ni ular
shu o'yin tufayli o'smaydi.
"""
from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.assets import MODULE_SCRIPT_RE, AssetStore  # noqa: E402

KB = 1024
PAGES = {  # sahifa: (JS byudjeti, CSS byudjeti) — gzip baytlarda
    "play.html": (20 * KB, 10 * KB),     # o'quvchi (telefon, sekin tarmoq) — spetsifikatsiya: ≤ 100 KB
    "index.html": (56 * KB, 34 * KB),    # asosiy ilova (kirish, duel, mashq, reyting)
}
STUDENT_HARD_LIMIT = 100 * KB
ROUTE_HARD_LIMIT = 150 * KB  # spetsifikatsiya: o'yin marshruti (JS + CSS, gzip) ≤ 150 KB
ROUTES = {  # kechiktirib yuklanadigan marshrut: (kirish moduli, CSS fayllari, byudjet) — umumiy modullar (lib/api/octagon) ham hisobda
    "Ipak Yo'li": ("js/views/silkroad.js", ["css/silkroad.css"], 80 * KB),   # hozir ~63 KB; qat'iy chegara — 150 KB
}
SILKROAD_CODE = re.compile(r"^js/(silkroad/|views/silkroad\.js)")
# bu yuklanishlar Ipak Yo'li kodini o'z ichiga olmasligi shart (o'quvchi, asosiy ilova va boshqa o'yinlar uchun)
NO_SILKROAD = ("js/views/octagon.js", "js/octagon/audio.js", "js/views/balloon.js", "js/views/games.js", "js/views/admin.js")
LAZY = {  # kerak bo'lganda yuklanadigan ko'rinishlar (faqat o'z hajmi)
    "js/views/octagon.js": 19 * KB,      # 16 -> 19: ovoz boshqaruvi (tugma, slayder, sozlash, «Ovozni yoqish»), 15,0 -> 16,9 KB
    "js/octagon/audio.js": 13 * KB,      # ovoz (sintez + 5 trek): faqat o'qituvchining Octagon sahifasida, import() bilan
    "js/views/admin.js": 28 * KB,
    "js/views/balloon.js": 18 * KB,
    "js/views/games.js": 4 * KB,
}
STUDENT_FORBIDDEN = re.compile(r"^js/(views/|silkroad/|octagon/audio\.js|app\.js|api\.js|lib\.js|live\.js|topic-browser\.js|balloon-scene\.js)")


def gz(store: AssetStore, rels: list[str]) -> int:
    return sum(len(gzip.compress(store.files[r].body, 9, mtime=0)) for r in rels)


def main() -> int:
    store = AssetStore(ROOT / "static")
    rows, failed = [], []
    for page, (js_budget, css_budget) in PAGES.items():
        html = (ROOT / "static" / page).read_text(encoding="utf-8")
        entry = "js/" + MODULE_SCRIPT_RE.search(html).group(1)
        js = [entry, *store.static_imports(entry)]
        css = ["css/" + c for c in re.findall(r'href="/css/([^"]+)"', html)]
        rows.append((f"{page} JS ({len(js)} fayl)", gz(store, js), js_budget))
        rows.append((f"{page} CSS", gz(store, css), css_budget))
        leaked = [r for r in js if SILKROAD_CODE.match(r)]
        if leaked:
            failed.append(f"{page} Ipak Yo'li kodini boshidanoq yuklaydi (kechiktirilishi kerak): {leaked}")
        if page == "play.html":
            bad = [r for r in js if STUDENT_FORBIDDEN.match(r)]
            if bad:
                failed.append(f"o'quvchi sahifasi o'qituvchi/ilova kodini yuklaydi: {bad}")
            if gz(store, js) > STUDENT_HARD_LIMIT:
                failed.append("o'quvchi sahifasi JS > 100 KB (gzip)")
    for rel, budget in LAZY.items():
        rows.append((rel, gz(store, [rel]), budget))
        leaked = [r for r in [rel, *store.static_imports(rel)] if SILKROAD_CODE.match(r) and r != rel] if rel in NO_SILKROAD else []
        if leaked:
            failed.append(f"{rel} Ipak Yo'li kodini yuklaydi: {leaked}")
    for name, (entry, css, budget) in ROUTES.items():
        js = [entry, *store.static_imports(entry)]
        size = gz(store, js) + gz(store, css)
        rows.append((f"{name}: marshrut JS+CSS ({len(js)} fayl)", size, budget))
        if size > ROUTE_HARD_LIMIT:
            failed.append(f"{name}: marshrut {size / KB:.1f} KB > {ROUTE_HARD_LIMIT / KB:.0f} KB (spetsifikatsiya chegarasi)")
    width = max(len(r[0]) for r in rows)
    for name, size, budget in rows:
        mark = "OK " if size <= budget else "OSHDI"
        print(f"  {mark} {name:<{width}}  {size / KB:6.1f} KB  (byudjet {budget / KB:.0f} KB)")
        if size > budget:
            failed.append(f"{name}: {size / KB:.1f} KB > {budget / KB:.0f} KB")
    if failed:
        print("\nByudjet buzildi:\n  - " + "\n  - ".join(failed))
        return 1
    print("\nHammasi byudjet ichida.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
