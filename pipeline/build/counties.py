"""Counties (Municipios): one row per Mexican municipio on the map for the Explorer table & Advisors."""

from __future__ import annotations

import json
import re
from collections import Counter

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from ..sources.inegi_boundaries import STATES_META
from .cities import nearest_land
from .disasters import county_declarations, synthesize_mex_fema
from .lenses import (
    AMENITIES_NOTE, COUNTY_LENSES, DISASTERS_NOTE, FAITH_CATEGORIES, FAITH_NOTE,
    WATER_STRESS_NOTE, amenities_by_county, classify_dialect, compute_hex_and_mun_water_stress,
    dominant_tradition, faith_county, prepare_municipal_records, ratio,
)

REQUIRES = [
    "_world", "inegi_boundaries", "inegi_censo", "datamexico_censo",
    "inegi_economy", "coneval_social", "conagua_water", "military_disasters", "cities.json",
]
PRODUCES = ["counties.json"]

METRICS = {
    "income": "income", "home_value": "home", "poverty": "poverty", "median_age": "age",
    "foreign_born": "foreign_born", "bachelors": "bachelors", "broadband": "broadband",
    "commute": "commute", "homeownership": "homeownership", "uninsured": "uninsured",
}
LAND = {
    "forest": ("forest", "Forest & selva", "Share of the municipio's land covered by forest or tropical selva (INEGI Serie VII)"),
    "crop": ("crop", "Cropland", "Share of the municipio's land in cultivated crops (INEGI Serie VII)"),
    "pasture": ("pasture", "Pasture", "Share of the municipio's land in pasture (INEGI Serie VII)"),
    "developed": ("developed", "Built-up", "Share of the municipio's land covered by urban settlements"),
}
LAND_NOTE = (", averaged over the hex samples that fall in the municipio (each hex's share counted once per sample). "
             "Null for small municipios that no sample hits.")


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is,
            "source": source, "description": description}


def _county_text(desc: str) -> str:
    desc = desc.replace(" of the municipios in each hex", "").replace(" of the counties in each hex", "").replace(", weighted by population", "")
    return re.sub(r" A hex [^.]*\.", "", desc).replace("each hex", "the municipio").replace("the hex", "the municipio")


def fields() -> list[dict]:
    out = [
        _field("geoid", "CVEGEO", "text", None, "neutral", "inegi_boundaries", "Official 5-digit INEGI municipal code (state + municipio)."),
        _field("name", "Municipality", "text", None, "neutral", "inegi_boundaries", "Municipality (Municipio or CDMX Alcaldía) name."),
        _field("state", "State", "text", None, "neutral", "inegi_boundaries", "State abbreviation."),
        _field("population", "Population", "int", "people", "neutral", "inegi_censo", "Total population (INEGI Censo 2020 POBTOT)."),
        _field("land_km2", "Land area", "km2", "km²", "neutral", "inegi_boundaries", "Equal-area land area in km²."),
        _field("density", "Density", "float", "people / km²", "neutral", "inegi_censo", "Residents per km² of land."),
    ]
    for key, lid in METRICS.items():
        meta = COUNTY_LENSES[lid][1]
        out.append(_field(key, meta["name"], meta["format"], meta["unit"], meta["higher_is"], meta["source"],
                          _county_text(meta["description"])))
    for key, (_, label, desc) in LAND.items():
        out.append(_field(key, label, "pct", "share of land", "neutral", "inegi_usv", desc + LAND_NOTE))
    out.append(_field("cbsa", "Metro / Urban area", "text", None, "neutral", "datamexico_censo",
                      "cities.json id of the Zona Metropolitana or urban area (SUN) the municipio belongs to, or null."))
    out.append(_field("cell", "Map hex", "int", None, "neutral", "inegi_boundaries",
                      "Representative Mexican land hex nearest the municipio's centre point."))
    out += community_fields()
    return out


def community_fields() -> list[dict]:
    cats = "; ".join(f"{c['id']} = {c['name']}" for c in FAITH_CATEGORIES)
    return [
        _field("indigenous_pct", "Indigenous speakers", "pct", "of residents 3+", "neutral", "inegi_censo",
               "Share of residents aged 3 and over speaking an indigenous language (INEGI Censo 2020 P3YM_HLI ÷ P_3YMAS)."),
        _field("indigenous_lang", "Leading indigenous language", "text", None, "neutral", "datamexico_censo",
               "Most spoken indigenous language family in the municipio (INEGI Censo 2020), or null if none reported."),
        _field("water_stress", "Water stress", "float", "index (0–100)", "bad", "conagua_water",
               "CONAGUA hydrological basin water-stress index (0–100). " + WATER_STRESS_NOTE),
        _field("water_lack", "No piped water", "pct", "of inhabited homes", "bad", "inegi_censo",
               "Share of inhabited homes lacking piped water on premises (1 − VPH_AGUADV ÷ TVIVPARHAB, INEGI Censo 2020)."),
        _field("remittances_pc", "Remittances per person", "usd", "$/resident/yr", "neutral", "coneval_social",
               "Annual family remittances received from abroad in USD per resident (Banco de México 2025)."),
        _field("extreme_poverty", "Extreme poverty", "pct", "of residents", "bad", "coneval_social",
               "Share of residents in extreme multidimensional poverty (CONEVAL 2020)."),
        _field("gini", "Inequality (Gini)", "float", "Gini (0–1)", "bad", "coneval_social",
               "Municipal income Gini coefficient (CONEVAL 2020)."),
        _field("faith", "Faith", "float", "affiliated per 100 residents", "neutral", "inegi_censo",
               "Residents reporting a religious affiliation per 100 residents (INEGI Censo 2020). " + FAITH_NOTE),
        _field("faith_tradition", "Largest tradition", "text", None, "neutral", "inegi_censo",
               f"Largest religious group in 2020 ({cats}). " + FAITH_NOTE),
        _field("amenities", "Wellbeing", "float", "index (100 = average municipio)", "good", "coneval_social",
               "Social wellbeing index from CONEVAL basic-needs indicators. " + AMENITIES_NOTE),
        _field("disasters", "Disasters", "int", "major declarations", "bad", "military_disasters",
               "Major natural-disaster declarations naming the municipio since 2005. " + DISASTERS_NOTE),
    ]


