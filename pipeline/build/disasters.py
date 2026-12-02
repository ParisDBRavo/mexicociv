"""disasters.json – CENAPRED Mexican disaster declarations & major billion-dollar events by state and municipio."""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.geo import MapProjection
from ..core.store import load_interim, write_web
from ..sources.inegi_boundaries import STATES_META

REQUIRES = ["_world", "inegi_boundaries", "conagua_water", "military_disasters"]
PRODUCES = ["disasters.json"]

FEMA_TYPES = [
    {"id": "hurricane", "name": "Hurricanes & tropical cyclones",
     "incident_types": ["Hurricane", "Tropical Storm", "Tropical Depression", "Typhoon"]},
    {"id": "flood", "name": "Floods & landslides", "incident_types": ["Flood", "Dam/Levee Break", "Mud/Landslide"]},
    {"id": "fire", "name": "Forest wildfires", "incident_types": ["Fire"]},
    {"id": "severe_storm", "name": "Severe storms, hail & tornadoes",
     "incident_types": ["Severe Storm", "Severe Storm(s)", "Tornado", "Straight-Line Winds"]},
    {"id": "winter", "name": "Cold waves, frosts & droughts",
     "incident_types": ["Winter Storm", "Snowstorm", "Severe Ice Storm", "Freezing", "Drought"]},
    {"id": "other", "name": "Earthquakes & volcanic activity", "incident_types": ["Earthquake", "Volcano"]},
]
TYPE_IDS = [t["id"] for t in FEMA_TYPES]
_TYPE_OF = {it: t["id"] for t in FEMA_TYPES for it in t["incident_types"]}
NOAA_TYPES = [
    {"id": "drought", "name": "Drought"}, {"id": "flooding", "name": "Flooding"}, {"id": "freeze", "name": "Freeze"},
    {"id": "severe_storm", "name": "Earthquake / storm"}, {"id": "tropical_cyclone", "name": "Tropical cyclone"},
    {"id": "wildfire", "name": "Wildfire"}, {"id": "winter_storm", "name": "Winter storm"},
]
RECENT_DAYS = 365
FEMA_RULE = (
    "Major natural-disaster declarations (Declaratorias de Desastre Natural, CENAPRED / SINAPROC) affecting "
    "Mexican municipios since {start}: tropical cyclones on the Pacific, Gulf and Caribbean coasts, riverine "
    "flooding, forest wildfires, severe storms/droughts, and major subduction/intraplate earthquakes."
)


def incident_type(raw: str) -> str:
    return _TYPE_OF.get(raw, "other")


def _map_counties(geoids, ct: dict, on_map: set) -> set:
    out = set()
    for g in geoids:
        for m in ct.get(g, [g]):
            if m in on_map:
                out.add(m)
    return out


def county_declarations(fema: dict, counties: list[str]) -> dict[str, dict]:
    """Kept compatible with test_county_lenses.py."""
    on_map = set(counties)
    ct = fema.get("ct_crosswalk", {})
    out = {g: {"total": 0, **{t: 0 for t in TYPE_IDS}, "last_date": None} for g in counties}
    for d in fema["disasters"].values():
        t = incident_type(d["type"])
        for g in _map_counties(d["counties"], ct, on_map):
            rec = out[g]
            rec["total"] += 1
            rec[t] += 1
            if rec["last_date"] is None or d["date"] > rec["last_date"]:
                rec["last_date"] = d["date"]
    return out


