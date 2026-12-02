"""Tile resources: Mexican power plants, major mines, and CNH oil & gas provinces placed on the hex map.

Follows the exact v2 DATA_CONTRACTS.md schema (`types`, `items`, `summary`) and ranks `types` from rarest /
most significant first so the frontend can pick the leading icon when several resources share a hex.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["_world", "energy_mines", "inegi_boundaries", "cities.json"]
PRODUCES = ["resources.json"]

PLANT_MIN = {"hydro": 120, "coal": 500, "gas": 350}
CLUSTER_MIN = {"wind": 80, "solar": 80, "geothermal": 25}
LATTICE = 2

ENERGY_SRC = "energy_mines"
MINE_SRC = "energy_mines"
THINNED = (
    "thinned to about one hex in four on a regular lattice where no two icons touch; a province too small to "
    "hold a lattice hex gets one icon near its centre."
)


def _t(id, name, category, emoji, color, unit, description, source=ENERGY_SRC):
    return {
        "id": id, "name": name, "category": category, "emoji": emoji,
        "icon": f"r-{id}", "color": color, "unit": unit,
        "description": description, "source": source,
    }


def _metal(id, name, emoji, color, what):
    return _t(
        id, name, "mineral", emoji, color, "employees",
        f"{what} Flagship Mexican mining complexes documented in SGM (Servicio Geológico Mexicano) and CAMIMEX "
        "yearbooks. Mines of the same primary commodity in one hex are combined.",
        MINE_SRC,
    )


TYPES = [
    _t("nuclear", "Nuclear plant", "energy", "☢️", "#e8d44d", "MW",
       "Mexico's nuclear power station (Central Nucleoeléctrica Laguna Verde, CFE, Alto Lucero, Veracruz) with two BWR-5 reactors in service."),
    _t("hydro", "Hydroelectric dam", "energy", "💧", "#3fa7d6", "MW",
       f"Major Mexican hydroelectric dams of at least {PLANT_MIN['hydro']:,} MW installed capacity (Grijalva basin Chicoasén, Malpaso, Angostura & Peñitas; Balsas Infiernillo; Santiago Aguamilpa, El Cajón & La Yesca)."),
    _t("coal_mine", "Coal mine", "mineral", "⛏️", "#4a4038", "employees",
       "Major metallurgical and thermal coal mining complexes of the Sabinas–Múzquiz basin in Coahuila (SGM / CAMIMEX)."),
    _metal("silver", "Silver mine", "🥈", "#b8c0c8", "Primary silver mines — Mexico is the world's #1 silver producer (Fresnillo, Saucito, Juanicipio, San Dimas, Palmarejo)."),
    _metal("gold", "Gold mine", "🥇", "#d4af37", "Major gold and gold-polymetallic mines (Peñasquito, Herradura, Limón-Guajes, Mulatos, Los Filos)."),
    _metal("copper", "Copper mine", "🥉", "#b87333", "World-class porphyry copper mines in Sonora (Buenavista del Cobre / Cananea and La Caridad / Nacozari)."),
    _metal("iron", "Iron mine", "⛓️", "#8a4b2a", "Major iron-ore mines (Peña Colorada in Colima, Las Truchas in Michoacán, Hércules in Coahuila)."),
    _metal("lead_zinc", "Lead-zinc mine", "🪨", "#7d8a99", "Polymetallic lead-zinc-silver underground mines (Charcas, Velardeña, Bismark, Tizapa)."),
    _metal("lithium", "Lithium deposit", "🧪", "#c7e3f0", "Strategic claystone lithium reserve in Bacadéhuachi, Sonora (Litio para México / SGM)."),
    _t("coal_plant", "Coal power plant", "energy", "🏭", "#5a5a5a", "MW",
       f"CFE coal/dual-fuel thermal power stations of at least {PLANT_MIN['coal']:,} MW (Petacalco in Guerrero; Carbón II and José López Portillo in Nava, Coahuila)."),
    _t("gas_plant", "Combined-cycle & thermal plant", "energy", "⚡", "#f08a24", "MW",
       f"Natural-gas combined-cycle and conventional thermal power complexes of at least {PLANT_MIN['gas']:,} MW (CFE & IPP fleet)."),
    _t("geothermal", "Geothermal field", "energy", "♨️", "#d9534f", "MW",
       f"Geothermal power fields where a hex totals at least {CLUSTER_MIN['geothermal']} MW (Cerro Prieto BC, Los Azufres MICH, Los Humeros PUE, Tres Vírgenes BCS, Domo San Pedro NAY)."),
    _t("wind", "Wind farms", "energy", "🌬️", "#9fd8cb", "MW",
       f"Utility-scale wind farms summed per hex where capacity reaches at least {CLUSTER_MIN['wind']} MW (Istmo de Tehuantepec OAX, Reynosa TAM, La Rumorosa BC, Yucatán)."),
    _t("solar", "Solar farms", "energy", "☀️", "#ffc93c", "MW",
       f"Utility-scale photovoltaic solar parks summed per hex where capacity reaches at least {CLUSTER_MIN['solar']} MW (Puerto Peñasco SON, Villanueva COAH, Chihuahua & Sonora deserts)."),
    _t("oil", "Oil province", "energy", "🛢️", "#3a2f2a", "km² play area",
       f"Hexes inside Mexico's principal CNH crude-oil provinces (Sonda de Campeche coastal margin, Reforma-Comalcalco/Macuspana in Tabasco-Chiapas, Tampico-Misantla/Chicontepec), {THINNED}"),
    _t("gas", "Natural gas basin", "energy", "🔥", "#8fb3c9", "km² play area",
       f"Hexes inside Mexico's principal non-associated natural-gas basins (Cuenca de Burgos, Cuenca de Sabinas-Burro-Picachos, Cuenca de Veracruz), {THINNED}"),
]
RANK = {t["id"]: i for i, t in enumerate(TYPES)}
NOT_ADDITIVE = {"oil", "gas"}
SUMMARY_NOTE = (
    "Totals of the mapped sites only: each type has a size threshold (see its description), so these represent "
    "Mexico's major utility-scale power complexes and flagship mines rather than every small generator or quarry. "
    "Oil and gas values are CNH geological province areas, not summed."
)


def _fmt(n: float) -> str:
    return f"{n:,.0f}"


def _dist2(a, b) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


class Placer:
    def __init__(self, world: dict):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]

    def land_cell(self, x: float, y: float, rings: int = 2) -> int:
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = []
            for c in frontier:
                for n in self.grid.neighbours(c):
                    if n not in seen:
                        seen.add(n)
                        ring.append(n)
            land = [n for n in ring if self.owner[n] >= 0]
            if land:
                return min(land, key=lambda n: _dist2(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def __call__(self, lon: float, lat: float, rings: int = 2):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, rings)


def _item(type_id: str, name: str, x: float, y: float, cell: int, value, detail: str):
    return {
        "type": type_id, "name": " ".join(name.split()),
        "x": x, "y": y, "cell": cell, "value": value, "detail": detail,
    }


def _on_lattice(grid: HexGrid, cell: int) -> bool:
    col, row = grid.col_row(cell)
    q = col - (row - (row & 1)) // 2
    return q % LATTICE == 0 and row % LATTICE == 0


def build_power_plants(place: Placer, plants: list[dict]) -> list[dict]:
    singles = defaultdict(list)
    clusters = defaultdict(list)
    for p in plants:
        fuel = p["fuel"]
        mw = float(p["mw"] or 0)
        if mw <= 0:
            continue
        x, y, cell = place(p["lon"], p["lat"], rings=2)
        if cell < 0:
            continue
        if fuel == "nuclear":
            singles[("nuclear", cell, p["name"])].append((p, x, y))
        elif fuel == "hydro" and mw >= PLANT_MIN["hydro"]:
            singles[("hydro", cell, p["name"])].append((p, x, y))
        elif fuel == "coal" and mw >= PLANT_MIN["coal"]:
            singles[("coal_plant", cell, p["name"])].append((p, x, y))
        elif fuel in ("gas", "oil") and mw >= PLANT_MIN["gas"]:
            singles[("gas_plant", cell, p["name"])].append((p, x, y))
        elif fuel in CLUSTER_MIN:
            clusters[(fuel, cell)].append((p, x, y))

    items = []
    for (t_id, cell, name), grp in singles.items():
        tot_mw = sum(p["mw"] for p, _, _ in grp)
        x = sum(px * p["mw"] for p, px, _ in grp) / tot_mw
        y = sum(py * p["mw"] for p, _, py in grp) / tot_mw
        lead = grp[0][0]
        fuel_lbl = "Conventional thermal" if lead["fuel"] == "oil" else ("Combined-cycle gas" if lead["fuel"] == "gas" else lead["fuel"].capitalize())
        op = lead.get("owner") or "CFE / IPP"
        detail = f"{fuel_lbl} ({_fmt(tot_mw)} MW), operator: {op}"
        items.append(_item(t_id, name, x, y, cell, round(tot_mw), detail))

    for (cat, cell), grp in clusters.items():
        tot_mw = sum(p["mw"] for p, _, _ in grp)
        if tot_mw < CLUSTER_MIN[cat]:
            continue
        grp.sort(key=lambda g: -g[0]["mw"])
        x = sum(px * p["mw"] for p, px, _ in grp) / tot_mw
        y = sum(py * p["mw"] for p, _, py in grp) / tot_mw
        lead = grp[0][0]
        if len(grp) == 1:
            name = lead["name"]
            detail = f"{cat.capitalize()} facility ({_fmt(tot_mw)} MW), {lead.get('owner') or 'IPP / CFE'}"
        else:
            name = f"{lead['name']} (+{len(grp) - 1})"
            detail = f"{len(grp)} {cat} plants incl. {lead['name']} ({_fmt(lead['mw'])} MW); total {_fmt(tot_mw)} MW"
        items.append(_item(cat, name, x, y, cell, round(tot_mw), detail))
    return items


def build_mines(place: Placer, mines: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for m in mines:
        x, y, cell = place(m["lon"], m["lat"], rings=2)
        if cell >= 0:
            groups[(m["commodity"], cell)].append((m, x, y))
    items = []
    for (comm, cell), grp in groups.items():
        grp.sort(key=lambda g: -(g[0].get("employees") or 0))
        lead, x, y = grp[0]
        emps = [m["employees"] for m, _, _ in grp if m.get("employees") is not None]
        val = sum(emps) if emps else None
        if len(grp) == 1:
            name = lead["name"]
            detail = lead["detail"]
        else:
            name = f"{lead['name']} (+{len(grp) - 1})"
            others = ", ".join(m["name"] for m, _, _ in grp[1:3])
            detail = f"{len(grp)} mining complexes incl. {lead['name']}, {others} — {lead['detail']}"
        items.append(_item(comm, name, x, y, cell, val, detail))
    return items


def build_plays(place: Placer, plays_raw: list[dict]) -> list[dict]:
    grid, proj = place.grid, place.proj
    plays = []
    for k, p in enumerate(plays_raw):
        rings = p.get("rings") or ([p["ring"]] if p.get("ring") else [])
        if not rings:
            continue
        shape = Shape([[proj(lon, lat) for lon, lat in ring] for ring in rings])
        plays.append((k, p["kind"], p, shape))

    in_cell = defaultdict(list)
    for k, _, _, shape in plays:
        x0, y0, x1, y1 = shape.bbox
        for row in range(max(0, int(y0 / (1.5 * grid.radius)) - 1), min(grid.rows, int(y1 / (1.5 * grid.radius)) + 2)):
            for col in range(grid.cols):
                idx = grid.index(col, row)
                if place.owner[idx] < 0:
                    continue
                cx, cy = grid.center(col, row)
                if x0 <= cx <= x1 and y0 <= cy <= y1 and shape.contains(cx, cy):
                    in_cell[idx].append(k)

    cells_of = defaultdict(list)
    for cell, ks in in_cell.items():
        cells_of[ks[0]].append(cell)
    keep = {c for c in in_cell if _on_lattice(grid, c)}
    for k, cells in sorted(cells_of.items()):
        if keep.intersection(cells) or not cells:
            continue
        free = [c for c in cells if not keep.intersection(grid.neighbours(c))]
        pts = [grid.center(*grid.col_row(c)) for c in cells]
        mid = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
        keep.add(min(free or cells, key=lambda c: _dist2(grid.center(*grid.col_row(c)), mid)))

    items = []
    for cell in sorted(keep):
        ks = in_cell[cell]
        _, kind, p, _ = plays[ks[0]]
        x, y = grid.center(*grid.col_row(cell))
        items.append(_item(kind, p["name"], x, y, cell, round(p["area_km2"]) if p.get("area_km2") else None, p["detail"]))
    return items


def _settle(items: list[dict], grid: HexGrid) -> int:
    moved = 0
    for it in items:
        x, y = round(it["x"], 1), round(it["y"], 1)
        if grid.cell_at(x, y) != it["cell"]:
            x, y = (round(v, 1) for v in grid.center(*grid.col_row(it["cell"])))
            moved += 1
        it["x"], it["y"] = x, y
    return moved


def locate(items: list[dict], world: dict) -> None:
    bounds = load_interim("inegi_boundaries")["states"]
    abbr_of = {s["fips"]: s["abbr"] for s in bounds}
    abbrs = [abbr_of.get(f) for f in world["states"]]
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    cbsa_of = {g: c["id"] for c in cities for g in c.get("counties", [])}
    owner, county, geoids = world["owner"], world["county"], world["counties"]
    for it in items:
        c = it["cell"]
        it["state"] = abbrs[owner[c]] if owner[c] >= 0 else None
        it["cbsa"] = cbsa_of.get(geoids[county[c]]) if county[c] >= 0 else None


def summarize(items: list[dict], types: list[dict]) -> dict:
    def blank(t):
        return {"count": 0, "value": None if t["id"] in NOT_ADDITIVE else 0, "unit": t["unit"]}

    by_id = {t["id"]: t for t in types}
    national = {t["id"]: blank(t) for t in types}
    states: dict[str, dict] = {}
    for it in items:
        t = by_id[it["type"]]
        rows = [national[t["id"]]]
        if it["state"]:
            rows.append(states.setdefault(it["state"], {}).setdefault(t["id"], blank(t)))
        for row in rows:
            row["count"] += 1
            if row["value"] is not None and it["value"] is not None:
                row["value"] += it["value"]
    for row in [*national.values(), *(r for st in states.values() for r in st.values())]:
        if row["value"] is not None:
            row["value"] = round(row["value"])
    return {"note": SUMMARY_NOTE, "national": national, "states": dict(sorted(states.items()))}


def build() -> None:
    world = load_interim("_world")
    em = load_interim("energy_mines")
    place = Placer(world)
    items = build_power_plants(place, em["plants"]) + build_mines(place, em["mines"]) + build_plays(place, em["plays"])
    items.sort(key=lambda it: (RANK[it["type"]], -(it["value"] or 0)))
    moved = _settle(items, place.grid)
    locate(items, world)
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]
    write_web("resources.json", {"types": types, "items": items, "summary": summarize(items, types)})
    counts = defaultdict(int)
    for it in items:
        counts[it["type"]] += 1
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in types))
    print(f"    resources.json: {len(items)} items across {len(types)} types ({moved} settled to cell centre)")
