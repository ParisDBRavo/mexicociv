"""DataMéxico (Secretaría de Economía / INEGI / CONAPO): SUN urban system, metro series, projections,
commute mode & travel time, education levels, foreign-born residents, and 72 indigenous languages by municipality.
"""

from __future__ import annotations

import json
from collections import defaultdict

from ..core.source import Source, SourceInfo

BASE = "https://www.economia.gob.mx/apidatamexico/tesseract/data.jsonrecords?"

QUERIES = {
    "sun_municipios.json": "cube=inegi_population&drilldowns=National+Urban+System,Municipality+SUN,Year&measures=Population",
    "metro_series.json": "cube=conapo_metro_area_population&drilldowns=Metro+Area,Year&measures=Population",
    "state_proj.json": "cube=population_projection&drilldowns=State,Year&measures=Projected+Population",
    "commute_mode.json": "cube=inegi_population&drilldowns=Municipality,Work+Mean,Year&measures=Population",
    "commute_time.json": "cube=inegi_population&drilldowns=Municipality,Time+to+Work,Year&measures=Population",
    "education.json": "cube=inegi_population&drilldowns=Municipality,Academic+Degree,Year&measures=Population",
    "foreign_migrant.json": "cube=inegi_population&drilldowns=Municipality,Foreign+Migrant,Year&measures=Population",
    "indigenous_dialects.json": "cube=inegi_population&drilldowns=Municipality,Indigenous+Dialect,Year&measures=Population",
}

# Travel-time bracket midpoints (minutes, one-way) for workers who travel to work (IDs 1..5).
TIME_MIDPOINTS = {1: 10.0, 2: 23.0, 3: 45.0, 4: 85.0, 5: 135.0}


def _geoid(mun_id) -> str | None:
    if mun_id is None:
        return None
    s = str(int(mun_id)).zfill(5)
    return s if len(s) == 5 and "01" <= s[:2] <= "32" else None


def sun_to_5digit(sun_id: str) -> tuple[str, bool] | None:
    """Convert official 5-char SUN code ('M09.01' / 'M0901', 'C0101', 'P3208') → (5-digit string, is_metro)."""
    s = (sun_id or "").replace(".", "").strip().upper()
    if len(s) != 5 or s[0] not in ("M", "C", "P") or not s[1:].isdigit():
        return None
    prefix = {"M": "9", "C": "8", "P": "7"}[s[0]]
    return prefix + s[1:], (s[0] == "M")


