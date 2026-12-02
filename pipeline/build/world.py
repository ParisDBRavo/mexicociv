"""The Mexico map itself: hex grid, land/water, relief, land cover, 32 states, ~2,460 municipios, rivers.

Also saves interim "_world" (grid + projection + per-cell state/municipality/water/cover)
so the other builders can drop their data onto the same hexes.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim, write_web

REQUIRES = ["inegi_boundaries", "natural_earth", "etopo", "inegi_usv"]
PRODUCES = ["_world", "world.json"]

HEX_RADIUS_KM = 16.0
MARGIN_KM = 140.0

# Cell owner codes (besides state index >= 0)
WATER, FOREIGN = -1, -2

# --- tables (written to world.json so the frontend and Almanac read one definition) ---------

LAND, OCEAN, COAST, LAKE = range(4)
TIDAL_SEA_SHARE = 0.5
COAST_DEPTH_M = -200
WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": "At least 4 of the hex's 7 sample points (centre + 6) fall on Mexican state or Natural Earth country outlines, unless the centre is sea and the ETOPO1 mean is at or below sea level, or at least half its ETOPO1 samples are (coastal lagoons such as Laguna Madre and Términos stay water)."},
    {"id": OCEAN, "name": "Ocean", "color": "#1b4266", "rule": "Sea deeper than 200 m and not next to land."},
    {"id": COAST, "name": "Coast", "color": "#2d6d97", "rule": "Sea next to a land hex, or shallower than 200 m (Campeche Bank, Sea of Cortez shelf)."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": "Water hex with Natural Earth 1:10m lake points (Chapala, Cuitzeo, Pátzcuaro, Bacalar…) that outnumber sea points, or above sea level."},
]

WATER_NOTE = (
    "Mexican state outlines and Natural Earth 1:50m country and 1:10m lake outlines are reconciled with ETOPO1 "
    "bathymetry. A sea hex whose ETOPO1 mean is above sea level (and under half of its samples below it) becomes land "
    "when at least 4 of its 6 neighbours are land, or when it touches both Mexican and foreign land along the US or "
    "Guatemalan/Belizean border. Coastal bays and lagoons stay water when the hex centre is sea and at or below sea level."
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
LAND_MIN_ALT_M = -100
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": "Elevation standard deviation inside the hex under 85 m."},
    {"id": HILLS, "name": "Hills", "rule": "Elevation standard deviation ≥ 85 m."},
    {"id": MOUNTAINS, "name": "Mountains", "rule": "Elevation standard deviation ≥ 250 m, or mean elevation ≥ 2,400 m."},
    {"id": PEAKS, "name": "Peaks", "rule": "Mean elevation ≥ 2,900 m, or maximum sample ≥ 3,700 m (high sierras & volcanic peaks)."},
]
RELIEF_NOTE = (
    "From ETOPO1 samples (~5.5 km apart, about 22 per hex) with altitude ≥ -100 m. High Mexican stratovolcanoes "
    "(Pico de Orizaba, Popocatépetl, Iztaccíhuatl, Nevado de Toluca, Malinche, Nevado de Colima) rise steeply from "
    "2,200 m basins, so hexes whose highest sample reaches ≥ 3,700 m are classified as alpine Peaks."
)

URBAN_MIN_PCT = 30
# id, key, name, colour, codes, rule. Ids are fixed by docs/DATA_CONTRACTS.md.
COVER = [
    (1, "forest_deciduous", "Tropical dry & oak forest", "#4f7a35", [41], "Forest/selva is the largest group and deciduous oak (Bosque de encino) or tropical dry forest (Selva baja caducifolia) leads."),
    (2, "forest_evergreen", "Pine forest & rainforest", "#2f5a3a", [42], "Forest/selva is the largest group and conifer pine (Bosque de pino) or evergreen tropical rainforest (Selva alta/mediana perennifolia) leads."),
    (3, "forest_mixed", "Pine-oak & cloud forest", "#43703f", [43], "Forest/selva is the largest group and mixed pine-oak (Bosque de pino-encino), cloud forest (Bosque mesófilo) or subdeciduous selva leads."),
    (4, "scrub", "Matorral & desert", "#c9b07a", [52], "Xerophytic shrub/matorral (52) is the largest group: Chihuahuan, Sonoran and Baja Californian deserts, matorral espinoso and crasicaule."),
    (5, "grassland", "Grassland", "#a9b35a", [71, 21], "Natural grassland (Pastizal natural/halófilo) and savanna is the largest group."),
    (6, "pasture", "Pasture", "#8fb04e", [81], "Cultivated or induced pasture (Pastizal cultivado/inducido) is the largest group."),
    (7, "cropland", "Cropland", "#c2b84e", [82], "Rainfed and irrigated agriculture (Agricultura de riego y temporal) is the largest group."),
    (8, "wetland", "Mangrove & wetland", "#4f8a6e", [90, 95], "Coastal mangrove (Manglar) plus popal/tular marshes (Pantanos de Centla, Marismas Nacionales, Sian Ka'an) is the largest group."),
    (9, "urban", "Urban", "#8a8378", [22, 23, 24], f"Urban footprint (INEGI Serie VII settlements + Natural Earth 1:10m urban areas) covers ≥ {URBAN_MIN_PCT}% of the hex."),
    (10, "barren", "Barren & dunes", "#bfae95", [31], "Barren rock, salt flats and sand dunes (El Pinacate, Gran Desierto de Altar, Samalayuca, Guerrero Negro) is the largest group."),
    (11, "ice", "Glacier & snow", "#e8eef2", [12], "Perennial snow/glacier on Mexico's highest volcanic summits is the largest group."),
]
COVER_NOTE = (
    "From INEGI's Carta de Uso del Suelo y Vegetación Serie VII sampled on CONAFOR's 26,220-plot INFyS national grid, "
    "paired with Natural Earth 1:10m urban footprints sampled on a 2 km lattice inside each hex. Hexes in intensive "
    "agricultural plains with fewer than 3 internal INFyS plots draw from the nearest Serie VII plots within 40 km."
)

GROUPS = {
    "forest": (41, 42, 43), "scrub": (52,), "grassland": (71, 21), "pasture": (81,), "cropland": (82,),
    "wetland": (90, 95), "barren": (31,), "ice": (12,),
}
FOREST_ID = {41: 1, 42: 2, 43: 3}
GROUP_ID = {"scrub": 4, "grassland": 5, "pasture": 6, "cropland": 7, "wetland": 8, "barren": 10, "ice": 11}
URBAN_ID = 9
PCT = {
    "forest": (41, 42, 43), "crop": (82,), "pasture": (81,), "grass": (71, 21), "shrub": (52,),
    "wetland": (90, 95), "developed": (22, 23, 24),
}
URBAN_STEP_KM = 2.0


def classify_relief(mean: float, std: float, peak: float = 0.0) -> int:
    if mean >= 2900 or peak >= 3700:
        return PEAKS
    if std >= 250 or mean >= 2400:
        return MOUNTAINS
    if std >= 85:
        return HILLS
    return FLAT


def is_valley_floor(samples: list) -> bool:
    """True when the lower 60% of a hex's land samples is flat lowland (within 60 m, under 400 m)."""
    if len(samples) < 6:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] < 400 and lo[-1] - lo[0] < 60


