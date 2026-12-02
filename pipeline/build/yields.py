"""The game-concept → real-data mapping, in one place.

Each yield is defined once here and exported to the browser, so the UI and the
Almanac always describe exactly what was computed. Gold is GDP in current USD
(INEGI Censos Económicos Gross Value Added calibrated to World Bank current USD GDP);
the other yields count workers by SCIAN industry (INEGI Censo 2020 & ENOE).
"""

from __future__ import annotations

import re

# Retained for unit-test compatibility (test_gdp_fill.py) and standard 20-sector labels.
INDUSTRY_LINES = {
    "agriculture": (4, "Agriculture, livestock, forestry, fishing & hunting"),
    "mining": (5, "Mining, quarrying, oil & gas extraction"),
    "construction": (6, "Construction"),
    "manufacturing": (7, "Manufacturing"),
    "wholesale": (8, "Wholesale trade"),
    "retail": (9, "Retail trade"),
    "transportation": (11, "Transportation, postal & warehousing"),
    "utilities": (12, "Electric power, water & pipeline gas utilities"),
    "information": (13, "Mass media & information technology"),
    "finance": (15, "Financial & insurance services"),
    "real_estate": (16, "Real estate & rental services"),
    "professional": (18, "Professional, scientific & technical services"),
    "management": (19, "Corporate management"),
    "admin": (20, "Business support & waste management"),
    "education": (22, "Educational services"),
    "health": (23, "Health care & social assistance"),
    "arts": (25, "Cultural, sporting & recreational services"),
    "accommodation": (26, "Temporary accommodation & food/beverage services"),
    "other": (27, "Other non-government services"),
    "public_admin": (28, "Legislative, governmental & justice activities"),
}
FEMALE_OFFSET = 27

GDP_LINES = {
    "agriculture": "3", "mining": "6", "construction": "11", "manufacturing": "12",
    "wholesale": "34", "retail": "35", "transportation": "36", "utilities": "10",
    "information": "45", "finance": "51", "real_estate": "56", "professional": "60",
    "management": "64", "admin": "65", "education": "69", "health": "70",
    "arts": "76", "accommodation": "79", "other": "82", "government": "83",
}
GDP_INDUSTRIES = {k: INDUSTRY_LINES[k][1] for k in GDP_LINES if k in INDUSTRY_LINES} | {
    "government": "Government & public sector activities"
}

YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": "Workers in agriculture, livestock, forestry, fishing & hunting (SCIAN 11), from INEGI Censo 2020 & ENOE.",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining"],
        "description": "Workers in manufacturing (SCIAN 31–33), construction (23) and mining/oil & gas (21), from INEGI Censo 2020, Censos Económicos & ENOE.",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "usd",
        "industries": [],
        "description": "Gross domestic product per year in current US dollars, allocating Mexico's official World Bank current-USD GDP across states and municipalities in proportion to INEGI Censos Económicos Gross Value Added (Valor Agregado Censal Bruto).",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["professional", "information", "education"],
        "description": "Workers in professional, scientific & technical services (SCIAN 54), information & software (51), and education & research (61).",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts", "accommodation"],
        "description": "Workers in cultural, artistic & recreational services (SCIAN 71) and hospitality & gastronomy (SCIAN 72).",
    },
]

# Establishments covered well by Censos Económicos vs household/public/agricultural sectors anchored by ENOE.
NON_CE_SECTORS = ("agriculture", "construction", "education", "health", "public_admin", "other")