class DataMexicoCenso(Source):
    info = SourceInfo(
        id="datamexico_censo",
        title="Censo 2020 Extended Questionnaire, Sistema Urbano Nacional (SUN) & CONAPO Projections",
        publisher="Secretaría de Economía (DataMéxico) / INEGI / CONAPO / SEDATU",
        homepage="https://www.economia.gob.mx/datamexico/",
        license="Libre Uso MX (Datos Abiertos Gobierno de México)",
        description="Extended 2020 Census municipal tables (commute means, travel time to work, educational degrees, "
        "foreign-born residents, and speaker counts across 72 indigenous languages), official Sistema Urbano Nacional "
        "(SUN) metropolitan/urban delineations, and CONAPO population projections (2020–2025).",
        used_for=[
            "Metropolitan & urban city delineations (SUN)",
            "Population growth (2020–2025) & metro history",
            "Citizen commute, education & nativity mixes",
            "Dominant indigenous language categorical lens",
        ],
    )

    def fetch(self, force=False):
        for fname, query in QUERIES.items():
            self.download(BASE + query, fname, force=force)

    def _rows(self, fname: str) -> list[dict]:
        return json.loads((self.raw_dir / fname).read_text(encoding="utf-8")).get("data", [])

    def process(self):
        # 1. Sistema Urbano Nacional (SUN) cities & metros (2020)
        sun_cities: dict[str, dict] = {}
        for r in self._rows("sun_municipios.json"):
            if r.get("Year") not in (2020, None):
                continue
            conv = sun_to_5digit(str(r.get("National Urban System ID") or ""))
            g = _geoid(r.get("Municipality SUN ID"))
            if not conv or not g:
                continue
            cid, is_metro = conv
            rec = sun_cities.setdefault(cid, {
                "id": cid,
                "sun_id": str(r.get("National Urban System ID")),
                "name": (r.get("National Urban System") or "").strip(),
                "metro": is_metro,
                "counties": [],
                "mun_pop": {},
            })
            if g not in rec["counties"]:
                rec["counties"].append(g)
            rec["mun_pop"][g] = int(r.get("Population") or 0)
        for rec in sun_cities.values():
            rec["counties"].sort()

        # 2. CONAPO Metro historical population series (2000..2020) matched by normalized name
        metro_hist: dict[str, dict[str, int]] = defaultdict(dict)
        for r in self._rows("metro_series.json"):
            mname = (r.get("Metro Area") or "").strip()
            yr = r.get("Year")
            pop = r.get("Population")
            if mname and yr and pop:
                metro_hist[mname.lower()][str(int(yr))] = round(pop)

        # 3. CONAPO State & National population projections (2020..2025)
        state_proj: dict[str, dict[str, int]] = defaultdict(dict)
        nat_proj: dict[str, int] = defaultdict(int)
        for r in self._rows("state_proj.json"):
            yr = r.get("Year")
            sid = r.get("State ID")
            pop = r.get("Projected Population")
            if yr and sid and pop and 2015 <= int(yr) <= 2026:
                ent = str(int(sid)).zfill(2)
                if "01" <= ent <= "32":
                    state_proj[ent][str(int(yr))] = state_proj[ent].get(str(int(yr)), 0) + round(pop)
                    nat_proj[str(int(yr))] += round(pop)

        # 4. Commute mode + work-from-home + travel time by municipality (2020)
        wfh_by_mun: dict[str, int] = defaultdict(int)
        commute_mins: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])  # [weighted_sum, workers]
        for r in self._rows("commute_time.json"):
            if r.get("Year") not in (2020, None):
                continue
            g = _geoid(r.get("Municipality ID"))
            tid = r.get("Time to Work ID")
            pop = float(r.get("Population") or 0)
            if not g or pop <= 0:
                continue
            if tid == 7:
                wfh_by_mun[g] += round(pop)
            elif tid in TIME_MIDPOINTS:
                commute_mins[g][0] += pop * TIME_MIDPOINTS[tid]
                commute_mins[g][1] += pop

        commute_by_mun: dict[str, dict[str, int]] = defaultdict(lambda: {
            "drove_alone": 0, "carpool": 0, "transit": 0, "walk": 0, "other": 0, "home": 0
        })
        for r in self._rows("commute_mode.json"):
            if r.get("Year") not in (2020, None):
                continue
            g = _geoid(r.get("Municipality ID"))
            wid = r.get("Work Mean ID")
            pop = round(float(r.get("Population") or 0))
            if not g or pop <= 0:
                continue
            if wid == 3:
                commute_by_mun[g]["drove_alone"] += pop
            elif wid == 4:
                commute_by_mun[g]["carpool"] += pop
            elif wid in (1, 2):
                commute_by_mun[g]["transit"] += pop
            elif wid == 6:
                commute_by_mun[g]["walk"] += pop
            elif wid in (5, 7):
                commute_by_mun[g]["other"] += pop
        for g, wfh in wfh_by_mun.items():
            commute_by_mun[g]["home"] = wfh

        mean_commute_mun = {
            g: round(s / w, 1) for g, (s, w) in commute_mins.items() if w > 0
        }

        # 5. Education degrees by municipality (2020)
        edu_by_mun: dict[str, dict[str, int]] = defaultdict(lambda: {
            "less_than_hs": 0, "high_school": 0, "some_college": 0, "bachelors": 0, "graduate": 0
        })
        for r in self._rows("education.json"):
            if r.get("Year") not in (2020, None):
                continue
            g = _geoid(r.get("Municipality ID"))
            aid = r.get("Academic Degree ID")
            pop = round(float(r.get("Population") or 0))
            if not g or pop <= 0 or aid in (0, 1, 99, None):
                continue
            if aid in (2, 3, 6, 7, 9):
                edu_by_mun[g]["less_than_hs"] += pop
            elif aid in (4, 5):
                edu_by_mun[g]["high_school"] += pop
            elif aid == 8:
                edu_by_mun[g]["some_college"] += pop
            elif aid in (10, 11):
                edu_by_mun[g]["bachelors"] += pop
            elif aid in (12, 13, 14):
                edu_by_mun[g]["graduate"] += pop

        # 6. Foreign-born residents by municipality (2020)
        foreign_by_mun: dict[str, dict[str, int]] = defaultdict(lambda: {"foreign": 0, "total": 0})
        for r in self._rows("foreign_migrant.json"):
            if r.get("Year") not in (2020, None):
                continue
            g = _geoid(r.get("Municipality ID"))
            fid = r.get("Foreign Migrant ID")
            pop = round(float(r.get("Population") or 0))
            if not g or pop <= 0:
                continue
            foreign_by_mun[g]["total"] += pop
            if fid == 1:
                foreign_by_mun[g]["foreign"] += pop

        # 7. Indigenous languages by municipality (2020)
        indig_by_mun: dict[str, dict[str, int]] = defaultdict(dict)
        dialect_totals: dict[str, int] = defaultdict(int)
        for r in self._rows("indigenous_dialects.json"):
            if r.get("Year") not in (2020, None):
                continue
            g = _geoid(r.get("Municipality ID"))
            dname = (r.get("Indigenous Dialect") or "").strip()
            pop = round(float(r.get("Population") or 0))
            if not g or not dname or dname.lower() in ("undefined", "not specified", "no especificado") or pop <= 0:
                continue
            indig_by_mun[g][dname] = indig_by_mun[g].get(dname, 0) + pop
            dialect_totals[dname] += pop

        print(f"    SUN cities: {len(sun_cities)}, commute muns: {len(commute_by_mun)}, indigenous muns: {len(indig_by_mun)}")
        return {
            "vintage": "INEGI Censo 2020 (Cuestionario Ampliado), SUN 2020 & CONAPO Projections (2020–2025)",
            "_files": sorted(QUERIES.keys()),
            "sun_cities": sun_cities,
            "metro_hist": dict(metro_hist),
            "state_proj": dict(state_proj),
            "nat_proj": dict(nat_proj),
            "commute_by_mun": dict(commute_by_mun),
            "mean_commute_mun": mean_commute_mun,
            "edu_by_mun": dict(edu_by_mun),
            "foreign_by_mun": dict(foreign_by_mun),
            "indig_by_mun": dict(indig_by_mun),
            "dialect_totals": dict(dialect_totals),
        }
