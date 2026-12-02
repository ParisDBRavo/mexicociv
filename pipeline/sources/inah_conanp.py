"""INAH Archaeological Zones & Museums (with official visitor counts), CONANP Protected Areas & ANUIES Universities."""

from __future__ import annotations

import csv
import json
import urllib.parse
from collections import defaultdict

from ..core.geo import geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

INAH_BASE = "https://datos.inah.gob.mx/sites/default/files/conjuntos/datos"
IDEFOR_ANP = (
    "https://idefor.cnf.gob.mx/geoserver/ows?service=WFS&version=1.0.0&request=GetFeature"
    "&typeName=geonode:_225_anp_wgs84_08012024&outputFormat=application/json"
)
ANUIES_URL = (
    "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"
    "cube=anuies_enrollment&drilldowns=Institution,Municipality,Academic+Degree,Year&measures=Students"
)
# Wikidata CC0 coordinates for Mexican archaeological sites (Q839954) & museums (Q33506)
SPARQL_ARCH = """
SELECT ?itemLabel ?lat ?lon ?stateLabel WHERE {
  ?item wdt:P17 wd:Q96; wdt:P625 ?coord.
  { ?item wdt:P31/wdt:P279* wd:Q839954. } UNION { ?item wdt:P31/wdt:P279* wd:Q33506; wdt:P137 wd:Q1520902. }
  OPTIONAL { ?item wdt:P131 ?state. }
  BIND(geof:latitude(?coord) AS ?lat)
  BIND(geof:longitude(?coord) AS ?lon)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "es,en". }
}
"""
WIKIDATA_URL = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(SPARQL_ARCH)

FILES = {
    "INAH_zonas_arqueologicas.csv": f"{INAH_BASE}/INAH_zonas_arqueologicas.csv",
    "INAH_visitantes_zonas_general.csv": f"{INAH_BASE}/INAH_visitantes_zonas_general.csv",
    "INAH_museos.csv": f"{INAH_BASE}/INAH_museos.csv",
    "INAH_visitantes_museos_general.csv": f"{INAH_BASE}/INAH_visitantes_museos_general.csv",
    "conanp_anp_2024.geojson": IDEFOR_ANP,
    "anuies_universities.json": ANUIES_URL,
    "wikidata_inah_coords.json": WIKIDATA_URL,
}

MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _geoid(mun_id) -> str | None:
    if mun_id is None:
        return None
    s = str(int(mun_id)).zfill(5)
    return s if len(s) == 5 and "01" <= s[:2] <= "32" else None


def _sum_year_visits(path) -> tuple[int, dict[str, dict]]:
    """Return (latest_complete_year, {clave_siinah: {name, state, visits, nac, ext}}) from an INAH CSV."""
    by_year_complete: dict[int, list[dict]] = defaultdict(list)
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            yr_s = (r.get("anio") or "").strip()
            if not yr_s.isdigit():
                continue
            yr = int(yr_s)
            has_dec = bool((r.get("diciembre_nac") or "").strip() or (r.get("diciembre_ext") or "").strip())
            by_year_complete[yr].append((has_dec, r))

    complete_years = [y for y, rows in by_year_complete.items() if sum(1 for hd, _ in rows if hd) >= len(rows) * 0.5]
    target_year = max(complete_years) if complete_years else max(by_year_complete, default=2025)

    sites: dict[str, dict] = {}
    for _, r in by_year_complete.get(target_year, []):
        code = (r.get("clave_siinah") or "").strip() or (r.get("recinto") or "").strip()
        nac = sum(int(float(r.get(f"{m}_nac") or 0)) for m in MONTHS if (r.get(f"{m}_nac") or "").strip().replace(".", "").isdigit())
        ext = sum(int(float(r.get(f"{m}_ext") or 0)) for m in MONTHS if (r.get(f"{m}_ext") or "").strip().replace(".", "").isdigit())
        tot = nac + ext
        prev = sites.get(code)
        if not prev or tot > prev["visits"]:
            sites[code] = {
                "code": code,
                "name": (r.get("recinto") or "").strip(),
                "state_name": (r.get("estado") or "").strip(),
                "visits": tot,
                "visits_nac": nac,
                "visits_ext": ext,
                "year": target_year,
            }
    return target_year, sites


