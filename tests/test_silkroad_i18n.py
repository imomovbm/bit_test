"""«Ipak Yo'li» matnlari (i18n): o'yin ekrani matnlari bitta jadvalda — static/js/silkroad/text.js (`T`). Kodda qattiq yozilgan
matn yo'q. Tekshiruv: ishlatilgan har bir `T.kalit` jadvalda bor (ekranda "undefined" chiqmaydi), hech bir matn bo'sh emas,
va serverdagi har bir identifikator (katak, karta, hudud, xato kodi, xona holati, hodisa) uchun mijozda matn bor — yangi katak
yoki karta qo'shilsa, matni qo'shilmaguncha shu test yiqiladi."""
import re
from pathlib import Path

import pytest

from app import silkroad_data as D

ROOT = Path(__file__).resolve().parent.parent
TEXT_FILE = ROOT / "static/js/silkroad/text.js"
CLIENT = sorted((ROOT / "static/js/silkroad").glob("*.js")) + [ROOT / "static/js/views/silkroad.js"]


def table() -> str:
    src = TEXT_FILE.read_text(encoding="utf-8")
    start = src.index("\nconst T = {\n") + 1
    end = src.index("\n};\n", start)
    return src[start:end]


def top_level_keys(block: str) -> set[str]:
    return set(re.findall(r"^  ([A-Za-z_$][\w$]*):", block, re.M))


def nested(block: str, name: str) -> set[str]:
    """`  name: {` … `  },` ichidagi kalitlar (4 bo'sh joy bilan boshlanadigan)."""
    start = block.index(f"\n  {name}: {{\n") + 1
    end = block.index("\n  },", start)
    return set(re.findall(r"^    ([A-Za-z_$][\w$]*):", block[start:end], re.M))


def test_text_table_exists_and_is_nonempty():
    assert len(top_level_keys(table())) > 100


def test_every_used_string_key_exists():
    keys = top_level_keys(table())
    used: dict[str, set[str]] = {}
    for path in CLIENT:
        if path == TEXT_FILE:
            continue
        for name in re.findall(r"(?<![\w$.])T\.([A-Za-z_$][\w$]*)", path.read_text(encoding="utf-8")):
            used.setdefault(name, set()).add(path.name)
    assert used
    missing = {k: sorted(v) for k, v in used.items() if k not in keys}
    assert not missing, f"jadvalda yo'q: {missing}"


def test_no_unused_strings():
    """Ishlatilmaydigan matn — o'lik kod (tarjimonga ortiqcha ish): har bir kalit biror joyda ishlatilishi kerak."""
    keys = top_level_keys(table())
    src = "\n".join(p.read_text(encoding="utf-8") for p in CLIENT if p != TEXT_FILE)
    used = set(re.findall(r"(?<![\w$.])T\.([A-Za-z_$][\w$]*)", src))
    # jadval ichida bir matn boshqasini ishlatishi mumkin (this.x emas, lekin T.x yoki x(...) — bu yerda faqat tashqi ishlatish sanaladi)
    unused = sorted(keys - used)
    assert not unused, f"ishlatilmaydi: {unused}"


def test_no_empty_strings():
    assert not re.search(r":\s*(''|\"\"|``)\s*,", table())


def test_every_tile_has_a_name():
    names = nested(table(), "tiles")
    ids = {t["id"] for t in D.TILES if "id" in t}
    assert ids and not ids - names, f"katak nomi yo'q: {sorted(ids - names)}"
    assert not names - ids, f"serverda yo'q katak: {sorted(names - ids)}"


def test_every_tile_kind_has_a_name():
    kinds = nested(table(), "kinds")
    assert not {t["k"] for t in D.TILES} - kinds


def test_every_region_has_a_name():
    regions = nested(table(), "regions")
    assert not set(D.REGIONS) - regions, sorted(set(D.REGIONS) - regions)


def test_every_luck_card_has_a_text():
    cards = nested(table(), "cards")
    ids = {c["id"] for c in D.CARDS}
    assert ids and not ids - cards, f"karta matni yo'q: {sorted(ids - cards)}"
    assert not cards - ids, f"serverda yo'q karta: {sorted(cards - ids)}"


def test_every_server_error_code_has_a_client_text():
    """Mijoz xatoni o'z jadvalidan ko'rsatadi (server matni zaxira): hub va dvigatel yuboradigan har bir kod uchun matn bo'lsin."""
    errs = nested(table(), "err")
    hub = (ROOT / "app/silkroad.py").read_text(encoding="utf-8")
    engine = (ROOT / "app/silkroad_engine.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'SilkRoadError\("([a-z_]+)"', hub)) | set(re.findall(r'^    "([a-z_]+)": "', hub[hub.index("TEXT = {"):hub.index("class SilkRoadError")], re.M))
    codes |= set(re.findall(r'EngineError\("([a-z_]+)"', engine))
    codes -= {"bank", "choice_none"}                      # ichki: mijozga to'g'ridan-to'g'ri yetmaydi (hub "bad" ga aylantiradi)
    assert codes
    assert not codes - errs, f"xato kodi uchun matn yo'q: {sorted(codes - errs)}"


def test_every_question_purpose_has_texts():
    block = table()
    purposes = {"turn", "jail", "rent", "upgrade", "review"}
    assert not purposes - nested(block, "purpose")
    assert not purposes - nested(block, "purposeHint")


def test_report_reasons_and_room_events_are_named():
    block = table()
    assert {"rounds", "limit", "last"} <= nested(block, "reportReason")
    engine = (ROOT / "app/silkroad_engine.py").read_text(encoding="utf-8")
    events = set(re.findall(r'"e": "([a-z_]+)"', engine))
    described = nested(block, "ev")
    # `out` — sabab bo'yicha ikkiga bo'linadi (bankrupt/left); `ask` savol varag'ida, `coins` — hamyon animatsiyasida ko'rsatiladi;
    # `luck_skip` — ichki himoya (karta ustiga karta): jurnalga yozilmaydi
    assert {"bankrupt", "left"} <= described
    exempt = {"out", "ask", "coins", "luck_skip"}
    assert not events - described - exempt, f"hodisa matni yo'q: {sorted(events - described - exempt)}"


@pytest.mark.parametrize("path", [p for p in CLIENT if p != TEXT_FILE], ids=lambda p: p.name)
def test_no_hardcoded_uzbek_sentences_in_ui_code(path):
    """O'yin ekrani kodida o'zbekcha matn yo'q (jadvaldan olinadi): tutuq belgisi (ʻ) yoki «Yaxshi» kabi so'zli satr topilmasin."""
    src = path.read_text(encoding="utf-8")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith(("//", "*", "/*")) and "//" not in line.split("'")[0])
    literals = re.findall(r"'([^'\n]{12,})'", code)
    bad = [s for s in literals if re.search(r"[ʻʼ]|\b(sizning|siz|tanga|oʻyin|xona|savol|navbat)\b", s, re.I)]
    assert not bad, f"{path.name}: qattiq yozilgan matn: {bad[:5]}"
