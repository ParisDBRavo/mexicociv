"""Mexican Power Plants (WRI Global Power Plant DB + CFE/CENACE major stations), SGM Mines & CNH Oil/Gas Basins."""

from __future__ import annotations

import csv
import json
import urllib.parse

from ..core.source import Source, SourceInfo

GPPD_URL = "https://raw.githubusercontent.com/wri/global-power-plant-database/master/output_database/global_power_plant_database.csv"
GPPD_FILE = "global_power_plant_database.csv"

SPARQL_MINES = """
SELECT ?itemLabel ?lat ?lon ?mineralLabel WHERE {
  ?item wdt:P17 wd:Q96; wdt:P625 ?coord; wdt:P31/wdt:P279* wd:Q820477.
  OPTIONAL { ?item wdt:P1056 ?mineral. }
  BIND(geof:latitude(?coord) AS ?lat)
  BIND(geof:longitude(?coord) AS ?lon)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "es,en". }
}
"""
MINES_URL = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(SPARQL_MINES)
MINES_FILE = "wikidata_mines_mex.json"

# Major active Mexican mining operations published in CAMIMEX / SGM Anuario Estadístico de la Minería Mexicana
# (ensuring Mexico's world-leading silver, copper, gold, iron, zinc, coal & lithium districts are all represented
# alongside Wikidata mines, with real headcount/scale estimates).
SGM_FLAGSHIP_MINES = [
    {"name": "Peñasquito", "commodity": "gold", "lat": 24.647, "lon": -101.693, "employees": 2800, "detail": "Gold, silver, zinc & lead open-pit complex (Mazapil, Zacatecas — Newmont)"},
    {"name": "Fresnillo & Saucito", "commodity": "silver", "lat": 23.153, "lon": -102.879, "employees": 3400, "detail": "World's largest primary silver mining district (Fresnillo, Zacatecas — Fresnillo plc)"},
    {"name": "Buenavista del Cobre (Cananea)", "commodity": "copper", "lat": 30.975, "lon": -110.335, "employees": 3600, "detail": "Mexico's largest copper porphyry mine (Cananea, Sonora — Grupo México)"},
    {"name": "La Caridad", "commodity": "copper", "lat": 30.319, "lon": -109.556, "employees": 2200, "detail": "Open-pit copper-molybdenum mine & smelter (Nacozari de García, Sonora — Grupo México)"},
    {"name": "La Herradura", "commodity": "gold", "lat": 31.132, "lon": -112.881, "employees": 1900, "detail": "Large open-pit gold mine in the Sonoran Desert (Caborca, Sonora — Fresnillo plc)"},
    {"name": "El Limón-Guajes (Media Luna)", "commodity": "gold", "lat": 18.012, "lon": -99.782, "employees": 1400, "detail": "Guerrero Gold Belt mine complex (Cocula, Guerrero — Torex Gold)"},
    {"name": "Los Filos", "commodity": "gold", "lat": 17.882, "lon": -99.664, "employees": 1200, "detail": "Open-pit and underground gold mine (Eduardo Neri, Guerrero)"},
    {"name": "Mulatos", "commodity": "gold", "lat": 28.647, "lon": -108.739, "employees": 950, "detail": "Sierra Madre Occidental gold mine (Sahuaripa, Sonora)"},
    {"name": "Pinos Altos", "commodity": "gold", "lat": 28.268, "lon": -108.297, "employees": 1050, "detail": "Gold-silver mine in the Sierra Tarahumara (Ocampo, Chihuahua — Agnico Eagle)"},
    {"name": "San Julián", "commodity": "silver", "lat": 26.086, "lon": -106.952, "employees": 1100, "detail": "Underground silver-gold mine (Guadalupe y Calvo, Chihuahua — Fresnillo plc)"},
    {"name": "Ciénega", "commodity": "gold", "lat": 25.098, "lon": -106.332, "employees": 900, "detail": "Underground gold-silver mine (Santiago Papasquiaro, Durango)"},
    {"name": "Tayoltita (San Dimas)", "commodity": "silver", "lat": 24.104, "lon": -105.931, "employees": 1350, "detail": "Historic silver-gold district in the Piaxtla canyon (San Dimas, Durango — First Majestic)"},
    {"name": "Charcas", "commodity": "lead_zinc", "lat": 23.133, "lon": -101.114, "employees": 1150, "detail": "Underground zinc-lead-silver-copper mine (Charcas, San Luis Potosí — Grupo México)"},
    {"name": "San Martín", "commodity": "lead_zinc", "lat": 23.660, "lon": -103.743, "employees": 950, "detail": "Polymetallic zinc-silver-copper underground mine (Sombrerete, Zacatecas)"},
    {"name": "Velardeña", "commodity": "lead_zinc", "lat": 25.064, "lon": -103.737, "employees": 850, "detail": "Zinc-lead-silver underground complex (Cuencamé, Durango — Peñoles)"},
    {"name": "Tizapa", "commodity": "lead_zinc", "lat": 19.044, "lon": -100.228, "employees": 800, "detail": "Polymetallic zinc-silver-gold mine (Zacazonapan, Estado de México — Peñoles)"},
    {"name": "Las Truchas", "commodity": "iron", "lat": 18.065, "lon": -102.317, "employees": 1200, "detail": "Iron-ore mines supplying the Lázaro Cárdenas steelworks (Michoacán — ArcelorMittal)"},
    {"name": "Peña Colorada", "commodity": "iron", "lat": 19.378, "lon": -104.093, "employees": 1300, "detail": "Mexico's largest iron-ore pelletizing operation (Minatitlán, Colima — Ternium/ArcelorMittal)"},
    {"name": "Hércules", "commodity": "iron", "lat": 28.043, "lon": -103.789, "employees": 900, "detail": "Northern desert iron-ore mine (Sierra Mojada, Coahuila)"},
    {"name": "Región Carbonífera (Sabinas-Nava)", "commodity": "coal_mine", "lat": 27.852, "lon": -101.125, "tons": 6500000, "detail": "Sabinas & Río Escondido coal basin (Coahuila — SGM)"},
    {"name": "Bacadéhuachi (La Ventana)", "commodity": "lithium", "lat": 29.812, "lon": -109.142, "employees": 120, "detail": "Clay-hosted lithium deposit reserved under LitioMx (Bacadéhuachi, Sonora)"},
    {"name": "Guerrero Negro", "commodity": "silver", "lat": 27.971, "lon": -114.041, "employees": 1100, "detail": "Exportadora de Sal — world's largest solar sea-salt works (Mulegé, BCS)"},
]

