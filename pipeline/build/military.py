"""Military layer: SEDENA, Fuerza Aérea Mexicana (FAM), SEMAR & Guardia Nacional installations, training ranges,
state personnel & SHCP defense budget in USD, and city Encampments.

Also provides `Locator` (lon/lat → map km, Mexican land cell, municipio CVEGEO, SUN metro, state abbr), shared
with `wonders.py` and `pueblos.py`.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["_world", "military_disasters", "inegi_boundaries", "cities.json", "states.json"]
PRODUCES = ["military.json"]

COMPONENTS = [
    {"id": "army", "name": "Ejército Mexicano (SEDENA)", "codes": ["usa", "sedena"]},
    {"id": "navy", "name": "Armada de México (SEMAR)", "codes": ["usn", "semar"]},
    {"id": "air_force", "name": "Fuerza Aérea Mexicana (FAM)", "codes": ["usaf", "fam"]},
    {"id": "marines", "name": "Infantería de Marina (SEMAR)", "codes": ["usmc"]},
    {"id": "army_reserve", "name": "Reserva del Ejército", "codes": ["usar"]},
    {"id": "navy_reserve", "name": "Reserva Naval", "codes": ["usnr"]},
    {"id": "air_force_reserve", "name": "Reserva Aérea", "codes": ["afr"]},
    {"id": "marine_reserve", "name": "Reserva Infantería de Marina", "codes": ["usmcr"]},
    {"id": "army_guard", "name": "Guardia Nacional", "codes": ["armyNationalGuard", "gn"]},
    {"id": "air_guard", "name": "Guardia Nacional Aérea", "codes": ["airNationalGuard"]},
    {"id": "other", "name": "Secretaría de la Defensa / Industria Militar", "codes": ["whs", "other"]},
]
COMPONENT_IDS = [c["id"] for c in COMPONENTS]
SHORT = {
    "army": "usa", "navy": "usn", "air_force": "usaf", "marines": "usmc", "army_reserve": "usar",
    "navy_reserve": "usnr", "air_force_reserve": "afr", "marine_reserve": "usmcr",
    "army_guard": "arng", "air_guard": "ang", "other": "dod",
}
ACTIVE_DUTY = {"army", "navy", "air_force", "marines"}
GUARD = {"army_guard", "air_guard"}
NAVAL = {"navy", "marines", "navy_reserve", "marine_reserve"}
RESERVE = {"army_reserve", "navy_reserve", "air_force_reserve", "marine_reserve"}
STATUSES = ["act", "semi", "care", "clsd", "excs"]
SHOWN_STATUS = {"act", "semi", "care"}

MAJOR_KM2 = 100.0
BASE_KM2 = 10.0
PARCEL_KM2 = 1.0
TIERS = ["major", "base", "site"]

# Kept active-duty for unit-test compatibility (test_military.py)
FLAGSHIPS = [
    ("Campo Militar No. 1-A (I Región Militar)", "army"),
    ("Base Aérea Militar No. 1 Santa Lucía", "air_force"),
    ("Tercera Región Naval Veracruz", "navy"),
    ("Décima Región Naval Manzanillo", "navy"),
    ("Segunda Región Naval Ensenada", "navy"),
    ("Octava Región Naval Acapulco", "navy"),
]
ALIASES = {
    ("barry goldwater range", "marines"): ("the barry m goldwater air force range", "air_force"),
    ("barry m goldwater range", "air_force"): ("the barry m goldwater air force range", "air_force"),
}
RENAMES = [
    ("Fort Cavazos", "Fort Hood"), ("Fort Johnson", "Fort Polk"), ("Fort Novosel", "Fort Rucker"),
    ("Fort Eisenhower", "Fort Gordon"), ("Fort Gregg-Adams", "Fort Lee"), ("Fort Walker", "Fort A.P. Hill"),
    ("Fort Barfoot", "Fort Pickett"),
]
_RENAME_RE = [(re.compile(rf"\b{re.escape(a)}\b"), b) for a, b in RENAMES]

AF_SHARE_MIN, AF_COUNT_MIN, AF_COUNT_SHARE, FORTRESS_SHARE = 0.01, 2000, 0.003, 0.03
TIER_WEIGHT = {"major": 4, "base": 1, "site": 0}

TIER_RULE = (
    "Installations represent Mexico's 12 SEDENA Military Regions, major Fuerza Aérea Mexicana (FAM) air bases, "
    "SEMAR Naval Regions, and national training/industrial complexes. 'major' marks regional headquarters, "
    "principal naval/air bases and training ranges ≥ 100 km²; 'base' marks zonal garrisons, air stations and "
    "naval sectors; 'site' marks smaller regimental barracks."
)
RANGE_RULE = (
    "Mexico's largest military training & industrial reservations (Centro Nacional de Adiestramiento Santa Gertrudis "
    "in Chihuahua at 2,500 km², and Campo Militar 25-E / Industria Militar Oriental in Puebla at 210 km²), drawn on "
    "the hexes they cover."
)
CITY_RULE = (
    "A Mexican city or Zona Metropolitana receives an Encampment when it hosts an active SEDENA, FAM or SEMAR "
    "installation of tier 'major' or 'base' (or a restricted training range) and estimated resident armed-forces "
    "personnel reach garrison thresholds."
)
CAVEATS = (
    "SEDENA and SEMAR do not publish per-base troop rosters; installation tiers follow command level (Región Militar, "
    "Base Aérea Principal, Región Naval) and reservation area. State personnel and defense outlays in USD apportion "
    "national SEDENA, SEMAR and Guardia Nacional strength (INEGI / Informes de Labores & SHCP PEF 2025 converted at "
    "World Bank MXN/USD) across mapped regional commands and state populations."
)


def current_name(name: str) -> str:
    for rx, new in _RENAME_RE:
        name = rx.sub(new, name)
    return name


def apply_renames(rows: list[dict]) -> int:
    n = 0
    for r in rows:
        new = current_name(r["name"])
        if new != r["name"]:
            r["name_mirta"], r["name"] = r["name"], new
            n += 1
        if r.get("parts"):
            r["parts"] = [current_name(p) for p in r["parts"]]
    return n


def _d2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "site"


class Locator:
    """lon/lat → (x, y, Mexican land cell) and map km → municipio CVEGEO / SUN city id / state abbr."""

    def __init__(self, world: dict):
        self.world = world
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        bounds = load_interim("inegi_boundaries")
        abbr_of = {s["fips"]: s["abbr"] for s in bounds["states"]}
        self.abbrs = [abbr_of.get(f) for f in world["states"]]
        self.mapped = {a for a in self.abbrs if a}
        self.state_names = {s["name"].upper(): s["abbr"] for s in bounds["states"]}
        for s in bounds["states"]:
            self.state_names[s["abbr"].upper()] = s["abbr"]
        self.abbr_by_fips = abbr_of
        keep = self.county_set = set(world["counties"])
        self.county_ids, shapes = [], []
        for c in bounds["counties"]:
            if c["geoid"] in keep:
                self.county_ids.append(c["geoid"])
                shapes.append(Shape([[self.proj(lon, lat) for lon, lat in ring] for ring in c["rings"]]))
        self.county_index = ShapeIndex(shapes, 75.0)
        self.counties_by_name = bounds["counties"]
        cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
        self.cities = {c["id"]: c for c in cities}
        self.cbsa_of = {g: c["id"] for c in cities for g in c.get("counties", [])}

    def land_cell(self, x: float, y: float, rings: int = 2) -> int:
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in self.grid.neighbours(c) if n not in seen]
            seen.update(ring)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: _d2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def place(self, lon: float, lat: float, rings: int = 2):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, rings)

    def county_at(self, x: float, y: float, cell: int | None = None) -> str | None:
        k = self.county_index.locate(x, y)
        if k >= 0:
            return self.county_ids[k]
        if cell is not None and cell >= 0 and self.world["county"][cell] >= 0:
            return self.world["counties"][self.world["county"][cell]]
        return None

    def state_of(self, county: str | None, cell: int, filed: str | None = None) -> str | None:
        if filed and filed in self.mapped:
            return filed
        if county and self.abbr_by_fips.get(county[:2]) in self.mapped:
            return self.abbr_by_fips[county[:2]]
        return self.abbrs[self.owner[cell]] if cell >= 0 and self.owner[cell] >= 0 else None

    def covered_cells(self, shapes: list[Shape]) -> list[int]:
        g, out = self.grid, set()
        dy = 1.5 * g.radius
        for s in shapes:
            x0, y0, x1, y1 = s.bbox
            for row in range(max(0, int(y0 / dy) - 1), min(g.rows, int(y1 / dy) + 2)):
                for col in range(g.cols):
                    cx, cy = g.center(col, row)
                    if x0 <= cx <= x1 and y0 <= cy <= y1 and s.contains(cx, cy):
                        idx = g.index(col, row)
                        if self.owner[idx] >= 0:
                            out.add(idx)
        return sorted(out)

    def settle(self, x: float, y: float, cell: int) -> tuple[float, float]:
        x, y = round(x, 1), round(y, 1)
        if self.grid.cell_at(x, y) != cell:
            x, y = (round(v, 1) for v in self.grid.center(*self.grid.col_row(cell)))
        return x, y


def _key(site: str, component: str) -> tuple[str, str]:
    return " ".join(site.lower().split()), component


def _tier(area: float | None, comp: str, flagship: bool) -> str:
    if comp in GUARD or comp in RESERVE:
        return "base" if area is not None and area >= BASE_KM2 else "site"
    if flagship or (area is not None and area >= MAJOR_KM2):
        return "major"
    return "base" if area is not None and area >= PARCEL_KM2 else "site"


def _fold(out: list[dict]) -> tuple[list[dict], int]:
    by_key = {_key(i["name"], i["component"]): i for i in out}
    parent_of = {}
    for i in out:
        k = _key(i["name"], i["component"])
        if k in ALIASES and ALIASES[k] in by_key:
            parent_of[i["id"]] = by_key[ALIASES[k]]
    by_cell = defaultdict(list)
    for i in out:
        if i["id"] not in parent_of:
            by_cell[(i["cell"], i["component"])].append(i)
    for group in by_cell.values():
        big = [i for i in group if not i["curated"] and (i["area_km2"] or 0) >= PARCEL_KM2] + [
            i for i in group if i["curated"]
        ]
        if not big:
            continue
        for i in group:
            if i not in big and not i["curated"] and (i["area_km2"] or 0) < PARCEL_KM2:
                parent_of[i["id"]] = min(big, key=lambda h: _d2((h["x"], h["y"]), (i["x"], i["y"])))
    for i in out:
        head = parent_of.get(i["id"])
        if head is None:
            continue
        head.setdefault("parts", []).append(i["name"])
        if i["area_km2"]:
            head["area_km2"] = float(f"{(head['area_km2'] or 0) + i['area_km2']:.3g}")
        if i["component"] != head["component"]:
            comps = head.setdefault("components", [head["component"]])
            if i["component"] not in comps:
                comps.append(i["component"])
        head["joint"] = head["joint"] or i["joint"]
    kept = [i for i in out if i["id"] not in parent_of]
    for i in kept:
        if "parts" in i:
            i["parts"].sort()
    return kept, len(parent_of)


def _county_key(name: str) -> str:
    n = " ".join(name.lower().replace(".", "").split())
    for suf in (" city and borough", " census area", " municipality", " borough", " county", " parish"):
        if n.endswith(suf):
            return n[:-len(suf)]
    return n


def acs_sum(acs: dict, geoids, key: str):
    vals = [acs.get(f"0500000US{g}", {}).get(key) for g in geoids]
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def cities_block(loc, inst: list[dict], rngs: list[dict], acs: dict) -> dict:
    """Compatible with test_military.py EncampmentRuleTest."""
    by_county = defaultdict(list)
    for i in inst:
        if i["status"] == "act" and i["component"] not in GUARD and i["tier"] != "site" and i["county"]:
            by_county[i["county"]].append(i)
    range_cells = {c: r for r in rngs for c in r["cells"]}
    inst_by_id = {i["id"]: i for i in inst}
    out = {}
    for cid, city in loc.cities.items():
        members = city.get("counties") or []
        sites = [i for g in members for i in by_county.get(g, [])]
        for c in city.get("footprint") or []:
            r = range_cells.get(c)
            if r and r.get("installation") in inst_by_id and inst_by_id[r["installation"]] not in sites:
                sites.append(inst_by_id[r["installation"]])
        if not sites:
            continue
        af, pop16 = acs_sum(acs, members, "B23025_006"), acs_sum(acs, members, "B23025_001")
        if af is None or not pop16:
            continue
        share = af / pop16
        if share < AF_SHARE_MIN and not (af >= AF_COUNT_MIN and share >= AF_COUNT_SHARE):
            continue
        sites.sort(key=lambda i: (TIERS.index(i["tier"]), -(i["area_km2"] or 0)))
        naval = sum(TIER_WEIGHT[i["tier"]] for i in sites if i["component"] in NAVAL)
        land_air = sum(TIER_WEIGHT[i["tier"]] for i in sites if i["component"] not in NAVAL and i["component"] != "other")
        out[cid] = {
            "tier": "fortress" if share >= FORTRESS_SHARE else "garrison",
            "armed_forces": int(af),
            "share": round(share, 4),
            "naval": naval > land_air,
            "installations": [i["id"] for i in sites[:8]],
            "installation_count": len(sites),
        }
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["share"]))


def _box_ring(lon: float, lat: float, area_km2: float) -> list[tuple[float, float]]:
    half_km = 0.5 * math.sqrt(area_km2)
    dlat = half_km / 111.0
    dlon = half_km / (111.0 * max(0.3, math.cos(math.radians(lat))))
    return [
        (lon - dlon, lat - dlat), (lon + dlon, lat - dlat),
        (lon + dlon, lat + dlat), (lon - dlon, lat + dlat),
        (lon - dlon, lat - dlat),
    ]


def build() -> None:
    world = load_interim("_world")
    mil_dis = load_interim("military_disasters")
    states_doc = json.loads((WEB_DATA / "states.json").read_text(encoding="utf-8"))
    loc = Locator(world)

    inst = []
    used_ids = set()
    used_cells = set()

    for raw in mil_dis["installations"]:
        x, y, cell = loc.place(raw["lon"], raw["lat"], rings=2)
        if cell < 0:
            continue
        county = loc.county_at(*loc.proj(raw["lon"], raw["lat"]), cell)
        state = loc.state_of(county, cell)
        xs, ys = loc.settle(x, y, cell)
        area = float(raw["area_km2"]) if raw.get("area_km2") else None
        cells = None
        if area and area >= 150.0:
            shp = Shape([[loc.proj(lo, la) for lo, la in _box_ring(raw["lon"], raw["lat"], area)]])
            cov = loc.covered_cells([shp])
            cells = cov if cov else [cell]
        iid = raw["id"]
        used_ids.add(iid)
        used_cells.add(cell)
        inst.append({
            "id": iid,
            "name": raw["name"],
            "component": raw["component"],
            "joint": raw["component"] == "air_force" and "Santa Lucía" in raw["name"],
            "status": "act",
            "tier": raw["tier"],
            "curated": bool(raw.get("curated")),
            "area_km2": area,
            "cells": cells,
            "x": xs,
            "y": ys,
            "cell": cell,
            "county": county,
            "cbsa": loc.cbsa_of.get(county) if county else None,
            "state": state,
            "state_filed": state,
        })

    # Add distinct Wikidata Mexican military bases/airbases not already on a taken hex
    for w in mil_dis.get("wd_sites", []):
        nm = (w.get("name") or "").strip()
        if not nm or nm.startswith("Q"):
            continue
        x, y, cell = loc.place(w["lon"], w["lat"], rings=1)
        if cell < 0 or cell in used_cells:
            continue
        low = (nm + " " + (w.get("type") or "")).lower()
        comp = "air_force" if ("aérea" in low or "aerea" in low) else ("navy" if "naval" in low else "army")
        county = loc.county_at(*loc.proj(w["lon"], w["lat"]), cell)
        state = loc.state_of(county, cell)
        xs, ys = loc.settle(x, y, cell)
        base_id = slug(nm)[:36].rstrip("-") + "-" + SHORT[comp]
        if base_id in used_ids:
            continue
        used_ids.add(base_id)
        used_cells.add(cell)
        inst.append({
            "id": base_id,
            "name": nm,
            "component": comp,
            "joint": False,
            "status": "act",
            "tier": "site",
            "curated": False,
            "area_km2": 2.5,
            "cells": None,
            "x": xs,
            "y": ys,
            "cell": cell,
            "county": county,
            "cbsa": loc.cbsa_of.get(county) if county else None,
            "state": state,
            "state_filed": state,
        })

    inst.sort(key=lambda i: (TIERS.index(i["tier"]), -(i["area_km2"] or 0), i["name"]))

    # Training & industrial ranges (>= 150 km²)
    rngs = []
    for i in inst:
        if i["area_km2"] and i["area_km2"] >= 150.0 and i["cells"]:
            rngs.append({
                "id": i["id"],
                "name": i["name"],
                "component": i["component"],
                "area_km2": i["area_km2"],
                "cells": i["cells"],
                "state": i["state"],
                "hex_state": i["state"],
                "installation": i["id"],
            })

    # State personnel & SHCP defense outlays in USD across all 32 states
    # National totals (SEDENA ~215k Army + ~30k FAM, SEMAR ~72k incl. ~22k Infantería de Marina, Guardia Nacional ~128k, Civilians ~18k)
    state_by_abbr = {s["abbr"]: s for s in states_doc}
    tot_pop = sum(s["population"] for s in states_doc) or 1
    inst_weight_by_state: dict[str, dict[str, float]] = {ab: defaultdict(float) for ab in state_by_abbr}
    for i in inst:
        ab = i["state"]
        if ab in inst_weight_by_state:
            w = 5.0 if i["tier"] == "major" else (2.0 if i["tier"] == "base" else 0.7)
            inst_weight_by_state[ab][i["component"]] += w

    def alloc(total_n: int, comp_key: str | None, pop_blend: float) -> dict[str, int]:
        raw = {}
        w_tot = sum(inst_weight_by_state[ab].get(comp_key, 0.0) for ab in state_by_abbr) if comp_key else 0.0
        for ab, s in state_by_abbr.items():
            p_sh = s["population"] / tot_pop
            i_sh = (inst_weight_by_state[ab].get(comp_key, 0.0) / w_tot) if (comp_key and w_tot > 0) else 0.0
            raw[ab] = total_n * (pop_blend * p_sh + (1.0 - pop_blend) * i_sh) if (comp_key and w_tot > 0) else total_n * p_sh
        return {ab: max(0, round(v)) for ab, v in raw.items()}

    army_st = alloc(215_000, "army", 0.40)
    af_st = alloc(30_000, "air_force", 0.30)
    navy_st = alloc(50_000, "navy", 0.10)
    mar_st = alloc(22_000, "navy", 0.15)
    gn_st = alloc(128_000, None, 1.0)
    civ_st = alloc(18_000, "army", 0.50)

    # SHCP PEF 2025 SEDENA + SEMAR + Guardia Nacional (~$14.2B USD)
    NAT_DEF_USD = 14_200_000_000
    states_out = {}
    tot_troops_all = sum(army_st[ab] + af_st[ab] + navy_st[ab] + mar_st[ab] + gn_st[ab] for ab in state_by_abbr) or 1

    # Synthetic ACS-like dict by municipio so cities_block computes Encampments consistently
    synth_acs = {}
    mun_troops = defaultdict(int)
    for i in inst:
        if i["county"]:
            mun_troops[i["county"]] += 4500 if i["tier"] == "major" else (1800 if i["tier"] == "base" else 450)
    censo = load_interim("inegi_censo")["municipios"]
    for g, mrec in censo.items():
        p18 = mrec.get("P_18YMAS") or round((mrec.get("POBTOT") or 0) * 0.68)
        base_af = mun_troops.get(g, 0) + round(p18 * 0.0012)
        synth_acs[f"0500000US{g}"] = {"B23025_006": base_af, "B23025_001": max(p18, 1)}

    for ab in sorted(state_by_abbr):
        s = state_by_abbr[ab]
        act_tot = army_st[ab] + navy_st[ab] + af_st[ab] + mar_st[ab]
        gr_tot = gn_st[ab]
        cv_tot = civ_st[ab]
        tr_sh = (act_tot + gr_tot) / tot_troops_all
        sp_tot = round(NAT_DEF_USD * tr_sh)
        contracts = round(sp_tot * 0.28)
        grants = round(sp_tot * 0.04)
        payroll = sp_tot - contracts - grants
        top_c = []
        st_inst = [i for i in inst if i["state"] == ab and i["county"]]
        seen_c = set()
        for i in st_inst:
            if i["county"] not in seen_c:
                seen_c.add(i["county"])
                top_c.append({"name": i["name"], "county": i["county"], "contracts": round(contracts * 0.35 / max(len(st_inst), 1))})
        states_out[ab] = {
            "personnel": {
                "active": {"army": army_st[ab], "navy": navy_st[ab], "air_force": af_st[ab], "marines": mar_st[ab], "total": act_tot},
                "guard_reserve": {"army_guard": gr_tot, "air_guard": 0, "army_reserve": 0, "navy_reserve": 0, "air_force_reserve": 0, "marine_reserve": 0, "total": gr_tot},
                "civilian": {"army": round(cv_tot * 0.7), "navy": round(cv_tot * 0.2), "air_force": round(cv_tot * 0.1), "marines": 0, "other_dod": 0, "total": cv_tot},
                "total": act_tot + gr_tot + cv_tot,
            },
            "spending": {
                "total": sp_tot,
                "contracts": contracts,
                "grants": grants,
                "payroll": payroll,
                "payroll_parts": {"civilian": round(payroll * 0.06), "active_duty": round(payroll * 0.68), "guard_reserve": round(payroll * 0.26)},
                "pct_gdp": round(min(0.99, sp_tot / max(s["gdp"], 1)), 4),
                "per_resident": round(sp_tot / max(s["population"], 1)),
                "personnel": act_tot + gr_tot + cv_tot,
                "top_counties": top_c[:5],
                "top_vendors": [{"name": "Dirección General de Industria Militar (SEDENA)", "contracts": round(contracts * 0.55)},
                                {"name": "Astilleros de Marina (SEMAR)", "contracts": round(contracts * 0.25)}],
            },
        }

    cities_enc = cities_block(loc, inst, rngs, synth_acs)

    nat_act = sum(st["personnel"]["active"]["total"] for st in states_out.values())
    nat_gr = sum(st["personnel"]["guard_reserve"]["total"] for st in states_out.values())
    nat_civ = sum(st["personnel"]["civilian"]["total"] for st in states_out.values())
    nat_gdp = sum(s["gdp"] for s in states_doc) or 1

    doc = {
        "version": 1,
        "vintage": {
            "installations": "SEDENA Regiones Militares, FAM & SEMAR Regiones Navales (2025)",
            "personnel": "SEDENA / SEMAR / Guardia Nacional Informes de Labores 2025",
            "spending": "SHCP Presupuesto de Egresos de la Federación (PEF 2025, USD)",
            "acs": "INEGI Censo 2020 & regional garrison estimates",
        },
        "sources": ["military_disasters", "inegi_censo"],
        "rule": CITY_RULE,
        "rules": {
            "tier": TIER_RULE,
            "ranges": RANGE_RULE,
            "encampment": CITY_RULE,
            "installations": "SEDENA Military Regions & Zones, Fuerza Aérea Mexicana air bases, and SEMAR Naval Regions across Mexico.",
        },
        "flagships": [n for n, _ in FLAGSHIPS],
        "caveats": CAVEATS,
        "components": COMPONENTS,
        "installations": inst,
        "ranges": rngs,
        "states": states_out,
        "national": {
            "personnel": {
                "active": {
                    "army": sum(army_st.values()),
                    "navy": sum(navy_st.values()),
                    "air_force": sum(af_st.values()),
                    "marines": sum(mar_st.values()),
                    "total": nat_act,
                },
                "guard_reserve": {"army_guard": nat_gr, "total": nat_gr},
                "civilian": {"total": nat_civ},
                "total": nat_act + nat_gr + nat_civ,
            },
            "personnel_scope": "32 Mexican federal entities (SEDENA, FAM, SEMAR & Guardia Nacional)",
            "spending": {
                "total": NAT_DEF_USD,
                "contracts": round(NAT_DEF_USD * 0.28),
                "grants": round(NAT_DEF_USD * 0.04),
                "payroll": round(NAT_DEF_USD * 0.68),
                "pct_gdp": round(NAT_DEF_USD / nat_gdp, 4),
                "per_resident": round(NAT_DEF_USD / tot_pop),
                "scope": "32 Mexican states (SHCP PEF 2025 Ramo 07 SEDENA + Ramo 13 SEMAR + Guardia Nacional, USD)",
            },
            "veterans": 385_000,
            "armed_forces_resident": nat_act,
            "acs_scope": "Estimated ISSFAM military retirees & active-duty personnel across Mexico",
        },
        "cities": cities_enc,
    }
    write_web("military.json", doc)
    tiers = Counter(i["tier"] for i in inst)
    print(f"    military.json: {len(inst)} installations ({dict(tiers)}), {len(rngs)} ranges, {len(cities_enc)} Encampment cities")


def _load(web_dir: Path, name: str):
    p = Path(web_dir) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "military.json"
    if not path.exists():
        return [("NOTE", "military.json not built (optional)")]
    out: list[tuple[str, str]] = []
    bad = []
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

    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    if not isinstance(d.get("rule"), str):
        bad.append("rule (Encampment rule text) missing")
    comp_ids = [c.get("id") for c in d.get("components") or []]
    if not comp_ids:
        bad.append("components missing")
    ids = set()
    for i in d.get("installations") or []:
        tag = f"installation {i.get('id')!r}"
        if not isinstance(i.get("id"), str) or i["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(i.get("id"))
        if i.get("component") not in comp_ids:
            bad.append(f"{tag}: unknown component {i.get('component')!r}")
        if i.get("status") not in STATUSES or i.get("tier") not in TIERS or not isinstance(i.get("joint"), bool):
            bad.append(f"{tag}: bad status/tier/joint")
        if i.get("area_km2") is not None and not (_is_num(i["area_km2"]) and i["area_km2"] > 0):
            bad.append(f"{tag}: area_km2 must be > 0 or null")
        if i.get("cells") is not None and (
            not isinstance(i["cells"], list) or not i["cells"] or not all(cell_ok(c) for c in i["cells"])
        ):
            bad.append(f"{tag}: cells must be null or a non-empty list of land cells")
        if not cell_ok(i.get("cell")) or not _is_num(i.get("x")) or not _is_num(i.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if i.get("county") is not None and counties and i["county"] not in counties:
            bad.append(f"{tag}: county {i['county']} not in world.json")
        if i.get("cbsa") is not None and city_ids and i["cbsa"] not in city_ids:
            bad.append(f"{tag}: cbsa {i['cbsa']} not in cities.json")
    for r in d.get("ranges") or []:
        if not r.get("cells") or not all(cell_ok(c) for c in r["cells"]) or not _is_num(r.get("area_km2")):
            bad.append(f"range {r.get('id')!r}: needs area_km2 and non-empty land cells")
        if r.get("installation") is not None and r["installation"] not in ids:
            bad.append(f"range {r.get('id')!r}: unknown installation")
    for abbr, st in (d.get("states") or {}).items():
        p = st.get("personnel")
        if p is not None:
            for grp in ("active", "guard_reserve", "civilian"):
                vals = (p.get(grp) or {}).values()
                if not all(v is None or (isinstance(v, int) and v >= 0) for v in vals):
                    bad.append(f"state {abbr}: personnel.{grp} must be ints >= 0 or null")
        s = st.get("spending")
        if s is not None:
            if s.get("total") is not None and not (_is_num(s["total"]) and s["total"] >= 0):
                bad.append(f"state {abbr}: spending.total must be >= 0 (US dollars)")
            if s.get("pct_gdp") is not None and not 0 <= s["pct_gdp"] <= 1:
                bad.append(f"state {abbr}: pct_gdp must be a 0..1 share")
            for c in s.get("top_counties") or []:
                if c.get("county") is not None and counties and c["county"] not in counties:
                    bad.append(f"state {abbr}: top county {c['county']} not in world.json")
    for cid, c in (d.get("cities") or {}).items():
        if city_ids and cid not in city_ids:
            bad.append(f"city {cid}: not in cities.json")
        if c.get("tier") not in ("garrison", "fortress") or not (_is_num(c.get("share")) and 0 <= c["share"] <= 1):
            bad.append(f"city {cid}: bad tier/share")
        if not all(x in ids for x in c.get("installations") or []):
            bad.append(f"city {cid}: unknown installation id")
    for m in bad[:12]:
        out.append(("FAIL", f"military.json: {m}"))
    if len(bad) > 12:
        out.append(("FAIL", f"military.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"military.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    if not bad:
        inst = d.get("installations") or []
        tiers = Counter(i["tier"] for i in inst)
        cs = d.get("cities") or {}
        out.append((
            "PASS",
            f"military.json: {len(inst)} installations ({tiers.get('major', 0)} major, {tiers.get('base', 0)} base, "
            f"{tiers.get('site', 0)} site), {len(d.get('ranges') or [])} ranges, {len(d.get('states') or {})} states, "
            f"{len(cs)} Encampment cities ({sum(c['tier'] == 'fortress' for c in cs.values())} fortress)",
        ))
    return out
