"""INEGI Carta de Uso del Suelo y Vegetación Serie VII (via CONAFOR IDEFOR INFyS grid) + Natural Earth Urban Areas."""

from __future__ import annotations

import csv

from ..core.geo import bbox_intersects, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

INFYS_URL = (
    "https://idefor.cnf.gob.mx/geoserver/ows?service=WFS&version=1.0.0&request=GetFeature"
    "&typeName=geonode:infys_teoricas_cusv_svii_mgm_2023_wgs84"
    "&propertyName=CLAVE,DESCRIPCIO,StratoForm,CVE_ENT,CVE_MUN,X_WGS84,Y_WGS84&outputFormat=csv"
)
INFYS_FILE = "infys_cusv_svii_2023.csv"

NE_TAG = "v5.1.2"
URBAN_URL = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{NE_TAG}/geojson/ne_10m_urban_areas.geojson"
URBAN_FILE = f"{NE_TAG}/ne_10m_urban_areas.geojson"
BBOX = (-119.0, 14.0, -86.0, 33.0)


def classify_usv(clave: str, desc: str, strato: str) -> int:
    """Map INEGI Serie VII (CLAVE, DESCRIPCIO, StratoForm) to NLCD-compatible codes used by world.py:
    11 water, 12 ice/snow, 23 urban, 31 barren, 41 deciduous/tropical-dry forest, 42 evergreen conifer/rainforest,
    43 mixed pine-oak/cloud forest, 52 desert/scrub, 71 grassland, 81 pasture, 82 cropland, 90 woody wetland/mangrove,
    95 herbaceous wetland.
    """
    c = (clave or "").strip().upper()
    base = c.split("/")[-1]  # strip VSa/ or VSA/ secondary vegetation prefix
    d = (desc or "").upper()
    st = (strato or "").upper()

    if "CUERPOS DE AGUA" in st or base in ("H2O", "ACUI") or "AGUA" in d and "SIN" not in d:
        return 11
    if "NIEVE" in d or "GLACIAR" in d:
        return 12
    if base in ("ZU", "AH") or "URBANA" in d or "ASENTAMIENTO" in d:
        return 23
    if base in ("ADV", "DV") or "SIN VEGETACIÓN" in d or "SIN VEGETACION" in d or "DESPROVISTO" in d or "DUNA" in d:
        return 31
    if "MANGLAR" in st or base in ("VM", "VP", "VT", "VA") or "POPAL" in d or "TULAR" in d or "HUMEDAL" in d:
        return 90 if ("MANGLAR" in st or base == "VM") else 95
    # Agriculture vs Pasture vs Grassland inside AREAS NO FORESTALES
    if base.startswith(("TA", "TP", "TS", "RA", "RP", "RS", "HA")) or "AGRICULTURA" in d:
        return 82
    if base in ("PC", "PI") or "PASTIZAL CULTIVADO" in d or "PASTIZAL INDUCIDO" in d:
        return 81
    if base.startswith(("PN", "PH", "PY", "VW", "VS")) and "PASTIZAL" in d or "PASTIZAL" in d or "PRADERA" in d or "SABANA" in d:
        return 71
    # Arid & semiarid matorral / chaparral / mezquital
    if st in ("ZONAS ARIDAS", "ZONAS SEMIARIDAS") or base.startswith(("MD", "MS", "ME", "MC", "ML", "MK", "MZ", "CH")):
        return 52
    # Forests & Tropical Selvas
    if st == "CONIFERAS" or base in ("BP", "BA", "BJ", "BS", "BT", "BC"):
        return 42
    if st in ("CONIFERAS Y LATIFOLIADAS", "BOSQUE MESOFILO") or base in ("BPQ", "BQP", "BM"):
        return 43
    if st == "SELVAS ALTAS Y MEDIANAS":
        # Evergreen rainforests (SAP, SMQ, Crinifolia) -> 42 evergreen; subdeciduous (SMS) -> 43 mixed
        return 43 if ("SUBCADUCIFOLIA" in d or base == "SMS") else 42
    if st in ("LATIFOLIADAS", "SELVAS BAJAS") or base in ("BQ", "SBC", "SBE", "SBK", "SBS", "BG"):
        return 41
    if "FORESTAL" in st:
        return 43
    return 52


class InegiUsv(Source):
    info = SourceInfo(
        id="inegi_usv",
        title="Carta de Uso del Suelo y Vegetación Serie VII (INFyS 2023) & Natural Earth Urban Areas",
        publisher="INEGI / CONAFOR (Sistema Nacional de Información y Gestión Forestal - IDEFOR) & Natural Earth",
        homepage="https://idefor.cnf.gob.mx/",
        license="Libre Uso MX (INEGI / CONAFOR) & Public Domain (Natural Earth)",
        description="26,220 systematic sample plots of Mexico's National Forest and Soil Inventory (INFyS) tagged with "
        "INEGI's Land Use & Vegetation Series VII classes across all 32 states, paired with Natural Earth 1:10m urban "
        "footprints to classify every Mexican hex into forest, selva, desert scrub, grassland, pasture, cropland, "
        "mangrove/wetland, barren or urban land.",
        used_for=["Hex land cover (biomes)", "Forest / cropland / matorral / wetland / developed shares"],
    )

    def fetch(self, force=False):
        self.download(INFYS_URL, INFYS_FILE, force=force)
        self.download(URBAN_URL, URBAN_FILE, force=force)

    def process(self):
        pts = []
        with open(self.raw_dir / INFYS_FILE, newline="", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                try:
                    lon = float(r["X_WGS84"])
                    lat = float(r["Y_WGS84"])
                except (KeyError, ValueError, TypeError):
                    continue
                code = classify_usv(r.get("CLAVE", ""), r.get("DESCRIPCIO", ""), r.get("StratoForm", ""))
                pts.append([round(lon, 4), round(lat, 4), code])

        urban_rings = []
        for f in load_geojson(self.raw_dir / URBAN_FILE):
            for ring in geojson_rings(f["geometry"]):
                if bbox_intersects(ring, BBOX):
                    urban_rings.append(ring)

        print(f"    {len(pts)} INEGI Serie VII points, {len(urban_rings)} Natural Earth 1:10m urban polygons")
        return {
            "vintage": "INEGI Uso del Suelo y Vegetación Serie VII (CONAFOR INFyS 2023) & Natural Earth v5.1.2",
            "_files": [INFYS_FILE, URBAN_FILE],
            "points": pts,
            "urban_rings": urban_rings,
        }
