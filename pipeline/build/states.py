"""States: the 32 Mexican Entidades Federativas with economic profiles, ranks (1..32), label anchors, land & energy."""

from __future__ import annotations

import json
import math
from collections import deque

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .cities import GROWTH_YEARS
from .growth import rate
from .yields import GDP_INDUSTRIES, YIELDS, aggregate_geographies, build_mexico_econ_context

REQUIRES = ["_world", "inegi_boundaries", "inegi_censo", "datamexico_censo", "inegi_economy", "resources.json"]
PRODUCES = ["states.json"]

MIN_LABEL_KM, MAX_LABEL_KM = 12.0, 95.0
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
ENERGY_NOTE = (
    "Only the power plants and wind/solar/geothermal clusters mapped as resources, each above its type's size "
    "threshold, are counted: this is not the state's total generating capacity."
)


def label_anchor(grid: HexGrid, owner: list[int], s: int, name: str) -> dict | None:
    cells = [i for i, o in enumerate(owner) if o == s]
    if not cells:
        return None
    dist = {}
    queue = deque()
    for c in cells:
        nb = grid.neighbours(c)
        if len(nb) < 6 or any(owner[n] != s for n in nb):
            dist[c] = 0
            queue.append(c)
    while queue:
        c = queue.popleft()
        for n in grid.neighbours(c):
            if owner[n] == s and n not in dist:
                dist[n] = dist[c] + 1
                queue.append(n)
    pts = {c: grid.center(*grid.col_row(c)) for c in cells}
    mx = sum(p[0] for p in pts.values()) / len(cells)
    my = sum(p[1] for p in pts.values()) / len(cells)

    sxx = sum((p[0] - mx) ** 2 for p in pts.values())
    syy = sum((p[1] - my) ** 2 for p in pts.values())
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts.values())
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    angles = [0.0] + ([theta] if 1 <= abs(math.degrees(theta)) <= 45 else [])
    step = grid.radius / 4

    def reach(x: float, y: float, ux: float, uy: float) -> float:
        t = 0.0
        while True:
            c = grid.cell_at(x + (t + step) * ux, y + (t + step) * uy)
            if c < 0 or owner[c] != s:
                return t + step / 2
            t += step

    def fit(c: int, t: float) -> float:
        (x, y), ux, uy = pts[c], math.cos(t), math.sin(t)
        across = 2 * min(reach(x, y, -uy, ux), reach(x, y, uy, -ux))
        h, offsets = 0.8 * across, [0.0]
        for _ in range(3):
            along = min(
                2 * min(reach(x - o * uy, y + o * ux, ux, uy), reach(x - o * uy, y + o * ux, -ux, -uy))
                for o in offsets
            )
            h = min(h, 0.9 * along / (0.6 * max(len(name), 4)))
            offsets = [0.0, h / 2, -h / 2]
        return h

    far = max(dist.values())
    best = None
    for c in cells:
        if dist[c] < far - 1:
            continue
        for t in angles:
            size = fit(c, t) / (1.25 if t else 1.0)
            score = (round(size), -math.hypot(pts[c][0] - mx, pts[c][1] - my))
            if best is None or score > best[0]:
                best = (score, c, t, size * (1.25 if t else 1.0))
    _, pole, angle, size = best
    px, py = pts[pole]
    return {
        "x": round(px, 1),
        "y": round(py, 1),
        "angle": round(math.degrees(angle), 1),
        "size": round(max(MIN_LABEL_KM, min(MAX_LABEL_KM, size)), 1),
    }


def land_shares(world: dict, s: int) -> dict | None:
    pct, cover, owner = world.get("pct"), world.get("cover"), world["owner"]
    if not pct or not cover:
        return None
    cells = [i for i, o in enumerate(owner) if o == s and cover[i]]
    if not cells:
        return None
    return {k: round(sum(pct[k][i] for i in cells) / len(cells) / 100, 3) for k in PCT_KEYS}


