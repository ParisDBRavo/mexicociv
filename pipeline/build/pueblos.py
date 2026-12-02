"""Pueblos Mágicos: all 177 SECTUR-designated cultural & historic towns of Mexico placed on the hex map.

Writes `web/data/pueblos.json` (~85 kB) with bilingual descriptions (`description_en`, `description_es`),
year designated, elevation, tags, municipio CVEGEO, and SUN metro link, plus `check(web_dir)` for `pipeline check`.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web
from .military import Locator, _is_num, _load

REQUIRES = ["_world", "pueblos_magicos", "inegi_boundaries", "cities.json"]
PRODUCES = ["pueblos.json"]

RULE = (
    "All 177 towns officially designated as Pueblos Mágicos by Mexico's Secretaría de Turismo (SECTUR, 2001–2023), "
    "recognizing living indigenous heritage, viceregal architecture, natural beauty and historic events. Ordered by "
    "year of designation and population so pioneer 2001 towns appear first when zoomed out and all 177 appear as you zoom in."
)


def build() -> None:
    world = load_interim("_world")
    pm_p = load_interim_payload("pueblos_magicos")
    raw_list = pm_p["data"]["pueblos"]
    loc = Locator(world)

    items = []
    for p in raw_list:
        lon, lat = p["lon"], p["lat"]
        x, y, cell = loc.place(lon, lat, rings=3)
        if cell < 0:
            continue
        county = loc.county_at(*loc.proj(lon, lat), cell)
        state = loc.state_of(county, cell)
        xs, ys = loc.settle(x, y, cell)
        items.append({
            "id": p["slug"],
            "name": p["name"],
            "short": p["name"].split(" de ")[0] if len(p["name"]) > 22 else p["name"],
            "state": state,
            "state_name": p["state_name"],
            "county": county,
            "cbsa": loc.cbsa_of.get(county) if county else None,
            "x": xs,
            "y": ys,
            "cell": cell,
            "year": int(p["year"]) if p.get("year") else None,
            "population": int(p["population"]) if p.get("population") else None,
            "elevation_m": int(p["elevation_m"]) if p.get("elevation_m") is not None else None,
            "tags": (p.get("tags") or [])[:5],
            "description_en": p.get("description_en") or "",
            "description_es": p.get("description_es") or "",
            "url": p.get("url") or "",
        })

    items.sort(key=lambda it: (it["year"] or 2099, -(it["population"] or 0), it["name"]))
    for rank, it in enumerate(items, 1):
        it["rank"] = rank

    by_state = Counter(it["state"] for it in items if it["state"])
    doc = {
        "version": 1,
        "vintage": pm_p.get("vintage") or "SECTUR Pueblos Mágicos (177 localidades, 2001–2023)",
        "sources": ["pueblos_magicos"],
        "rule": RULE,
        "count": len(items),
        "by_state": dict(sorted(by_state.items())),
        "pueblos": items,
    }
    write_web("pueblos.json", doc)
    print(f"    pueblos.json: {len(items)} Pueblos Mágicos across {len(by_state)} states")


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "pueblos.json"
    if not path.exists():
        return [("NOTE", "pueblos.json not built (optional)")]
    d = json.loads(path.read_text(encoding="utf-8"))
    world = _load(web_dir, "world.json") or {}
    cities = _load(web_dir, "cities.json") or []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    counties = {c["geoid"] for c in world.get("counties") or []}
    city_ids = {c["id"] for c in cities}

    def cell_ok(c):
        return (
            isinstance(c, int) and not isinstance(c, bool)
            and (not n_cells or 0 <= c < n_cells)
            and (not owner or (c < len(owner) and owner[c] >= 0))
        )

    bad = []
    if d.get("version") != 1:
        bad.append("version must be 1")
    pueblos = d.get("pueblos") or []
    if not pueblos or (len(counties) >= 100 and len(pueblos) < 170):
        bad.append(f"expected ~177 Pueblos Mágicos, got {len(pueblos)}")
    ids = set()
    for p in pueblos:
        pid = p.get("id")
        if not isinstance(pid, str) or pid in ids:
            bad.append(f"pueblo {pid!r}: missing or duplicate id")
        ids.add(pid)
        if not cell_ok(p.get("cell")) or not _is_num(p.get("x")) or not _is_num(p.get("y")):
            bad.append(f"pueblo {pid!r}: bad cell/x/y")
        if p.get("county") is not None and counties and p["county"] not in counties:
            bad.append(f"pueblo {pid!r}: county {p['county']} not in world.json")
        if p.get("cbsa") is not None and city_ids and p["cbsa"] not in city_ids:
            bad.append(f"pueblo {pid!r}: cbsa {p['cbsa']} not in cities.json")
        if not p.get("description_en") or not p.get("description_es"):
            bad.append(f"pueblo {pid!r}: missing bilingual description")
        yr = p.get("year")
        if yr is not None and (not isinstance(yr, int) or yr < 2001 or yr > 2030):
            bad.append(f"pueblo {pid!r}: bad designation year {yr!r}")
    out = [("FAIL", f"pueblos.json: {m}") for m in bad[:10]]
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"pueblos.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    if not bad:
        out.append(("PASS", f"pueblos.json: {len(pueblos)} Pueblos Mágicos across {len(d.get('by_state') or {})} states"))
    return out
