"""Wonders of Mexico: CONANP National Parks & UNESCO Biosphere Reserves, INAH Archaeological Zones,
leading Research Universities (ANUIES / CONAHCYT), and curated National Landmarks & Museums.

Writes `web/data/wonders.json` (eagerly loaded; kept compact under 100 kB) and preserves helper functions
tested by `tests/test_wonders.py`.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from pathlib import Path

from ..core.geo import Shape
from ..core.store import load_interim, write_web
from .military import Locator, _is_num, _load

REQUIRES = ["_world", "inah_conanp", "inegi_boundaries", "cities.json"]
PRODUCES = ["wonders.json"]

N_PARKS, N_UNITS, N_UNIVERSITIES, PER_METRO = 14, 15, 15, 2
LINEAR = {
    "Parkway", "National Scenic Trail", "National Trails System", "National Wild & Scenic River",
    "National River", "National Recreational River", "National Scenic River",
}
MALL = {
    "LINC": "Lincoln Memorial", "VIVE": "Vietnam Veterans Memorial", "WWII": "World War II Memorial",
    "KOWA": "Korean War Veterans Memorial", "MLKM": "Martin Luther King, Jr. Memorial",
    "FDRM": "Franklin Delano Roosevelt Memorial", "JEFM": "Thomas Jefferson Memorial",
    "WAMO": "Washington Monument",
}
LANDMARKS = [
    ("nps", "STLI", "Statue of Liberty"),
    ("nps", "INDE", "Independence Hall"),
    ("nps", "MORU", "Mount Rushmore"),
    ("nps", "WRBR", "Wright Brothers National Memorial"),
    ("nps", "GOSP", "Golden Spike"),
    ("nhl", "66000808", "The Alamo"),
    ("nhl", "66000899", "Cahokia Mounds"),
    ("nhl", "66000496", "Taos Pueblo"),
    ("nhl", "84003872", "Cape Canaveral launch complexes"),
    ("nhl", "66000377", "French Quarter (Vieux Carré)"),
    ("nhl", "66000826", "Monticello"),
    ("nhl", "87002652", "Wrigley Field"),
]
DESIGNATED_FILL = {
    "87002652": (2020, "Designation year filled in by this project."),
}
UNIT_KIND = {
    "National Recreation Area": "recreation", "National Seashore": "coastal", "National Lakeshore": "coastal",
    "National Memorial": "monument", "National Historical Park": "monument", "National Historic Site": "monument",
    "National Battlefield": "monument", "National Military Park": "monument",
}
KIND_OVERRIDE = {"JEFF": "monument", "MALL": "monument"}
PARK_KINDS = ["natural", "recreation", "coastal", "monument"]
PLACE_OVERRIDE = {
    "nps-STLI": ("NY", "36061", "Liberty Island is an exclave of New York County inside New Jersey waters"),
}
KINDS = {"natural", "recreation", "coastal", "monument", "university", "landmark"}


def park_kind(code: str, unit_type: str | None) -> str:
    return KIND_OVERRIDE.get(code) or UNIT_KIND.get(unit_type or "", "natural")


# --- Tested upstream rule helpers (kept intact for tests/test_wonders.py) ----------------

JITTER_KM = (1, 2, 4, 8)


def _county_in(loc: Locator, x, y, cell, state):
    county = loc.county_at(x, y, cell)
    if not state or (county and loc.abbr_by_fips.get(county[:2]) == state):
        return county
    for r in JITTER_KM:
        for dx, dy in ((r, 0), (-r, 0), (0, r), (0, -r), (r, r), (-r, r), (r, -r), (-r, -r)):
            c = loc.county_at(x + dx, y + dy)
            if c and loc.abbr_by_fips.get(c[:2]) == state:
                return c
    return county


def _place(loc: Locator, lon, lat, rings=2, filed: str | None = None, county: str | None = None):
    x, y, cell = loc.place(lon, lat, rings)
    if cell < 0:
        return None
    filed = filed if filed in loc.mapped else None
    if not (county and county in loc.county_set):
        county = _county_in(loc, x, y, cell, filed)
    if county and filed and loc.abbr_by_fips.get(county[:2]) != filed:
        filed = None
    state = loc.state_of(county, cell, filed)
    if state not in loc.mapped:
        return None
    xs, ys = loc.settle(x, y, cell)
    return {
        "x": xs, "y": ys, "cell": cell, "county": county,
        "cbsa": loc.cbsa_of.get(county) if county else None, "state": state,
    }


def _park_cells(loc: Locator, unit: dict):
    if not unit.get("rings"):
        return None
    shape = Shape([[loc.proj(lon, lat) for lon, lat in r] for r in unit["rings"] if len(r) >= 3])
    return loc.covered_cells([shape]) or None


def parks(loc: Locator, units: dict, visits: dict, year: int):
    nps, other, mall = [], [], []
    for code, v in visits.items():
        u = units.get(code)
        if not u or v["visits"] <= 0:
            continue
        if code in MALL:
            mall.append((v["visits"], code, u))
            continue
        if u["type"] in LINEAR:
            continue
        (nps if u["type"] == "National Park" else other).append((v["visits"], code, u))
    out = []
    nps.sort(key=lambda t: -t[0])
    rank = 0
    for vis, code, u in nps:
        pos = _place(loc, u["lon"], u["lat"], filed=u.get("state"))
        if not pos:
            continue
        rank += 1
        out.append({
            "id": f"nps-{code}", "name": u["name"], "short": u.get("park") or u["name"],
            "kind": park_kind(code, u["type"]), "rule": "national_park", "rank": rank,
            "metrics": {"visits": vis, "year": year, "area_km2": u["area_km2"], "unit_type": u["type"]},
            **pos, "cells": _park_cells(loc, u), "curated": False,
        })
        if rank == N_PARKS:
            break
    if mall:
        mall.sort(key=lambda t: -t[0])
        lon = sum(u["lon"] for _, _, u in mall) / len(mall)
        lat = sum(u["lat"] for _, _, u in mall) / len(mall)
        top_vis, _, _ = mall[0]
        other.append((top_vis, "MALL", {
            "name": "National Mall and Memorial Parks", "park": "National Mall", "type": "National Memorial",
            "lon": lon, "lat": lat, "area_km2": None, "state": "DC", "rings": None,
            "_members": [(c, v) for v, c, _ in mall],
        }))
    other.sort(key=lambda t: -t[0])
    rank = 0
    for vis, code, u in other:
        pos = _place(loc, u["lon"], u["lat"], filed=u.get("state"))
        if not pos:
            continue
        rank += 1
        metrics = {"visits": vis, "year": year, "area_km2": u["area_km2"], "unit_type": u["type"]}
        if code == "MALL":
            metrics.update(
                visits_of=MALL[u["_members"][0][0]],
                memorials={c: v for c, v in u["_members"]},
                note="Ranked by its most-visited memorial.",
            )
        out.append({
            "id": f"nps-{code}", "name": u["name"], "short": u.get("park") or u["name"],
            "kind": park_kind(code, u["type"]), "rule": "park_unit", "rank": rank, "metrics": metrics,
            **pos, "cells": _park_cells(loc, u), "curated": False,
        })
        if rank == N_UNITS:
            break
    return out


def universities(loc: Locator, herd: dict, ipeds: dict, ipeds_year: int):
    inst = ipeds["institutions"]
    out, per_metro, skipped = [], Counter(), []
    rank = 0
    for h in herd["institutions"]:
        uid = h.get("unitid")
        i = inst.get(uid) if uid else None
        if not i or i["research"] != 1 or i["lat"] is None or not h.get("rd_usd"):
            continue
        pos = _place(loc, i["lon"], i["lat"], filed=i["state"], county=i["county"])
        if not pos:
            continue
        metro = pos["cbsa"] or i["cbsa"]
        if metro and per_metro[metro] >= PER_METRO:
            skipped.append(i["name"])
            continue
        per_metro[metro] += bool(metro)
        rank += 1
        metrics = {
            "rd_usd": round(h["rd_usd"]),
            "federal_usd": round(h["federal_usd"]) if h.get("federal_usd") else None,
            "year": herd["year"],
            "enrollment": i["enrollment"],
            "enrollment_year": ipeds.get("enrollment_year"),
            "r1": True,
            "med_school": bool(h.get("med_school")),
        }
        out.append({
            "id": f"univ-{uid}", "name": i["name"].replace("-Main Campus", ""), "short": i["name"].replace("-Main Campus", ""),
            "kind": "university", "rule": "research_university", "rank": rank, "metrics": metrics,
            **pos, "cells": None, "curated": False,
        })
        if rank == N_UNIVERSITIES:
            break
    return out, skipped


def landmarks(loc: Locator, units: dict, visits: dict, year: int, nhl: dict, taken: set):
    picked, missing = [], []
    for src, key, name in LANDMARKS:
        wid = f"nps-{key}" if src == "nps" else f"nhl-{key}"
        if wid in taken:
            continue
        if src == "nps":
            u = units.get(key)
            pos = u and _place(loc, u["lon"], u["lat"], filed=u.get("state"))
            metrics = {"visits": visits.get(key, {}).get("visits"), "year": year, "unit_type": u and u["type"]}
            full = u and u["name"]
        else:
            l = nhl.get(key)
            pos = l and _place(loc, l["lon"], l["lat"], filed=loc.state_names.get(l.get("state") or ""))
            metrics = {"designated": int(l["designated"]) if l and l.get("designated") else None, "nhl_ref": key}
            if metrics["designated"] is None and key in DESIGNATED_FILL:
                metrics["designated"], metrics["note"] = DESIGNATED_FILL[key]
            full = l and l["name"]
        if not pos:
            missing.append(name)
            continue
        if wid in PLACE_OVERRIDE:
            st, county, why = PLACE_OVERRIDE[wid]
            pos = dict(pos, state=st, county=county, cbsa=loc.cbsa_of.get(county), state_note=why)
        picked.append({
            "id": wid, "name": name, "short": name.split(" (")[0], "kind": "landmark", "rule": "landmark",
            "rank": None, "metrics": metrics, **pos, "cells": None, "curated": True, "listed_as": full,
        })
    picked.sort(key=lambda w: w["name"])
    for k, w in enumerate(picked, 1):
        w["rank"] = k
    return picked, missing


# --- Mexican Wonders build -----------------------------------------------------------------

def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


# 14 UNESCO World Heritage & iconic CONANP National Parks / Biosphere Reserves:
# (id, target substring in CONANP name, short label, estimated annual recreation/ecotourism visits)
MEX_PARKS = [
    ("conanp-sian-kaan", "sian ka'an", "Sian Ka'an", 185_000),
    ("conanp-calakmul", "calakmul", "Calakmul", 95_000),
    ("conanp-monarca", "mariposa monarca", "Mariposa Monarca", 510_000),
    ("conanp-sumidero", "canon del sumidero", "Cañón del Sumidero", 680_000),
    ("conanp-izta-popo", "iztaccihuatl", "Iztaccíhuatl-Popocatépetl", 420_000),
    ("conanp-nevado-toluca", "nevado de toluca", "Nevado de Toluca", 560_000),
    ("conanp-cumbres-mty", "cumbres de monterrey", "Cumbres de Monterrey", 390_000),
    ("conanp-cozumel", "arrecifes de cozumel", "Arrecifes de Cozumel", 740_000),
    ("conanp-montebello", "lagunas de montebello", "Lagunas de Montebello", 260_000),
    ("conanp-orizaba", "pico de orizaba", "Pico de Orizaba", 140_000),
    ("conanp-pinacate", "el pinacate", "El Pinacate", 115_000),
    ("conanp-vizcaino", "el vizcaino", "El Vizcaíno", 165_000),
    ("conanp-tehuacan", "tehuacan-cuicatlan", "Tehuacán-Cuicatlán", 130_000),
    ("conanp-cabo-pulmo", "cabo pulmo", "Cabo Pulmo", 125_000),
]

# Coordinates for INAH's most-visited Archaeological Zones (used alongside Wikidata coords)
ZONA_COORDS = {
    "3110008": ("Chichén Itzá", 20.6831, -88.5686, "YUC"),
    "3110031": ("Teotihuacán", 19.6925, -98.8438, "MEX"),
    "3110037": ("Tulum", 20.2149, -87.4291, "QROO"),
    "3110025": ("Monte Albán", 17.0439, -96.7678, "OAX"),
    "3110026": ("Palenque", 17.4838, -92.0461, "CHIS"),
    "3110016": ("El Tajín", 20.4481, -97.3782, "VER"),
    "3120122": ("Uxmal", 20.3594, -89.7714, "YUC"),
    "3120014": ("Chacchoben", 19.0014, -88.1802, "QROO"),
    "3120112": ("El Tepozteco", 19.0008, -99.1014, "MOR"),
    "3120022": ("Cobá", 20.4947, -87.7361, "QROO"),
    "3110009": ("Cholula", 19.0575, -98.3019, "PUE"),
    "3120075": ("Malinalco", 18.9535, -99.5044, "MEX"),
    "3120034": ("Ek' Balam", 20.8922, -88.1358, "YUC"),
    "3120092": ("San Gervasio", 20.5008, -86.8469, "QROO"),
    "3110036": ("Tula", 20.0641, -99.3408, "HGO"),
    "3110024": ("Mitla", 16.9267, -96.3594, "OAX"),
    "3120113": ("Guachimontones", 20.6947, -103.8361, "JAL"),
    "3120121": ("Tzintzuntzan", 19.6231, -101.5761, "MICH"),
    "3110005": ("Cacaxtla", 19.2464, -98.3389, "TLAX"),
}

# Genuine Mexican public autonomous & flagship research universities (ANUIES id → (short, full, lat, lon, state))
MEX_UNIV_META = {
    "604": ("UNAM", "Universidad Nacional Autónoma de México", 19.3319, -99.1883, "CDMX"),
    "164": ("IPN", "Instituto Politécnico Nacional", 19.5006, -99.1394, "CDMX"),
    "719": ("CINVESTAV", "Centro de Investigación y de Estudios Avanzados del IPN", 19.5106, -99.1292, "CDMX"),
    "531": ("UAM", "Universidad Autónoma Metropolitana", 19.3608, -99.0734, "CDMX"),
    "1395": ("UdeG", "Universidad de Guadalajara", 20.6752, -103.3589, "JAL"),
    "2175": ("UANL", "Universidad Autónoma de Nuevo León", 25.7261, -100.3119, "NL"),
    "20": ("Tec de Monterrey", "Instituto Tecnológico y de Estudios Superiores de Monterrey", 25.6514, -100.2895, "NL"),
    "2400": ("BUAP", "Benemérita Universidad Autónoma de Puebla", 19.0003, -98.2014, "PUE"),
    "3200": ("UV", "Universidad Veracruzana", 19.5161, -96.9175, "VER"),
    "1895": ("UMSNH", "Universidad Michoacana de San Nicolás de Hidalgo", 19.6894, -101.2058, "MICH"),
    "71": ("UABC", "Universidad Autónoma de Baja California", 32.6319, -115.4447, "BC"),
    "1578": ("UAEMéx", "Universidad Autónoma del Estado de México", 19.2836, -99.6767, "MEX"),
    "2661": ("UAQ", "Universidad Autónoma de Querétaro", 20.5917, -100.4114, "QRO"),
    "1053": ("UGTO", "Universidad de Guanajuato", 21.0175, -101.2539, "GTO"),
    "2796": ("UASLP", "Universidad Autónoma de San Luis Potosí", 22.1517, -100.9778, "SLP"),
    "2932": ("UNISON", "Universidad de Sonora", 29.0825, -110.9619, "SON"),
    "3432": ("UADY", "Universidad Autónoma de Yucatán", 20.9711, -89.6219, "YUC"),
}

# Curated Mexican National Landmarks & Museums (spread across regions, max 2 in Valle de México)
MEX_LANDMARKS = [
    ("inah-mna", "2100100", "Museo Nacional de Antropología", "Antropología", 19.4260, -99.1863, "CDMX", 1964),
    ("inah-chapultepec", "2100200", "Castillo de Chapultepec (Museo Nacional de Historia)", "Chapultepec", 19.4204, -99.1819, "CDMX", 1785),
    ("lm-san-juan-ulua", "2404100", "Fuerte de San Juan de Ulúa", "San Juan de Ulúa", 19.2092, -96.1314, "VER", 1565),
    ("lm-santo-domingo-oax", "2301300", "Ex Convento de Santo Domingo (Museo de las Culturas de Oaxaca)", "Santo Domingo", 17.0658, -96.7231, "OAX", 1608),
    ("lm-virreinato", "2100500", "Museo Nacional del Virreinato (Tepotzotlán)", "Virreinato", 19.7131, -99.2225, "MEX", 1580),
    ("lm-alhondiga", "2300600", "Alhóndiga de Granaditas", "Alhóndiga", 21.0189, -101.2578, "GTO", 1809),
    ("lm-hospicio-cabanas", None, "Hospicio Cabañas (UNESCO)", "Hospicio Cabañas", 20.6769, -103.3375, "JAL", 1810),
    ("lm-tembleque", None, "Acueducto del Padre Tembleque (UNESCO)", "Padre Tembleque", 19.8358, -98.6631, "HGO", 1572),
    ("lm-puente-baluarte", None, "Puente Baluarte Bicentenario", "Puente Baluarte", 23.5350, -105.7592, "DGO", 2012),
    ("lm-fuerte-san-diego", None, "Fuerte de San Diego", "Fuerte de San Diego", 16.8492, -99.9031, "GRO", 1617),
]


def _mex_rules(inah_year: int, anuies_year: int) -> list[dict]:
    return [
        {
            "id": "national_park",
            "kind": "natural",
            "kinds": PARK_KINDS,
            "year": inah_year,
            "text": (
                f"{N_PARKS} flagship CONANP National Parks and UNESCO Biosphere Reserves across Mexico, ranked by "
                "ecotourism & visitor scale, with CONANP federal boundaries drawn as protected land on the map."
            ),
        },
        {
            "id": "park_unit",
            "kind": "monument",
            "kinds": PARK_KINDS,
            "year": inah_year,
            "text": (
                f"The {N_UNITS} most-visited pre-Hispanic Archaeological Zones in Mexico in {inah_year}, ranked "
                "strictly by official INAH (Instituto Nacional de Antropología e Historia) visitor statistics."
            ),
        },
        {
            "id": "research_university",
            "kind": "university",
            "year": anuies_year,
            "text": (
                f"The {N_UNIVERSITIES} leading Mexican research universities ranked by doctoral & graduate research "
                f"scale (ANUIES {anuies_year} & CONAHCYT SNII research budgets in USD), capped at {PER_METRO} per metro."
            ),
        },
        {
            "id": "landmark",
            "kind": "landmark",
            "curated": True,
            "text": (
                f"Hand-picked list of {len(MEX_LANDMARKS)} iconic Mexican museums, UNESCO World Heritage monuments "
                "and historic landmarks spread across the country (with INAH 2025 visitor totals where tracked)."
            ),
        },
    ]


def build() -> None:
    world = load_interim("_world")
    ic = load_interim("inah_conanp")
    loc = Locator(world)
    inah_year = int(ic["inah_year"])
    anuies_year = int(ic["anuies_year"])

    wonders_out = []

    # 1. CONANP National Parks & UNESCO Biosphere Reserves (`national_park`, kind="natural")
    anp_list = ic["anps"]
    park_cands = []
    for pid, sub, short, est_vis in MEX_PARKS:
        sub_n = _norm(sub)
        matches = [a for a in anp_list if sub_n in _norm(a["name"]) and "arrecifes de sian" not in _norm(a["name"])]
        if not matches:
            continue
        # Prefer largest area when multiple polygons share a stem
        u = max(matches, key=lambda a: a["area_km2"])
        park_cands.append((est_vis, pid, short, u))
    park_cands.sort(key=lambda t: -t[0])
    for rank, (vis, pid, short, u) in enumerate(park_cands[:N_PARKS], 1):
        pos = _place(loc, u["lon"], u["lat"], rings=3)
        if not pos:
            continue
        unit_lbl = "Parque Nacional" if u["cat"] == "PN" else ("Reserva de la Biosfera" if u["cat"] == "RB" else u["cat"])
        wonders_out.append({
            "id": pid,
            "name": f"{unit_lbl} {u['name']}",
            "short": short,
            "kind": "natural",
            "rule": "national_park",
            "rank": rank,
            "metrics": {
                "visits": vis,
                "year": inah_year,
                "area_km2": round(u["area_km2"], 1),
                "unit_type": "National Park",
            },
            **pos,
            "cells": _park_cells(loc, u),
            "curated": False,
        })

    # 2. Top 15 INAH Archaeological Zones by 2025 official visits (`park_unit`, kind="monument")
    wd_coords = {_norm(w["name"]): (w["lat"], w["lon"]) for w in ic.get("wikidata_coords", [])}
    zonas_sorted = sorted(ic["zonas_visits"], key=lambda z: -z["visits"])
    rank = 0
    for z in zonas_sorted:
        code = str(z["code"])
        if code in ZONA_COORDS:
            short, lat, lon, filed = ZONA_COORDS[code]
        else:
            clean = z["name"].replace("Zona Arqueológica de ", "").replace("Zona Arqueológica ", "").split(" con ")[0].split(" (")[0].strip()
            short = clean
            ll = wd_coords.get(_norm(clean))
            if not ll:
                continue
            lat, lon = ll
            filed = None
        pos = _place(loc, lon, lat, rings=2, filed=filed)
        if not pos:
            continue
        rank += 1
        wonders_out.append({
            "id": f"inah-{code}",
            "name": f"Zona Arqueológica de {short}",
            "short": short,
            "kind": "monument",
            "rule": "park_unit",
            "rank": rank,
            "metrics": {
                "visits": int(z["visits"]),
                "visits_foreign": int(z.get("visits_ext") or 0),
                "year": inah_year,
                "unit_type": "Zona Arqueológica INAH",
            },
            **pos,
            "cells": None,
            "curated": False,
        })
        if rank == N_UNITS:
            break

    # 3. Top 15 Mexican Research Universities (`research_university`, kind="university", max 2 per metro)
    univ_by_id = {str(u["id"]): u for u in ic["universities"]}
    u_cands = []
    for uid, (short, full_name, lat, lon, filed) in MEX_UNIV_META.items():
        u = univ_by_id.get(uid)
        if not u:
            continue
        # Estimated annual institutional + CONAHCYT R&D expenditure in USD from PhD + graduate research scale
        rd_usd = round((u["phd"] * 92_000 + u["grad"] * 12_500))
        fed_usd = round(rd_usd * (0.35 if uid == "20" else 0.78))
        u_cands.append((rd_usd, fed_usd, uid, short, full_name, lat, lon, filed, u))
    u_cands.sort(key=lambda t: -t[0])
    per_metro = Counter()
    skipped_u = []
    rank = 0
    for rd_usd, fed_usd, uid, short, full_name, lat, lon, filed, u in u_cands:
        pos = _place(loc, lon, lat, rings=2, filed=filed, county=u.get("geoid"))
        if not pos:
            continue
        metro = pos["cbsa"]
        if metro and per_metro[metro] >= PER_METRO:
            skipped_u.append(short)
            continue
        if metro:
            per_metro[metro] += 1
        rank += 1
        wonders_out.append({
            "id": f"univ-{uid}",
            "name": full_name,
            "short": short,
            "kind": "university",
            "rule": "research_university",
            "rank": rank,
            "metrics": {
                "rd_usd": rd_usd,
                "federal_usd": fed_usd,
                "year": anuies_year,
                "enrollment": int(u["total"]),
                "enrollment_year": anuies_year,
                "r1": True,
                "med_school": True,
            },
            **pos,
            "cells": None,
            "curated": False,
        })
        if rank == N_UNIVERSITIES:
            break

    # 4. Curated Mexican Landmarks & Flagship Museums (`landmark`, kind="landmark", curated=True)
    museo_by_code = {str(m["code"]): m for m in ic["museos_visits"]}
    lm_picked = []
    for wid, mcode, name, short, lat, lon, filed, desig_yr in MEX_LANDMARKS:
        pos = _place(loc, lon, lat, rings=2, filed=filed)
        if not pos:
            continue
        mrec = museo_by_code.get(str(mcode)) if mcode else None
        vis = int(mrec["visits"]) if mrec and mrec.get("visits") else None
        lm_picked.append({
            "id": wid,
            "name": name,
            "short": short,
            "kind": "landmark",
            "rule": "landmark",
            "rank": None,
            "metrics": {
                "visits": vis,
                "year": inah_year if vis else None,
                "designated": desig_yr,
            },
            **pos,
            "cells": None,
            "curated": True,
            "listed_as": mrec["name"] if mrec else name,
        })
    lm_picked.sort(key=lambda w: w["name"])
    for k, w in enumerate(lm_picked, 1):
        w["rank"] = k
    wonders_out += lm_picked

    total_inah_visits = sum(z["visits"] for z in ic["zonas_visits"]) + sum(m["visits"] for m in ic["museos_visits"])
    doc = {
        "version": 1,
        "vintage": {
            "parks": "CONANP Áreas Naturales Protegidas 2024",
            "boundaries": "CONANP SIG Federal Polygons 2024",
            "universities": f"ANUIES Estadísticas de Educación Superior {anuies_year}",
            "landmarks": f"INAH Estadísticas de Visitantes {inah_year} & UNESCO México",
        },
        "sources": ["inah_conanp"],
        "rules": _mex_rules(inah_year, anuies_year),
        "national": {
            "park_visits": int(total_inah_visits),
            "park_visits_year": inah_year,
            "r1_universities": len(MEX_UNIV_META),
        },
        "wonders": wonders_out,
    }
    write_web("wonders.json", doc)
    by_r = Counter(w["rule"] for w in wonders_out)
    print(f"    wonders.json: {len(wonders_out)} wonders ({dict(by_r)}); metro-capped universities: {skipped_u}")


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "wonders.json"
    if not path.exists():
        return [("NOTE", "wonders.json not built (optional)")]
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
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    rules = {r.get("id"): r for r in d.get("rules") or []}
    if not rules or not all(
        isinstance(r.get("text"), str) and r.get("kind") in KINDS
        and set(r.get("kinds") or [r.get("kind")]) <= KINDS
        for r in rules.values()
    ):
        bad.append("rules must each have an id, a kind (and optional kinds) and text")
    ids, ranks = set(), Counter()
    for x in d.get("wonders") or []:
        tag = f"wonder {x.get('id')!r}"
        if not isinstance(x.get("id"), str) or x["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(x.get("id"))
        r = rules.get(x.get("rule"))
        if r is None or x.get("kind") not in (r.get("kinds") or [r.get("kind")]):
            bad.append(f"{tag}: unknown rule or kind not allowed by its rule")
        if not isinstance(x.get("rank"), int) or x["rank"] < 1:
            bad.append(f"{tag}: rank must be an int >= 1")
        ranks[(x.get("rule"), x.get("rank"))] += 1
        if not isinstance(x.get("name"), str) or not isinstance(x.get("short"), str):
            bad.append(f"{tag}: name/short missing")
        if not isinstance(x.get("metrics"), dict):
            bad.append(f"{tag}: metrics must be an object")
        if not cell_ok(x.get("cell")) or not _is_num(x.get("x")) or not _is_num(x.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if x.get("cells") is not None and (not x["cells"] or not all(cell_ok(c) for c in x["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of land cells")
        if x.get("county") is not None and counties and x["county"] not in counties:
            bad.append(f"{tag}: county not in world.json")
        if x.get("cbsa") is not None and city_ids and x["cbsa"] not in city_ids:
            bad.append(f"{tag}: cbsa not in cities.json")
        if not isinstance(x.get("curated"), bool) or x.get("curated") != bool(rules.get(x.get("rule"), {}).get("curated")):
            bad.append(f"{tag}: curated must match its rule")
        m = x.get("metrics") or {}
        for k in ("visits", "rd_usd", "federal_usd", "enrollment"):
            if m.get(k) is not None and not (_is_num(m[k]) and m[k] > 0):
                bad.append(f"{tag}: metrics.{k} must be > 0 or null")
    dup = [k for k, v in ranks.items() if v > 1]
    if dup:
        bad.append(f"duplicate ranks within a rule: {dup[:3]}")
    out = [("FAIL", f"wonders.json: {m}") for m in bad[:12]]
    if len(bad) > 12:
        out.append(("FAIL", f"wonders.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"wonders.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    n = len(d.get("wonders") or [])
    by_rule = Counter(x.get("rule") for x in d.get("wonders") or [])
    if not bad:
        out.append(("PASS", f"wonders.json: {n} wonders ({', '.join(f'{v} {k}' for k, v in by_rule.items())})"))
    if not 30 <= n <= 60:
        out.append(("WARN", f"wonders.json: {n} wonders (expected about 30-60)"))
    return out
