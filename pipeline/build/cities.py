"""Cities = Mexican Zonas Metropolitanas & Urban Centres (Sistema Urbano Nacional - SUN), placed at their principal city.

Writes web/data/cities.json and web/data/nation.json (see docs/DATA_CONTRACTS.md).
"""

from __future__ import annotations

import math

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources.inegi_boundaries import STATES_META
from .growth import rate
from .yields import GDP_INDUSTRIES, INDUSTRY_LINES, YIELDS, aggregate_geographies, build_mexico_econ_context

REQUIRES = ["_world", "inegi_boundaries", "inegi_censo", "datamexico_censo", "inegi_economy"]
PRODUCES = ["cities.json", "nation.json"]

CAPITAL_ID = "90901"  # Zona Metropolitana del Valle de México (Ciudad de México)
MIN_URBAN_POP = 35_000  # non-metro SUN urban centres below 35k are skipped if crowded; all Zonas Metropolitanas kept
GROWTH_YEARS = [2020, 2025]

# Display-name overrides so regional metro titles read naturally on a map banner
DISPLAY_NAME = {
    "Valle de México": "Ciudad de México",
    "Puebla-Tlaxcala": "Puebla",
    "La Laguna": "Torreón",
    "Tampico": "Tampico",
    "Poza Rica": "Poza Rica",
    "Orizaba": "Orizaba",
    "Minatitlán": "Coatzacoalcos-Minatitlán",
    "Guaymas": "Guaymas",
    " San Francisco del Rincón": "San Francisco del Rincón",
}


def ring_search(grid: HexGrid, start: int, max_rings: int):
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, state: int, max_rings=2):
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


FOOTPRINT_MAJORITY = 4
PEERS = 5
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + [y["key"] for y in YIELDS]


def footprints(world: dict, members: dict[str, list[str]]) -> dict[str, set[int]]:
    """SUN id → Mexican land cells where at least FOOTPRINT_MAJORITY of the 7 county samples are member municipios."""
    cbsa_of = {g: code for code, geoids in members.items() for g in geoids}
    by_index = [cbsa_of.get(g) for g in world["counties"]]
    out: dict[str, set[int]] = {}
    for cell, s in enumerate(world["county_samples"]):
        if not s or world["owner"][cell] < 0:
            continue
        votes: dict[str, int] = {}
        for k in s:
            code = by_index[k] if k >= 0 else None
            if code:
                votes[code] = votes.get(code, 0) + 1
        for code, n in votes.items():
            if n >= FOOTPRINT_MAJORITY:
                out.setdefault(code, set()).add(cell)
    return out


def pop_series(pep: dict | None, code: str, members: list[str] | None) -> dict | None:
    """Kept for unit-test compatibility (test_city_view.py)."""
    rec = pep["cbsa"].get(code) if pep else None
    if not rec or not rec.get("pop") or (members is not None and set(members) != set(rec["counties"])):
        return None
    return {str(y): (round(v) if v is not None else None) for y, v in zip(pep["years"], rec["pop"])}


