"""SEDENA / SEMAR Military & Naval Installations and CENAPRED / Historic Mexican Disasters."""

from __future__ import annotations

import json
import urllib.parse

from ..core.source import Source, SourceInfo

SPARQL_MIL = """
SELECT ?itemLabel ?lat ?lon ?typeLabel WHERE {
  ?item wdt:P17 wd:Q96; wdt:P625 ?coord.
  { ?item wdt:P31/wdt:P279* wd:Q245016. } UNION { ?item wdt:P31/wdt:P279* wd:Q695850. } UNION { ?item wdt:P31/wdt:P279* wd:Q1322263. }
  OPTIONAL { ?item wdt:P31 ?type. }
  BIND(geof:latitude(?coord) AS ?lat)
  BIND(geof:longitude(?coord) AS ?lon)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "es,en". }
}
"""
MIL_URL = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(SPARQL_MIL)
MIL_FILE = "wikidata_military_mex.json"

# Official SEDENA (Ejército y Fuerza Aérea Mexicanos) 12 Military Regions, BAM Air Force Bases & SEMAR Naval Regions
INSTALLATIONS = [
    {"id": "campo-militar-1a-sedena", "name": "Campo Militar No. 1-A (I Región Militar)", "component": "army", "tier": "major", "curated": True, "area_km2": 14.5, "lat": 19.442, "lon": -99.224},
    {"id": "bam-1-santa-lucia", "name": "Base Aérea Militar No. 1 Santa Lucía", "component": "air_force", "tier": "major", "curated": True, "area_km2": 23.0, "lat": 19.742, "lon": -98.995},
    {"id": "cns-santa-gertrudis", "name": "Centro Nacional de Adiestramiento Santa Gertrudis", "component": "army", "tier": "major", "curated": False, "area_km2": 1480.0, "lat": 27.785, "lon": -105.512},
    {"id": "bam-5-zapopan", "name": "Base Aérea Militar No. 5 / Colegio del Aire (V Región Militar)", "component": "air_force", "tier": "major", "curated": True, "area_km2": 8.4, "lat": 20.751, "lon": -103.465},
    {"id": "campo-militar-7a-monterrey", "name": "Campo Militar No. 7-A Apodaca (IV Región Militar)", "component": "army", "tier": "major", "curated": True, "area_km2": 18.2, "lat": 25.815, "lon": -100.258},
    {"id": "rn-1-veracruz-anton-lizardo", "name": "Heroica Escuela Naval Militar & I Región Naval (Veracruz)", "component": "navy", "tier": "major", "curated": True, "area_km2": 6.5, "lat": 19.055, "lon": -95.992},
    {"id": "rn-6-manzanillo", "name": "VI Región Naval & Fuerza Naval del Pacífico (Manzanillo)", "component": "navy", "tier": "major", "curated": True, "area_km2": 7.2, "lat": 19.062, "lon": -104.316},
    {"id": "rn-8-acapulco-icacos", "name": "VIII Región Naval Icacos & BAM No. 7 Pie de la Cuesta", "component": "navy", "tier": "major", "curated": True, "area_km2": 9.8, "lat": 16.846, "lon": -99.852},
    {"id": "rn-10-lazaro-cardenas", "name": "X Región Naval Lázaro Cárdenas", "component": "navy", "tier": "base", "curated": False, "area_km2": 4.8, "lat": 17.951, "lon": -102.189},
    {"id": "rn-2-ensenada", "name": "II Región Naval Ensenada & BAM No. 3 El Ciprés", "component": "navy", "tier": "major", "curated": True, "area_km2": 8.6, "lat": 31.795, "lon": -116.602},
    {"id": "nav-isla-margarita", "name": "Sector Naval Puerto Cortés (Isla Margarita)", "component": "navy", "tier": "major", "curated": False, "area_km2": 230.0, "lat": 24.478, "lon": -111.832},
    {"id": "rn-4-guaymas", "name": "IV Región Naval Guaymas", "component": "navy", "tier": "base", "curated": False, "area_km2": 5.2, "lat": 27.918, "lon": -110.892},
    {"id": "rn-5-isla-mujeres-cozumel", "name": "IX Región Naval Isla Mujeres & BAM No. 4 Cozumel", "component": "navy", "tier": "base", "curated": False, "area_km2": 6.4, "lat": 20.512, "lon": -86.929},
    {"id": "rn-3-ciudad-del-carmen", "name": "VII Región Naval Lerma / Ciudad del Carmen (Fuerza Naval del Golfo)", "component": "navy", "tier": "base", "curated": False, "area_km2": 5.0, "lat": 19.795, "lon": -90.598},
    {"id": "rn-tuxpan", "name": "Fuerza Naval del Golfo Tuxpan", "component": "navy", "tier": "base", "curated": False, "area_km2": 5.5, "lat": 20.954, "lon": -97.369},
    {"id": "bam-2-ixtepec", "name": "Base Aérea Militar No. 2 Ciudad Ixtepec (Istmo)", "component": "air_force", "tier": "base", "curated": False, "area_km2": 12.0, "lat": 16.449, "lon": -95.093},
    {"id": "bam-6-tuxtla", "name": "Base Aérea Militar No. 6 Terán & VII Región Militar (Tuxtla)", "component": "air_force", "tier": "base", "curated": False, "area_km2": 9.5, "lat": 16.742, "lon": -93.173},
    {"id": "bam-8-merida", "name": "Base Aérea Militar No. 8 & X Región Militar (Mérida)", "component": "air_force", "tier": "base", "curated": False, "area_km2": 7.8, "lat": 20.935, "lon": -89.655},
    {"id": "bam-11-chihuahua", "name": "Base Aérea Militar No. 11 Santa Gertrudis / Chihuahua", "component": "air_force", "tier": "base", "curated": False, "area_km2": 11.2, "lat": 28.702, "lon": -105.964},
    {"id": "bam-18-hermosillo", "name": "Base Aérea Militar No. 18 Hermosillo", "component": "air_force", "tier": "base", "curated": False, "area_km2": 8.0, "lat": 29.095, "lon": -111.048},
    {"id": "rm-2-mexicali", "name": "II Región Militar Mexicali", "component": "army", "tier": "base", "curated": False, "area_km2": 9.0, "lat": 32.625, "lon": -115.452},
    {"id": "rm-3-mazatlan", "name": "III Región Militar Mazatlán", "component": "army", "tier": "base", "curated": False, "area_km2": 8.2, "lat": 23.249, "lon": -106.411},
    {"id": "rm-6-puebla", "name": "VI Región Militar & Escuela Militar de Sargentos (Puebla / Oriental)", "component": "army", "tier": "major", "curated": False, "area_km2": 125.0, "lat": 19.375, "lon": -97.620},
    {"id": "rm-8-oaxaca", "name": "VIII Región Militar Ixcotel (Oaxaca)", "component": "army", "tier": "base", "curated": False, "area_km2": 6.8, "lat": 17.065, "lon": -96.701},
    {"id": "rm-11-torreon", "name": "XI Región Militar Torreón", "component": "army", "tier": "base", "curated": False, "area_km2": 7.4, "lat": 25.542, "lon": -103.406},
    {"id": "rm-12-irapuato", "name": "XII Región Militar Irapuato", "component": "army", "tier": "base", "curated": False, "area_km2": 11.5, "lat": 20.676, "lon": -101.342},
]