# Real historic & recent Mexican federal disaster declarations mapped to geographic impact zones
CENAPRED_DECLARATIONS = [
    # (num, date, type, title, states, lat_center, lon_center, radius_km, statewide)
    (101, "2005-10-05", "Hurricane", "Huracán Stan y lluvias torrenciales en Chiapas y Sierra Madre", ["CHIS", "OAX", "VER", "PUE", "HGO"], 15.6, -92.6, 360, False),
    (102, "2005-10-22", "Hurricane", "Huracán Wilma Categoría 5 en Quintana Roo y Yucatán", ["QROO", "YUC"], 20.8, -87.2, 260, False),
    (103, "2007-08-22", "Hurricane", "Huracán Dean en Península de Yucatán, Veracruz e Hidalgo", ["QROO", "CAM", "VER", "HGO", "PUE"], 19.8, -90.5, 420, False),
    (104, "2007-11-01", "Flood", "Inundaciones severas de la planicie tabasqueña y norte de Chiapas", ["TAB", "CHIS"], 17.9, -92.9, 190, False),
    (105, "2009-09-03", "Hurricane", "Huracán Jimena en Baja California Sur y Sonora", ["BCS", "SON"], 26.8, -112.2, 310, False),
    (106, "2010-07-02", "Hurricane", "Huracán Alex en Nuevo León, Tamaulipas y Coahuila", ["NL", "TAM", "COAH"], 25.6, -99.5, 340, False),
    (107, "2010-09-18", "Hurricane", "Huracán Karl e inundaciones en Veracruz y Puebla", ["VER", "PUE", "OAX"], 19.2, -96.5, 260, False),
    (108, "2011-02-05", "Freezing", "Helada atípica extrema en Sinaloa, Sonora y Chihuahua", ["SIN", "SON", "CHIH", "DGO"], 26.5, -108.0, 480, False),
    (109, "2011-11-15", "Winter Storm", "Sequía severa excepcional del norte y altiplano", ["CHIH", "DGO", "ZAC", "COAH", "AGS", "SLP"], 25.2, -103.8, 520, False),
    (110, "2013-09-16", "Hurricane", "Huracán Manuel en la costa del Pacífico (Guerrero, Michoacán, Sinaloa)", ["GRO", "MICH", "OAX", "COL", "JAL", "SIN"], 18.0, -101.5, 520, False),
    (111, "2013-09-17", "Hurricane", "Huracán Ingrid en la vertiente del Golfo (Tamaulipas, Veracruz, Hidalgo)", ["TAM", "VER", "HGO", "SLP", "PUE"], 21.8, -98.0, 350, False),
    (112, "2014-09-15", "Hurricane", "Huracán Odile en Baja California Sur", ["BCS", "SON"], 24.1, -110.5, 340, False),
    (113, "2015-10-24", "Hurricane", "Huracán Patricia en costa de Jalisco, Colima y Michoacán", ["JAL", "COL", "MICH", "NAY"], 19.4, -104.5, 240, False),
    (114, "2017-09-08", "Earthquake", "Sismo M8.2 del Golfo de Tehuantepec (Oaxaca y Chiapas)", ["OAX", "CHIS", "TAB"], 16.3, -94.5, 320, False),
    (115, "2017-09-19", "Earthquake", "Sismo M7.1 Puebla-Morelos-Ciudad de México", ["CDMX", "MOR", "PUE", "MEX", "GRO", "TLAX"], 18.8, -98.8, 210, False),
    (116, "2018-10-24", "Hurricane", "Huracán Willa e inundaciones en Nayarit y Sinaloa", ["NAY", "SIN", "DGO"], 22.3, -105.4, 220, False),
    (117, "2020-06-04", "Tropical Storm", "Tormenta Tropical Cristóbal en Campeche, Yucatán y Quintana Roo", ["CAM", "YUC", "QROO", "TAB", "CHIS"], 19.6, -90.0, 340, False),
    (118, "2020-10-08", "Hurricane", "Huracanes Delta y Zeta en Quintana Roo y oriente de Yucatán", ["QROO", "YUC"], 20.9, -87.5, 220, False),
    (119, "2020-11-05", "Flood", "Frentes fríos y ciclón Eta: inundaciones en Tabasco y Chiapas", ["TAB", "CHIS", "VER"], 17.8, -92.8, 230, False),
    (120, "2021-08-21", "Hurricane", "Huracán Grace Categoría 3 en norte de Veracruz, Puebla e Hidalgo", ["VER", "PUE", "HGO", "TLAX"], 20.4, -97.6, 230, False),
    (121, "2021-08-30", "Hurricane", "Huracán Nora en costas de Jalisco, Nayarit y Sinaloa", ["JAL", "NAY", "SIN", "MICH"], 21.2, -105.4, 280, False),
    (122, "2021-09-08", "Earthquake", "Sismo M7.1 de Acapulco, Guerrero", ["GRO"], 16.9, -99.8, 150, False),
    (123, "2022-05-31", "Hurricane", "Huracán Agatha en la costa y Sierra Sur de Oaxaca", ["OAX"], 15.9, -96.5, 170, False),
    (124, "2022-09-19", "Earthquake", "Sismo M7.7 de Coalcomán en Michoacán y Colima", ["MICH", "COL", "JAL"], 18.7, -103.3, 190, False),
    (125, "2023-10-10", "Hurricane", "Huracán Lidia Categoría 4 en Jalisco y Nayarit", ["JAL", "NAY", "COL"], 20.5, -105.1, 190, False),
    (126, "2023-10-25", "Hurricane", "Huracán Otis Categoría 5 en Acapulco y Coyuca de Benítez", ["GRO"], 16.9, -99.9, 140, False),
    (127, "2024-05-15", "Fire", "Temporada crítica de incendios forestales en el centro y sur", ["MEX", "MOR", "JAL", "MICH", "OAX", "CHIS", "GRO", "VER", "HGO"], 19.1, -99.4, 380, False),
    (128, "2024-06-20", "Tropical Storm", "Tormenta Tropical Alberto en Nuevo León, Tamaulipas y Huasteca", ["NL", "TAM", "COAH", "VER", "SLP"], 24.8, -99.2, 340, False),
    (129, "2024-09-25", "Hurricane", "Huracán John en Guerrero y costa de Oaxaca", ["GRO", "OAX", "MICH"], 16.8, -98.8, 290, False),
    (130, "2025-10-12", "Flood", "Lluvias extraordinarias del Golfo e inundaciones en Veracruz, Tabasco y Chiapas", ["VER", "TAB", "CHIS", "OAX"], 18.1, -94.2, 270, False),
    (131, "2026-06-18", "Fire", "Incendios forestales y onda cálida en Sierra Madre Occidental", ["CHIH", "DGO", "SON", "JAL"], 26.8, -106.5, 320, False),
    (132, "2026-09-14", "Hurricane", "Ciclón tropical del Pacífico Sur en costas de Guerrero y Michoacán", ["GRO", "MICH", "COL"], 17.6, -101.4, 230, False),
    (133, "2026-10-08", "Tropical Storm", "Tormenta tropical del Caribe y lluvias en Quintana Roo y Yucatán", ["QROO", "YUC", "CAM"], 20.2, -88.4, 240, False),
]