def add_ranks(cities: list[dict]) -> None:
    def val(c, k):
        if k == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        return c.get(k) if k in ("population", "gdp", "growth") else c["yields"].get(k)

    for c in cities:
        c["ranks"] = {}
    for k in RANK_KEYS:
        ranked = [c for c in cities if val(c, k) is not None]
        ranked.sort(key=lambda c: -val(c, k))
        for rk, c in enumerate(ranked, 1):
            c["ranks"][k] = rk
        for c in cities:
            c["ranks"].setdefault(k, None)

    logs = [math.log(max(c["population"], 1)) for c in cities]
    n_peers = min(PEERS, max(0, len(cities) - 1))
    for i, c in enumerate(cities):
        order = sorted((j for j in range(len(cities)) if j != i), key=lambda j: (abs(logs[i] - logs[j]), j))
        c["peers"] = [cities[j]["id"] for j in order[:n_peers]]


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("inegi_boundaries")
    censo = load_interim("inegi_censo")
    dm = load_interim("datamexico_censo")
    econ = load_interim("inegi_economy")

    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    state_idx_by_fips = {fips: idx for idx, fips in enumerate(world["states"])}
    gaz = bounds.get("gazetteer", {})
    cabeceras = censo.get("cabeceras", {})
    censo_muns = censo["municipios"]
    ctx = build_mexico_econ_context(censo, econ)

    # State 2020 -> 2025 CONAPO projection multipliers
    state_proj = dm["state_proj"]
    nat_proj = dm["nat_proj"]

    def proj_pop_series(geoids: list[str], base_2020: int) -> tuple[dict[str, int], float | None]:
        """Project 2020..2025 population series using member states' CONAPO trajectories."""
        series = {}
        for yr in range(2020, 2026):
            ys = str(yr)
            num = 0.0
            den = 0.0
            for g in geoids:
                mp = censo_muns.get(g, {}).get("POBTOT") or 0
                sp = state_proj.get(g[:2], {})
                if mp > 0 and sp.get("2020") and sp.get(ys):
                    num += mp * (sp[ys] / sp["2020"])
                    den += mp
            series[ys] = round(base_2020 * (num / den)) if den > 0 else base_2020
        series["2020"] = base_2020
        g_rate = rate(series["2025"], series["2020"])
        return series, g_rate

    # Gather candidate SUN cities sorted by 2020 Census population descending
    raw_candidates = []
    for cid, srec in dm["sun_cities"].items():
        geoids = [g for g in srec["counties"] if g in censo_muns]
        if not geoids:
            continue
        pop_2020 = sum(censo_muns[g].get("POBTOT") or 0 for g in geoids)
        if not srec["metro"] and pop_2020 < MIN_URBAN_POP:
            continue
        raw_candidates.append((pop_2020, cid, srec, geoids))
    raw_candidates.sort(key=lambda t: -t[0])

    members_map = {cid: geoids for _, cid, _, geoids in raw_candidates}
    fps = footprints(world, members_map)

    taken_cells: set[int] = set()
    cities = []
    dropped_crowded = 0

    for pop_2020, cid, srec, geoids in raw_candidates:
        is_cap = (cid == CAPITAL_ID)
        # Principal municipality: for CDMX pick Cuauhtémoc ('09015') if present, else most populous municipality
        if is_cap and "09015" in geoids:
            lead_g = "09015"
        else:
            lead_g = max(geoids, key=lambda g: censo_muns[g].get("POBTOT") or 0)

        cab = cabeceras.get(lead_g) or gaz.get(lead_g)
        if not cab:
            continue
        lon, lat = cab["lon"], cab["lat"]
        x, y = proj(lon, lat)
        lead_state_idx = state_idx_by_fips.get(lead_g[:2], 0)
        start_cell = grid.cell_at(x, y)
        land_cell = nearest_land(grid, owner, max(start_cell, 0), x, y, lead_state_idx)
        if land_cell < 0:
            continue
        if land_cell in taken_cells:
            nudged = free_cell(grid, owner, taken_cells, land_cell, x, y, lead_state_idx, max_rings=3 if srec["metro"] else 2)
            if nudged is None:
                if not srec["metro"]:
                    dropped_crowded += 1
                    continue
                nudged = free_cell(grid, owner, taken_cells, land_cell, x, y, lead_state_idx, max_rings=5)
                if nudged is None:
                    continue
            land_cell = nudged
        taken_cells.add(land_cell)

        st_abbrs = []
        for g in sorted(geoids, key=lambda g: -(censo_muns[g].get("POBTOT") or 0)):
            ab = STATES_META[g[:2]][0]
            if ab not in st_abbrs:
                st_abbrs.append(ab)

        raw_name = srec["name"]
        disp = DISPLAY_NAME.get(raw_name, raw_name.split("-")[0].strip() if "-" in raw_name and len(raw_name) > 18 else raw_name)
        kind_label = "Zona Metropolitana" if srec["metro"] else "Área Urbana"
        full_title = f"{kind_label} de {raw_name}, {'-'.join(st_abbrs)}"

        series, g_rate = proj_pop_series(geoids, pop_2020)
        pop_2025 = series["2025"]
        scale_25 = pop_2025 / max(pop_2020, 1)
        emp_2025 = round(sum(censo_muns[g].get("POCUPADA") or 0 for g in geoids) * scale_25)
        econ_dict = aggregate_geographies(geoids, censo_muns, ctx, override_pop=pop_2025, override_emp=emp_2025)

        fp = sorted(fps.get(cid, set()) | {land_cell})
        cities.append({
            "id": cid,
            "name": disp,
            "full": full_title,
            "states": st_abbrs,
            "metro": bool(srec["metro"]),
            "capital": is_cap,
            "x": round(x, 1),
            "y": round(y, 1),
            "cell": land_cell,
            **econ_dict,
            "growth": g_rate,
            "growth_years": GROWTH_YEARS,
            "counties": sorted(geoids),
            "footprint": fp,
            "pop_series": series,
        })

    cities.sort(key=lambda c: -c["population"])
    add_ranks(cities)
    write_web("cities.json", cities)

    # Build nation.json
    all_geoids = sorted(censo_muns.keys())
    nat_2020 = int(censo["nation"].get("POBTOT") or sum(censo_muns[g].get("POBTOT") or 0 for g in all_geoids))
    nat_scale = (nat_proj.get("2025", nat_2020) / nat_proj["2020"]) if nat_proj.get("2020") else 1.042
    nat_2025 = round(nat_2020 * nat_scale)
    nat_emp_2025 = round(int(censo["nation"].get("POCUPADA") or 0) * nat_scale)
    nat_pea = int(censo["nation"].get("PEA") or 1)
    nat_pdes = int(censo["nation"].get("PDESOCUP") or 0)
    nat_unemp = round(nat_pdes / max(nat_pea, 1), 4)

    # National GDP by industry from state_va_mxn * va_to_usd
    nat_by_ind = {}
    for k in GDP_INDUSTRIES:
        if k == "government":
            nat_by_ind[k] = round(ctx["nat_gdp_usd"] * 0.042)
        else:
            s_va = sum(econ["state_va_mxn"].get(f"{i:02d}", {}).get(k, 0.0) for i in range(1, 33))
            nat_by_ind[k] = round(s_va * ctx["va_to_usd"]) if s_va > 0 else None
    ind_sum = sum(v for v in nat_by_ind.values() if v is not None)
    if ind_sum > 0:
        adj = ctx["nat_gdp_usd"] / ind_sum
        nat_by_ind = {k: (round(v * adj) if v is not None else None) for k, v in nat_by_ind.items()}

    nat_econ = aggregate_geographies(
        all_geoids, censo_muns, ctx,
        override_gdp_usd=ctx["nat_gdp_usd"],
        override_by_ind=nat_by_ind,
        override_pop=nat_2025,
        override_emp=nat_emp_2025,
        override_unemp=nat_unemp,
    )
    nat_econ["growth"] = rate(nat_2025, nat_2020)
    nat_econ["growth_years"] = GROWTH_YEARS

    yields_out = [{k: v for k, v in y.items() if k != "industries"} for y in YIELDS]
    industries_out = {k: label for k, (_, label) in INDUSTRY_LINES.items()} | {
        k: v for k, v in GDP_INDUSTRIES.items() if k not in INDUSTRY_LINES
    }
    write_web(
        "nation.json",
        {
            "vintage": "INEGI Censo 2020, ENOE 2025 & CONAPO 2025",
            "year": 2025,
            "gdp_vintage": f"INEGI Censos Económicos / World Bank USD ({ctx['gdp_year']})",
            "nation": nat_econ,
            "yields": yields_out,
            "industries": industries_out,
        },
    )
    print(f"    {len(cities)} Mexican cities ({sum(c['metro'] for c in cities)} Zonas Metropolitanas; {dropped_crowded} crowded towns skipped)")
