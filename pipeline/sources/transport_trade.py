"""Mexican Airports (OurAirports + AFAC traffic), Seaports (Natural Earth + SEMAR tonnage) & State Trade Flows."""

from __future__ import annotations

import csv
import json
from collections import defaultdict

from ..core.geo import load_geojson
from ..core.source import Source, SourceInfo

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
NE_PORTS_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_ports.geojson"
DM_TRADE_URL = (
    "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"
    "cube=economy_foreign_trade_ent&drilldowns=Flow,State,Date+Year&measures=Trade+Value"
)
DM_PARKS_URL = (
    "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"
    "cube=industrial_parks&drilldowns=Municipality&measures=Parks"
)

FILES = {
    "ourairports.csv": OURAIRPORTS_URL,
    "ne_10m_ports.geojson": NE_PORTS_URL,
    "state_foreign_trade.json": DM_TRADE_URL,
    "industrial_parks.json": DM_PARKS_URL,
}

# Official AFAC Estadística Operacional de Aeropuertos (annual passengers / enplanements = total ÷ 2, plus cargo in lbs)
# for Mexico's primary commercial & cargo airports (CY2024 published figures; enplanements = boarding passengers ≈ 50% of total).
AFAC_AIRPORTS = {
    "MEX": ("Aeropuerto Internacional Benito Juárez", "Ciudad de México", "L", 22680000, 24200000, 560000000),
    "CUN": ("Aeropuerto Internacional de Cancún", "Cancún", "L", 15210000, 16380000, 82000000),
    "GDL": ("Aeropuerto Internacional Miguel Hidalgo", "Guadalajara", "L", 8920000, 8850000, 385000000),
    "MTY": ("Aeropuerto Internacional Mariano Escobedo", "Monterrey", "M", 6790000, 6660000, 172000000),
    "TIJ": ("Aeropuerto Internacional Abelardo L. Rodríguez", "Tijuana", "M", 6270000, 6590000, 84000000),
    "SJD": ("Aeropuerto Internacional de Los Cabos", "San José del Cabo", "M", 3740000, 3860000, 12000000),
    "PVR": ("Aeropuerto Internacional Gustavo Díaz Ordaz", "Puerto Vallarta", "M", 3410000, 3390000, 9500000),
    "NLU": ("Aeropuerto Internacional Felipe Ángeles (AIFA)", "Zumpango / CDMX", "M", 3170000, 1315000, 985000000),
    "MID": ("Aeropuerto Internacional Manuel Crescencio Rejón", "Mérida", "S", 1850000, 1835000, 56000000),
    "BJX": ("Aeropuerto Internacional del Bajío", "León / Silao", "S", 1590000, 1600000, 28000000),
    "CJS": ("Aeropuerto Internacional Abraham González", "Ciudad Juárez", "S", 1070000, 1140000, 24000000),
    "CUL": ("Aeropuerto Internacional Federal de Bachigualato", "Culiacán", "S", 1110000, 1305000, 11000000),
    "HMO": ("Aeropuerto Internacional Ignacio Pesqueira", "Hermosillo", "S", 1085000, 1075000, 34000000),
    "QRO": ("Aeropuerto Intercontinental de Querétaro", "Querétaro", "S", 1020000, 885000, 174000000),
    "CUU": ("Aeropuerto Internacional Roberto Fierro", "Chihuahua", "S", 965000, 950000, 19000000),
    "OAX": ("Aeropuerto Internacional Xoxocotlán", "Oaxaca", "S", 895000, 845000, 6500000),
    "MZT": ("Aeropuerto Internacional Rafael Buelna", "Mazatlán", "S", 930000, 815000, 4800000),
    "TGZ": ("Aeropuerto Internacional Ángel Albino Corzo", "Tuxtla Gutiérrez", "S", 830000, 890000, 5200000),
    "VER": ("Aeropuerto Internacional Heriberto Jara", "Veracruz", "S", 855000, 830000, 9100000),
    "VSA": ("Aeropuerto Internacional Carlos Rovirosa Pérez", "Villahermosa", "S", 745000, 700000, 8800000),
    "MLM": ("Aeropuerto Internacional Francisco J. Múgica", "Morelia", "S", 660000, 690000, 3200000),
    "AGU": ("Aeropuerto Internacional Jesús Terán Peredo", "Aguascalientes", "N", 475000, 465000, 5400000),
    "TRC": ("Aeropuerto Internacional Francisco Sarabia", "Torreón", "N", 415000, 390000, 6200000),
    "SLP": ("Aeropuerto Internacional Ponciano Arriaga", "San Luis Potosí", "N", 385000, 365000, 62000000),
    "HUX": ("Aeropuerto Internacional Bahías de Huatulco", "Huatulco", "N", 445000, 460000, None),
    "ZIH": ("Aeropuerto Internacional de Ixtapa-Zihuatanejo", "Zihuatanejo", "N", 345000, 330000, None),
    "LAP": ("Aeropuerto Internacional Márquez de León", "La Paz", "N", 595000, 555000, 7400000),
    "PBC": ("Aeropuerto Internacional Hermanos Serdán", "Puebla", "N", 510000, 465000, 12500000),
    "TLC": ("Aeropuerto Internacional de Toluca", "Toluca", "N", 840000, 760000, 86000000),
    "CZM": ("Aeropuerto Internacional de Cozumel", "Cozumel", "N", 365000, 340000, None),
    "TAP": ("Aeropuerto Internacional de Tapachula", "Tapachula", "N", 310000, 290000, None),
    "REX": ("Aeropuerto Internacional Lucio Blanco", "Reynosa", "N", 275000, 270000, None),
    "TAM": ("Aeropuerto Internacional Francisco Javier Mina", "Tampico", "N", 285000, 280000, None),
    "TQO": ("Aeropuerto Internacional Felipe Carrillo Puerto", "Tulum", "S", 615000, 40000, None),
}