# CNH (Comisión Nacional de Hidrocarburos) Major Producing Oil & Gas Provinces (polygons as lon/lat bounding rings)
CNH_PLAYS = [
    {
        "name": "Sonda de Campeche (Ku-Maloob-Zaap & Cantarell)",
        "kind": "oil",
        "area_km2": 15400,
        "detail": "CNH Cuencas del Sureste Marino (Campeche Sound; ~60% of Mexico's crude oil, snapped to Campeche/Carmen coast)",
        "ring": [[-92.4, 18.5], [-90.5, 19.8], [-90.4, 19.3], [-91.9, 18.2], [-92.4, 18.5]],
    },
    {
        "name": "Reforma-Comalcalco & Macuspana (Tabasco-Chiapas)",
        "kind": "oil",
        "area_km2": 18200,
        "detail": "CNH Cuencas del Sureste Terrestre (Cactus, Samaria, Jujo-Tecominoacán, Quesqui & Ixachi giant fields)",
        "ring": [[-94.2, 17.6], [-92.0, 18.5], [-91.8, 17.4], [-93.8, 17.1], [-94.2, 17.6]],
    },
    {
        "name": "Tampico-Misantla (Poza Rica & Chicontepec)",
        "kind": "oil",
        "area_km2": 22500,
        "detail": "CNH Provincia Petrolera Tampico-Misantla & Paleocanal de Chicontepec (Veracruz–Puebla–Tamaulipas)",
        "ring": [[-98.3, 22.3], [-97.2, 22.3], [-96.8, 19.9], [-97.9, 20.1], [-98.3, 22.3]],
    },
    {
        "name": "Cuenca de Burgos",
        "kind": "gas",
        "area_km2": 28600,
        "detail": "CNH Provincia Gasífera Cuenca de Burgos — Mexico's largest non-associated natural-gas basin (Tamaulipas–Nuevo León)",
        "ring": [[-99.9, 27.4], [-97.6, 26.0], [-98.0, 24.6], [-100.1, 25.8], [-99.9, 27.4]],
    },
    {
        "name": "Cuenca de Sabinas-Burro-Picachos",
        "kind": "gas",
        "area_km2": 19000,
        "detail": "CNH Provincia de Sabinas dry-gas & shale-gas play (Coahuila–Nuevo León)",
        "ring": [[-102.0, 28.2], [-100.1, 27.8], [-100.3, 26.4], [-102.0, 26.8], [-102.0, 28.2]],
    },
    {
        "name": "Cuenca de Veracruz (Papaloapan)",
        "kind": "gas",
        "area_km2": 11500,
        "detail": "CNH Provincia de Veracruz gas & condensate fields (Tierra Blanca–Cotaxtla–Cosamaloapan)",
        "ring": [[-96.6, 19.1], [-95.4, 18.6], [-95.6, 17.9], [-96.7, 18.4], [-96.6, 19.1]],
    },
]