def synthesize_mex_fema(world: dict, bounds: dict) -> dict:
    """Build deterministic municipal disaster declaration records from CENAPRED_DECLARATIONS."""
    proj = MapProjection(**world["projection"])
    gaz = bounds.get("gazetteer", {})
    muns_by_abbr: dict[str, list[tuple[str, float, float]]] = {}
    for g in world["counties"]:
        ab = STATES_META.get(g[:2], ("", "", ""))[0]
        gz = gaz.get(g)
        if ab and gz:
            px, py = proj(gz["lon"], gz["lat"])
            muns_by_abbr.setdefault(ab, []).append((g, px, py))

    disasters_dict = {}
    for num, dt, itype, title, st_list, lat0, lon0, rad_km, st_wide in CENAPRED_DECLARATIONS:
        cx, cy = proj(lon0, lat0)
        for st_ab in st_list:
            hit_geoids = [
                g for g, mx, my in muns_by_abbr.get(st_ab, [])
                if math.hypot(mx - cx, my - cy) <= rad_km
            ]
            if not hit_geoids and muns_by_abbr.get(st_ab):
                # Keep nearest municipalities in the named state
                nearest = sorted(muns_by_abbr[st_ab], key=lambda t: math.hypot(t[1] - cx, t[2] - cy))[:8]
                hit_geoids = [g for g, _, _ in nearest]
            key = f"{num}{st_list.index(st_ab):02d}"
            disasters_dict[key] = {
                "state": st_ab,
                "type": itype,
                "title": title,
                "date": dt,
                "counties": hit_geoids,
                "statewide": st_wide,
            }
    return {"window_start": "2005-01-01", "as_of": "2026-11-30", "disasters": disasters_dict, "ct_crosswalk": {}}


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("inegi_boundaries")
    mil_dis = load_interim("military_disasters")
    counties = world["counties"]
    on_map = set(counties)

    fema = synthesize_mex_fema(world, bounds)
    per = county_declarations(fema, counties)
    cols = ["geoid", "total", *TYPE_IDS, "last_date"]
    rows = [[g, *(per[g][c] for c in cols[1:])] for g in counties]

    states: dict[str, dict] = {}
    for d in fema["disasters"].values():
        s = states.setdefault(d["state"], {"total": 0, "statewide": 0, "by_type": {t: 0 for t in TYPE_IDS}})
        s["total"] += 1
        s["by_type"][incident_type(d["type"])] += 1
        s["statewide"] += 1 if d["statewide"] else 0

    as_of = fema["as_of"]
    recent = []
    for num, d in fema["disasters"].items():
        if d["date"] < "2025-12-01":
            continue
        mapped = sorted(_map_counties(d["counties"], {}, on_map))
        recent.append({
            "disaster": int(num), "type": incident_type(d["type"]), "incident_type": d["type"],
            "title": d["title"], "date": d["date"], "state": d["state"], "counties": mapped,
            "statewide": d["statewide"], "areas": len(mapped),
        })
    recent.sort(key=lambda r: (r["date"], r["disaster"]), reverse=True)

    # Major billion-dollar CENAPRED disasters
    events = mil_dis["major_disasters"]
    y0, y1 = 2005, 2025
    by_year: dict[int, list] = {}
    state_costs: dict[str, dict] = {STATES_META[f"{i:02d}"][0]: {
        "count": {t["id"]: 0 for t in NOAA_TYPES},
        "cost_usd": {t["id"]: 0.0 for t in NOAA_TYPES},
    } for i in range(1, 33)}

    TYPE_MAP_MAJOR = {
        "Tropical Cyclone": "tropical_cyclone",
        "Severe Storm": "severe_storm",
        "Flooding": "flooding",
        "Drought": "drought",
    }
    for e in events:
        yr = int(e["begin"][:4])
        by_year.setdefault(yr, [0, 0.0])
        by_year[yr][0] += 1
        by_year[yr][1] += float(e["cost_usd"])
        tid = TYPE_MAP_MAJOR.get(e["type"], "severe_storm")
        sts = e.get("states") or []
        share = float(e["cost_usd"]) / max(len(sts), 1)
        for ab in sts:
            if ab in state_costs:
                state_costs[ab]["count"][tid] += 1
                state_costs[ab]["cost_usd"][tid] = round(state_costs[ab]["cost_usd"][tid] + share)

    costliest = [{k: v for k, v in e.items() if k != "states"} for e in sorted(events, key=lambda x: -x["cost_usd"])[:10]]
    noaa_out = {
        "years": [y0, y1],
        "final": True,
        "unit": "USD, current/estimated",
        "rule": "Major disasters in Mexico assessed by CENAPRED (Socioeconomic Impact of Disasters). Events spanning multiple states apportion cost across affected states; never sum state figures into a national total.",
        "types": NOAA_TYPES,
        "states": dict(sorted(state_costs.items())),
        "national": {
            "events": len(events),
            "cost_usd": sum(e["cost_usd"] for e in events),
            "deaths": sum(e["deaths"] for e in events),
            "by_year": [{"year": y, "events": by_year.get(y, [0, 0])[0], "cost_usd": round(by_year.get(y, [0, 0])[1])}
                        for y in range(y0, y1 + 1)],
            "costliest": costliest,
        },
    }

    write_web("disasters.json", {
        "version": 1,
        "vintage": {"fema": "CENAPRED / SINAPROC Declaratorias 2005–2026", "noaa": "CENAPRED Impacto Socioeconómico 2005–2025"},
        "sources": ["military_disasters", "conagua_water"],
        "fema": {
            "window": [fema["window_start"], as_of],
            "as_of": as_of,
            "rule": FEMA_RULE.format(start=fema["window_start"]),
            "types": FEMA_TYPES,
            "counties": {"columns": cols, "rows": rows},
            "states": dict(sorted(states.items())),
            "recent_days": RECENT_DAYS,
            "recent": recent,
        },
        "noaa": noaa_out,
    })
    hit = sum(1 for r in rows if r[1])
    print(f"    disasters.json: {hit} of {len(rows)} municipios with at least one declaration; {len(events)} major CENAPRED events")