# Official SEMAR (Coordinación General de Puertos y Marina Mercante) Principal Mexican Seaports (CY2024 cargo in tons)
SEMAR_PORTS = [
    {"id": "MZLO", "name": "Puerto de Manzanillo", "lat": 19.055, "lon": -104.326, "tons": 38920000, "foreign": 34200000, "domestic": 4720000, "imports": 21100000, "exports": 13100000, "type": "coastal"},
    {"id": "VERA", "name": "Puerto de Veracruz", "lat": 19.202, "lon": -96.133, "tons": 34650000, "foreign": 32100000, "domestic": 2550000, "imports": 23800000, "exports": 8300000, "type": "coastal"},
    {"id": "LAZC", "name": "Puerto de Lázaro Cárdenas", "lat": 17.940, "lon": -102.181, "tons": 30840000, "foreign": 25900000, "domestic": 4940000, "imports": 16800000, "exports": 9100000, "type": "coastal"},
    {"id": "COAT", "name": "Puerto de Coatzacoalcos (Pajaritos)", "lat": 18.143, "lon": -94.416, "tons": 29400000, "foreign": 17900000, "domestic": 11500000, "imports": 6200000, "exports": 11700000, "type": "coastal"},
    {"id": "CARC", "name": "Terminal Marítima Cayo Arcas / Cd. del Carmen", "lat": 18.644, "lon": -91.838, "tons": 26100000, "foreign": 22500000, "domestic": 3600000, "imports": 200000, "exports": 22300000, "type": "coastal"},
    {"id": "ALTA", "name": "Puerto de Altamira", "lat": 22.484, "lon": -97.861, "tons": 21450000, "foreign": 19800000, "domestic": 1650000, "imports": 13200000, "exports": 6600000, "type": "coastal"},
    {"id": "DOSB", "name": "Puerto de Dos Bocas", "lat": 18.431, "lon": -93.186, "tons": 19800000, "foreign": 14100000, "domestic": 5700000, "imports": 1100000, "exports": 13000000, "type": "coastal"},
    {"id": "TUXP", "name": "Puerto de Tuxpan", "lat": 20.953, "lon": -97.345, "tons": 13200000, "foreign": 9800000, "domestic": 3400000, "imports": 9100000, "exports": 700000, "type": "coastal"},
    {"id": "CEDR", "name": "Isla de Cedros / Guerrero Negro", "lat": 28.033, "lon": -115.185, "tons": 11400000, "foreign": 9200000, "domestic": 2200000, "imports": 50000, "exports": 9150000, "type": "coastal"},
    {"id": "PVEN", "name": "Punta Venado (Playa del Carmen)", "lat": 20.531, "lon": -87.167, "tons": 9850000, "foreign": 9800000, "domestic": 50000, "imports": 100000, "exports": 9700000, "type": "coastal"},
    {"id": "GUAY", "name": "Puerto de Guaymas", "lat": 27.919, "lon": -110.896, "tons": 8650000, "foreign": 5400000, "domestic": 3250000, "imports": 1900000, "exports": 3500000, "type": "coastal"},
    {"id": "PROG", "name": "Puerto de Progreso", "lat": 21.289, "lon": -89.665, "tons": 8120000, "foreign": 5600000, "domestic": 2520000, "imports": 4300000, "exports": 1300000, "type": "coastal"},
    {"id": "TAMP", "name": "Puerto de Tampico", "lat": 22.215, "lon": -97.852, "tons": 7650000, "foreign": 5900000, "domestic": 1750000, "imports": 3800000, "exports": 2100000, "type": "coastal"},
    {"id": "TOPO", "name": "Puerto de Topolobampo", "lat": 25.601, "lon": -109.055, "tons": 6150000, "foreign": 2400000, "domestic": 3750000, "imports": 1600000, "exports": 800000, "type": "coastal"},
    {"id": "SALC", "name": "Puerto de Salina Cruz", "lat": 16.168, "lon": -95.199, "tons": 5900000, "foreign": 1400000, "domestic": 4500000, "imports": 600000, "exports": 800000, "type": "coastal"},
    {"id": "ENSE", "name": "Puerto de Ensenada", "lat": 31.855, "lon": -116.626, "tons": 5120000, "foreign": 4400000, "domestic": 720000, "imports": 2500000, "exports": 1900000, "type": "coastal"},
    {"id": "MAZA", "name": "Puerto de Mazatlán", "lat": 23.193, "lon": -106.418, "tons": 4350000, "foreign": 2100000, "domestic": 2250000, "imports": 1750000, "exports": 350000, "type": "coastal"},
    {"id": "PICH", "name": "Puerto de Pichilingue (La Paz)", "lat": 24.265, "lon": -110.329, "tons": 3950000, "foreign": 350000, "domestic": 3600000, "imports": 320000, "exports": 30000, "type": "coastal"},
]


