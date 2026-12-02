"""INEGI Censos Económicos (SCIAN), ENOE Workforce & Wages, and World Bank Official USD GDP / Exchange Rate."""

from __future__ import annotations

import json
from collections import defaultdict

from ..core.source import Source, SourceInfo

DM_BASE = "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"

FILES = {
    "wb_gdp_usd.json": "https://api.worldbank.org/v2/country/MEX/indicator/NY.GDP.MKTP.CD?format=json&per_page=15",
    "wb_fx_mxn.json": "https://api.worldbank.org/v2/country/MEX/indicator/PA.NUS.FCRF?format=json&per_page=15",
    "ce2019_mun_sector.json": (
        DM_BASE + "cube=inegi_economic_census_additional&drilldowns=Level,Municipality,Sector"
        "&measures=Economic+Unit,Census+Gross+Value+Added,Total+Employees+with+or+without+a+Contract+with+the+Economic+Unit,Total+Remuneration"
    ),
    "ce2019_state_sector.json": (
        DM_BASE + "cube=inegi_economic_census_additional&drilldowns=Level,State,Sector"
        "&measures=Economic+Unit,Census+Gross+Value+Added,Total+Employees+with+or+without+a+Contract+with+the+Economic+Unit,Total+Remuneration"
    ),
    "ce2019_state_ind4.json": (
        DM_BASE + "cube=inegi_economic_census_additional&drilldowns=Level,State,Industry+Group"
        "&measures=Economic+Unit,Census+Gross+Value+Added,Total+Employees+with+or+without+a+Contract+with+the+Economic+Unit,Total+Remuneration"
    ),
    "ce_mun_ind4.json": (
        DM_BASE + "cube=inegi_economic_census&drilldowns=Municipality,Industry+Group,Year"
        "&measures=Economic+Unit,Total+Employees+Depends+on+the+Economic+Unit,Total+Remuneration,Census+Gross+Value+Added"
    ),
    "enoe_state_sector.json": DM_BASE + "cube=inegi_enoe&drilldowns=Quarter,State,Sector&measures=Workforce,Monthly+Wage",
    "enoe_state_occ.json": DM_BASE + "cube=inegi_enoe&drilldowns=Quarter,State,Category&measures=Workforce,Monthly+Wage",
    "enoe_metro_occ.json": DM_BASE + "cube=inegi_enoe&drilldowns=Quarter,Metro+Area,Category&measures=Workforce,Monthly+Wage",
}

# SCIAN 2-digit Sector ID → canonical industry key in nation.json / cities.json / yields.py
SCIAN_SECTOR_MAP = {
    "11": "agriculture",
    "21": "mining",
    "22": "utilities",
    "23": "construction",
    "31-33": "manufacturing",
    "43": "wholesale",
    "46": "retail",
    "48-49": "transportation",
    "51": "information",
    "52": "finance",
    "53": "real_estate",
    "54": "professional",
    "55": "management",
    "56": "admin",
    "61": "education",
    "62": "health",
    "71": "arts",
    "72": "accommodation",
    "81": "other",
    "93": "public_admin",
}


def _geoid(mun_id) -> str | None:
    if mun_id is None:
        return None
    s = str(int(mun_id)).zfill(5)
    return s if len(s) == 5 and "01" <= s[:2] <= "32" else None


def _wb_latest(raw: list) -> tuple[int, float]:
    rows = raw[1] if isinstance(raw, list) and len(raw) > 1 else []
    valid = [(int(r["date"]), float(r["value"])) for r in rows if r.get("value") is not None and str(r.get("date", "")).isdigit()]
    valid.sort()
    return valid[-1] if valid else (2024, 1.85e12)


