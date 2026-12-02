"""CONAGUA Official Hydrological Basin Water Availability & Water Stress (DOF / IDEFOR WFS)."""

from __future__ import annotations

import math

from ..core.geo import Albers, geojson_rings, load_geojson, ring_area_km2
from ..core.source import Source, SourceInfo

URL = (
    "https://idefor.cnf.gob.mx/geoserver/ows?service=WFS&version=1.0.0&request=GetFeature"
    "&typeName=geonode:cuencas_disp2020_ll&outputFormat=application/json"
)
FILE = "cuencas_disp2020_ll.geojson"


def compute_basin_stress(vol_disp_hm3: float, area_km2: float, clasif: str) -> float:
    """Convert CONAGUA's DOF uncommitted water availability (`vol_disp` in hm³/yr = million m³/yr)
    into a 0..100 Hydrological Water Stress Index:
    - Basins in official Deficit (`vol_disp <= 0` or 'déficit'/'sin disponibilidad'): 70..100 depending on deficit depth (mm/yr).
    - Positive availability: mapped smoothly from uncommitted runoff depth `mm_yr = vol_disp * 1000 / area_km2`:
      < 5 mm/yr → 55..70 (high stress), 5..50 mm/yr → 30..55 (moderate), 50..300 mm/yr → 12..30, > 300 mm/yr → 2..12 (abundant).
    """
    a = max(area_km2, 10.0)
    depth_mm = (vol_disp_hm3 * 1000.0) / a
    is_deficit = vol_disp_hm3 <= 0 or "deficit" in clasif.lower() or "déficit" in clasif.lower() or "sin " in clasif.lower()
    if is_deficit:
        def_mm = abs(min(0.0, depth_mm))
        return round(min(100.0, 70.0 + 30.0 * (1.0 - math.exp(-def_mm / 35.0))), 1)
    # Smooth decay from 68 at 0 mm/yr toward 4 in wet tropical basins (Grijalva-Usumacinta > 600 mm/yr)
    score = 4.0 + 64.0 / (1.0 + (depth_mm / 28.0) ** 0.72)
    return round(max(2.0, min(69.5, score)), 1)


class ConaguaWater(Source):
    info = SourceInfo(
        id="conagua_water",
        title="CONAGUA Disponibilidad Media Anual de Agua en Cuencas Hidrológicas (DOF)",
        publisher="Comisión Nacional del Agua (CONAGUA) / Diario Oficial de la Federación (via IDEFOR)",
        homepage="https://sinav30.conagua.gob.mx:8080/",
        license="Libre Uso MX (CONAGUA / Gobierno de México)",
        description="Official boundaries, Administrative Hydrological Regions (13 RHA), classification (surplus vs. "
        "deficit/over-allocated) and uncommitted annual water volume (hm³/yr) for Mexico's 757 hydrological basins "
        "(NOM-011-CONAGUA), transformed into a 0–100 Hydrological Water Stress index.",
        used_for=["Water Stress lens (hydrological basin deficit & pressure)", "Explorer municipal water-stress column"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        albers = Albers()
        basins = []
        deficit_n = 0
        for f in load_geojson(self.raw_dir / FILE):
            p = f["properties"]
            rings = geojson_rings(f["geometry"])
            if not rings:
                continue
            area_m2 = float(p.get("Shape_area") or 0.0)
            if area_m2 > 0:
                area_km2 = area_m2 / 1e6
            else:
                area_km2 = sum(abs(ring_area_km2([albers(lon, lat) for lon, lat in r])) for r in rings if len(r) >= 3)
            vol = float(p.get("vol_disp") or 0.0)
            clasif = (p.get("clasif") or "").strip()
            stress = compute_basin_stress(vol, area_km2, clasif)
            if vol <= 0 or "deficit" in clasif.lower() or "déficit" in clasif.lower():
                deficit_n += 1
            basins.append({
                "id": p.get("id_cuenca"),
                "name": (p.get("nom_cuenca") or "").strip(),
                "rha_id": p.get("id_rha"),
                "rha_name": (p.get("nom_rha") or "").strip(),
                "clasif": clasif,
                "vol_disp_hm3": round(vol, 3),
                "area_km2": round(max(area_km2, 0.1), 1),
                "stress": stress,
                "rings": [r[::max(1, len(r) // 100)] for r in rings if len(r) >= 3],
            })
        print(f"    CONAGUA: {len(basins)} hydrological basins ({deficit_n} in deficit / zero spare availability)")
        return {
            "vintage": "CONAGUA Disponibilidad de Cuencas Hidrológicas (DOF 2020)",
            "_files": [FILE],
            "basins": basins,
        }