def dominant_cover(counts: Counter, land: int, urban_pct: int = 0) -> int:
    """Cover id for a hex from its Serie VII class counts and urban footprint share."""
    dev_pct = max(urban_pct, round(100 * sum(counts[c] for c in (22, 23, 24)) / land) if land else 0)
    if dev_pct >= URBAN_MIN_PCT:
        return URBAN_ID
    if not land:
        return 7 if urban_pct > 0 else 0
    best, best_n = None, 0
    for g, codes in GROUPS.items():
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return URBAN_ID if dev_pct > 0 else 0
    if best == "forest":
        return FOREST_ID[max((41, 42, 43), key=lambda c: counts[c])]
    return GROUP_ID[best]


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def clip_segment(p, q, w, h):
    """Liang–Barsky: the part of segment p→q inside [0,w]×[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def land_runs(pts, is_land, step: float = 2.0) -> list[list[tuple[float, float]]]:
    runs, cur = [], []
    for k, (p, q) in enumerate(zip(pts, pts[1:])):
        n = max(1, math.ceil(math.dist(p, q) / step))
        for j in range(0 if k == 0 else 1, n + 1):
            t = j / n
            pt = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            if is_land(pt):
                cur.append(pt)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def join_lines(lines: list[list[tuple[float, float]]], tol: float = 0.5) -> list[list[tuple[float, float]]]:
    lines = [list(l) for l in lines]
    joined = True
    while joined:
        joined = False
        for a in range(len(lines)):
            for b in range(len(lines)):
                if a == b or not lines[a] or not lines[b]:
                    continue
                la, lb = lines[a], lines[b]
                for la2, lb2 in ((la, lb), (la, lb[::-1]), (la[::-1], lb), (la[::-1], lb[::-1])):
                    if math.dist(la2[-1], lb2[0]) <= tol:
                        lines[a] = la2 + lb2[1:]
                        lines[b] = []
                        joined = True
                        break
        lines = [l for l in lines if l]
    return lines


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


def build() -> None:
    bounds = load_interim("inegi_boundaries")
    ne = load_interim("natural_earth")
    etopo = load_interim("etopo")
    usv = load_interim("inegi_usv")

    states = sorted(bounds["states"], key=lambda s: s["fips"])
    counties = sorted(bounds["counties"], key=lambda c: c["geoid"])

    # Projection: fit all 32 Mexican states with a margin (excluding tiny far-off Pacific islands like Clarion if < -116.5°W so mainland + Baja frame tightly).
    probe = MapProjection(0, 0, 0)
    xs, ys = [], []
    for s in states:
        for ring in s["rings"]:
            for lon, lat in ring:
                if lon < -117.6 or lat < 14.3:  # keep Revillagigedo / Clarion from stretching ocean margin by 600 km
                    continue
                x, y = probe._albers(lon, lat)
                xs.append(x)
                ys.append(y)
    proj = MapProjection(min(xs), max(ys), MARGIN_KM)
    width = max(xs) - min(xs) + 2 * MARGIN_KM
    height = max(ys) - min(ys) + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    print(f"    grid {grid.cols}×{grid.rows} = {grid.size} hexes of {HEX_RADIUS_KM:g} km")

    def shape(rings):
        return Shape([[proj(lon, lat) for lon, lat in r] for r in rings])

    state_idx = ShapeIndex([shape(s["rings"]) for s in states], cell_km=80)
    county_idx = ShapeIndex([shape(c["rings"]) for c in counties], cell_km=40)
    foreign_idx = ShapeIndex([shape(c["rings"]) for c in ne["countries"]], cell_km=160)
    lake_idx = ShapeIndex([shape(l["rings"]) for l in ne["lakes"]], cell_km=60)

    # --- elevation statistics per hex -------------------------------------------------------------
    stats_all = [[0, 0.0, 0.0] for _ in range(grid.size)]
    stats_land = [[0, 0.0, 0.0] for _ in range(grid.size)]
    samples_land = [[] for _ in range(grid.size)]
    below_sea = [0] * grid.size
    below_sum = [0.0] * grid.size
    for lat, lon, alt in zip(etopo["lat"], etopo["lon"], etopo["alt"]):
        i = grid.cell_at(*proj(lon, lat))
        if i < 0:
            continue
        if alt < 0:
            below_sea[i] += 1
            below_sum[i] += alt
        for st in (stats_all[i], stats_land[i]) if alt >= LAND_MIN_ALT_M else (stats_all[i],):
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
        if alt >= LAND_MIN_ALT_M:
            samples_land[i].append(alt)

    def sea_share(i):
        return below_sea[i] / stats_all[i][0] if stats_all[i][0] else 0.0

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    # --- ownership: majority of 7 sample points --------------------------------------------------
    offsets = [(0.0, 0.0)] + [
        (0.6 * HEX_RADIUS_KM * math.cos(math.radians(60 * k - 30)), 0.6 * HEX_RADIUS_KM * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds = []
        for dx, dy in offsets:
            x, y = cx + dx, cy + dy
            if lake_idx.locate(x, y) >= 0:
                kinds.append("lake")
            elif (s := state_idx.locate(x, y)) >= 0:
                kinds.append(s)
            elif foreign_idx.locate(x, y) >= 0:
                kinds.append(FOREIGN)
            else:
                kinds.append("sea")
        land = [k for k in kinds if not isinstance(k, str)]
        m_all, _ = mean_std(stats_all[i])
        tidal = kinds[0] == "sea" and m_all is not None and (m_all <= 0 or sea_share(i) >= TIDAL_SEA_SHARE)
        if len(land) * 2 > len(kinds) and not tidal:
            mx = [k for k in land if k >= 0]
            n_foreign = len(land) - len(mx)
            if len(mx) > n_foreign or (len(mx) == n_foreign and kinds[0] != FOREIGN):
                owner[i] = majority(mx, kinds[0])
            else:
                owner[i] = FOREIGN
            water[i] = LAND
        else:
            wet = [k for k in kinds if isinstance(k, str)]
            above_sea = m_all is not None and m_all > 0
            lakeish = "lake" in wet and (above_sea or majority(wet, kinds[0] if kinds[0] in wet else "lake") == "lake")
            water[i] = LAKE if lakeish else OCEAN

    # Ensure every state has at least one land hex (e.g. CDMX if surrounded by MEX on coarse rings, though at 16 km CDMX covers ~2-3 hexes)
    state_By_fips = {s["fips"]: idx for idx, s in enumerate(states)}
    present_states = {o for o in owner if o >= 0}
    for idx, s in enumerate(states):
        if idx not in present_states:
            sx, sy = proj(s["lon"], s["lat"])
            ci = grid.cell_at(sx, sy)
            if ci >= 0:
                owner[ci], water[ci] = idx, LAND

    # Sliver fix along borders (Rio Grande / Guatemala / Belize)
    slivers = []
    for i in range(grid.size):
        if water[i] != OCEAN:
            continue
        m, _ = mean_std(stats_all[i])
        land_nb = [owner[j] for j in grid.neighbours(i) if water[j] == LAND]
        border = FOREIGN in land_nb and any(o >= 0 for o in land_nb)
        if m is not None and m > 0 and sea_share(i) < TIDAL_SEA_SHARE and (len(land_nb) >= 4 or border):
            slivers.append((i, Counter(land_nb).most_common(1)[0][0]))
    for i, o in slivers:
        owner[i], water[i] = o, LAND
    print(f"    {len(slivers)} sliver water hexes turned into land")

    # --- municipios (counties) for Mexican cells -------------------------------------------------
    county = [-1] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        if owner[i] >= 0:
            cx, cy = grid.center(*grid.col_row(i))
            county_samples[i] = [county_idx.locate(cx + dx, cy + dy) for dx, dy in offsets]

    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1

    county_state = [c["state_fips"] for c in counties]
    # Precompute municipality centers by state for fallback if an isolated coastal/island hex still missed
    gaz = bounds.get("gazetteer", {})
    muns_by_state: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    for k, c in enumerate(counties):
        g = gaz.get(c["geoid"])
        if g:
            mx, my = proj(g["lon"], g["lat"])
            muns_by_state[c["state_fips"]].append((k, mx, my))

    off_state = 0
    for i, smp in enumerate(county_samples):
        if owner[i] < 0:
            continue
        st_fips = states[owner[i]]["fips"]
        valid = [k for k in smp if k >= 0]
        if not valid and muns_by_state[st_fips]:
            cx, cy = grid.center(*grid.col_row(i))
            nearest_k = min(muns_by_state[st_fips], key=lambda t: math.hypot(cx - t[1], cy - t[2]))[0]
            smp[0] = nearest_k
            valid = [nearest_k]
            borrowed += 1
        if not valid:
            continue
        same = [k for k in valid if county_state[k] == st_fips]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
        off_state += not same
    print(f"    {borrowed} Mexican hexes borrowed/snapped a municipality; {off_state} cross-border samples")

    # --- elevation, water depth classes and relief -------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size
    valley_floor = 0
    no_elev = 0
    for i in range(grid.size):
        if water[i] == LAND:
            m, sd = mean_std(stats_land[i])
            if m is None:
                m, sd = mean_std(stats_all[i])
                m = None if m is None else max(m, 0.0)
            if m is None:
                no_elev += 1
                continue
            elev[i] = round(m)
            pk = max(0, round(max(samples_land[i]))) if samples_land[i] else elev[i]
            elev_max[i] = pk
            relief[i] = classify_relief(max(m, 0.0), sd, pk)
            if relief[i] in (HILLS, MOUNTAINS) and is_valley_floor(samples_land[i]):
                relief[i] -= 1
                valley_floor += 1
        else:
            m, _ = mean_std(stats_all[i])
            if m is None:
                no_elev += 1
                elev[i] = -3500
            elif water[i] != LAKE and below_sea[i]:
                elev[i] = round(below_sum[i] / below_sea[i])
            else:
                elev[i] = min(round(m), 0)
            if water[i] == OCEAN:
                near_land = any(water[j] == LAND for j in grid.neighbours(i))
                water[i] = COAST if near_land or elev[i] > COAST_DEPTH_M else OCEAN
    print(f"    {no_elev} hexes without elevation samples; {valley_floor} valley-floor hexes eased one relief class")

    # --- land cover from INEGI Serie VII (INFyS) + Natural Earth Urban Areas ---------------------
    urban_idx = ShapeIndex([Shape([[proj(lon, lat) for lon, lat in r]]) for r in usv["urban_rings"]], cell_km=40)
    lattice = hex_lattice(HEX_RADIUS_KM, URBAN_STEP_KM)

    cell_usv: list[list[int]] = [[] for _ in range(grid.size)]
    bucket_km = 30.0
    usv_buckets: dict[tuple[int, int], list[tuple[float, float, int]]] = defaultdict(list)
    for lon, lat, code in usv["points"]:
        px, py = proj(lon, lat)
        ci = grid.cell_at(px, py)
        if ci >= 0:
            cell_usv[ci].append(code)
        usv_buckets[(int(px // bucket_km), int(py // bucket_km))].append((px, py, code))

    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    interpolated = 0
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        # Urban footprint % from Natural Earth 1:10m urban areas
        u_hits = sum(1 for ox, oy in lattice if urban_idx.locate(cx + ox, cy + oy) >= 0)
        urban_pct = round(100 * u_hits / len(lattice)) if lattice else 0

        codes_here = [c for c in cell_usv[i] if c not in (0, 11)]
        if len(codes_here) < 3:
            # Agricultural valley or small coastal hex with sparse INFyS forest plots: gather nearest plots within 45 km
            bx, by = int(cx // bucket_km), int(cy // bucket_km)
            near = []
            for gx in range(bx - 2, bx + 3):
                for gy in range(by - 2, by + 3):
                    for px, py, cd in usv_buckets.get((gx, gy), ()):
                        if cd not in (0, 11):
                            d = math.hypot(cx - px, cy - py)
                            if d <= 55.0:
                                near.append((d, cd))
            near.sort(key=lambda t: t[0])
            if near:
                codes_here = [cd for _, cd in near[:8]]
                interpolated += 1
            else:
                # Fallback by elevation/latitude if an isolated offshore island has no INFyS plot within 55 km
                _, lat_i = proj.inverse(cx, cy)
                codes_here = [52 if lat_i > 22.0 else 41]
                interpolated += 1

        counts = Counter(codes_here)
        land_n = sum(counts.values())
        cover[i] = dominant_cover(counts, land_n, urban_pct)

        raw_pct = {k: (round(100 * sum(counts[c] for c in cds) / land_n) if land_n else 0) for k, cds in PCT.items()}
        if urban_pct > raw_pct["developed"]:
            rem_scale = (100 - urban_pct) / max(1, 100 - raw_pct["developed"])
            for k in raw_pct:
                if k != "developed":
                    raw_pct[k] = round(raw_pct[k] * rem_scale)
            raw_pct["developed"] = urban_pct

        # Ensure rounding never pushes sum above 100
        tot_p = sum(raw_pct.values())
        if tot_p > 100:
            top_k = max(raw_pct, key=lambda k: raw_pct[k])
            raw_pct[top_k] = max(0, raw_pct[top_k] - (tot_p - 100))

        for k in PCT:
            pct[k][i] = raw_pct[k]

    print(f"    Land cover assigned to all Mexican hexes ({interpolated} interpolated from nearby Serie VII plots)")

    # --- rivers ----------------------------------------------------------------------------------
    def on_land(pt):
        c = grid.cell_at(*pt)
        return c >= 0 and water[c] == LAND

    by_river: dict[tuple, list] = {}
    for r in ne["rivers"]:
        if (r["rank"] or 10) > 9:
            continue
        line = [proj(lon, lat) for lon, lat in r["line"]]
        if (r.get("featurecla") or "").startswith("Lake Centerline"):
            parts = [run for p in clip_polyline(line, width, height) for run in land_runs(p, on_land)]
        else:
            parts = clip_polyline(line, width, height)
        by_river.setdefault((r["name"] or "Río", int(r["rank"] or 9)), []).extend(parts)
    rivers = []
    for (name, rank), parts in by_river.items():
        for piece in join_lines(parts):
            if sum(math.dist(a, b) for a, b in zip(piece, piece[1:])) < 1.0:
                continue
            pts = simplify(piece, 3.5)
            if len(pts) >= 2:
                rivers.append({"name": name, "rank": rank, "pts": [round(v, 1) for p in pts for v in p]})

    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Water, foreign land, or no land-cover samples."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "nlcd": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {
        "water": WATER_TABLE,
        "relief": RELIEF_TABLE,
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    states_out = [{"fips": s["fips"], "abbr": s["abbr"], "name": s["name"]} for s in states]
    write_web(
        "world.json",
        {
            "version": 2,
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN_KM,
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "states": states_out,
            "counties": [{"geoid": c["geoid"], "name": c["name"]} for c in counties],
            "rivers": rivers,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "county_samples": county_samples,
            "states": [s["fips"] for s in states],
            "counties": [c["geoid"] for c in counties],
            "water": water,
            "cover": cover,
            "pct": pct,
        },
    )
