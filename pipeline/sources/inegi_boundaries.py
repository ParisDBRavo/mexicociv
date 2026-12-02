"""Mexican state (32 Entidades Federativas) and municipal (~2,469 Municipios) boundaries & gazetteer."""

from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
import zipfile
from collections import defaultdict

from ..core.geo import Albers, Shape, ShapeIndex, geojson_rings, load_geojson, ring_area_km2
from ..core.source import Source, SourceInfo

GB_HASH = "1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc"
ADM1_URL = f"https://www.geoboundaries.org/data/snapshots/{GB_HASH}/gbOpen/MEX/ADM1/geoBoundaries-MEX-ADM1_simplified.geojson"
ADM2_URL = f"https://www.geoboundaries.org/data/snapshots/{GB_HASH}/gbOpen/MEX/ADM2/geoBoundaries-MEX-ADM2_simplified.geojson"
AGEEML_URL = "https://www.inegi.org.mx/contenidos/app/ageeml/catun_municipio.zip"

ADM1_FILE = "geoBoundaries-MEX-ADM1_simplified.geojson"
ADM2_FILE = "geoBoundaries-MEX-ADM2_simplified.geojson"
AGEEML_FILE = "catun_municipio.zip"

# Official INEGI 2-digit CVE_ENT → (standard Mexican state abbreviation, clean Spanish/English display name, ISO code)
STATES_META = {
    "01": ("AGS", "Aguascalientes", "MX-AGU"),
    "02": ("BC", "Baja California", "MX-BCN"),
    "03": ("BCS", "Baja California Sur", "MX-BCS"),
    "04": ("CAM", "Campeche", "MX-CAM"),
    "05": ("COAH", "Coahuila", "MX-COA"),
    "06": ("COL", "Colima", "MX-COL"),
    "07": ("CHIS", "Chiapas", "MX-CHP"),
    "08": ("CHIH", "Chihuahua", "MX-CHH"),
    "09": ("CDMX", "Ciudad de México", "MX-CMX"),
    "10": ("DGO", "Durango", "MX-DUR"),
    "11": ("GTO", "Guanajuato", "MX-GUA"),
    "12": ("GRO", "Guerrero", "MX-GRO"),
    "13": ("HGO", "Hidalgo", "MX-HID"),
    "14": ("JAL", "Jalisco", "MX-JAL"),
    "15": ("MEX", "Estado de México", "MX-MEX"),
    "16": ("MICH", "Michoacán", "MX-MIC"),
    "17": ("MOR", "Morelos", "MX-MOR"),
    "18": ("NAY", "Nayarit", "MX-NAY"),
    "19": ("NL", "Nuevo León", "MX-NLE"),
    "20": ("OAX", "Oaxaca", "MX-OAX"),
    "21": ("PUE", "Puebla", "MX-PUE"),
    "22": ("QRO", "Querétaro", "MX-QUE"),
    "23": ("QROO", "Quintana Roo", "MX-ROO"),
    "24": ("SLP", "San Luis Potosí", "MX-SLP"),
    "25": ("SIN", "Sinaloa", "MX-SIN"),
    "26": ("SON", "Sonora", "MX-SON"),
    "27": ("TAB", "Tabasco", "MX-TAB"),
    "28": ("TAM", "Tamaulipas", "MX-TAM"),
    "29": ("TLAX", "Tlaxcala", "MX-TLA"),
    "30": ("VER", "Veracruz", "MX-VER"),
    "31": ("YUC", "Yucatán", "MX-YUC"),
    "32": ("ZAC", "Zacatecas", "MX-ZAC"),
}
ISO_TO_ENT = {iso: ent for ent, (_, _, iso) in STATES_META.items()} | {
    "MX-DIF": "09",  # geoBoundaries uses legacy ISO code MX-DIF ("Distrito Federal") for Ciudad de México
    "MX-DF": "09",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"\b(de|del|la|las|los|el|y|dto|distrito)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _poly_area_and_center(albers: Albers, rings: list[list[tuple[float, float]]]) -> tuple[float, float, float]:
    """Return (land_area_km2, rep_lon, rep_lat) using projected rings."""
    total_area = 0.0
    best_ring = None
    best_abs = -1.0
    for r in rings:
        if len(r) < 3:
            continue
        proj_r = [albers(lon, lat) for lon, lat in r]
        a = abs(ring_area_km2(proj_r))
        total_area += a
        if a > best_abs:
            best_abs = a
            best_ring = r
    if not best_ring:
        return 0.0, -102.0, 24.0
    lons = [p[0] for p in best_ring]
    lats = [p[1] for p in best_ring]
    cx = sum(lons) / len(lons)
    cy = sum(lats) / len(lats)
    return round(max(total_area, 0.1), 2), round(cx, 5), round(cy, 5)


class InegiBoundaries(Source):
    info = SourceInfo(
        id="inegi_boundaries",
        title="Marco Geoestadístico / geoBoundaries Mexico (ADM1 States & ADM2 Municipalities)",
        publisher="INEGI (AGEEML) & geoBoundaries (William & Mary GeoLab)",
        homepage="https://www.inegi.org.mx/temas/mg/",
        license="Libre Uso MX (INEGI) & CC BY 4.0 (geoBoundaries)",
        description="Outlines of Mexico's 32 Entidades Federativas and ~2,460+ Municipios matched to official "
        "5-digit INEGI CVEGEO codes, with equal-area land areas (km²) and representative points.",
        used_for=["Map: land vs. water", "32 State borders", "Municipal lookup for lenses & metros"],
    )

    def fetch(self, force=False):
        self.download(ADM1_URL, ADM1_FILE, force=force)
        self.download(ADM2_URL, ADM2_FILE, force=force)
        self.download(AGEEML_URL, AGEEML_FILE, force=force, expect_binary=True)

    def _read_ageeml(self) -> dict[str, list[dict]]:
        by_state: dict[str, list[dict]] = defaultdict(list)
        with zipfile.ZipFile(self.raw_dir / AGEEML_FILE) as z:
            utf8_csvs = [n for n in z.namelist() if n.endswith("_utf8.csv")]
            target = utf8_csvs[0] if utf8_csvs else next(n for n in z.namelist() if n.endswith(".csv"))
            enc = "utf-8-sig" if "utf8" in target else "latin-1"
            raw = z.read(target).decode(enc, errors="replace")
            for row in csv.DictReader(io.StringIO(raw)):
                geoid = (row.get("CVEGEO") or "").strip().strip('"')
                ent = (row.get("CVE_ENT") or "").strip().strip('"')
                name = (row.get("NOM_MUN") or "").strip().strip('"')
                if len(geoid) == 5 and ent in STATES_META and name:
                    pob_raw = (row.get("POB_TOTAL") or "").strip().strip('"')
                    pob = int(pob_raw) if pob_raw.isdigit() else 0
                    by_state[ent].append({"geoid": geoid, "state_fips": ent, "name": name, "norm": _norm(name), "pop": pob})
        return by_state

    def process(self):
        albers = Albers()
        ageeml = self._read_ageeml()

        # 1. States (ADM1)
        by_ent_state: dict[str, dict] = {}
        state_shapes = []
        state_centers = []
        for f in load_geojson(self.raw_dir / ADM1_FILE):
            p = f["properties"]
            iso = (p.get("shapeISO") or "").strip().upper()
            raw_sn = (p.get("shapeName") or "").strip().lower()
            sn = _norm(raw_sn)
            # Note: geoBoundaries erroneously tags 'Distrito Federal' with shapeISO 'MX-MEX', so check name first!
            if "distrito federal" in raw_sn or ("ciudad" in raw_sn and "mexico" in raw_sn) or sn == "federal":
                ent = "09"
            else:
                ent = ISO_TO_ENT.get(iso)
            if not ent:
                for k, (_, nm, _) in STATES_META.items():
                    if _norm(nm) == sn:
                        ent = k
                        break
            if not ent:
                continue
            abbr, name, _ = STATES_META[ent]
            rings = geojson_rings(f["geometry"])
            area, lon, lat = _poly_area_and_center(albers, rings)
            if ent in by_ent_state:
                by_ent_state[ent]["rings"].extend(rings)
                by_ent_state[ent]["aland_km2"] = round(by_ent_state[ent]["aland_km2"] + area, 2)
            else:
                by_ent_state[ent] = {"fips": ent, "abbr": abbr, "name": name, "rings": rings, "aland_km2": area, "lon": lon, "lat": lat}

        states = [by_ent_state[k] for k in sorted(by_ent_state)]
        for s in states:
            proj_rings = [[albers(lon, lat) for lon, lat in r] for r in s["rings"]]
            state_shapes.append(Shape(proj_rings))
            state_centers.append(albers(s["lon"], s["lat"]))
        # Put smaller states first in lookup order so enclaves (CDMX inside MEX, TLAX inside PUE/MEX/HGO) win ties
        state_order = sorted(range(len(states)), key=lambda k: states[k]["aland_km2"])
        ordered_idx = ShapeIndex([state_shapes[k] for k in state_order], cell_km=80.0)

        # 2. Municipalities (ADM2) matched to official 5-digit INEGI CVEGEO
        adm2_features = load_geojson(self.raw_dir / ADM2_FILE)
        by_ent_polys: dict[str, list[dict]] = defaultdict(list)
        for f in adm2_features:
            rings = geojson_rings(f["geometry"])
            if not rings:
                continue
            area, lon, lat = _poly_area_and_center(albers, rings)
            px, py = albers(lon, lat)
            oi = ordered_idx.locate(px, py)
            si = state_order[oi] if oi >= 0 else -1
            if si < 0:
                # Coastal island or border simplification: pick state with nearest polygon vertex / center
                si = min(range(len(states)), key=lambda k: min(
                    math.hypot(px - vx, py - vy)
                    for r in state_shapes[k].rings[::max(1, len(state_shapes[k].rings) // 5)]
                    for vx, vy in r[::max(1, len(r) // 40)]
                ))
            ent = states[si]["fips"]
            sname = (f["properties"].get("shapeName") or "").strip()
            by_ent_polys[ent].append({
                "shape_name": sname,
                "norm": _norm(sname),
                "rings": rings,
                "aland_km2": area,
                "lon": lon,
                "lat": lat,
            })

        counties = []
        gaz_counties = {}
        matched_total = 0
        merged_extra = 0

        for ent in sorted(STATES_META):
            catalog = ageeml.get(ent, [])
            polys = by_ent_polys.get(ent, [])
            used_geoids: set[str] = set()
            assigned: dict[str, dict] = {}

            # Pass 1: exact normalized name match
            by_norm = defaultdict(list)
            for c in catalog:
                by_norm[c["norm"]].append(c)

            unmatched_polys = []
            for poly in polys:
                cands = [c for c in by_norm.get(poly["norm"], []) if c["geoid"] not in used_geoids]
                if len(cands) == 1:
                    g = cands[0]["geoid"]
                    used_geoids.add(g)
                    assigned[g] = {**poly, "geoid": g, "name": cands[0]["name"], "state_fips": ent}
                    matched_total += 1
                else:
                    unmatched_polys.append(poly)

            # Pass 2: prefix / substring / token-jaccard match against remaining catalog entries in the same state
            still_unmatched = []
            for poly in unmatched_polys:
                rem = [c for c in catalog if c["geoid"] not in used_geoids]
                if not rem:
                    still_unmatched.append(poly)
                    continue
                pn = poly["norm"]
                ptoks = set(pn.split())

                def score(c):
                    cn = c["norm"]
                    ctoks = set(cn.split())
                    exact_prefix = (cn.startswith(pn + " ") or pn.startswith(cn + " ")) and len(min(pn, cn)) >= 4
                    inter = len(ptoks & ctoks) / max(1, len(ptoks | ctoks))
                    return (exact_prefix, inter, -abs(len(cn) - len(pn)))

                best = max(rem, key=score)
                sc = score(best)
                if sc[0] or sc[1] >= 0.45:
                    g = best["geoid"]
                    used_geoids.add(g)
                    assigned[g] = {**poly, "geoid": g, "name": best["name"], "state_fips": ent}
                    matched_total += 1
                else:
                    still_unmatched.append(poly)

            # Pass 3: pair remaining polygons in the state with remaining catalog entries (if counts align or duplicate polygons of an island municipality)
            for poly in still_unmatched:
                rem = [c for c in catalog if c["geoid"] not in used_geoids]
                # Check if this polygon has the exact same name as an already-matched municipality (e.g. island part)
                same = [c for c in by_norm.get(poly["norm"], []) if c["geoid"] in assigned]
                if same:
                    g = same[0]["geoid"]
                    assigned[g]["rings"].extend(poly["rings"])
                    assigned[g]["aland_km2"] = round(assigned[g]["aland_km2"] + poly["aland_km2"], 2)
                    merged_extra += 1
                elif rem:
                    best = rem[0]
                    g = best["geoid"]
                    used_geoids.add(g)
                    assigned[g] = {**poly, "geoid": g, "name": best["name"], "state_fips": ent}

            for g, rec in sorted(assigned.items()):
                counties.append({
                    "geoid": g,
                    "name": rec["name"],
                    "state_fips": ent,
                    "rings": rec["rings"],
                })
                gaz_counties[g] = {
                    "name": rec["name"],
                    "usps": STATES_META[ent][0],
                    "aland_km2": rec["aland_km2"],
                    "lon": rec["lon"],
                    "lat": rec["lat"],
                }

        counties.sort(key=lambda c: c["geoid"])
        print(f"    {len(states)} states, {len(counties)} municipalities matched ({matched_total} by name, {merged_extra} island/multipart merged)")
        return {
            "vintage": "INEGI AGEEML 2026 & geoBoundaries MEX ADM1/ADM2",
            "_files": [ADM1_FILE, ADM2_FILE, AGEEML_FILE],
            "states": states,
            "counties": counties,
            "gazetteer": gaz_counties,
        }