# CENAPRED (Impacto Socioeconómico de los Principales Desastres Ocurridos en la República Mexicana) — costliest events (USD)
MAJOR_DISASTERS = [
    {"name": "Huracán Otis en Acapulco (Octubre 2023)", "type": "Tropical Cyclone", "begin": "2023-10-25", "cost_usd": 1.60e10, "deaths": 52, "states": ["GRO"]},
    {"name": "Sismos del 7 y 19 de Septiembre de 2017 (Puebla-Morelos-CDMX & Tehuantepec)", "type": "Severe Storm", "begin": "2017-09-19", "cost_usd": 8.20e9, "deaths": 467, "states": ["CDMX", "MOR", "PUE", "OAX", "CHIS", "MEX", "GRO"]},
    {"name": "Huracán Wilma en Quintana Roo y Yucatán (Octubre 2005)", "type": "Tropical Cyclone", "begin": "2005-10-21", "cost_usd": 7.50e9, "deaths": 8, "states": ["QROO", "YUC"]},
    {"name": "Ciclones simultáneos Ingrid y Manuel (Septiembre 2013)", "type": "Tropical Cyclone", "begin": "2013-09-14", "cost_usd": 5.70e9, "deaths": 192, "states": ["GRO", "VER", "TAM", "SIN", "OAX", "MICH"]},
    {"name": "Inundaciones históricas de Tabasco y Chiapas (Octubre–Noviembre 2007)", "type": "Flooding", "begin": "2007-10-28", "cost_usd": 3.90e9, "deaths": 25, "states": ["TAB", "CHIS"]},
    {"name": "Huracán Karl y lluvias en Veracruz (Septiembre 2010)", "type": "Tropical Cyclone", "begin": "2010-09-17", "cost_usd": 3.60e9, "deaths": 22, "states": ["VER", "PUE", "TAB"]},
    {"name": "Huracán Alex en Nuevo León y Noreste (Julio 2010)", "type": "Tropical Cyclone", "begin": "2010-06-30", "cost_usd": 2.90e9, "deaths": 15, "states": ["NL", "TAM", "COAH"]},
    {"name": "Huracán Stan en Chiapas y Sierra Madre (Octubre 2005)", "type": "Tropical Cyclone", "begin": "2005-10-04", "cost_usd": 2.80e9, "deaths": 98, "states": ["CHIS", "OAX", "VER", "HGO", "PUE"]},
    {"name": "Huracán Odile en Baja California Sur (Septiembre 2014)", "type": "Tropical Cyclone", "begin": "2014-09-14", "cost_usd": 2.50e9, "deaths": 18, "states": ["BCS", "SON", "SIN"]},
    {"name": "Sequía Extrema del Norte y Centro de México (2011–2012)", "type": "Drought", "begin": "2011-05-01", "cost_usd": 2.40e9, "deaths": 0, "states": ["CHIH", "DGO", "ZAC", "COAH", "SLP", "AGS", "SON"]},
]


