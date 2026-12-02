"""INEGI Censo de Población y Vivienda 2020 (Principales resultados por localidad - ITER)."""

from __future__ import annotations

import csv
import io
import re
import zipfile

from ..core.source import Source, SourceInfo

URL = "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/iter/iter_00_cpv2020_csv.zip"
FILE = "iter_00_cpv2020_csv.zip"

DMS_RE = re.compile(r"(\d+)°(\d+)'([\d.]+)\"\s*([NSEW])")

# Numeric columns we extract cleanly (missing / '*' / 'N/D' → None, never 0).
NUM_COLS = [
    "POBTOT", "POBFEM", "POBMAS",
    "P_0A2", "P_3YMAS", "P_5YMAS", "P_12YMAS", "P_15YMAS", "P_18YMAS",
    "P_3A5", "P_6A11", "P_8A14", "P_12A14", "P_15A17", "P_18A24", "P_15A49_F", "P_60YMAS",
    "PNACENT", "PNACOE", "PRES2015", "PRESOE15",
    "P3YM_HLI", "P3HLINHE", "P3HLI_HE", "P5_HLI", "PHOG_IND", "POB_AFRO",
    "PCON_DISC", "PCON_LIMI",
    "P15YM_AN", "P15YM_SE", "P15PRI_IN", "P15PRI_CO", "P15SEC_IN", "P15SEC_CO", "P18YM_PB",
    "PEA", "PE_INAC", "POCUPADA", "PDESOCUP",
    "PSINDER", "PDER_SS", "PDER_IMSS", "PDER_ISTE",
    "PCATOLICA", "PRO_CRIEVA", "POTRAS_REL", "PSIN_RELIG",
    "TOTHOG", "POBHOG",
    "VIVTOT", "TVIVHAB", "TVIVPARHAB", "PROM_OCUP",
    "VPH_PISODT", "VPH_PISOTI", "VPH_C_ELEC", "VPH_S_ELEC",
    "VPH_AGUADV", "VPH_AEASP", "VPH_AGUAFV",
    "VPH_TINACO", "VPH_CISTER",
    "VPH_EXCSA", "VPH_DRENAJ", "VPH_NODREN",
    "VPH_REFRI", "VPH_LAVAD", "VPH_AUTOM", "VPH_MOTO", "VPH_BICI",
    "VPH_PC", "VPH_CEL", "VPH_INTER", "VPH_STVP",
]
FLOAT_COLS = ["GRAPROES", "PROM_HNV", "PROM_OCUP", "PRO_OCUP_C"]


def _parse_dms(s: str) -> float | None:
    m = DMS_RE.search((s or "").strip())
    if not m:
        return None
    deg, mn, sec, hemi = int(m.group(1)), int(m.group(2)), float(m.group(3)), m.group(4)
    val = deg + mn / 60.0 + sec / 3600.0
    return round(-val if hemi in ("W", "S") else val, 5)


def _num(val: str | None, as_float: bool = False):
    if val is None:
        return None
    v = val.strip()
    if not v or v in ("*", "N/D", "ND", "NA"):
        return None
    try:
        return round(float(v), 4) if as_float else int(float(v))
    except ValueError:
        return None


def _extract_metrics(row: dict) -> dict:
    out = {}
    for k in NUM_COLS:
        if k in row:
            out[k] = _num(row[k], as_float=(k in FLOAT_COLS))
    for k in FLOAT_COLS:
        if k in row:
            out[k] = _num(row[k], as_float=True)
    return out


class InegiCenso(Source):
    info = SourceInfo(
        id="inegi_censo",
        title="Censo de Población y Vivienda 2020 — Principales resultados por localidad (ITER)",
        publisher="Instituto Nacional de Estadística y Geografía (INEGI)",
        homepage="https://www.inegi.org.mx/programas/ccpv/2020/",
        license="Libre Uso MX (Datos Abiertos INEGI)",
        description="Complete 2020 Mexican Census counts at national, state, municipal and locality levels: "
        "population, age structure, indigenous language speakers (3+ years), Afro-Mexican population, "
        "education & schooling, employment & unemployment, health coverage, religious affiliation, "
        "piped water access, broadband internet, vehicles, and exact locality coordinates.",
        used_for=[
            "City, state & municipal populations",
            "Indigenous language speakers lens",
            "Household piped water & internet lenses",
            "Religious affiliation & uninsured lenses",
            "Principal city & locality coordinates",
        ],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        nation = {}
        states = {}
        municipios = {}
        cabeceras = {}
        localities = []

        with zipfile.ZipFile(self.raw_dir / FILE) as z:
            csv_name = next(n for n in z.namelist() if n.lower().endswith(".csv") and "conjunto_de_datos" in n.lower())
            with z.open(csv_name) as raw_f:
                reader = csv.DictReader(io.TextIOWrapper(raw_f, encoding="utf-8-sig", errors="replace"))
                for row in reader:
                    ent = (row.get("ENTIDAD") or "").strip().zfill(2)
                    mun = (row.get("MUN") or "").strip().zfill(3)
                    loc = (row.get("LOC") or "").strip().zfill(4)
                    nom_loc = (row.get("NOM_LOC") or "").strip()

                    if ent == "00" and mun == "000" and loc == "0000":
                        nation = _extract_metrics(row)
                        continue
                    if ent == "00" or not ent.isdigit() or not (1 <= int(ent) <= 32):
                        continue

                    if mun == "000" and loc == "0000":
                        states[ent] = {"name": (row.get("NOM_ENT") or "").strip(), **_extract_metrics(row)}
                        continue

                    if mun != "000" and loc == "0000":
                        geoid = ent + mun
                        municipios[geoid] = {
                            "name": (row.get("NOM_MUN") or "").strip(),
                            "state_fips": ent,
                            **_extract_metrics(row),
                        }
                        continue

                    # Individual localities: keep cabeceras (0001) and urban localities >= 2,500 residents
                    if mun != "000" and loc not in ("0000", "9998", "9999"):
                        pob = _num(row.get("POBTOT")) or 0
                        if loc == "0001" or pob >= 2500:
                            lon = _parse_dms(row.get("LONGITUD", ""))
                            lat = _parse_dms(row.get("LATITUD", ""))
                            alt = _num(row.get("ALTITUD"))
                            if lon is not None and lat is not None:
                                geoid = ent + mun
                                rec = {
                                    "loc_id": geoid + loc,
                                    "geoid": geoid,
                                    "state_fips": ent,
                                    "name": nom_loc,
                                    "mun_name": (row.get("NOM_MUN") or "").strip(),
                                    "pop": pob,
                                    "lon": lon,
                                    "lat": lat,
                                    "alt": alt,
                                }
                                if loc == "0001":
                                    cabeceras[geoid] = rec
                                if pob >= 2500 or loc == "0001":
                                    localities.append(rec)

        print(f"    Censo 2020: {len(states)} states, {len(municipios)} municipios, {len(cabeceras)} cabeceras, {len(localities)} localities")
        return {
            "vintage": "INEGI Censo de Población y Vivienda 2020 (ITER)",
            "year": 2020,
            "_files": [FILE],
            "nation": nation,
            "states": states,
            "municipios": municipios,
            "cabeceras": cabeceras,
            "localities": localities,
        }
