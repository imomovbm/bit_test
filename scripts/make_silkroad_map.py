"""Ipak Yo'li xaritasi: O'zbekiston viloyatlari konturi -> static/js/silkroad/map.js (inline SVG yo'llari).

Manba: Natural Earth «Admin 1 – States, Provinces» (ommaviy mulk / public domain, https://www.naturalearthdata.com).
Faylni (ne_10m_admin_1_states_provinces.geojson, ~40 MB) alohida papkaga yuklab oling va yo'lini bering:

    python3 -I scripts/make_silkroad_map.py --src /yo'l/ne_10m_admin_1_states_provinces.geojson

Natija ilovaning o'zida (tashqi rasmlar yo'q): 14 viloyat, soddalashtirilgan. Soddalashtirish viloyatlar chegarasida
YAXLIT: umumiy chegara bir marta soddalashtiriladi (yoylar bo'yicha), shuning uchun qo'shni viloyatlar orasida tirqish va
ustma-ust tushish bo'lmaydi. Katta xatolik chegarasi — TOLERANCE (xarita birligida; xarita eni 1000 birlik ≈ 1400 km).
Natija faylini qo'lda tahrirlamang — shu skriptni qayta ishga tushiring.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

WIDTH = 1000.0           # xarita eni (SVG birligi)
TOLERANCE = 0.9          # Ramer–Douglas–Peucker chegarasi (SVG birligi ≈ 1,3 km)
MIN_AREA = 0.15          # shundan kichik (kv. daraja) bo'laklar (eksklavlar) tashlanadi
IDS = {  # ISO 3166-2 -> qisqa id (static/js/silkroad va app/silkroad_data.py shu idlardan foydalanadi)
    "UZ-QR": "qr", "UZ-XO": "xo", "UZ-BU": "bu", "UZ-NW": "nw", "UZ-SA": "sa", "UZ-QA": "qa", "UZ-SU": "su",
    "UZ-JI": "ji", "UZ-SI": "si", "UZ-TO": "to", "UZ-TK": "tk", "UZ-FA": "fa", "UZ-AN": "an", "UZ-NG": "ng",
}


def ring_area(ring: list[list[float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2


def rdp(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Ramer–Douglas–Peucker (iterativ): ochiq yo'l, uchlari saqlanadi."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = points[a], points[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        far, far_i = -1.0, -1
        for i in range(a + 1, b):
            px, py = points[i]
            d = math.hypot(px - ax, py - ay) if norm == 0 else abs(dx * (ay - py) - (ax - px) * dy) / norm
            if d > far:
                far, far_i = d, i
        if far > eps:
            keep[far_i] = True
            stack.append((a, far_i))
            stack.append((far_i, b))
    return [p for p, k in zip(points, keep) if k]


def split_arcs(rings: dict[str, list[list[tuple[float, float]]]]):
    """Har bir halqani chorrahalarda yoylarga bo'ladi. Chorraha — bir nechta halqada uchraydigan va qo'shnilari
    (oldingi/keyingi nuqta) turlicha bo'lgan nuqta."""
    seen: dict[tuple, set] = {}
    for pid, rs in rings.items():
        for ri, ring in enumerate(rs):
            n = len(ring)
            for i, p in enumerate(ring):
                seen.setdefault(p, set()).add((pid, ri, frozenset((ring[i - 1], ring[(i + 1) % n]))))
    junction = {p for p, s in seen.items() if len({(a, b) for a, b, _ in s}) > 1 and len({c for _, _, c in s}) > 1}
    out: dict[str, list[list[list[tuple]]]] = {}
    for pid, rs in rings.items():
        out[pid] = []
        for ring in rs:
            idx = [i for i, p in enumerate(ring) if p in junction] or [0]
            arcs = []
            for a, b in zip(idx, idx[1:] + [idx[0] + len(ring)]):
                arcs.append([ring[k % len(ring)] for k in range(a, b + 1)])
            out[pid].append(arcs)
    return out


