"""CONEVAL Municipal Poverty, Social Deprivation & Gini + Banco de México Municipal Remittances (USD)."""

from __future__ import annotations

import json
from collections import defaultdict

from ..core.source import Source, SourceInfo

DM_BASE = "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"

FILES = {
    "coneval_poverty.json": (
        DM_BASE + "cube=coneval_poverty&drilldowns=Municipality,Year"
        "&measures=Population,Poverty,Extreme+Poverty,Moderate+Poverty,"
        "Educational+Backwardness,Deprivation+Health+Services,Deprivation+Social+Security,"
        "Deprivation+Quality+Housing+Spaces,Deprivation+Basic+Services+Housing,Deprivation+Food+Access"
    ),
    "coneval_gini.json": DM_BASE + "cube=coneval_gini_mun&drilldowns=Municipality,Year&measures=GINI,Income+Rate",
    "banxico_remittances.json": DM_BASE + "cube=banxico_mun_income_remittances&drilldowns=Municipality,Year&measures=Remittance+Amount",
}


def _geoid(mun_id) -> str | None:
    if mun_id is None:
        return None
    s = str(int(mun_id)).zfill(5)
    return s if len(s) == 5 and "01" <= s[:2] <= "32" else None


class ConevalSocial(Source):
    info = SourceInfo(
        id="coneval_social",
        title="CONEVAL Multidimensional Poverty & Gini + Banco de México Municipal Remittances",
        publisher="CONEVAL & Banco de México (via Secretaría de Economía DataMéxico)",
        homepage="https://www.coneval.org.mx/Medicion/MP/Paginas/Pobreza_2020.aspx",
        license="Libre Uso MX (CONEVAL & Banco de México)",
        description="Municipal multidimensional poverty, extreme poverty, six social deprivation indicators and Gini "
        "inequality index from CONEVAL (2020), plus annual family remittances in US dollars by municipality from "
        "Banco de México.",
        used_for=[
            "Poverty, Extreme Poverty & Gini lenses",
            "Social Wellbeing (Amenities) index",
            "Municipal Remittances (USD) lens & Explorer columns",
        ],
    )

    def fetch(self, force=False):
        for fname, url in FILES.items():
            self.download(url, fname, force=force)

    def _rows(self, fname: str) -> list[dict]:
        return json.loads((self.raw_dir / fname).read_text(encoding="utf-8")).get("data", [])

    def process(self):
        pov_rows = self._rows("coneval_poverty.json")
        pov_year = max((int(r["Year"]) for r in pov_rows if r.get("Year")), default=2020)
        poverty: dict[str, dict] = {}
        for r in pov_rows:
            if r.get("Year") != pov_year:
                continue
            g = _geoid(r.get("Municipality ID"))
            pop = r.get("Population")
            if not g or not pop or pop <= 0:
                continue
            p_tot = float(pop)
            def share(key):
                v = r.get(key)
                return round(max(0.0, min(1.0, float(v) / p_tot)), 4) if v is not None else None

            poverty[g] = {
                "pop": round(p_tot),
                "poverty": share("Poverty"),
                "extreme_poverty": share("Extreme Poverty"),
                "edu_lag": share("Educational Backwardness"),
                "lack_health": share("Deprivation Health Services"),
                "lack_ss": share("Deprivation Social Security"),
                "lack_housing": share("Deprivation Quality Housing Spaces"),
                "lack_services": share("Deprivation Basic Services Housing"),
                "lack_food": share("Deprivation Food Access"),
            }

        gini_rows = self._rows("coneval_gini.json")
        gini_year = max((int(r["Year"]) for r in gini_rows if r.get("Year")), default=2020)
        for r in gini_rows:
            if r.get("Year") != gini_year:
                continue
            g = _geoid(r.get("Municipality ID"))
            if g and r.get("GINI") is not None:
                poverty.setdefault(g, {})["gini"] = round(float(r["GINI"]), 4)

        rem_rows = self._rows("banxico_remittances.json")
        # Pick latest complete year (exclude partial current year if < 70% of prior year)
        by_yr: dict[int, float] = defaultdict(float)
        for r in rem_rows:
            if r.get("Year") and r.get("Remittance Amount"):
                by_yr[int(r["Year"])] += float(r["Remittance Amount"])
        yrs = sorted(by_yr)
        rem_year = yrs[-1] if len(yrs) < 2 or by_yr[yrs[-1]] >= 0.7 * by_yr[yrs[-2]] else yrs[-2]

        remittances: dict[str, float] = {}
        for r in rem_rows:
            if r.get("Year") == rem_year:
                g = _geoid(r.get("Municipality ID"))
                val = r.get("Remittance Amount")
                if g and val is not None:
                    remittances[g] = round(float(val), 2)

        print(f"    CONEVAL {pov_year}: {len(poverty)} muns; Banxico remittances {rem_year}: {len(remittances)} muns (${by_yr[rem_year]/1e9:.2f}B USD)")
        return {
            "vintage": f"CONEVAL {pov_year} & Banco de México Remittances {rem_year}",
            "poverty_year": pov_year,
            "remittances_year": rem_year,
            "remittances_total_usd": round(by_yr.get(rem_year, 0.0)),
            "_files": sorted(FILES.keys()),
            "municipios": poverty,
            "remittances_usd": remittances,
        }