class EnergyMines(Source):
    info = SourceInfo(
        id="energy_mines",
        title="Global Power Plant Database (Mexico), SGM/CAMIMEX Mining Districts & CNH Hydrocarbon Provinces",
        publisher="World Resources Institute (WRI), Servicio Geológico Mexicano (SGM), CNH & Wikidata",
        homepage="https://datasets.wri.org/dataset/globalpowerplantdatabase",
        license="CC BY 4.0 (WRI GPPD), Libre Uso MX (SGM / CNH) & CC0 (Wikidata)",
        description="Mexican utility-scale power plants (nuclear, hydro, gas, coal, oil, geothermal, wind & solar) from "
        "WRI's Global Power Plant Database, principal active metallic & coal mines from SGM/CAMIMEX and Wikidata, and "
        "Mexico's 6 major CNH producing oil and natural-gas provinces.",
        used_for=["Power plant tiles & state MW summaries", "Silver, gold, copper, iron, zinc, coal & lithium mines", "Oil & gas provinces"],
    )

    def fetch(self, force=False):
        self.download(GPPD_URL, GPPD_FILE, force=force)
        self.download(MINES_URL, MINES_FILE, force=force)

    def process(self):
        plants = []
        with open(self.raw_dir / GPPD_FILE, newline="", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("country") != "MEX":
                    continue
                try:
                    mw = float(r.get("capacity_mw") or 0)
                    lat = float(r.get("latitude"))
                    lon = float(r.get("longitude"))
                except (TypeError, ValueError):
                    continue
                if mw <= 0:
                    continue
                plants.append({
                    "name": (r.get("name") or "").strip(),
                    "fuel": (r.get("primary_fuel") or "").strip().lower(),
                    "mw": round(mw, 1),
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                    "owner": (r.get("owner") or "CFE / IPP").strip(),
                })

        # Ensure Puerto Peñasco Solar (CFE, Sonora, commissioned after WRI v1.3.0) is included if absent
        if not any("peñasco" in p["name"].lower() for p in plants):
            plants.append({
                "name": "Central Fotovoltaica Puerto Peñasco",
                "fuel": "solar",
                "mw": 420.0,
                "lat": 31.355,
                "lon": -113.452,
                "owner": "CFE",
            })

        wd_raw = json.loads((self.raw_dir / MINES_FILE).read_text(encoding="utf-8"))
        wd_mines = []
        for b in wd_raw.get("results", {}).get("bindings", []):
            nm = b.get("itemLabel", {}).get("value", "").strip()
            min_lbl = b.get("mineralLabel", {}).get("value", "").strip().lower()
            try:
                lat = round(float(b["lat"]["value"]), 4)
                lon = round(float(b["lon"]["value"]), 4)
            except (KeyError, ValueError):
                continue
            if nm and not nm.startswith("Q"):
                wd_mines.append({"name": nm, "mineral": min_lbl, "lat": lat, "lon": lon})

        print(f"    Energy & Mines: {len(plants)} MEX power plants, {len(SGM_FLAGSHIP_MINES)} SGM flagship mines (+{len(wd_mines)} Wikidata), {len(CNH_PLAYS)} CNH basins")
        return {
            "vintage": "WRI Global Power Plant DB v1.3 (+CFE), SGM/CAMIMEX & CNH Provinces",
            "_files": [GPPD_FILE, MINES_FILE],
            "plants": plants,
            "mines": SGM_FLAGSHIP_MINES,
            "wd_mines": wd_mines,
            "plays": CNH_PLAYS,
        }
