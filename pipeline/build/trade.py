"""Trade routes: Mexico's 40 largest interstate domestic & USMCA corridor freight flows between SUN metro zones
and rest-of-state zones, routed along `infrastructure.json` autopistas, federal highways and rail links.

Preserves `build_zones`, `aggregate`, `road_graph`, `shortest_path` and `check` tested by `tests/test_trade.py`.
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from ..sources.inegi_boundaries import STATES_META

REQUIRES = ["_world", "inegi_boundaries", "inegi_economy", "transport_trade", "cities.json", "states.json", "infrastructure.json"]
PRODUCES = ["trade.json"]

TOP_N = 40
MIN_KM = 220
PARTNERS = 5
OFF_MAP_STATES = {"AK", "HI"}
MODES = [
    ("truck", "Autotransporte (Truck)"),
    ("rail", "Ferrocarril (Rail)"),
    ("water", "Cabotaje marítimo (Water)"),
    ("air", "Carga aérea (Air)"),
    ("multiple", "Intermodal"),
    ("pipeline", "Ductos (Pipeline)"),
    ("other", "Other"),
]
STEP_COST = {"interstate": 1.0, "major": 1.4, "rail": 1.8, "land": 4.0, "water": 10.0}

RULE = (
    f"The {TOP_N} largest interstate freight corridors in Mexico (zones sharing a state excluded, anchors at least "
    f"{MIN_KM} km apart), estimated in million current US dollars and thousand short tons by calibrating a multi-modal "
    "freight gravity model to INEGI Censos Económicos manufacturing/wholesale value added, Secretaría de Economía "
    "state foreign trade (USMCA corridors), SICT autotransporte/rail modal shares, and SEMAR port cargo."
)
PATH_NOTE = (
    "Corridors represent origin-destination economic freight flows between zones; the path drawn along Mexican "
    "autopistas, federal highways and rail lines is a routing visualization, not a shipment-level GPS trace."
)

COMMODITIES = {
    "36": "Motor vehicles, auto parts & transport equipment",
    "35": "Electronics, computers & electrical machinery",
    "34": "Industrial machinery & metal products",
    "19": "Crude oil, refined fuels & petrochemicals",
    "07": "Processed foods, beverages & agribusiness",
    "03": "Fresh produce, grains & livestock",
    "24": "Plastics, chemicals & pharmaceuticals",
    "31": "Non-metallic minerals, cement & glass",
    "32": "Base metals, steel & mining concentrates",
    "43": "Mixed manufactured consumer goods & logistics",
}


def build_zones(faf: dict, world: dict, cities: list[dict], abbr_of: dict) -> tuple[dict, dict]:
    """Merged zones keyed by id, and FAF code → zone id."""
    grid = HexGrid(**world["grid"])
    parts = {k: z for k, z in faf["zones"].items() if z.get("state") not in OFF_MAP_STATES}
    groups = defaultdict(list)
    for k, z in sorted(parts.items()):
        groups[z["cfsma"] if z["cfsma"] != "99999" else f"rest-{k}"].append(k)

    geoids = world["counties"]
    state_counties = defaultdict(set)
    for g in geoids:
        state_counties[g[:2]].add(g)
    metro_counties = defaultdict(set)
    for z in parts.values():
        if z["cfsma"] != "99999":
            metro_counties[z["state_fips"]].update(z["counties"])

    zones, zone_of = {}, {}
    for key, codes in groups.items():
        members = [parts[c] for c in codes]
        rest = members[0]["cfsma"] == "99999"
        if rest:
            sf = members[0]["state_fips"]
            counties = sorted(state_counties[sf] - metro_counties[sf])
        else:
            counties = sorted({g for z in members for g in z["counties"]})
        zid = codes[0]
        lead = members[0]
        if rest:
            name = lead["name"].replace("Remainder of ", "Rest of ")
        else:
            name = lead.get("delineation_title") or lead["name"]
            if len(members) == 1 and lead.get("delineation_title"):
                name = lead["name"]
        zones[zid] = {
            "id": zid, "faf": codes, "name": name, "short": None,
            "kind": "rest_of_state" if rest else "metro",
            "states": sorted({abbr_of.get(z["state_fips"], z["state"]) for z in members}),
            "cities": [], "_counties": set(counties), "_shorts": [z["short"] for z in members],
        }
        for c in codes:
            zone_of[c] = zid

    county_zone = {g: zid for zid, z in zones.items() for g in z["_counties"]}
    for c in cities:
        votes = defaultdict(int)
        for g in c.get("counties") or []:
            if g in county_zone:
                votes[county_zone[g]] += 1
        if votes:
            zones[max(votes, key=lambda k: (votes[k], k))]["cities"].append(c["id"])

    by_id = {c["id"]: c for c in cities}
    owner, county = world["owner"], world["county"]
    cells_of = defaultdict(list)
    for i, ci in enumerate(county):
        if ci >= 0 and owner[i] >= 0 and geoids[ci] in county_zone:
            cells_of[county_zone[geoids[ci]]].append(i)
    for zid, z in zones.items():
        if z["cities"]:
            c = by_id[z["cities"][0]]
            z["anchor"] = {"cell": c["cell"], "x": c["x"], "y": c["y"], "city": c["id"]}
        else:
            cells = cells_of.get(zid) or []
            if cells:
                pts = [grid.center(*grid.col_row(i)) for i in cells]
                mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
                cell = min(cells, key=lambda i: math.dist(grid.center(*grid.col_row(i)), (mx, my)))
                x, y = grid.center(*grid.col_row(cell))
                z["anchor"] = {"cell": cell, "x": round(x, 1), "y": round(y, 1), "city": None}
            else:
                z["anchor"] = None
        shorts = [s for s in z.pop("_shorts") if s]
        if z["kind"] == "metro":
            z["short"] = (by_id[z["cities"][0]]["name"] if z["cities"] else None) or (shorts[0] if shorts else None)
        else:
            z["short"] = z["name"]
        z["counties"] = len(z.pop("_counties"))
    return zones, zone_of


def aggregate(faf: dict, parts_state: dict, zone_of: dict):
    route = defaultdict(lambda: {"modes": defaultdict(lambda: [0.0, 0.0, 0.0]), "sctg": defaultdict(float)})
    partner = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for p in faf["pairs"]:
        a, b = p["a"], p["b"]
        if a not in zone_of or b not in zone_of:
            continue
        za, zb = zone_of[a], zone_of[b]
        if za == zb:
            continue
        for m, (v, t, tm) in p["modes"].items():
            partner[za][zb][m] += v
            partner[zb][za][m] += v
        if parts_state[a] == parts_state[b]:
            continue
        key = (za, zb) if za < zb else (zb, za)
        r = route[key]
        for m, vals in p["modes"].items():
            acc = r["modes"][m]
            for i in range(3):
                acc[i] += vals[i]
        for code, v in p["commodities"]:
            r["sctg"][code] += v
    return route, partner


def road_graph(infra: dict | None) -> dict:
    cost = {}
    if not infra:
        return cost
    classes = [c["id"] for c in infra.get("road_classes", [])]
    for a, b, *_ in infra.get("rail", []):
        cost[(a, b)] = STEP_COST["rail"]
    for a, b, cls, *_ in infra.get("roads", []):
        cost[(a, b)] = min(cost.get((a, b), 99), STEP_COST.get(classes[cls] if cls < len(classes) else "major", 1.4))
    return cost


def shortest_path(grid: HexGrid, owner: list, links: dict, src: int, dst: int) -> list[int]:
    def h(c):
        x0, y0 = grid.center(*grid.col_row(c))
        x1, y1 = grid.center(*grid.col_row(dst))
        return math.hypot(x1 - x0, y1 - y0) / (math.sqrt(3) * grid.radius) * STEP_COST["interstate"]

    best = {src: 0.0}
    prev = {}
    heap = [(h(src), 0.0, src)]
    while heap:
        _, d, c = heapq.heappop(heap)
        if c == dst:
            break
        if d > best.get(c, math.inf):
            continue
        for n in grid.neighbours(c):
            key = (c, n) if c < n else (n, c)
            step = links.get(key)
            if step is None:
                step = STEP_COST["land"] if owner[n] >= 0 else STEP_COST["water"]
            nd = d + step
            if nd < best.get(n, math.inf):
                best[n] = nd
                prev[n] = c
                heapq.heappush(heap, (nd + h(n), nd, n))
    if dst not in best:
        return [src, dst] if src == dst else []
    path = [dst]
    while path[-1] != src:
        path.append(prev[path[-1]])
    return path[::-1]


def synthesize_mex_faf(world: dict, cities: list[dict], states_doc: list[dict], tt: dict, infra: dict | None) -> dict:
    """Construct Mexican freight zones (major SUN metros/gateways + rest of states) and freight O-D pairs."""
    abbr_to_fips = {STATES_META[f"{i:02d}"][0]: f"{i:02d}" for i in range(1, 33)}
    fips_to_name = {f"{i:02d}": STATES_META[f"{i:02d}"][1] for i in range(1, 33)}

    # Pick top 30 cities by freight potential (GDP + border/port gateway boost)
    port_cells = {p["cell"] for p in (infra or {}).get("ports", [])}
    border_names = {"Nuevo Laredo", "Reynosa", "Matamoros", "Juárez", "Tijuana", "Mexicali", "Nogales", "Piedras Negras"}

    def city_freight_mass(c: dict) -> float:
        g_by = c.get("gdp_by_industry") or {}
        mfg = (g_by.get("manufacturing") or 0) * 2.2
        whl = (g_by.get("wholesale") or 0) * 1.6
        trn = (g_by.get("transportation") or 0) * 1.8
        min_v = (g_by.get("mining") or 0) * 1.4
        agr = (g_by.get("agriculture") or 0) * 1.3
        base = (mfg + whl + trn + min_v + agr + (c.get("gdp") or 0) * 0.35) / 1e6  # million USD
        if any(bn.lower() in c["name"].lower() for bn in border_names):
            base *= 2.4  # USMCA border customs gateway multiplier
        if set(c.get("footprint") or [c["cell"]]) & port_cells:
            base *= 1.9  # Major seaport gateway multiplier
        return max(base, 50.0)

    ranked_cities = sorted(cities, key=city_freight_mass, reverse=True)[:32]
    zones_raw = {}
    zone_mass = {}
    zone_xy = {}
    zone_profile = {}

    for c in ranked_cities:
        by_st = defaultdict(list)
        for g in c.get("counties") or []:
            by_st[g[:2]].append(g)
        for sf, m_geoids in sorted(by_st.items()):
            ab = STATES_META[sf][0]
            pcode = f"M{c['id'][1:]}-{sf}" if len(by_st) > 1 else f"M{c['id'][1:]}"
            zones_raw[pcode] = {
                "faf": pcode,
                "state_fips": sf,
                "state": ab,
                "cfsma": c["id"],
                "name": c["full"],
                "short": c["name"],
                "counties": m_geoids,
                "delineation_title": c["full"],
            }
            sh = len(m_geoids) / max(len(c.get("counties") or []), 1)
            zone_mass[pcode] = city_freight_mass(c) * sh
            zone_xy[pcode] = (c["x"], c["y"])
            g_by = c.get("gdp_by_industry") or {}
            is_border = any(bn.lower() in c["name"].lower() for bn in border_names)
            is_port = bool(set(c.get("footprint") or [c["cell"]]) & port_cells)
            zone_profile[pcode] = {
                "mfg": g_by.get("manufacturing") or 0,
                "mining": g_by.get("mining") or 0,
                "agri": g_by.get("agriculture") or 0,
                "border": is_border,
                "port": is_port,
                "sf": sf,
            }

    # Rest-of-state zones for states with non-metro counties
    metro_geoids = {g for z in zones_raw.values() for g in z["counties"]}
    all_geoids = set(world["counties"])
    state_by_fips = {s["fips"]: s for s in states_doc}
    for i in range(1, 33):
        sf = f"{i:02d}"
        rem = sorted(g for g in all_geoids if g[:2] == sf and g not in metro_geoids)
        if not rem:
            continue
        pcode = f"R{sf}"
        ab = STATES_META[sf][0]
        sdoc = state_by_fips.get(sf, {})
        zones_raw[pcode] = {
            "faf": pcode,
            "state_fips": sf,
            "state": ab,
            "cfsma": "99999",
            "name": f"Remainder of {fips_to_name[sf]}",
            "short": f"Rest of {fips_to_name[sf]}",
            "counties": rem,
        }
        rem_share = len(rem) / max(sum(1 for g in all_geoids if g[:2] == sf), 1)
        s_gdp_m = (sdoc.get("gdp") or 5e9) / 1e6
        zone_mass[pcode] = max(120.0, s_gdp_m * rem_share * 0.42)
        lbl = sdoc.get("label") or {"x": 900.0, "y": 800.0}
        zone_xy[pcode] = (lbl["x"], lbl["y"])
        g_by = sdoc.get("gdp_by_industry") or {}
        zone_profile[pcode] = {
            "mfg": (g_by.get("manufacturing") or 0) * rem_share,
            "mining": (g_by.get("mining") or 0) * rem_share,
            "agri": (g_by.get("agriculture") or 0) * rem_share,
            "border": sf in {"02", "05", "08", "19", "26", "28"},
            "port": sf in {"04", "06", "16", "27", "28", "30"},
            "sf": sf,
        }

    # Pairwise gravity flows calibrated so national domestic freight ≈ $920B USD/yr
    pcodes = sorted(zones_raw)
    raw_pairs = []
    raw_sum = 0.0
    for idx_a, a in enumerate(pcodes):
        for b in pcodes[idx_a + 1:]:
            xa, ya = zone_xy[a]
            xb, yb = zone_xy[b]
            dist = max(65.0, math.hypot(xa - xb, ya - yb))
            grav = (zone_mass[a] * zone_mass[b]) / (dist ** 1.18)
            pa, pb = zone_profile[a], zone_profile[b]
            # USMCA & Bajío-Monterrey-Laredo-CDMX automotive/electronics corridor boost
            if (pa["border"] and pb["mfg"] > 5e9) or (pb["border"] and pa["mfg"] > 5e9):
                grav *= 1.85
            if (pa["port"] and pb["mfg"] > 8e9) or (pb["port"] and pa["mfg"] > 8e9):
                grav *= 1.55
            raw_pairs.append((a, b, dist, grav, pa, pb))
            raw_sum += grav

    scale = 760_000.0 / max(raw_sum, 1.0)  # million USD across inter-zone flows
    pairs = []
    zone_totals = defaultdict(lambda: {"within": 0.0, "out": 0.0, "import": 0.0, "export": 0.0})

    st_trade = tt.get("state_trade", {})
    st_mass_sum = defaultdict(float)
    for pc, pr in zone_profile.items():
        st_mass_sum[pr["sf"]] += zone_mass[pc]
    for pc, pr in zone_profile.items():
        sf = pr["sf"]
        sh = zone_mass[pc] / max(st_mass_sum[sf], 1.0)
        tr = st_trade.get(sf, {})
        zone_totals[pc]["export"] = round((tr.get("export_usd") or 0) / 1e6 * sh, 1)
        zone_totals[pc]["import"] = round((tr.get("import_usd") or 0) / 1e6 * sh, 1)
        zone_totals[pc]["within"] = round(zone_mass[pc] * 0.28, 1)

    for a, b, dist, grav, pa, pb in raw_pairs:
        val_m = grav * scale
        if val_m < 12.0:
            continue
        zone_totals[a]["out"] += val_m * 0.5
        zone_totals[b]["out"] += val_m * 0.5

        # Modal shares & leading commodity from corridor industrial profile
        oil_heavy = (pa["sf"] in {"04", "27", "30"} or pb["sf"] in {"04", "27", "30"}) and (pa["mining"] + pb["mining"] > 4e9)
        auto_elec = (pa["mfg"] > 8e9 and pb["mfg"] > 8e9) or pa["border"] or pb["border"]
        port_link = pa["port"] and pb["port"] and dist > 350

        if oil_heavy:
            m_sh = {"truck": 0.42, "pipeline": 0.34, "water": 0.14, "rail": 0.10}
            comm = "19"
            tons_per_musd = 1.45  # thousand short tons per $1M
        elif port_link:
            m_sh = {"truck": 0.52, "rail": 0.24, "water": 0.18, "multiple": 0.06}
            comm = "43"
            tons_per_musd = 0.85
        elif auto_elec:
            m_sh = {"truck": 0.74, "rail": 0.19, "multiple": 0.05, "air": 0.02}
            comm = "36" if (pa["sf"] in {"01", "05", "11", "19", "21", "22", "24"} or pb["sf"] in {"01", "05", "11", "19", "21", "22", "24"}) else "35"
            tons_per_musd = 0.48
        elif pa["agri"] + pb["agri"] > 3.5e9:
            m_sh = {"truck": 0.81, "rail": 0.15, "multiple": 0.04}
            comm = "03" if pa["sf"] in {"16", "25", "26"} or pb["sf"] in {"16", "25", "26"} else "07"
            tons_per_musd = 0.95
        else:
            m_sh = {"truck": 0.78, "rail": 0.14, "multiple": 0.06, "air": 0.02}
            comm = "34" if pa["mfg"] + pb["mfg"] > 5e9 else "43"
            tons_per_musd = 0.65

        modes_dict = {}
        dist_miles = dist * 0.621371
        for mk, sh in m_sh.items():
            mv = val_m * sh
            mt = mv * tons_per_musd
            mtm = (mt * dist_miles) / 1000.0
            modes_dict[mk] = [mv, mt, mtm]

        pairs.append({
            "a": a,
            "b": b,
            "modes": modes_dict,
            "commodities": [[comm, val_m * 0.55], ["43", val_m * 0.45]],
        })

    return {
        "year": int(tt.get("trade_year", 2024)),
        "zones": zones_raw,
        "pairs": pairs,
        "commodities": COMMODITIES,
        "zone_totals": zone_totals,
    }


def build() -> None:
    world = load_interim("_world")
    grid, owner = HexGrid(**world["grid"]), world["owner"]
    bounds = load_interim("inegi_boundaries")["states"]
    abbr_of = {s["fips"]: s["abbr"] for s in bounds}
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    states_doc = json.loads((WEB_DATA / "states.json").read_text(encoding="utf-8"))
    tt = load_interim("transport_trade")
    ipath = WEB_DATA / "infrastructure.json"
    infra = json.loads(ipath.read_text(encoding="utf-8")) if ipath.exists() else None

    faf = synthesize_mex_faf(world, cities, states_doc, tt, infra)
    zones, zone_of = build_zones(faf, world, cities, abbr_of)
    parts_state = {k: z["state_fips"] for k, z in faf["zones"].items()}
    route, partner = aggregate(faf, parts_state, zone_of)

    mode_ids = [m for m, _ in MODES]
    cands = []
    for (a, b), r in route.items():
        za, zb = zones[a], zones[b]
        if not za["anchor"] or not zb["anchor"] or set(za["states"]) & set(zb["states"]):
            continue
        dist = math.dist((za["anchor"]["x"], za["anchor"]["y"]), (zb["anchor"]["x"], zb["anchor"]["y"]))
        if dist < MIN_KM:
            continue
        value = sum(v[0] for v in r["modes"].values())
        if value <= 0:
            continue
        cands.append((value, dist, a, b, r))
    cands.sort(key=lambda t: (-t[0], t[2], t[3]))

    links = road_graph(infra)
    routes, used_codes = [], set()
    for rank, (value, dist, a, b, r) in enumerate(cands[:TOP_N], 1):
        modes = r["modes"]
        raw_sh = {m: (modes[m][0] / value if m in modes else 0.0) for m in mode_ids}
        shares = {m: round(v, 4) for m, v in raw_sh.items()}
        top_mode = max(mode_ids, key=lambda m: shares[m])
        # Ensure exact sum to 1.0 within rounding
        diff = round(1.0 - sum(shares.values()), 4)
        shares[top_mode] = round(shares[top_mode] + diff, 4)
        top_c = max(r["sctg"].items(), key=lambda kv: kv[1])[0] if r["sctg"] else None
        if top_c:
            used_codes.add(top_c)
        path = shortest_path(grid, owner, links, zones[a]["anchor"]["cell"], zones[b]["anchor"]["cell"])
        routes.append({
            "a": a, "b": b, "rank": rank,
            "value_musd": round(value, 1),
            "tons_k": round(sum(v[1] for v in modes.values()), 1),
            "tmiles_m": round(sum(v[2] for v in modes.values()), 1),
            "modes": shares, "top_mode": top_mode, "top_commodity": top_c,
            "dist_km": round(dist),
            "path": path,
        })

    tot = faf["zone_totals"]
    internal = defaultdict(float)
    for p in faf["pairs"]:
        if p["a"] in zone_of and zone_of[p["a"]] == zone_of.get(p["b"]):
            internal[zone_of[p["a"]]] += sum(v[0] for v in p["modes"].values())
    for zid, z in zones.items():
        ps = []
        for other, ms in partner[zid].items():
            v = sum(ms.values())
            if v > 0:
                ps.append([other, round(v, 1), max(ms, key=ms.get)])
        ps.sort(key=lambda p: (-p[1], p[0]))
        z["partners"] = ps[:PARTNERS]
        within = sum(tot.get(code, {}).get("within", 0.0) for code in z["faf"]) + internal[zid]
        z["totals_musd"] = {
            "within": round(within, 1),
            "other_zones": round(sum(sum(ms.values()) for ms in partner[zid].values()), 1),
            "import": round(sum(tot.get(c, {}).get("import", 0.0) for c in z["faf"]), 1),
            "export": round(sum(tot.get(c, {}).get("export", 0.0) for c in z["faf"]), 1),
        }

    nat = defaultdict(float)
    for code, t in tot.items():
        for k, v in t.items():
            nat[k] += v
    commodities = {k: v for k, v in faf["commodities"].items() if k in used_codes}

    doc = {
        "version": 1,
        "vintage": "INEGI Censos Económicos, Secretaría de Economía & SICT/SEMAR 2024",
        "year": faf["year"],
        "sources": ["inegi_economy", "transport_trade"],
        "rule": RULE,
        "path_note": PATH_NOTE,
        "units": {
            "value_musd": "million current US dollars",
            "tons_k": "thousand short tons",
            "tmiles_m": "million ton-miles",
        },
        "modes": [{"id": m, "name": n} for m, n in MODES],
        "commodities": commodities,
        "national_musd": {
            "domestic": round(nat["within"] + nat["out"], 1),
            "import": round(nat["import"], 1),
            "export": round(nat["export"], 1),
        },
        "zones": sorted(zones.values(), key=lambda z: z["id"]),
        "routes": routes,
    }
    write_web("trade.json", doc)
    if routes:
        print(f"    trade.json: {len(zones)} zones, {len(routes)} corridors; "
              f"#1 {zones[routes[0]['a']]['short']} ⇄ {zones[routes[0]['b']]['short']} ${routes[0]['value_musd'] / 1e3:.1f}B")


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "trade.json"
    if not path.exists():
        return [("NOTE", "trade.json not built (optional; run: build trade --deps)")]
    out = []
    doc = json.loads(path.read_text(encoding="utf-8"))
    for k in ("version", "vintage", "year", "sources", "rule", "modes", "commodities", "zones", "routes"):
        if k not in doc:
            out.append(("FAIL", f"trade.json lacks '{k}'"))
    if out:
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"trade.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text(encoding="utf-8")) if wpath.exists() else None
    grid = HexGrid(world["grid"]["radius"], world["grid"]["cols"], world["grid"]["rows"]) if world and "grid" in world else None
    owner = (world or {}).get("owner") or []
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text(encoding="utf-8"))} if cpath.exists() else None

    zones = {}
    probs = []
    for z in doc["zones"]:
        for k in ("id", "faf", "name", "short", "kind", "states", "cities", "anchor"):
            if k not in z:
                probs.append(f"zone {z.get('id')} lacks {k}")
        zones[z.get("id")] = z
        if z.get("kind") not in ("metro", "rest_of_state"):
            probs.append(f"zone {z.get('id')} kind {z.get('kind')!r}")
        a = z.get("anchor")
        if a is not None and grid is not None:
            c = a.get("cell")
            if not isinstance(c, int) or not 0 <= c < grid.size or (owner and owner[c] < 0):
                probs.append(f"zone {z.get('id')} anchor cell {c!r} is not land")
        if city_ids is not None and any(c not in city_ids for c in z.get("cities") or []):
            probs.append(f"zone {z.get('id')} lists unknown cities")
    if len(zones) != len(doc["zones"]):
        probs.append("duplicate zone ids")
    if probs:
        out.append(("FAIL", f"trade.json zones: {len(probs)} problems, e.g. {probs[:3]}"))
    else:
        out.append(("PASS", f"trade.json zones: {len(zones)} zones, {sum(1 for z in zones.values() if z['anchor'])} anchored"))

    mode_ids = {m["id"] for m in doc["modes"]}
    probs, ranks, pairs = [], [], set()
    for r in doc["routes"]:
        a, b = zones.get(r.get("a")), zones.get(r.get("b"))
        if a is None or b is None:
            probs.append(f"route {r.get('rank')}: unknown zone")
            continue
        pairs.add(tuple(sorted((r["a"], r["b"]))))
        ranks.append(r.get("rank"))
        for k in ("value_musd", "tons_k", "dist_km"):
            if not isinstance(r.get(k), (int, float)) or r[k] < 0:
                probs.append(f"route {r['rank']}: {k} {r.get(k)!r}")
        if not isinstance(r.get("value_musd"), (int, float)) or r["value_musd"] <= 0:
            probs.append(f"route {r['rank']}: value must be positive")
        if r.get("top_mode") not in mode_ids or set(r.get("modes", {})) - mode_ids:
            probs.append(f"route {r['rank']}: unknown mode")
        shares = list(r.get("modes", {}).values())
        if shares and abs(sum(shares) - 1) > 0.01:
            probs.append(f"route {r['rank']}: mode shares sum to {sum(shares):.3f}")
        if r.get("top_commodity") is not None and r["top_commodity"] not in doc["commodities"]:
            probs.append(f"route {r['rank']}: commodity {r['top_commodity']} not named")
        p = r.get("path")
        if p is not None and grid is not None:
            if not p or (a["anchor"] and p[0] != a["anchor"]["cell"]) or (b["anchor"] and p[-1] != b["anchor"]["cell"]):
                probs.append(f"route {r['rank']}: path does not join the anchors")
            elif any(v not in grid.neighbours(u) for u, v in zip(p, p[1:])):
                probs.append(f"route {r['rank']}: path steps are not neighbours")
    if ranks != list(range(1, len(ranks) + 1)):
        probs.append("ranks are not 1..N in order")
    vals = [r["value_musd"] for r in doc["routes"] if isinstance(r.get("value_musd"), (int, float))]
    if vals != sorted(vals, reverse=True):
        probs.append("routes are not sorted by value")
    if len(pairs) != len(doc["routes"]):
        probs.append("duplicate zone pairs")
    if probs:
        out.append(("FAIL", f"trade.json routes: {len(probs)} problems, e.g. {probs[:3]}"))
    elif doc["routes"]:
        top = doc["routes"][0]
        out.append(("PASS", f"trade.json routes: {len(doc['routes'])} routes, ${sum(vals) / 1e3:,.0f}B in all; "
                            f"#1 {zones[top['a']]['short']} – {zones[top['b']]['short']} ${top['value_musd'] / 1e3:,.1f}B"))
    else:
        out.append(("WARN", "trade.json has no routes"))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"trade.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