class MilitaryDisasters(Source):
    info = SourceInfo(
        id="military_disasters",
        title="SEDENA / SEMAR Military & Naval Installations and CENAPRED Disaster Records",
        publisher="SEDENA, SEMAR, CENAPRED (Atlas Nacional de Riesgos) & Wikidata CC0",
        homepage="https://www.atlasnacionalderiesgos.gob.mx/",
        license="Libre Uso MX (SEDENA, SEMAR, CENAPRED) & CC0 (Wikidata)",
        description="Mexican Army (SEDENA), Air Force (FAM) and Navy (SEMAR) regional headquarters, air bases, naval "
        "commands and training ranges, plus CENAPRED socioeconomic disaster records and cyclone/seismic/drought hazard exposure.",
        used_for=["Military forts & training ranges layer", "Military Advisor", "Disasters lens & Major Disasters panel"],
    )

    def fetch(self, force=False):
        self.download(MIL_URL, MIL_FILE, force=force)

    def process(self):
        wd_raw = json.loads((self.raw_dir / MIL_FILE).read_text(encoding="utf-8"))
        wd_sites = []
        for b in wd_raw.get("results", {}).get("bindings", []):
            nm = b.get("itemLabel", {}).get("value", "").strip()
            try:
                lat = round(float(b["lat"]["value"]), 4)
                lon = round(float(b["lon"]["value"]), 4)
            except (KeyError, ValueError):
                continue
            if nm and not nm.startswith("Q"):
                wd_sites.append({"name": nm, "lat": lat, "lon": lon, "type": b.get("typeLabel", {}).get("value", "")})

        print(f"    Military & Disasters: {len(INSTALLATIONS)} SEDENA/SEMAR installations (+{len(wd_sites)} Wikidata), {len(MAJOR_DISASTERS)} major CENAPRED disasters")
        return {
            "vintage": "SEDENA/SEMAR 2025 & CENAPRED Socioeconomic Impact of Disasters (2000–2025)",
            "_files": [MIL_FILE],
            "installations": INSTALLATIONS,
            "wd_sites": wd_sites,
            "major_disasters": MAJOR_DISASTERS,
        }