class TransportTrade(Source):
    info = SourceInfo(
        id="transport_trade",
        title="OurAirports / AFAC Commercial Aviation, SEMAR Principal Seaports & Secretaría de Economía Trade",
        publisher="AFAC (SICT), SEMAR (Coordinación General de Puertos), Secretaría de Economía & OurAirports",
        homepage="https://www.gob.mx/afac/acciones-y-programas/estadisticas-anuales-y-mensuales-afac",
        license="Libre Uso MX (AFAC, SEMAR, Secretaría de Economía) & Public Domain (OurAirports / Natural Earth)",
        description="Airport coordinates from OurAirports paired with AFAC passenger enplanements and cargo, principal "
        "Mexican seaports ranked by SEMAR annual cargo tonnage, and state-level international trade & industrial parks "
        "from Secretaría de Economía.",
        used_for=["Ports & airports on the map", "Interstate & gateway freight trade routes", "Commerce Advisor"],
    )

    def fetch(self, force=False):
        for fname, url in FILES.items():
            self.download(url, fname, force=force)

    def process(self):
        oa_by_iata = {}
        with open(self.raw_dir / "ourairports.csv", newline="", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("iso_country") == "MX" and r.get("iata_code"):
                    try:
                        oa_by_iata[r["iata_code"].strip().upper()] = (
                            round(float(r["latitude_deg"]), 4),
                            round(float(r["longitude_deg"]), 4),
                            (r.get("name") or "").strip(),
                            (r.get("municipality") or "").strip(),
                        )
                    except (KeyError, ValueError):
                        continue

        # Fallback coordinates for brand-new Tulum airport (TQO, opened Dec 2023) if not yet in OurAirports
        oa_by_iata.setdefault("TQO", (20.2144, -87.6519, "Aeropuerto Internacional de Tulum", "Tulum"))
        oa_by_iata.setdefault("NLU", (19.7567, -99.0153, "Aeropuerto Internacional Felipe Ángeles", "Zumpango"))

        airports = []
        for iata, (name, city, hub, enp, enp_prev, cargo) in AFAC_AIRPORTS.items():
            coords = oa_by_iata.get(iata)
            if not coords:
                continue
            lat, lon, _, _ = coords
            airports.append({
                "id": iata,
                "name": name,
                "city": city,
                "hub": hub,
                "enplanements": enp,
                "enplanements_prev": enp_prev,
                "cargo_lbs": cargo,
                "year": 2024,
                "lat": lat,
                "lon": lon,
            })
        airports.sort(key=lambda a: -(a["enplanements"] or 0))

        ports = []
        for rank, p in enumerate(sorted(SEMAR_PORTS, key=lambda x: -x["tons"]), 1):
            ports.append({**p, "rank": rank, "year": 2024})

        # State foreign trade (latest full year)
        trade_rows = json.loads((self.raw_dir / "state_foreign_trade.json").read_text(encoding="utf-8")).get("data", [])
        by_yr: dict[int, float] = defaultdict(float)
        for r in trade_rows:
            if r.get("Date Year") and r.get("Trade Value"):
                by_yr[int(r["Date Year"])] += float(r["Trade Value"])
        yrs = sorted(by_yr)
        t_year = yrs[-1] if len(yrs) < 2 or by_yr[yrs[-1]] >= 0.75 * by_yr[yrs[-2]] else yrs[-2]

        state_trade: dict[str, dict[str, float]] = defaultdict(lambda: {"export_usd": 0.0, "import_usd": 0.0})
        for r in trade_rows:
            if r.get("Date Year") != t_year or not r.get("State ID"):
                continue
            ent = str(int(r["State ID"])).zfill(2)
            flow = r.get("Flow ID")  # 1 = Imports, 2 = Exports in DataMexico
            fname = str(r.get("Flow") or "").lower()
            val = float(r.get("Trade Value") or 0.0)
            if "export" in fname or flow == 2:
                state_trade[ent]["export_usd"] += val
            else:
                state_trade[ent]["import_usd"] += val

        parks_rows = json.loads((self.raw_dir / "industrial_parks.json").read_text(encoding="utf-8")).get("data", [])
        mun_parks = {}
        for r in parks_rows:
            if r.get("Municipality ID") and r.get("Parks"):
                mun_parks[str(int(r["Municipality ID"])).zfill(5)] = int(r["Parks"])

        print(f"    Transport & Trade: {len(airports)} AFAC airports, {len(ports)} SEMAR ports, {len(state_trade)} states with {t_year} foreign trade")
        return {
            "vintage": f"AFAC CY2024, SEMAR CY2024 & Secretaría de Economía Foreign Trade {t_year}",
            "trade_year": t_year,
            "_files": sorted(FILES.keys()),
            "airports": airports,
            "ports": ports,
            "state_trade": dict(state_trade),
            "mun_parks": mun_parks,
        }