class InegiEconomy(Source):
    info = SourceInfo(
        id="inegi_economy",
        title="INEGI Censos Económicos (SCIAN), ENOE Workforce Survey & World Bank National Accounts",
        publisher="INEGI / Secretaría de Economía (DataMéxico) / World Bank",
        homepage="https://www.inegi.org.mx/programas/ce/2019/",
        license="Libre Uso MX (INEGI) & CC BY 4.0 (World Bank)",
        description="Municipal and state Gross Value Added, establishments, covered employment and remuneration by "
        "2-digit and 4-digit SCIAN (North American Industry Classification System) from INEGI's Censos Económicos, "
        "paired with ENOE quarterly employment & wages across all 20 sectors and 9 occupation classes, calibrated "
        "to current US dollars using World Bank official national GDP and MXN/USD exchange rates.",
        used_for=[
            "Gold yield (GDP in current USD) & GDP by industry",
            "Food, Production, Science & Culture worker yields",
            "SCIAN Location Quotient districts & city-type badges",
            "Citizen occupation mixes & median wages (USD)",
        ],
    )

    def fetch(self, force=False):
        for fname, url in FILES.items():
            self.download(url, fname, force=force)

    def _dm(self, fname: str) -> list[dict]:
        return json.loads((self.raw_dir / fname).read_text(encoding="utf-8")).get("data", [])

    def process(self):
        gdp_year, nat_gdp_usd = _wb_latest(json.loads((self.raw_dir / "wb_gdp_usd.json").read_text(encoding="utf-8")))
        fx_year, fx_mxn_per_usd = _wb_latest(json.loads((self.raw_dir / "wb_fx_mxn.json").read_text(encoding="utf-8")))

        # 1. State × Sector Value Added (million MXN) & establishment employees (CE 2019 Level 1)
        state_va_mxn: dict[str, dict[str, float]] = defaultdict(dict)
        state_ce_emp: dict[str, dict[str, int]] = defaultdict(dict)
        state_ce_rem: dict[str, float] = defaultdict(float)
        state_ce_emp_tot: dict[str, int] = defaultdict(int)
        for r in self._dm("ce2019_state_sector.json"):
            if r.get("Level ID") != 1:
                continue
            sid = r.get("State ID")
            sec = str(r.get("Sector ID") or "")
            ikey = SCIAN_SECTOR_MAP.get(sec)
            if not sid or not ikey:
                continue
            ent = str(int(sid)).zfill(2)
            va = r.get("Census Gross Value Added")
            emp = r.get("Total Employees with or without a Contract with the Economic Unit")
            rem = r.get("Total Remuneration")
            if va is not None:
                state_va_mxn[ent][ikey] = max(0.0, float(va))
            if emp is not None:
                state_ce_emp[ent][ikey] = round(float(emp))
                state_ce_emp_tot[ent] += round(float(emp))
            if rem is not None:
                state_ce_rem[ent] += max(0.0, float(rem))

        # 2. Municipality × Sector Value Added & employees & remuneration (CE 2019 Level 4; None = withheld)
        mun_va_mxn: dict[str, dict[str, float | None]] = defaultdict(dict)
        mun_ce_emp: dict[str, dict[str, int | None]] = defaultdict(dict)
        mun_ce_rem: dict[str, dict[str, float | None]] = defaultdict(dict)
        for r in self._dm("ce2019_mun_sector.json"):
            if r.get("Level ID") != 4:
                continue
            g = _geoid(r.get("Municipality ID"))
            sec = str(r.get("Sector ID") or "")
            ikey = SCIAN_SECTOR_MAP.get(sec)
            if not g or not ikey:
                continue
            va = r.get("Census Gross Value Added")
            emp = r.get("Total Employees with or without a Contract with the Economic Unit")
            rem = r.get("Total Remuneration")
            mun_va_mxn[g][ikey] = max(0.0, float(va)) if va is not None else None
            mun_ce_emp[g][ikey] = round(float(emp)) if emp is not None else None
            mun_ce_rem[g][ikey] = max(0.0, float(rem)) if rem is not None else None

        # 3. 4-digit SCIAN Industry Group by Municipality (latest year in ce_mun_ind4, scaled to 2019 state 4-digit totals!)
        state_ind4_2019: dict[tuple[str, str], tuple[int, float]] = {}
        ind4_titles: dict[str, str] = {}
        for r in self._dm("ce2019_state_ind4.json"):
            if r.get("Level ID") != 3:
                continue
            sid = r.get("State ID")
            ig = str(r.get("Industry Group ID") or "")
            if not sid or not ig:
                continue
            ent = str(int(sid)).zfill(2)
            ind4_titles[ig] = (r.get("Industry Group") or ig).strip()
            emp = r.get("Total Employees with or without a Contract with the Economic Unit")
            rem = r.get("Total Remuneration")
            if emp is not None:
                state_ind4_2019[(ent, ig)] = (round(float(emp)), float(rem or 0.0))

        ce_ind4_rows = self._dm("ce_mun_ind4.json")
        latest_ce_yr = max((int(r["Year"]) for r in ce_ind4_rows if r.get("Year")), default=2014)
        raw_mun_ind4: dict[str, dict[str, list]] = defaultdict(dict)  # geoid -> {naics4: [emp, rem_musd_equiv, suppressed]}
        state_sum_old: dict[tuple[str, str], int] = defaultdict(int)
        for r in ce_ind4_rows:
            if r.get("Year") != latest_ce_yr:
                continue
            g = _geoid(r.get("Municipality ID"))
            ig = str(r.get("Industry Group ID") or "")
            if not g or not ig:
                continue
            if ig not in ind4_titles and r.get("Industry Group"):
                ind4_titles[ig] = str(r["Industry Group"]).strip()
            emp = r.get("Total Employees Depends on the Economic Unit")
            rem = r.get("Total Remuneration")
            if emp is None:
                raw_mun_ind4[g][ig] = [None, None]
            else:
                e_int = round(float(emp))
                raw_mun_ind4[g][ig] = [e_int, float(rem or 0.0)]
                state_sum_old[(g[:2], ig)] += e_int

        # Scale municipal 4-digit employment to match 2019 State-Industry totals where available
        mun_ind4: dict[str, dict[str, list]] = defaultdict(dict)
        for g, d in raw_mun_ind4.items():
            ent = g[:2]
            for ig, (emp, rem) in d.items():
                if emp is None:
                    mun_ind4[g][ig] = [None, None]
                    continue
                old_tot = state_sum_old.get((ent, ig), 0)
                new_pair = state_ind4_2019.get((ent, ig))
                scale = (new_pair[0] / old_tot) if (new_pair and old_tot > 0) else 1.0
                # Convert remuneration from million MXN -> annual USD
                rem_usd = round((rem * scale * 1e6) / max(fx_mxn_per_usd, 1.0))
                mun_ind4[g][ig] = [round(emp * scale), rem_usd]

        # 4. ENOE latest full-year quarter (e.g. 20254) for full 20-sector jobs, 9 occupation classes & monthly wages
        enoe_ss = self._dm("enoe_state_sector.json")
        # Pick latest Q4 (or latest quarter) that has non-empty Sector rows
        valid_q = sorted({int(r["Quarter ID"]) for r in enoe_ss if r.get("Quarter ID") and r.get("Workforce")})
        q4s = [q for q in valid_q if q % 10 == 4]
        target_q = q4s[-1] if q4s else (valid_q[-1] if valid_q else 20254)

        state_jobs: dict[str, dict[str, int]] = defaultdict(dict)
        state_wage_mxn: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in enoe_ss:
            if r.get("Quarter ID") != target_q:
                continue
            sid = r.get("State ID")
            sec = str(r.get("Sector ID") or "")
            ikey = SCIAN_SECTOR_MAP.get(sec)
            wf = float(r.get("Workforce") or 0)
            wg = float(r.get("Monthly Wage") or 0)
            if not sid or wf <= 0:
                continue
            ent = str(int(sid)).zfill(2)
            if ikey:
                state_jobs[ent][ikey] = state_jobs[ent].get(ikey, 0) + round(wf)
            if wg > 0:
                state_wage_mxn[ent][0] += wf * wg
                state_wage_mxn[ent][1] += wf

        state_occ: dict[str, dict[str, int]] = defaultdict(dict)
        for r in self._dm("enoe_state_occ.json"):
            if r.get("Quarter ID") != target_q:
                continue
            sid = r.get("State ID")
            cid = r.get("Category ID")
            wf = round(float(r.get("Workforce") or 0))
            if sid and cid and wf > 0:
                state_occ[str(int(sid)).zfill(2)][str(int(cid))] = wf

        metro_occ: dict[str, dict[str, int]] = defaultdict(dict)
        metro_wage_mxn: dict[str, float] = {}
        metro_w_acc: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in self._dm("enoe_metro_occ.json"):
            if r.get("Quarter ID") != target_q:
                continue
            mname = (r.get("Metro Area") or "").strip().lower()
            cid = r.get("Category ID")
            wf = float(r.get("Workforce") or 0)
            wg = float(r.get("Monthly Wage") or 0)
            if mname and cid and wf > 0:
                metro_occ[mname][str(int(cid))] = round(wf)
                if wg > 0:
                    metro_w_acc[mname][0] += wf * wg
                    metro_w_acc[mname][1] += wf
        for mname, (s, w) in metro_w_acc.items():
            if w > 0:
                metro_wage_mxn[mname] = round(s / w, 1)

        state_monthly_wage_mxn = {
            ent: round(s / w, 1) for ent, (s, w) in state_wage_mxn.items() if w > 0
        }

        print(
            f"    Economy: WB GDP {gdp_year} = ${nat_gdp_usd / 1e12:.2f}T USD (FX {fx_year}: {fx_mxn_per_usd:.2f} MXN/USD), "
            f"ENOE quarter {target_q}, {len(mun_va_mxn)} muns with CE2019 VA"
        )
        return {
            "vintage": f"INEGI Censos Económicos (SCIAN), ENOE {target_q // 10}-Q{target_q % 10} & World Bank {gdp_year}",
            "gdp_year": gdp_year,
            "enoe_quarter": target_q,
            "nat_gdp_usd": nat_gdp_usd,
            "fx_mxn_per_usd": fx_mxn_per_usd,
            "fx_year": fx_year,
            "_files": sorted(FILES.keys()),
            "state_va_mxn": dict(state_va_mxn),
            "state_ce_emp": dict(state_ce_emp),
            "state_ce_rem": dict(state_ce_rem),
            "state_ce_emp_tot": dict(state_ce_emp_tot),
            "mun_va_mxn": dict(mun_va_mxn),
            "mun_ce_emp": dict(mun_ce_emp),
            "mun_ce_rem": dict(mun_ce_rem),
            "mun_ind4": dict(mun_ind4),
            "ind4_titles": ind4_titles,
            "state_jobs": dict(state_jobs),
            "state_occ": dict(state_occ),
            "metro_occ": dict(metro_occ),
            "state_monthly_wage_mxn": state_monthly_wage_mxn,
            "metro_wage_mxn": metro_wage_mxn,
        }