def simplify_arcs(arcs_by_province, eps: float):
    cache: dict[tuple, list] = {}
    result: dict[str, list[list[tuple]]] = {}
    for pid, rings in arcs_by_province.items():
        result[pid] = []
        for arcs in rings:
            ring: list[tuple] = []
            for arc in arcs:
                fwd, rev = tuple(arc), tuple(reversed(arc))
                key = min(fwd, rev)               # yo'nalishdan mustaqil kalit: qo'shni viloyat bir xil natija oladi
                if key not in cache:
                    cache[key] = rdp(list(key), eps)
                simple = cache[key] if fwd == key else list(reversed(cache[key]))
                ring.extend(simple[:-1])
            result[pid].append(ring)
    return result


def path_d(ring: list[tuple[float, float]]) -> str:
    def fmt(v: float) -> str:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return "M" + "L".join(f"{fmt(x)} {fmt(y)}" for x, y in ring) + "Z"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="ne_10m_admin_1_states_provinces.geojson yo'li")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "static/js/silkroad/map.js"))
    args = ap.parse_args()
    data = json.loads(Path(args.src).read_text(encoding="utf-8"))
    feats = [f for f in data["features"] if f["properties"].get("admin") == "Uzbekistan"]
    raw: dict[str, list[list[list[float]]]] = {}
    for f in feats:
        pid = IDS[f["properties"]["iso_3166_2"]]
        geom = f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        raw[pid] = [poly[0] for poly in polys if ring_area(poly[0]) >= MIN_AREA]   # faqat tashqi halqalar (teshiksiz)
        dropped = len(polys) - len(raw[pid])
        if dropped:
            print(f"  {pid}: {dropped} ta kichik eksklav tashlandi")
    lons = [p[0] for rs in raw.values() for r in rs for p in r]
    lats = [p[1] for rs in raw.values() for r in rs for p in r]
    lon0, lat1 = min(lons), max(lats)
    mid = (min(lats) + max(lats)) / 2
    ky = WIDTH / ((max(lons) - lon0) * math.cos(math.radians(mid)))     # birlik / daraja (bo'yi)
    kx = ky * math.cos(math.radians(mid))                               # birlik / daraja (uzunlik)
    height = (lat1 - min(lats)) * ky

    def project(p):
        return (round((p[0] - lon0) * kx, 4), round((lat1 - p[1]) * ky, 4))

    rings = {pid: [[project(p) for p in ring[:-1]] for ring in rs] for pid, rs in raw.items()}
    before = sum(len(r) for rs in rings.values() for r in rs)
    simple = simplify_arcs(split_arcs(rings), TOLERANCE)
    after = sum(len(r) for rs in simple.values() for r in rs)
    paths = {pid: "".join(path_d(r) for r in rs) for pid, rs in sorted(simple.items())}
    body = ",\n".join(f"    {pid}: '{d}'" for pid, d in paths.items())
    js = f"""// Avtomatik yaratilgan (scripts/make_silkroad_map.py) — qoʻlda tahrirlamang.
// Manba: Natural Earth admin-1 (ommaviy mulk / public domain), soddalashtirilgan: {before} -> {after} nuqta.
// Proyeksiya: x = (lon - lon0) * kx, y = (lat1 - lat) * ky.
export const MAP = {{
  w: {WIDTH:g},
  h: {height:.1f},
  lon0: {lon0:.4f},
  lat1: {lat1:.4f},
  kx: {kx:.4f},
  ky: {ky:.4f},
  provinces: {{
{body},
  }},
}};

/** [boylam, kenglik] -> [x, y] (xarita birligida). */
export function project(lon, lat) {{
  return [(lon - MAP.lon0) * MAP.kx, (MAP.lat1 - lat) * MAP.ky];
}}
"""
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(js, encoding="utf-8")
    print(f"{out}: {len(js)} bayt, {len(paths)} viloyat, nuqtalar {before} -> {after}, o'lcham {WIDTH:g} x {height:.1f}")


if __name__ == "__main__":
    main()