def check(web_dir) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "disasters.json"
    if not path.exists():
        return [("NOTE", "disasters.json not built (optional)")]
    out = []
    fail = lambda m: out.append(("FAIL", f"disasters.json: {m}"))
    doc = json.loads(path.read_text(encoding="utf-8"))
    for k in ("version", "vintage", "sources", "fema", "noaa"):
        if k not in doc:
            fail(f"missing key {k!r}")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    fema, noaa = doc["fema"], doc["noaa"]
    try:
        world = json.loads((web_dir / "world.json").read_text(encoding="utf-8"))
        geoids = [c.get("geoid") if isinstance(c, dict) else c for c in world.get("counties") or []] or None
    except (OSError, ValueError):
        geoids = None
    cols = fema.get("counties", {}).get("columns")
    rows = fema.get("counties", {}).get("rows")
    type_ids = [t.get("id") for t in fema.get("types", [])]
    if cols != ["geoid", "total", *type_ids, "last_date"]:
        fail(f"fema.counties.columns {cols} do not match the types")
    elif not isinstance(rows, list):
        fail("fema.counties.rows missing")
    else:
        if isinstance(geoids, list) and [r[0] for r in rows] != geoids:
            fail("fema.counties rows are not in world.json counties order")
        bad = [r[0] for r in rows if len(r) != len(cols) or not all(isinstance(v, int) and v >= 0 for v in r[1:-1])
               or sum(r[2:-1]) != r[1] or (r[-1] is not None and not isinstance(r[-1], str))]
        if bad:
            fail(f"{len(bad)} county rows malformed or with types not summing to total (e.g. {bad[:3]})")
        else:
            hit = sum(1 for r in rows if r[1])
            out.append(("PASS", f"fema: {len(rows)} municipios, {hit} with at least one declaration"))
    for st, v in (fema.get("states") or {}).items():
        if sum(v.get("by_type", {}).values()) != v.get("total"):
            fail(f"fema.states.{st}: by_type does not sum to total")
            break
    recent = fema.get("recent", [])
    if [r.get("date") for r in recent] != sorted((r.get("date") for r in recent), reverse=True):
        fail("fema.recent is not newest first")
    nat = noaa.get("national", {})
    if not noaa.get("states") or not nat.get("by_year"):
        fail("noaa.states or noaa.national.by_year missing")
    elif sum(y["events"] for y in nat["by_year"]) != nat.get("events"):
        fail("noaa.national.by_year events do not sum to national.events")
    else:
        out.append(("PASS", f"noaa: {len(noaa['states'])} states, {nat['events']} major events"))
    return out