class InahConanp(Source):
    info = SourceInfo(
        id="inah_conanp",
        title="INAH Archaeological & Museum Visitor Statistics, CONANP Federal Protected Areas & ANUIES Universities",
        publisher="INAH / CONANP (via IDEFOR) / ANUIES (via DataMéxico) / Wikidata CC0",
        homepage="https://datos.inah.gob.mx/",
        license="Libre Uso MX (INAH, CONANP, ANUIES) & CC0 (Wikidata coordinates)",
        description="Official annual visitor counts to Mexico's open archaeological zones and national/regional museums "
        "from INAH, boundaries and management categories of 232 federal Áreas Naturales Protegidas from CONANP, and "
        "higher-education & graduate research enrollment by institution and municipality from ANUIES.",
        used_for=[
            "Archaeological, Natural Park & Research University Wonders",
            "Protected natural land polygons on the map",
            "College-town badges in Districts",
        ],
    )

    def fetch(self, force=False):
        for fname, url in FILES.items():
            self.download(url, fname, force=force)

    def process(self):
        z_year, zonas_vis = _sum_year_visits(self.raw_dir / "INAH_visitantes_zonas_general.csv")
        m_year, museos_vis = _sum_year_visits(self.raw_dir / "INAH_visitantes_museos_general.csv")

        # Wikidata coordinates index
        wd_raw = json.loads((self.raw_dir / "wikidata_inah_coords.json").read_text(encoding="utf-8"))
        wd_coords = []
        seen_wd = set()
        for b in wd_raw.get("results", {}).get("bindings", []):
            lbl = b.get("itemLabel", {}).get("value", "").strip()
            try:
                lat = round(float(b["lat"]["value"]), 5)
                lon = round(float(b["lon"]["value"]), 5)
            except (KeyError, ValueError):
                continue
            if lbl and (lbl.lower(), round(lat, 2), round(lon, 2)) not in seen_wd:
                seen_wd.add((lbl.lower(), round(lat, 2), round(lon, 2)))
                wd_coords.append({"name": lbl, "lat": lat, "lon": lon, "place": b.get("stateLabel", {}).get("value", "")})

        # CONANP Protected Areas (polygons + area_km2 + category)
        anps = []
        for f in load_geojson(self.raw_dir / "conanp_anp_2024.geojson"):
            p = f["properties"]
            rings = geojson_rings(f["geometry"])
            if not rings:
                continue
            sup_ha = float(p.get("SUPERFICIE") or p.get("S_TERRES") or 0.0)
            lons = [pt[0] for r in rings[:3] for pt in r]
            lats = [pt[1] for r in rings[:3] for pt in r]
            if not lons:
                continue
            anps.append({
                "name": (p.get("NOMBRE") or "").strip(),
                "cat": (p.get("CAT_MANEJO") or "").strip(),
                "states_text": (p.get("ESTADOS") or "").strip(),
                "area_km2": round(sup_ha / 100.0, 1),
                "terrestrial_km2": round(float(p.get("S_TERRES") or 0.0) / 100.0, 1),
                "lon": round(sum(lons) / len(lons), 4),
                "lat": round(sum(lats) / len(lats), 4),
                "decreed": (p.get("PRIM_DEC") or "")[:10],
                "rings": [r[::max(1, len(r) // 80)] for r in rings if len(r) >= 4],  # keep interim compact
            })

        # ANUIES Universities (latest year)
        an_rows = json.loads((self.raw_dir / "anuies_universities.json").read_text(encoding="utf-8")).get("data", [])
        an_year = max((int(r["Year"]) for r in an_rows if r.get("Year")), default=2022)
        inst_by_id: dict[str, dict] = {}
        for r in an_rows:
            if r.get("Year") != an_year:
                continue
            iid = str(r.get("Institution ID") or "")
            iname = (r.get("Institution") or "").strip()
            g = _geoid(r.get("Municipality ID"))
            deg = r.get("Academic Degree ID")
            stu = int(r.get("Students") or 0)
            if not iid or not iname or stu <= 0:
                continue
            rec = inst_by_id.setdefault(iid, {
                "id": iid, "name": iname, "total": 0, "grad": 0, "phd": 0, "mun_students": defaultdict(int)
            })
            rec["total"] += stu
            if deg in (12, 13, 14):  # Specialty, Master's, PhD
                rec["grad"] += stu
            if deg == 14:
                rec["phd"] += stu
            if g:
                rec["mun_students"][g] += stu

        universities = []
        for rec in inst_by_id.values():
            muns = rec.pop("mun_students")
            lead_mun = max(muns, key=muns.get) if muns else None
            universities.append({**rec, "geoid": lead_mun, "mun_breakdown": dict(muns)})
        universities.sort(key=lambda u: (-u["grad"], -u["total"]))

        print(
            f"    INAH {z_year}: {len(zonas_vis)} arch zones, {len(museos_vis)} museums; "
            f"CONANP: {len(anps)} ANPs; ANUIES {an_year}: {len(universities)} universities"
        )
        return {
            "vintage": f"INAH {z_year}, CONANP 2024 & ANUIES {an_year}",
            "inah_year": z_year,
            "museos_year": m_year,
            "anuies_year": an_year,
            "_files": sorted(FILES.keys()),
            "zonas_visits": list(zonas_vis.values()),
            "museos_visits": list(museos_vis.values()),
            "wikidata_coords": wd_coords,
            "anps": anps,
            "universities": universities,
        }
