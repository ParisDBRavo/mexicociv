"""Lenses = per-hex map overlays built from Mexican municipal, hydrological & land-cover data.

Includes core socioeconomic lenses (in USD & metric) plus Mexico-specific lenses requested for MexicoCiv:
- Indigenous speakers (%) & Dominant Indigenous Language (72 INEGI languages grouped into 13 major families + Spanish-dominant)
- Water Stress (CONAGUA hydrological basin water-stress index 0–100) & Household Piped-Water Scarcity (%)
- Multidimensional Poverty, Extreme Poverty & Gini (CONEVAL)
- Family Remittances per capita in USD (Banco de México)
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land
from .citizens import _estimate_median_age
from .disasters import county_declarations, synthesize_mex_fema
from .yields import build_mexico_econ_context

REQUIRES = [
    "_world", "inegi_boundaries", "inegi_censo", "datamexico_censo",
    "inegi_economy", "coneval_social", "conagua_water", "military_disasters",
]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People & Languages"},
    {"id": "prosperity", "name": "Prosperity & Remittances"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "life", "name": "Daily life & Water"},
    {"id": "faith", "name": "Faith"},
    {"id": "hazards", "name": "Water Stress & Hazards"},
    {"id": "land", "name": "Land & Biomes"},
]


def ratio(rec: dict, num: list[str], den: str) -> float | None:
    d = rec.get(den)
    vals = [rec.get(k) for k in num]
    if not d or any(v is None for v in vals):
        return None
    return max(0.0, min(1.0, sum(vals) / d))


def nice(v: float, up: bool) -> float:
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    return [lo, hi] if hi > lo else [lo, nice(vals[-1], True) or lo + 1]


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."

# Metadata shared with counties.py (exact keys expected by test_city_view.py and advisors/core/data.js)
COUNTY_LENSES = {
    "income": (
        lambda r: r.get("_income_usd"),
        {
            "group": "prosperity", "name": "Income", "icon": "l-income", "emoji": "💵",
            "unit": "estimated household income, $/yr", "format": "usd", "scale": "linear",
            "higher_is": "good", "source": "inegi_economy",
            "ramp": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
            "description": "Estimated annual household income in US dollars of the municipios in each hex, weighted by population (ENOE wages & Censos Económicos remuneration converted at World Bank MXN/USD).",
        },
    ),
    "home": (
        lambda r: None,  # INEGI Censo does not collect home market values; kept in COUNTY_LENSES for counties.json schema
        {
            "group": "prosperity", "name": "Home value", "icon": "l-home", "emoji": "🏠",
            "unit": "median home value, $", "format": "usd", "scale": "log",
            "higher_is": "neutral", "source": "inegi_censo",
            "ramp": ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"],
            "description": "Median home value is not collected in Mexico's Population & Housing Census (left null).",
        },
    ),
    "poverty": (
        lambda r: r.get("_poverty"),
        {
            "group": "prosperity", "name": "Poverty", "icon": "l-poverty", "emoji": "🥣",
            "unit": "share of people in multidimensional poverty", "format": "pct", "scale": "linear",
            "higher_is": "bad", "source": "coneval_social",
            "ramp": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
            "description": "Share of residents in multidimensional poverty (CONEVAL 2020: income below the wellbeing threshold plus at least one social deprivation).",
        },
    ),
    "extreme_poverty": (
        lambda r: r.get("_extreme_poverty"),
        {
            "group": "prosperity", "name": "Extreme poverty", "icon": "l-poverty", "emoji": "⚠️",
            "unit": "share of people in extreme poverty", "format": "pct", "scale": "linear",
            "higher_is": "bad", "source": "coneval_social",
            "ramp": ["#0b0719", "#3b0f3f", "#7f194d", "#c62f42", "#f0784d", "#fce2c4"],
            "description": "Share of residents in extreme multidimensional poverty (CONEVAL 2020: income below the minimum food-basket line and 3+ social deprivations).",
        },
    ),
    "gini": (
        lambda r: r.get("_gini"),
        {
            "group": "prosperity", "name": "Inequality (Gini)", "icon": "l-income", "emoji": "⚖️",
            "unit": "Gini coefficient (0 = equal, 1 = unequal)", "format": "float", "scale": "linear",
            "higher_is": "bad", "source": "coneval_social",
            "ramp": ["#0d2238", "#1d4d6b", "#3f7d8c", "#8ab07c", "#dfcf6a", "#f7924a"],
            "description": "Municipal income Gini coefficient measured by CONEVAL (2020).",
        },
    ),
    "remittances": (
        lambda r: r.get("_remittances_pc"),
        {
            "group": "prosperity", "name": "Remittances", "icon": "l-income", "emoji": "💸",
            "unit": "USD per resident / year", "format": "usd", "scale": "log",
            "higher_is": "neutral", "source": "coneval_social",
            "ramp": ["#0a1f1c", "#14493f", "#247a63", "#4cb080", "#9be09e", "#eefce3"],
            "description": "Annual family remittances received from abroad in US dollars per resident (Banco de México 2025 ÷ municipal population).",
        },
    ),
    "indigenous": (
        lambda r: ratio(r, ["P3YM_HLI"], "P_3YMAS"),
        {
            "group": "people", "name": "Indigenous speakers", "icon": "l-people", "emoji": "🪶",
            "unit": "residents aged 3+ speaking an indigenous language", "format": "pct", "scale": "linear",
            "higher_is": "neutral", "source": "inegi_censo",
            "ramp": ["#120d24", "#351c59", "#6c2c82", "#b3467a", "#eb8158", "#fde28a"],
            "description": "Share of residents aged 3 and older who speak one of Mexico's 68+ indigenous languages (INEGI Censo 2020, P3YM_HLI ÷ P_3YMAS).",
        },
    ),
    "age": (
        lambda r: r.get("_median_age"),
        {
            "group": "people", "name": "Median age", "icon": "l-age", "emoji": "🎂",
            "unit": "years", "format": "years", "scale": "linear",
            "higher_is": "neutral", "source": "inegi_censo",
            "ramp": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"],
            "description": "Median age of residents interpolated from INEGI Censo 2020 municipal age brackets.",
        },
    ),
    "foreign_born": (
        lambda r: r.get("_foreign_born"),
        {
            "group": "people", "name": "Born abroad", "icon": "l-foreign-born", "emoji": "🌍",
            "unit": "share of residents born outside Mexico", "format": "pct", "scale": "linear",
            "higher_is": "neutral", "source": "datamexico_censo",
            "ramp": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"],
            "description": "Share of residents born in another country (INEGI Censo 2020: strong concentrations in border cities, Baja California, Los Cabos, San Miguel de Allende, Chapala & Mennonite regions).",
        },
    ),
    "bachelors": (
        lambda r: r.get("_bachelors"),
        {
            "group": "knowledge", "name": "Degrees", "icon": "l-degrees", "emoji": "🎓",
            "unit": "adults with bachelor's degree (licenciatura) or higher", "format": "pct", "scale": "linear",
            "higher_is": "good", "source": "datamexico_censo",
            "ramp": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
            "description": "Share of educated adults holding a bachelor's degree (licenciatura), specialty, master's or doctorate (INEGI Censo 2020).",
        },
    ),
    "broadband": (
        lambda r: ratio(r, ["VPH_INTER"], "TVIVPARHAB"),
        {
            "group": "knowledge", "name": "Broadband", "icon": "l-broadband", "emoji": "📡",
            "unit": "inhabited homes with internet access", "format": "pct", "scale": "linear",
            "higher_is": "good", "source": "inegi_censo",
            "ramp": ["#1a0a2e", "#3f1d6b", "#6a3fa0", "#9a72c9", "#c9a9e6", "#f3e8ff"],
            "description": "Share of inhabited private dwellings with internet access (INEGI Censo 2020, VPH_INTER ÷ TVIVPARHAB).",
        },
    ),
    "commute": (
        lambda r: r.get("_commute_min"),
        {
            "group": "life", "name": "Commute", "icon": "l-commute", "emoji": "🚗",
            "unit": "mean minutes to work, one way", "format": "minutes", "scale": "linear",
            "higher_is": "bad", "source": "datamexico_censo",
            "ramp": ["#2b0b1e", "#5e1742", "#93275f", "#c84f7c", "#ea8fa8", "#fbd9e1"],
            "description": "Mean one-way travel time to work among commuters who leave home (INEGI Censo 2020 Cuestionario Ampliado).",
        },
    ),
    "water_lack": (
        lambda r: (round(1.0 - r["VPH_AGUADV"] / r["TVIVPARHAB"], 4) if r.get("TVIVPARHAB") and r.get("VPH_AGUADV") is not None else None),
        {
            "group": "life", "name": "No piped water", "icon": "l-uninsured", "emoji": "🚰",
            "unit": "homes without piped water on premises", "format": "pct", "scale": "linear",
            "higher_is": "bad", "source": "inegi_censo",
            "ramp": ["#091a26", "#163f59", "#2b6e82", "#699f8c", "#d6be72", "#f26b43"],
            "description": "Share of inhabited homes lacking piped water inside the dwelling or lot (1 − VPH_AGUADV ÷ TVIVPARHAB, INEGI Censo 2020).",
        },
    ),
    "homeownership": (
        lambda r: ratio(r, ["VPH_PISODT"], "TVIVPARHAB"),
        {
            "group": "life", "name": "Solid housing", "icon": "l-homeownership", "emoji": "🔑",
            "unit": "homes with durable non-earth flooring", "format": "pct", "scale": "linear",
            "higher_is": "good", "source": "inegi_censo",
            "ramp": ["#1c1a05", "#45410f", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"],
            "description": "Share of inhabited homes built with cement, tile, wood or mosaic flooring rather than bare earth (INEGI Censo 2020, VPH_PISODT ÷ TVIVPARHAB).",
        },
    ),
    "uninsured": (
        lambda r: ratio(r, ["PSINDER"], "POBTOT"),
        {
            "group": "life", "name": "Uninsured", "icon": "l-uninsured", "emoji": "🩺",
            "unit": "residents without health-service affiliation", "format": "pct", "scale": "linear",
            "higher_is": "bad", "source": "inegi_censo",
            "ramp": ["#1a0505", "#4a0f0f", "#80201a", "#b8452b", "#e07b54", "#f9c9a8"],
            "description": "Share of residents not affiliated with IMSS, ISSSTE, Pemex, Defensa/Marina or public/private health institutions (INEGI Censo 2020, PSINDER ÷ POBTOT).",
        },
    ),
}

LAND_LENSES = {
    "forest": (
        ["forest"],
        {
            "name": "Forest & selva", "icon": "l-forest", "emoji": "🌲",
            "ramp": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
            "description": "Share of the hex's land covered by pine, oak, cloud forest or tropical selva (INEGI Uso del Suelo y Vegetación Serie VII).",
        },
    ),
    "farmland": (
        ["crop", "pasture"],
        {
            "name": "Farmland", "icon": "l-farmland", "emoji": "🚜",
            "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
            "description": "Share of the hex's land in irrigated/rainfed crops or cultivated pasture (INEGI Serie VII).",
        },
    ),
    "matorral": (
        ["shrub"],
        {
            "name": "Desert & matorral", "icon": "l-farmland", "emoji": "🌵",
            "ramp": ["#1f1810", "#4a3720", "#7d5b32", "#b0864d", "#d8b478", "#f6dfb2"],
            "description": "Share of the hex's land in xerophytic desert scrub and matorral (INEGI Serie VII).",
        },
    ),
    "developed": (
        ["developed"],
        {
            "name": "Built-up", "icon": "l-developed", "emoji": "🏙️",
            "ramp": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
            "description": "Share of the hex's land covered by urban settlements (INEGI Serie VII & Natural Earth 1:10m urban footprints).",
        },
    ),
}

# Indigenous Language categorical palette (index 0 = <1% indigenous speakers so 0% of Mexican hexes are null)
INDIGENOUS_CATEGORIES = [
    {"id": "spanish_majority", "name": "Spanish majority (<1% indigenous)", "color": "#2f3847",
     "description": "Fewer than 1% of residents aged 3+ speak an indigenous language."},
    {"id": "nahuatl", "name": "Náhuatl", "color": "#e05a47",
     "description": "Mexico's most spoken indigenous language (~1.65M speakers across Puebla, Veracruz, Hidalgo, Guerrero, San Luis Potosí, Morelos, Tlaxcala & Edomex)."},
    {"id": "maya", "name": "Maya (Yucatec)", "color": "#2ca58d",
     "description": "Yucatec Maya (~775k speakers across Yucatán, Quintana Roo & Campeche)."},
    {"id": "tseltal_tsotsil", "name": "Tseltal & Tsotsil", "color": "#4ea8de",
     "description": "Mayan languages of the Chiapas Highlands (~1.14M speakers combined)."},
    {"id": "mixteco", "name": "Mixteco (Tu'un Savi)", "color": "#9b5de5",
     "description": "Oto-Manguean language of La Mixteca in Oaxaca, Guerrero & Puebla (~526k speakers)."},
    {"id": "zapoteco", "name": "Zapoteco (Diidxazá)", "color": "#f4a261",
     "description": "Oto-Manguean languages of Oaxaca's Central Valleys, Sierra & Isthmus (~490k speakers)."},
    {"id": "otomi_mazahua", "name": "Otomí & Mazahua", "color": "#8ac926",
     "description": "Central highland Oto-Pamean languages of Hidalgo, Estado de México, Querétaro & Michoacán (~450k speakers)."},
    {"id": "totonaco_huasteco", "name": "Totonaco & Teenek (Huasteco)", "color": "#f7d154",
     "description": "Gulf-slope languages of Totonacapan (Veracruz/Puebla) and La Huasteca (SLP/Veracruz, ~425k speakers)."},
    {"id": "chol_maya", "name": "Ch'ol & Chontal", "color": "#00bbf9",
     "description": "Lowland Mayan languages of northern Chiapas, Palenque and Tabasco (~315k speakers)."},
    {"id": "mazateco_chinanteco", "name": "Mazateco, Chinanteco & Mixe", "color": "#f15bb5",
     "description": "Northern Oaxaca mountain languages of Papaloapan, Cañada and Sierra Mixe (~530k speakers)."},
    {"id": "purepecha", "name": "Purépecha (Tarasco)", "color": "#577590",
     "description": "Language isolate of the Michoacán Highlands and Lake Pátzcuaro (~142k speakers)."},
    {"id": "raramuri_north", "name": "Rarámuri (Tarahumara), Yaqui, Mayo & Wixárika", "color": "#d97724",
     "description": "Uto-Aztecan languages of the Sierra Madre Occidental and Northwest (Chihuahua, Sonora, Sinaloa, Durango, Nayarit & Jalisco)."},
    {"id": "other_indigenous", "name": "Tlapaneco, Amuzgo & other indigenous", "color": "#b5a886",
     "description": "Me'phaa (Tlapaneco), Ñomndaa (Amuzgo), Chatino, Triqui, Cora, Tepehuano and other Mexican indigenous languages."},
]
INDIG_INDEX = {c["id"]: idx for idx, c in enumerate(INDIGENOUS_CATEGORIES)}

# Kept identical to test_county_lenses.py contract (`FaithTest.test_categories_match_the_contract`)
FAITH_CATEGORIES = [
    {"id": "evangelical", "name": "Evangelical & Protestant", "color": "#c8643b",
     "description": "Protestant, Pentecostal, Evangelical and other non-Catholic Christian denominations (INEGI PRO_CRIEVA)."},
    {"id": "mainline", "name": "Mainline Protestant", "color": "#4f7cc0",
     "description": "Historical Protestant congregations (grouped in PRO_CRIEVA in the Mexican Census)."},
    {"id": "black_protestant", "name": "Afro-descendant Protestant", "color": "#8a5bb5",
     "description": "Included for schema compatibility."},
    {"id": "catholic", "name": "Catholic", "color": "#e3b23c",
     "description": "Roman Catholic affiliation (INEGI Censo 2020 PCATOLICA; ~77.7% nationally)."},
    {"id": "orthodox", "name": "Orthodox Christian", "color": "#2f9e95",
     "description": "Eastern and Oriental Orthodox communities."},
    {"id": "lds", "name": "Latter-day Saints", "color": "#6aa84f",
     "description": "Latter-day Saints communities."},
    {"id": "other", "name": "Other faiths / Unaffiliated", "color": "#9a9aa8",
     "description": "Other religious traditions (POTRAS_REL) and residents reporting no religion (PSIN_RELIG)."},
]
FAITH_NOTE = (
    "Self-reported religious affiliation of residents in INEGI's 2020 Population & Housing Census (unlike congregation "
    "rosters, this directly surveys residents; ~8.1% of Mexicans report no religious affiliation, rising above 15% in "
    "Quintana Roo, Baja California and parts of Chiapas)."
)
AMENITY_MEASURES = ["mhlth", "depression", "ghlth", "lpa"]
AMENITIES_NOTE = (
    "Composite social-wellbeing index (100 = average municipio; higher = fewer social deprivations) built from "
    "CONEVAL 2020 municipal shares lacking health access, quality housing, basic home utilities and nutritious food."
)
DISASTERS_NOTE = "Counts federal disaster declarations affecting the municipio since 2005; an administrative trigger, not direct monetary damage."
WATER_STRESS_NOTE = (
    "Derived from CONAGUA's official hydrological basin water-availability decrees (DOF, NOM-011-CONAGUA): "
    "70–100 indicates basins in official deficit / zero uncommitted runoff; <20 indicates water-abundant basins."
)


def classify_dialect(dname: str) -> str:
    s = dname.lower()
    if "náhuatl" in s or "nahuatl" in s:
        return "nahuatl"
    if s == "maya" or "lacand" in s:
        return "maya"
    if "tseltal" in s or "tzeltal" in s or "tsotsil" in s or "tzotzil" in s or "tojolabal" in s or "mam" in s:
        return "tseltal_tsotsil"
    if "mixtec" in s:
        return "mixteco"
    if "zapotec" in s:
        return "zapoteco"
    if "otom" in s or "mazahua" in s or "matlatzinca" in s or "pame" in s or "chichimec" in s:
        return "otomi_mazahua"
    if "totonac" in s or "huastec" in s or "tepehua" in s:
        return "totonaco_huasteco"
    if "ch'ol" in s or "chol" in s or "chontal" in s:
        return "chol_maya"
    if "mazatec" in s or "chinantec" in s or "mixe" in s or "cuicatec" in s or "popoluca" in s:
        return "mazateco_chinanteco"
    if "tarasc" in s or "purépecha" in s or "purepecha" in s:
        return "purepecha"
    if any(k in s for k in ("tarahumara", "rarámuri", "yaqui", "mayo", "huichol", "cora", "tepehuano", "seri", "pápago", "guarij")):
        return "raramuri_north"
    return "other_indigenous"


def faith_county(rec: dict | None) -> dict | None:
    """Compatible with test_county_lenses.py FaithTest."""
    if not rec or rec.get("adherents") is None or not rec.get("pop"):
        return None
    trad = {c["id"]: rec.get(c["id"]) or 0 for c in FAITH_CATEGORIES}
    trad["other"] = max((rec.get("other") or 0) - (rec.get("lds") or 0), 0)
    return {"faith": rec["adherents"] / rec["pop"] * 100, "trad": trad}


def dominant_tradition(trad: dict) -> int | None:
    best = max(range(len(FAITH_CATEGORIES)), key=lambda i: trad.get(FAITH_CATEGORIES[i]["id"], 0))
    return best if trad.get(FAITH_CATEGORIES[best]["id"], 0) > 0 else None


def amenities_by_county(places: dict, geoids: list[str]) -> tuple[dict, dict]:
    """Compatible with test_county_lenses.py AmenitiesTest."""
    rows = {g: places.get(g) for g in geoids}
    full = {g: r for g, r in rows.items() if r and all(r.get(m) is not None for m in AMENITY_MEASURES)}
    if not full:
        return {g: None for g in geoids}, {m: (0.0, 1.0) for m in AMENITY_MEASURES}
    stats = {}
    for m in AMENITY_MEASURES:
        vals = [r[m] for r in full.values()]
        mean = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) or 1.0
        stats[m] = (mean, sd)
    out = {
        g: (100 - 10 * sum((r[m] - stats[m][0]) / stats[m][1] for m in AMENITY_MEASURES) / len(AMENITY_MEASURES))
        if g in full else None
        for g, r in rows.items()
    }
    return out, stats


def veterans_share(rec: dict) -> float | None:
    return ratio(rec, ["B21001_002"], "B21001_001")


def _optional(name: str):
    try:
        return load_interim_payload(name)
    except FileNotFoundError:
        return None


def _spread(weights, cvals: list, digits: int) -> list:
    out = [None] * len(weights)
    for i, parts in enumerate(weights):
        vals = [(cvals[k], p) for k, p in parts if cvals[k] is not None]
        wsum = sum(p for _, p in vals)
        if wsum:
            out[i] = round(sum(v * p for v, p in vals) / wsum, digits)
    return out


def prepare_municipal_records(geoids: list[str], censo: dict, dm: dict, econ: dict, coneval: dict) -> tuple[dict[str, dict], dict[str, dict], dict[str, dict]]:
    """Return (enriched_mun_recs, faith_recs, wellbeing_places_recs) keyed by 5-digit geoid."""
    ctx = build_mexico_econ_context(censo, econ)
    censo_muns = censo["municipios"]
    pov_muns = coneval["municipios"]
    rem_usd = coneval["remittances_usd"]

    enriched = {}
    faith_recs = {}
    places_recs = {}

    for g in geoids:
        m = dict(censo_muns.get(g) or {})
        pop = m.get("POBTOT")
        if not pop:
            continue
        p18 = m.get("P_18YMAS") or round(pop * 0.68)
        p18_24 = m.get("P_18A24") or round(pop * 0.12)
        p60 = m.get("P_60YMAS") or round(pop * 0.11)
        child = max(0, pop - p18)
        elder = min(p18, p60)
        young = min(max(0, p18 - elder), round(p18_24 * 2.18))
        midlife = max(0, p18 - elder - young)

        m["_median_age"] = _estimate_median_age(child, young, midlife, elder)
        m["_income_usd"] = ctx["mun_income_usd"].get(g)

        pv = pov_muns.get(g, {})
        m["_poverty"] = pv.get("poverty")
        m["_extreme_poverty"] = pv.get("extreme_poverty")
        m["_gini"] = pv.get("gini")

        r_val = rem_usd.get(g)
        m["_remittances_pc"] = round(r_val / pop, 1) if r_val is not None and r_val > 0 else None

        fb = dm["foreign_by_mun"].get(g)
        m["_foreign_born"] = round(fb["foreign"] / fb["total"], 4) if fb and fb["total"] > 0 else 0.0

        ed = dm["edu_by_mun"].get(g)
        ed_tot = sum(ed.values()) if ed else 0
        m["_bachelors"] = round((ed["bachelors"] + ed["graduate"]) / ed_tot, 4) if ed_tot > 0 else None

        m["_commute_min"] = dm["mean_commute_mun"].get(g)
        enriched[g] = m

        # Religious affiliation (INEGI Censo 2020)
        cat = m.get("PCATOLICA")
        ev = m.get("PRO_CRIEVA")
        oth = m.get("POTRAS_REL")
        non_rel = m.get("PSIN_RELIG")
        if cat is not None and ev is not None:
            adh = cat + ev + (oth or 0)
            faith_recs[g] = {
                "pop": pop,
                "adherents": min(pop, adh),
                "catholic": cat,
                "evangelical": ev,
                "mainline": 0,
                "black_protestant": 0,
                "orthodox": 0,
                "lds": 0,
                "other": (oth or 0) + (non_rel or 0),
            }

        # CONEVAL 4 core deprivations (% 0..100) for Wellbeing index (`amenities`)
        if all(pv.get(k) is not None for k in ("lack_health", "lack_housing", "lack_services", "lack_food")):
            places_recs[g] = {
                "mhlth": pv["lack_health"] * 100,
                "depression": pv["lack_housing"] * 100,
                "ghlth": pv["lack_services"] * 100,
                "lpa": pv["lack_food"] * 100,
            }

    return enriched, faith_recs, places_recs


def compute_hex_and_mun_water_stress(world: dict, bounds: dict, conagua: dict) -> tuple[list[float | None], dict[str, float]]:
    """Sample CONAGUA's 757 hydrological basins at every Mexican hex and municipal centre."""
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]

    basin_shapes = []
    basin_stress = []
    basin_centers = []
    for b in conagua["basins"]:
        proj_rings = [[proj(lon, lat) for lon, lat in r] for r in b["rings"] if len(r) >= 3]
        if not proj_rings:
            continue
        s = Shape(proj_rings)
        basin_shapes.append(s)
        basin_stress.append(float(b["stress"]))
        x0, y0, x1, y1 = s.bbox
        basin_centers.append(((x0 + x1) * 0.5, (y0 + y1) * 0.5, float(b["stress"])))

    b_idx = ShapeIndex(basin_shapes, cell_km=70.0)
    offsets = [(0.0, 0.0)] + [
        (0.6 * grid.radius * math.cos(math.radians(60 * k - 30)), 0.6 * grid.radius * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]

    def stress_at(x: float, y: float) -> float:
        bi = b_idx.locate(x, y)
        if bi >= 0:
            return basin_stress[bi]
        return min(basin_centers, key=lambda t: math.hypot(x - t[0], y - t[1]))[2] if basin_centers else 35.0

    hex_stress: list[float | None] = [None] * grid.size
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        vals = [stress_at(cx + dx, cy + dy) for dx, dy in offsets]
        hex_stress[i] = round(sum(vals) / len(vals), 1)

    mun_stress: dict[str, float] = {}
    gaz = bounds.get("gazetteer", {})
    for g in world["counties"]:
        gz = gaz.get(g)
        if gz:
            mx, my = proj(gz["lon"], gz["lat"])
            mun_stress[g] = round(stress_at(mx, my), 1)

    return hex_stress, mun_stress


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("inegi_boundaries")
    censo = load_interim("inegi_censo")
    dm = load_interim("datamexico_censo")
    econ = load_interim("inegi_economy")
    coneval = load_interim("coneval_social")
    conagua = load_interim("conagua_water")

    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    samples = world["county_samples"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius ** 2
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    gaz = bounds["gazetteer"]
    geoids = world["counties"]

    enriched, faith_recs, places_recs = prepare_municipal_records(geoids, censo, dm, econ, coneval)
    total_hits = Counter(k for s in samples for k in s if k >= 0)

    county = []
    for geoid in geoids:
        rec = enriched.get(geoid)
        pop = rec.get("POBTOT") if rec else None
        county.append(
            {"geoid": geoid, "pop": pop, **{lid: fn(rec) for lid, (fn, _) in COUNTY_LENSES.items()}}
            if pop is not None
            else None
        )

    small_by_cell: dict[int, list[int]] = {}
    for k, c in enumerate(county):
        if not c or total_hits[k]:
            continue
        g = gaz.get(c["geoid"])
        if not g:
            continue
        x, y = proj(g["lon"], g["lat"])
        cell = grid.cell_at(x, y)
        if cell < 0 or not samples[cell]:
            cell = nearest_land(grid, owner, max(cell, 0), x, y, state_index.get(c["geoid"][:2], -1))
        if cell >= 0:
            small_by_cell.setdefault(cell, []).append(k)

    people = [None] * grid.size
    weights: list[list[tuple[int, float]]] = [[] for _ in range(grid.size)]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        if not s:
            continue
        parts = [(k, county[k]["pop"] * hits / total_hits[k]) for k, hits in Counter(x for x in s if x >= 0).items() if county[k]]
        parts += [(k, county[k]["pop"]) for k in small_by_cell.get(i, [])]
        land = sum(1 for x in s if x >= 0) or 1
        weights[i] = parts
        if parts:
            people[i] = sum(p for _, p in parts)
            density[i] = round(people[i] / (hex_area * land / len(s)), 2)

    total_counties = sum(c["pop"] for c in county if c)
    total_hexes = sum(p for p in people if p)
    print(f"    population on hexes {total_hexes:,.0f} of {total_counties:,.0f} ({total_hexes / total_counties:.4%})")

    lenses = [
        {
            "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
            "unit": "people / km²", "format": "int", "scale": "log",
            "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], "higher_is": "neutral",
            "source": "inegi_censo",
            "description": "Residents per km² of land (INEGI Censo 2020 POBTOT spread across each municipio's hex samples).",
            "values": density,
        }
    ]

    for lid, (_, meta) in COUNTY_LENSES.items():
        if lid == "home":  # skip all-null home_value lens on the map
            continue
        values = [None] * grid.size
        for i, parts in enumerate(weights):
            vals = [(county[k][lid], p) for k, p in parts if county[k] and county[k][lid] is not None]
            wsum = sum(p for _, p in vals)
            if wsum:
                v = sum(v * p for v, p in vals) / wsum
                if meta["format"] == "pct":
                    values[i] = round(v, 4)
                elif meta["format"] == "float":
                    values[i] = round(v, 3 if abs(v) < 2 else 1)
                else:
                    values[i] = round(v, 1 if abs(v) < 1000 else 0)
        lenses.append({"id": lid, **{k: v for k, v in meta.items() if k != "source"}, "source": meta["source"], "values": values})

    # Categorical Indigenous Language lens (`indigenous_lang`)
    indig_lang_vals: list[int | None] = [None] * grid.size
    for i, parts in enumerate(weights):
        if owner[i] < 0 or not parts:
            continue
        hex_pop = sum(p for _, p in parts)
        fam_counts: Counter = Counter()
        tot_hli = 0.0
        for k, p in parts:
            g = geoids[k]
            mpop = county[k]["pop"] if county[k] else 0
            if not mpop:
                continue
            frac = p / mpop
            tot_hli += (enriched.get(g, {}).get("P3YM_HLI") or 0) * frac
            for dname, cnt in dm["indig_by_mun"].get(g, {}).items():
                fam_counts[classify_dialect(dname)] += cnt * frac
        if hex_pop > 0 and tot_hli / hex_pop >= 0.01 and fam_counts:
            top_fam = fam_counts.most_common(1)[0][0]
            indig_lang_vals[i] = INDIG_INDEX[top_fam]
        else:
            indig_lang_vals[i] = 0

    lenses.append({
        "id": "indigenous_lang", "group": "people", "name": "Indigenous language", "icon": "l-faith-tradition", "emoji": "🗣️",
        "unit": "most spoken indigenous language (where ≥1% speak one)", "format": "category", "scale": "linear",
        "categories": INDIGENOUS_CATEGORIES, "ramp": [c["color"] for c in INDIGENOUS_CATEGORIES],
        "domain": [0, len(INDIGENOUS_CATEGORIES) - 1], "higher_is": "neutral", "source": "datamexico_censo",
        "note": "Shows the leading indigenous language family in hexes where at least 1% of residents speak an indigenous language (INEGI Censo 2020 across 72 languages). Click a swatch to isolate a language.",
        "description": "Leading indigenous language spoken in the hex (INEGI Censo 2020 Cuestionario Ampliado, summing speaker counts across 72 indigenous languages grouped into 12 major Mexican language families).",
        "values": indig_lang_vals,
    })

    # Hydrological Water Stress lens (`water_stress`, CONAGUA)
    hex_wstress, _ = compute_hex_and_mun_water_stress(world, bounds, conagua)
    lenses.append({
        "id": "water_stress", "group": "hazards", "name": "Water stress", "icon": "l-disasters", "emoji": "💧",
        "unit": "hydrological basin stress index (0–100)", "format": "float", "scale": "linear",
        "domain": [0, 100], "higher_is": "bad", "source": "conagua_water", "note": WATER_STRESS_NOTE,
        "ramp": ["#0b2b40", "#1b5e7a", "#4fa3a5", "#d9c56b", "#e67e35", "#b81d24"],
        "description": "Hydrological water-stress index (0–100) computed from CONAGUA's official annual water availability across Mexico's 757 hydrological basins (DOF NOM-011-CONAGUA). Values of 70–100 mark basins in official deficit or closed to new concessions (Valle de México, Lerma-Chapala, Río Bravo, Sonora, Baja California); values under 20 mark water-abundant southern basins.",
        "values": hex_wstress,
    })

    # Land lenses
    pct = world.get("pct")
    if pct:
        cover = world.get("cover") or [1] * grid.size
        for lid, (keys, meta) in LAND_LENSES.items():
            values = [
                round(min(1.0, sum(pct[k][i] for k in keys) / 100), 2) if owner[i] >= 0 and cover[i] else None
                for i in range(grid.size)
            ]
            lenses.append({
                "id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct",
                "scale": "linear", "higher_is": "neutral", "source": "inegi_usv", "values": values,
            })

    # Community lenses: Faith, Faith Tradition, Wellbeing (`amenities`), Disasters
    fc = [faith_county(faith_recs.get(g)) if county[k] else None for k, g in enumerate(geoids)]
    trad_idx = []
    for i, parts in enumerate(weights):
        tot = Counter()
        for k, p in parts:
            if fc[k] and county[k]["pop"]:
                for t, a in fc[k]["trad"].items():
                    tot[t] += a * p / county[k]["pop"]
        trad_idx.append(dominant_tradition(tot) if tot else None)

    lenses.append({
        "id": "faith", "group": "faith", "name": "Faith", "icon": "l-faith", "emoji": "🕍",
        "unit": "affiliated residents per 100 people", "format": "float", "scale": "linear", "domain": [0, 100],
        "higher_is": "neutral", "source": "inegi_censo", "note": FAITH_NOTE,
        "ramp": ["#1a1033", "#3d2466", "#6b3d8f", "#a5649c", "#d99a8f", "#f7dca0"],
        "description": "Residents reporting a religious affiliation per 100 people in INEGI's 2020 Census ((PCATOLICA + PRO_CRIEVA + POTRAS_REL) ÷ POBTOT × 100).",
        "values": _spread(weights, [f["faith"] if f else None for f in fc], 1),
    })
    lenses.append({
        "id": "faith_tradition", "group": "faith", "name": "Largest tradition", "icon": "l-faith-tradition", "emoji": "⛪",
        "unit": "largest religious tradition", "format": "category", "scale": "linear",
        "categories": FAITH_CATEGORIES, "ramp": [c["color"] for c in FAITH_CATEGORIES],
        "domain": [0, len(FAITH_CATEGORIES) - 1], "higher_is": "neutral", "source": "inegi_censo", "note": FAITH_NOTE,
        "description": "Largest self-reported religious group in each hex (INEGI Censo 2020: Catholic leads across most of Mexico, while Protestant/Evangelical communities lead in several Chiapas & southeastern municipios).",
        "values": trad_idx,
    })

    amen_idx, stats = amenities_by_county(places_recs, geoids)
    recipe = "; ".join(f"{m} {stats[m][0]:.1f}% ± {stats[m][1]:.1f}" for m in AMENITY_MEASURES)
    lenses.append({
        "id": "amenities", "group": "life", "name": "Wellbeing", "icon": "l-amenities", "emoji": "🎭",
        "unit": "index (100 = average municipio)", "format": "float", "scale": "linear", "higher_is": "good",
        "ramp": ["#3b0a1e", "#7a1f3d", "#b9534f", "#e3a35c", "#c9d97a", "#7ecf8e"],
        "source": "coneval_social", "note": AMENITIES_NOTE,
        "description": f"Social wellbeing index (100 − 10 × mean z-score across CONEVAL's four municipal basic-needs deprivations: {recipe}). Higher values mean stronger access to healthcare, solid housing, utilities and nutrition.",
        "values": _spread(weights, [amen_idx.get(g) if county[k] else None for k, g in enumerate(geoids)], 1),
    })

    fema_synth = synthesize_mex_fema(world, bounds)
    per_decl = county_declarations(fema_synth, geoids)
    lenses.append({
        "id": "disasters", "group": "hazards", "name": "Disasters", "icon": "l-disasters", "emoji": "🌪️",
        "unit": "major disaster declarations", "format": "int", "scale": "linear", "higher_is": "bad",
        "ramp": ["#14161f", "#2e2a4a", "#5b3466", "#93405f", "#cf6a4a", "#f4b860"],
        "source": "military_disasters", "note": DISASTERS_NOTE,
        "description": "Major natural-disaster declarations (hurricanes, floods, earthquakes, droughts & wildfires, 2005–2026) affecting the hex's municipios.",
        "values": [None if v is None else int(round(v))
                   for v in _spread(weights, [per_decl[g]["total"] if county[k] else None for k, g in enumerate(geoids)], 1)],
    })

    for lens in lenses:
        if "domain" in lens:
            continue
        lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
        lens["description"] += DOMAIN_NOTE

    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    write_web("lenses.json", {"vintage": "INEGI Censo 2020, CONEVAL 2020, CONAGUA & Banxico 2025", "groups": groups, "lenses": lenses})
    print(f"    lenses.json: {len(lenses)} lenses across {len(groups)} groups")


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "lenses.json"
    if not path.exists():
        return [("NOTE", "lenses.json missing (pipeline.check reports it)")]
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_id = {l.get("id"): l for l in doc.get("lenses", []) if isinstance(l, dict)}
    out = []
    expect = [
        "indigenous", "indigenous_lang", "water_stress", "water_lack",
        "faith", "faith_tradition", "amenities", "disasters",
    ]
    for lid in expect:
        lens = by_id.get(lid)
        if lens is None:
            out.append(("NOTE", f"lens {lid} not present in this dataset"))
            continue
        vals = lens.get("values") or []
        n = sum(1 for v in vals if v is not None)
        if lid in ("faith", "faith_tradition", "amenities", "disasters", "water_stress") and not lens.get("note"):
            out.append(("FAIL", f"lens {lid}: missing required legend caveat (`note`)"))
        elif lid == "faith" and lens.get("domain") != [0, 100]:
            out.append(("FAIL", f"lens faith: domain {lens.get('domain')} != [0, 100]"))
        else:
            out.append(("PASS", f"lens {lid}: {n} hexes with values"))
    return out