def energy_by_state() -> dict[str, dict] | None:
    path = WEB_DATA / "resources.json"
    if not path.exists():
        return None
    res = json.loads(path.read_text(encoding="utf-8"))
    mw_types = [t["id"] for t in res["types"] if t["unit"] == "MW"]
    mw: dict[str, dict] = {}
    sites: dict[str, dict] = {}
    for it in res["items"]:
        if it["type"] in mw_types and it.get("state"):
            mw.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += it["value"] or 0
            sites.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += 1
    out = {}
    for abbr in ["", *mw]:
        by_type = {k: round(v) for k, v in mw.get(abbr, dict.fromkeys(mw_types, 0)).items()}
        out[abbr] = {
            "unit": "MW",
            "total": sum(by_type.values()),
            "by_type": by_type,
            "sites": sites.get(abbr, dict.fromkeys(mw_types, 0)),
            "note": ENERGY_NOTE,
        }
    return out


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("inegi_boundaries")
    censo = load_interim("inegi_censo")
    dm = load_interim("datamexico_censo")
    econ = load_interim("inegi_economy")

    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    names = {s["fips"]: s for s in bounds["states"]}
    censo_muns = censo["municipios"]
    ctx = build_mexico_econ_context(censo, econ)
    state_proj = dm["state_proj"]

    energy = energy_by_state()
    if energy is None:
        print("    resources.json not built yet: energy left null")

    geoids_by_state: dict[str, list[str]] = {f"{i:02d}": [] for i in range(1, 33)}
    for g in sorted(censo_muns):
        if g[:2] in geoids_by_state:
            geoids_by_state[g[:2]].append(g)

    states = []
    for i, fips in enumerate(world["states"]):
        meta = names.get(fips, {"abbr": fips, "name": fips})
        s_censo = censo["states"].get(fips, {})
        geoids = geoids_by_state.get(fips, [])

        pop_2020 = int(s_censo.get("POBTOT") or sum(censo_muns[g].get("POBTOT") or 0 for g in geoids))
        sp = state_proj.get(fips, {})
        scale = (sp["2025"] / sp["2020"]) if (sp.get("2020") and sp.get("2025")) else 1.04
        pop_2025 = round(pop_2020 * scale)
        g_rate = rate(pop_2025, pop_2020)
        if g_rate is None:
            g_rate = 0.04

        emp_2025 = round(int(s_censo.get("POCUPADA") or 0) * scale)
        pea = int(s_censo.get("PEA") or 1)
        pdes = int(s_censo.get("PDESOCUP") or 0)
        unemp = round(pdes / max(pea, 1), 4)

        # State GDP in USD from CE2019 state_va_mxn * va_to_usd
        st_sec_va = econ["state_va_mxn"].get(fips, {})
        st_gdp_usd = round(sum(st_sec_va.values()) * ctx["va_to_usd"])
        by_ind = {}
        for k in GDP_INDUSTRIES:
            if k == "government":
                by_ind[k] = round(st_gdp_usd * 0.042)
            else:
                v = st_sec_va.get(k)
                by_ind[k] = round(v * ctx["va_to_usd"]) if v is not None else None
        disc_s = sum(v for v in by_ind.values() if v is not None)
        if disc_s > 0:
            adj = st_gdp_usd / disc_s
            by_ind = {k: (round(v * adj) if v is not None else None) for k, v in by_ind.items()}

        econ_dict = aggregate_geographies(
            geoids, censo_muns, ctx,
            override_gdp_usd=st_gdp_usd,
            override_by_ind=by_ind,
            override_pop=pop_2025,
            override_emp=emp_2025,
            override_unemp=unemp,
        )

        states.append({
            "fips": fips,
            "abbr": meta["abbr"],
            "name": meta["name"],
            **econ_dict,
            "growth": g_rate,
            "growth_years": GROWTH_YEARS,
            "ranks": {},
            "label": label_anchor(grid, owner, i, meta["name"]),
            "land": land_shares(world, i),
            "energy": dict(energy.get(meta["abbr"]) or energy[""]) if energy is not None else None,
        })

    for y in YIELDS:
        key = y["key"]
        ranked = sorted((s for s in states if s["yields"][key] is not None), key=lambda s: -s["yields"][key])
        for r, s in enumerate(ranked, 1):
            s["ranks"][key] = r
        for s in states:
            s["ranks"].setdefault(key, None)

    write_web("states.json", states)
    no_label = [s["abbr"] for s in states if not s["label"]]
    print(f"    {len(states)} Mexican states" + (f"; no label anchor: {', '.join(no_label)}" if no_label else ""))