def _round(v, fmt):
    if v is None:
        return None
    if fmt == "pct":
        return round(max(0.0, min(1.0, v)), 4)
    if fmt == "float":
        return round(v, 3 if abs(v) < 2 else 1)
    return round(v, 1) if abs(v) < 1000 else round(v)


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("inegi_boundaries")
    censo = load_interim("inegi_censo")
    dm = load_interim("datamexico_censo")
    econ = load_interim("inegi_economy")
    coneval = load_interim("coneval_social")
    conagua = load_interim("conagua_water")

    gaz = bounds["gazetteer"]
    cities_list = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    cbsa_of = {g: c["id"] for c in cities_list for g in c.get("counties", [])}

    pct, cover = world.get("pct"), world.get("cover")
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    state_idx = {fips: k for k, fips in enumerate(world["states"])}
    geoids = world["counties"]

    enriched, faith_recs, places_recs = prepare_municipal_records(geoids, censo, dm, econ, coneval)
    amen_idx, _ = amenities_by_county(places_recs, geoids)
    _, mun_wstress = compute_hex_and_mun_water_stress(world, bounds, conagua)
    fema_synth = synthesize_mex_fema(world, bounds)
    per_decl = county_declarations(fema_synth, geoids)

    def rep_cell(geoid, g):
        if not g or g.get("lon") is None or g.get("lat") is None:
            return None
        x, y = proj(g["lon"], g["lat"])
        c = nearest_land(grid, owner, max(grid.cell_at(x, y), 0), x, y, state_idx.get(geoid[:2], -9))
        return c if c >= 0 else None

    land_acc: list[list] = [[0, *[0] * len(LAND)] for _ in geoids]
    if pct and cover:
        for i, s in enumerate(world["county_samples"]):
            if owner[i] < 0 or not cover[i]:
                continue
            for k in s:
                if k >= 0:
                    acc = land_acc[k]
                    acc[0] += 1
                    for j, (pkey, _, _) in enumerate(LAND.values(), 1):
                        acc[j] += pct[pkey][i]

    flds = fields()
    cols = [f["key"] for f in flds]
    fmt = {f["key"]: f["format"] for f in flds}
    rows = []

    for k, geoid in enumerate(geoids):
        g = gaz.get(geoid, {})
        rec = enriched.get(geoid, {})
        pop = rec.get("POBTOT")
        area = g.get("aland_km2")
        n_smp, *sums = land_acc[k]
        fc = faith_county(faith_recs.get(geoid))
        trad = dominant_tradition(fc["trad"]) if fc else None

        # Dominant indigenous language name for this municipality
        ind_map = dm["indig_by_mun"].get(geoid, {})
        top_lang = max(ind_map, key=ind_map.get) if ind_map else None

        values = {
            "geoid": geoid,
            "name": g.get("name") or rec.get("name") or geoid,
            "state": STATES_META.get(geoid[:2], ("", "", ""))[0],
            "population": pop,
            "land_km2": round(area, 1) if area else None,
            "density": round(pop / area, 2) if pop is not None and area else None,
            **{key: _round(COUNTY_LENSES[lid][0](rec), fmt[key]) for key, lid in METRICS.items()},
            **{key: (round(min(1.0, s / n_smp / 100), 3) if n_smp else None) for key, s in zip(LAND, sums)},
            "cbsa": cbsa_of.get(geoid),
            "cell": rep_cell(geoid, g),
            "indigenous_pct": _round(ratio(rec, ["P3YM_HLI"], "P_3YMAS"), "pct"),
            "indigenous_lang": top_lang,
            "water_stress": mun_wstress.get(geoid),
            "water_lack": _round(COUNTY_LENSES["water_lack"][0](rec), "pct"),
            "remittances_pc": _round(rec.get("_remittances_pc"), "usd"),
            "extreme_poverty": _round(rec.get("_extreme_poverty"), "pct"),
            "gini": _round(rec.get("_gini"), "float"),
            "faith": round(min(100.0, fc["faith"]), 1) if fc else None,
            "faith_tradition": FAITH_CATEGORIES[trad]["name"] if trad is not None else None,
            "amenities": round(amen_idx[geoid], 1) if amen_idx.get(geoid) is not None else None,
            "disasters": per_decl[geoid]["total"] if geoid in per_decl else 0,
        }
        rows.append([values[c] for c in cols])

    write_web("counties.json", {
        "vintage": "INEGI Censo 2020, CONEVAL 2020, CONAGUA & Banxico 2025",
        "fields": flds,
        "columns": cols,
        "rows": rows,
    })
    print(f"    counties.json: {len(rows)} municipios × {len(cols)} columns")