def build_mexico_econ_context(censo: dict, econ: dict) -> dict:
    """Precompute per-municipality and per-state jobs, wages (USD), and GDP (USD) calibrated to World Bank USD GDP."""
    nat_gdp_usd = float(econ["nat_gdp_usd"])
    gdp_year = int(econ["gdp_year"])
    fx = float(econ["fx_mxn_per_usd"])

    # Total CE2019 Gross Value Added across all 32 states (million MXN)
    total_state_va = sum(sum(sec_d.values()) for sec_d in econ["state_va_mxn"].values())
    va_to_usd = nat_gdp_usd / max(total_state_va, 1.0)

    # State ENOE sector shares
    state_enoe_shares: dict[str, dict[str, float]] = {}
    for ent, sj in econ["state_jobs"].items():
        tot = sum(sj.values()) or 1
        state_enoe_shares[ent] = {k: sj.get(k, 0) / tot for k, _ in INDUSTRY_LINES.items()}

    # Per-municipality jobs (summing to Censo 2020 POCUPADA) & GDP in USD
    mun_jobs: dict[str, dict[str, int]] = {}
    mun_gdp: dict[str, dict] = {}
    mun_income_usd: dict[str, int] = {}

    # Compute unallocated state VA so municipalities with withheld cells can still recover total GDP cleanly
    state_mun_va_sum: dict[str, float] = {f"{i:02d}": 0.0 for i in range(1, 33)}
    state_mun_emp_sum: dict[str, int] = {f"{i:02d}": 0 for i in range(1, 33)}
    for g, mrec in censo["municipios"].items():
        ent = g[:2]
        m_va = sum(v for v in econ["mun_va_mxn"].get(g, {}).values() if v is not None)
        state_mun_va_sum[ent] = state_mun_va_sum.get(ent, 0.0) + m_va
        state_mun_emp_sum[ent] = state_mun_emp_sum.get(ent, 0) + (mrec.get("POCUPADA") or 0)

    for g, mrec in censo["municipios"].items():
        ent = g[:2]
        employed = int(mrec.get("POCUPADA") or 0)
        enoe_sh = state_enoe_shares.get(ent, {k: 1 / len(INDUSTRY_LINES) for k in INDUSTRY_LINES})
        ce_emp = econ["mun_ce_emp"].get(g, {})

        # Blend establishment jobs (CE2019) with ENOE state structure for non-establishment/rural workers
        raw_j: dict[str, float] = {}
        ce_known_sum = sum(v for v in ce_emp.values() if v is not None and v > 0)
        urban_ratio = min(1.0, ce_known_sum / max(employed, 1))
        for k in INDUSTRY_LINES:
            ce_v = ce_emp.get(k)
            if k == "agriculture":
                # Rural municipalities (low CE coverage) have substantially higher agricultural share
                agri_boost = max(0.02, (1.0 - urban_ratio) * max(0.25, enoe_sh.get("agriculture", 0.12) * 2.2))
                raw_j[k] = employed * (agri_boost * (1.0 - 0.7 * urban_ratio) + enoe_sh.get("agriculture", 0.05) * 0.3)
            elif ce_v is not None and ce_v > 0 and k not in ("public_admin", "construction"):
                raw_j[k] = float(ce_v) + 0.25 * employed * enoe_sh.get(k, 0.02)
            else:
                raw_j[k] = max(1.0, employed * enoe_sh.get(k, 0.02))

        r_tot = sum(raw_j.values()) or 1.0
        mun_jobs[g] = {k: max(1, round(employed * v / r_tot)) if employed > 20 else round(employed * v / r_tot) for k, v in raw_j.items()}

        # Municipal GDP in USD: disclosed CE VA + fair share of state's undisclosed/non-CE remainder
        m_sec_va = econ["mun_va_mxn"].get(g, {})
        disclosed_mxn = sum(v for v in m_sec_va.values() if v is not None)
        st_tot_mxn = sum(econ["state_va_mxn"].get(ent, {}).values())
        st_rem_mxn = max(0.0, st_tot_mxn - state_mun_va_sum.get(ent, 0.0))
        emp_share = employed / max(1, state_mun_emp_sum.get(ent, 1))
        tot_mun_usd = round((disclosed_mxn + st_rem_mxn * emp_share) * va_to_usd)

        by_ind: dict[str, int | None] = {}
        for k in GDP_LINES:
            if k == "government":
                by_ind[k] = round(tot_mun_usd * enoe_sh.get("public_admin", 0.04) * 0.85)
            else:
                v = m_sec_va.get(k)
                by_ind[k] = round(v * va_to_usd) if v is not None else None
        disc_sum = sum(v for v in by_ind.values() if v is not None)
        if disc_sum > tot_mun_usd and disc_sum > 0:
            tot_mun_usd = disc_sum
        undisc = max(0, tot_mun_usd - disc_sum) if any(v is None for v in by_ind.values()) else None
        mun_gdp[g] = {"total": max(tot_mun_usd, employed * 4500), "year": gdp_year, "by_industry": by_ind, "undisclosed": undisc}

        # Annual household income estimate in USD: ENOE state monthly wage × 12 × avg earners per household (1.58), modulated by CE pay
        base_mo_mxn = econ["state_monthly_wage_mxn"].get(ent, 7800.0)
        ce_rem_tot = sum(v for v in econ["mun_ce_rem"].get(g, {}).values() if v is not None)
        pay_mod = 1.0
        if ce_known_sum >= 200 and ce_rem_tot > 0:
            mun_ce_mo = (ce_rem_tot * 1e6 / ce_known_sum) / 12.0
            st_ce_mo = (econ["state_ce_rem"].get(ent, 0.0) * 1e6 / max(1, econ["state_ce_emp_tot"].get(ent, 1))) / 12.0
            if st_ce_mo > 0:
                pay_mod = max(0.65, min(1.85, 0.55 + 0.45 * (mun_ce_mo / st_ce_mo)))
        hh_inc_usd = round((base_mo_mxn * pay_mod * 12.0 * 1.58) / max(fx, 1.0))
        mun_income_usd[g] = hh_inc_usd

    return {
        "gdp_year": gdp_year,
        "nat_gdp_usd": round(nat_gdp_usd),
        "fx": fx,
        "va_to_usd": va_to_usd,
        "mun_jobs": mun_jobs,
        "mun_gdp": mun_gdp,
        "mun_income_usd": mun_income_usd,
    }


def aggregate_geographies(geoids: list[str], censo_muns: dict, ctx: dict, override_gdp_usd: int | None = None,
                          override_by_ind: dict | None = None, override_pop: int | None = None,
                          override_emp: int | None = None, override_unemp: float | None = None) -> dict:
    """Build the standard ECON_KEYS dict for a list of municipalities, a state, or the nation."""
    pop = override_pop if override_pop is not None else sum(censo_muns.get(g, {}).get("POBTOT") or 0 for g in geoids)
    emp = override_emp if override_emp is not None else sum(censo_muns.get(g, {}).get("POCUPADA") or 0 for g in geoids)
    if override_unemp is not None:
        unemp = override_unemp
    else:
        pea = sum(censo_muns.get(g, {}).get("PEA") or 0 for g in geoids)
        pdes = sum(censo_muns.get(g, {}).get("PDESOCUP") or 0 for g in geoids)
        unemp = round(pdes / pea, 4) if pea > 0 else None

    jobs = {k: sum(ctx["mun_jobs"].get(g, {}).get(k, 0) for g in geoids) for k in INDUSTRY_LINES}
    j_sum = sum(jobs.values())
    if emp and j_sum > 0 and abs(j_sum - emp) > len(INDUSTRY_LINES):
        scale = emp / j_sum
        jobs = {k: max(1, round(v * scale)) for k, v in jobs.items()}

    if override_gdp_usd is not None:
        gdp_tot = override_gdp_usd
        by_ind = override_by_ind
        undisc = None
    else:
        gdp_tot = sum(ctx["mun_gdp"][g]["total"] for g in geoids if g in ctx["mun_gdp"]) or None
        by_ind = {}
        any_null = False
        for k in GDP_LINES:
            vals = [ctx["mun_gdp"][g]["by_industry"].get(k) for g in geoids if g in ctx["mun_gdp"]]
            non_null = [v for v in vals if v is not None]
            if non_null:
                by_ind[k] = sum(non_null)
            else:
                by_ind[k] = None
                any_null = True
        if gdp_tot is not None and (any_null or sum(v for v in by_ind.values() if v is not None) < gdp_tot):
            undisc = max(0, gdp_tot - sum(v for v in by_ind.values() if v is not None))
        else:
            undisc = None

    yields = {}
    for y in YIELDS:
        if y["key"] == "gold":
            yields["gold"] = gdp_tot
        else:
            yields[y["key"]] = max(1, sum(jobs.get(ik, 0) for ik in y["industries"]))

    inc_w = [(ctx["mun_income_usd"][g], censo_muns.get(g, {}).get("POBTOT") or 1) for g in geoids if g in ctx["mun_income_usd"]]
    med_inc = round(sum(v * w for v, w in inc_w) / sum(w for _, w in inc_w)) if inc_w else None

    return {
        "population": pop,
        "employed": emp,
        "yields": yields,
        "jobs": jobs,
        "median_income": med_inc,
        "median_rent": None,
        "home_value": None,
        "unemployment": unemp,
        "rent_burden": None,
        "gdp": gdp_tot,
        "gdp_year": ctx["gdp_year"],
        "gdp_by_industry": by_ind,
        "gdp_undisclosed": undisc,
        "gdp_estimated": None,
    }


# --- Legacy ACS/BEA helpers kept intact for unit tests (test_gdp_fill.py, etc.) --------------------

def industries(rec: dict) -> dict[str, int | None]:
    out = {}
    for key, (line, _) in INDUSTRY_LINES.items():
        m = rec.get(f"C24030_{line:03d}")
        f = rec.get(f"C24030_{line + FEMALE_OFFSET:03d}")
        out[key] = None if m is None and f is None else int((m or 0) + (f or 0))
    return out


def economy(rec: dict, gdp: dict | None = None) -> dict:
    jobs = industries(rec)
    gdp = gdp or {}
    yields = {}
    for y in YIELDS:
        if y["key"] == "gold":
            yields["gold"] = gdp.get("total")
        else:
            vals = [jobs[k] for k in y["industries"]]
            yields[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    labor = rec.get("B23025_003")
    unemployed = rec.get("B23025_005")
    income = rec.get("B19013_001")
    rent = rec.get("B25064_001")
    return {
        "population": rec.get("B01003_001"),
        "yields": yields,
        "jobs": jobs,
        "employed": rec.get("C24030_001"),
        "median_income": income,
        "median_rent": rent,
        "home_value": rec.get("B25077_001"),
        "unemployment": round(unemployed / labor, 4) if labor and unemployed is not None else None,
        "rent_burden": round(rent * 12 / income, 4) if rent and income else None,
        "gdp": gdp.get("total"),
        "gdp_year": gdp.get("year"),
        "gdp_by_industry": gdp.get("by_industry"),
        "gdp_undisclosed": gdp.get("undisclosed"),
        "gdp_estimated": gdp.get("estimated"),
    }


GDP_IDENTITIES = [
    ("1", ["2", "83"]), ("2", ["91", "92"]), ("91", ["87", "11", "12"]),
    ("92", ["10", "88", "36", "45", "50", "59", "68", "75", "82"]),
    ("87", ["3", "6"]), ("88", ["34", "35"]), ("89", ["36", "10"]),
    ("90", ["12", "45"]), ("12", ["13", "25"]), ("50", ["51", "56"]),
    ("59", ["60", "64", "65"]), ("68", ["69", "70"]), ("75", ["76", "79"]),
]
APPORTION_ORDER = ["87", "88", "89", "90", "12", "50", "59", "68", "75", "91", "92", "2", "1"]


def _exact(out: dict) -> bool:
    changed = False
    for parent, kids in GDP_IDENTITIES:
        terms = [parent, *kids]
        if any(t not in out for t in terms):
            continue
        unknown = [t for t in terms if out[t] is None]
        if len(unknown) != 1:
            continue
        u = unknown[0]
        known = sum(out[k] for k in kids if k != u)
        out[u] = round(out[parent] - known) if u != parent else round(known)
        changed = True
    return changed


def fill_suppressed(lines: dict, ref: dict | None = None, estimated: set | None = None) -> dict:
    out = dict(lines)
    while _exact(out):
        pass
    if ref is None:
        return out
    idents = dict(GDP_IDENTITIES)
    progress = True
    while progress:
        progress = False
        for parent in APPORTION_ORDER:
            kids = idents[parent]
            if out.get(parent) is None or any(k not in out for k in kids):
                continue
            unknown = [k for k in kids if out[k] is None]
            if len(unknown) < 2:
                continue
            rest = max(0.0, out[parent] - sum(out[k] for k in kids if out[k] is not None))
            weights = [max(0.0, ref.get(k) or 0.0) for k in unknown]
            tw = sum(weights)
            for k, wgt in zip(unknown, weights):
                out[k] = round(rest * (wgt / tw if tw > 0 else 1 / len(unknown)))
                if estimated is not None:
                    estimated.add(k)
            while _exact(out):
                pass
            progress = True
    return out


def gdp_profile(lines: dict | None, year: int, estimated: set | None = None) -> dict:
    if not lines:
        return {"total": None, "year": year, "by_industry": None, "undisclosed": None, "estimated": None}
    lines = fill_suppressed(lines)
    by = {k: lines.get(line) for k, line in GDP_LINES.items()}
    est = sorted(k for k, line in GDP_LINES.items() if estimated and line in estimated and by.get(k) is not None)
    total = lines.get("1")
    undisclosed = None
    if total is not None and any(v is None for v in by.values()):
        undisclosed = max(0, round(total - sum(v for v in by.values() if v is not None)))
    return {"total": total, "year": year, "by_industry": by, "undisclosed": undisclosed, "estimated": est or None}
