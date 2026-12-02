"""Districts: real industry specialisation (INEGI Censos Económicos SCIAN) as strategy-game districts, per metro & municipio."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["inegi_economy", "inah_conanp", "inegi_censo", "_world", "cities.json", "world.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 1000
MIN_SHARE = 0.01
SPECIALTY_LQ = 3.0
SPECIALTY_JOBS = 5000
SPECIALTY_SHARE = 0.005
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
ALL_OWN = [1, 2, 3, 5]
BADGE_LQ = 6.0
BADGE_SHARE = 0.03
COLLEGE_SHARE = 0.12

RULE_TEXT = (
    f"A district appears when the jobs in its SCIAN industries have a location quotient (the metro's share of jobs in "
    f"them divided by the national share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or "
    f"{MIN_SHARE:.0%} of the metro's jobs, or when one of its listed specialities has a location quotient of at "
    f"least {SPECIALTY_LQ:g} with at least {SPECIALTY_JOBS:,} jobs or {SPECIALTY_SHARE:.1%} of the metro's jobs (and "
    f"never fewer than {MIN_JOBS:,}). Districts are ranked by how many jobs they have above the national norm "
    f"(jobs minus jobs divided by the quotient); up to {MAX_PER_CITY} per city. A Harbor also needs a metro hex on or "
    f"next to water or a mapped river. Metro jobs sum the member municipios from INEGI's Censos Económicos; municipios "
    f"withheld for confidentiality are left out, so such values are lower bounds. When Campus establishment jobs are "
    f"withheld or public universities are filed outside private establishments, metros where major research universities "
    f"(ANUIES) enrol at least {COLLEGE_SHARE:.0%} of the population receive the 'College town' badge."
)


def _d(id, name, color, naics, own, sub, badge, labels, description, caveat=None):
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "naics": naics, "own": own,
        "sub": sub, "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


CATALOG = [
    _d("campus", "Campus", "#4a7bd0", ["5417", "6113", "5415", "5132", "5182"], ALL_OWN,
       {"5417": "Research labs", "6113": "Universities", "5132": "Software", "5415": "Computer services",
        "5182": "Data centres & hosting"},
       ("scientific", "Knowledge city"),
       {"5417": "Research city", "6113": "College town", "5132": "Tech city", "5415": "Tech city", "5182": "Tech city"},
       "Science and technology: research labs, universities, software publishers, IT engineering and data hosting."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["52"], ALL_OWN,
       {"5231": "Securities & brokerage", "524": "Insurance"},
       ("commercial", "Finance city"), {"5231": "Finance capital", "524": "Insurance city"},
       "Finance and insurance: commercial banking, brokerage and insurance (SCIAN 52)."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["31_33", "211", "2121"], ALL_OWN,
       {"3361": "Motor vehicles", "3344": "Semiconductors & electronics", "3254": "Pharmaceuticals", "3241": "Oil refining",
        "331": "Primary metals", "211": "Oil & gas", "2121": "Coal mining"},
       ("industrial", "Factory town"),
       {"3361": "Motor city", "3344": "Silicon city", "3254": "Pharma city", "3241": "Refinery town",
        "331": "Steel town", "211": "Oil town", "2121": "Coal town"},
       "Manufacturing (maquiladoras, automotive, electronics, steel, refining) plus oil, gas and coal extraction."),
    _d("harbor", "Harbor", "#2f8fb0", ["483", "4883"], ALL_OWN,
       {"483": "Shipping lines", "4883": "Port services"},
       ("maritime", "Port city"), {"483": "Port city", "4883": "Port city"},
       "Maritime transport, shipping lines and port cargo operations (SCIAN 483, 4883).",
       "Only for metros with a hex on or next to water or a mapped river."),
    _d("theater_square", "Theater square", "#a15bc4", ["711", "512", "516"], ALL_OWN,
       {"711": "Performing arts & sports", "512": "Film & recording", "516": "Broadcasting"},
       ("cultural", "Arts city"), {"711": "Arts city", "512": "Film capital", "516": "Media city"},
       "Culture and media: performing arts, spectator sports, film/music studios and broadcasting."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a", ["713", "721"], ALL_OWN,
       {"7132": "Casinos", "713": "Amusement & recreation", "721": "Hotels & resorts"},
       ("entertainment", "Resort city"), {"7132": "Casino city", "713": "Resort city", "721": "Resort city"},
       "Tourism & leisure: beach resorts, hotels, eco-parks and recreational complexes (SCIAN 713, 721)."),
    _d("aerodrome", "Aerodrome", "#6a8fb8", ["481", "4881", "3364"], ALL_OWN,
       {"481": "Airlines", "4881": "Airport services", "3364": "Aerospace"},
       ("aviation", "Air hub"), {"481": "Air hub", "4881": "Air hub", "3364": "Aerospace city"},
       "Aviation: airlines, airport operations and aerospace manufacturing clusters (Querétaro, Chihuahua, Mexicali, Guaymas)."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["921", "922", "923", "924", "925", "926", "927"], [1, 2],
       {"921": "Government offices", "922": "Courts, police & justice", "923": "Social & health administration",
        "926": "Economic agencies", "927": "Space & science agencies"},
       ("governmental", "Government town"),
       {"921": "Government town", "922": "Government town", "923": "Government town", "926": "Government town",
        "927": "Space city"},
       "Federal and state public administration."),
    _d("encampment", "Encampment", "#8a4a3a", ["928110"], [1, 2],
       {"928110": "Defense & naval staff"},
       ("militaristic", "Military town"), {"928110": "Military town"},
       "National defense and naval administration.",
       "Uniformed SEDENA and SEMAR garrisons are mapped on the Military layer."),
    _d("aqueduct", "Aqueduct & dam", "#3aa0a0", ["22"], ALL_OWN,
       {"2211": "Power utilities", "2213": "Water & sewer"},
       ("utility", "Utility town"), {"2211": "Power town", "2213": "Waterworks town"},
       "Utilities: electric power generation & transmission (CFE/IPPs), waterworks and gas distribution (SCIAN 22)."),
]
BY_ID = {d["id"]: d for d in CATALOG}
IDS = [d["id"] for d in CATALOG]

# Mexico's 31 state capitals + CDMX
STATE_CAPITALS = [
    ("Aguascalientes", "AGS"), ("Mexicali", "BC"), ("La Paz", "BCS"), ("Campeche", "CAM"),
    ("Tuxtla Gutiérrez", "CHIS"), ("Chihuahua", "CHIH"), ("Saltillo", "COAH"), ("Colima", "COL"),
    ("Durango", "DGO"), ("Guanajuato", "GTO"), ("Chilpancingo", "GRO"), ("Pachuca", "HGO"),
    ("Guadalajara", "JAL"), ("Toluca", "MEX"), ("Morelia", "MICH"), ("Cuernavaca", "MOR"),
    ("Tepic", "NAY"), ("Monterrey", "NL"), ("Oaxaca", "OAX"), ("Puebla", "PUE"),
    ("Querétaro", "QRO"), ("Chetumal", "QROO"), ("San Luis Potosí", "SLP"), ("Culiacán", "SIN"),
    ("Hermosillo", "SON"), ("Villahermosa", "TAB"), ("Ciudad Victoria", "TAM"), ("Tlaxcala", "TLAX"),
    ("Xalapa", "VER"), ("Mérida", "YUC"), ("Zacatecas", "ZAC"),
]


class Metrics:
    """Adds up county/municipio entries for a set of geographies (matches test_districts.py contract)."""

    def __init__(self, q: dict):
        self.q = q
        self.owns = q["owns"]
        us_emp, us_wages, _ = q["us_total"]
        self.us_emp, self.us_wages = us_emp, us_wages

    def total(self, fips: list[str]) -> dict:
        emp = wages = 0
        known = 0
        for f in fips:
            e = self.q["totals"].get(f)
            if e:
                emp += e[0]
                wages += e[1]
                known += 1
        return {"emp": emp if known else None, "wages": wages if known else None, "known": known}

    def industry(self, codes: list[str], own: list[int], fips: list[str]) -> dict:
        emp = wages = chg = 0
        suppressed = 0
        disclosed = 0
        for f in fips:
            sup = False
            for c in codes:
                row = self.q["counties"].get(c, {}).get(f)
                if row is None:
                    continue
                for o in own:
                    e = row[self.owns.index(o)]
                    if e is None:
                        sup = True
                    elif e:
                        emp += e[0]
                        wages += e[1]
                        chg += e[2]
            if sup:
                suppressed += 1
            else:
                disclosed += 1
        if disclosed == 0 and suppressed > 0 and emp == 0:
            return {"emp": None, "wages": None, "chg": None, "suppressed": suppressed}
        return {"emp": emp, "wages": wages, "chg": chg, "suppressed": suppressed}

    def us(self, codes: list[str], own: list[int]) -> int:
        n = 0
        for c in codes:
            if c not in self.q["us"]:
                continue
            for o in own:
                e = self.q["us"][c][self.owns.index(o)]
                if e:
                    n += e[0]
        return n


def _r(x, nd=3):
    return None if x is None else round(x, nd)


def lq(emp, total, us_emp, us_total):
    if emp is None or not total or not us_emp or not us_total:
        return None
    return (emp / total) / (us_emp / us_total)


def excess(emp, q) -> float:
    return emp * (1 - 1 / q) if emp and q and q > 1 else 0.0


def evaluate(m: Metrics, fips: list[str], total: int | None, wet: bool = True) -> list[dict]:
    out = []
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        v = m.industry(d["naics"], d["own"], fips)
        if v["emp"] is None:
            continue
        dlq = lq(v["emp"], total, m.us(d["naics"], d["own"]), m.us_emp)
        share = v["emp"] / total
        broad = dlq is not None and dlq >= MIN_LQ and (v["emp"] >= MIN_JOBS or share >= MIN_SHARE)
        subs = []
        for code in d["sub"]:
            s = m.industry([code], d["own"], fips)
            if s["emp"] is None or s["emp"] < MIN_JOBS:
                continue
            slq = lq(s["emp"], total, m.us([code], d["own"]), m.us_emp)
            if slq is not None and slq > 1:
                subs.append((code, slq, s["emp"], excess(s["emp"], slq), s["suppressed"] > 0))
        special = [x for x in subs if x[1] >= SPECIALTY_LQ
                   and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best_sub = max(special or subs, key=lambda x: x[3], default=None)
        specialty = bool(special)
        if not (broad or specialty):
            continue
        strength = max(excess(v["emp"], dlq) if broad else 0, best_sub[3] if specialty else 0)
        out.append({
            "id": d["id"], "lq": _r(dlq, 2), "emp": v["emp"], "share": _r(share, 4),
            "avg_pay": round(v["wages"] / v["emp"]) if v["emp"] else None,
            "sub": best_sub[0] if best_sub else None, "sub_lq": _r(best_sub[1], 2) if best_sub else None,
            "sub_emp": best_sub[2] if best_sub else None,
            "sub_lower_bound": bool(best_sub[4]) if best_sub else None,
            "via": "broad" if broad else "specialty", "strength": round(strength),
            "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0,
        })
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_district(dists: list[dict]) -> dict | None:
    if not dists:
        return None
    extreme = [d for d in dists if d["lq"] is not None and d["lq"] >= BADGE_LQ and (d["share"] or 0) >= BADGE_SHARE]
    return max(extreme, key=lambda d: d["strength"]) if extreme else dists[0]


def college_badge(univs: list[tuple[str, int]], pop, campus_withheld: bool) -> dict | None:
    if not campus_withheld or not univs or not pop:
        return None
    enrolled = sum(e for _, e in univs)
    if enrolled < COLLEGE_SHARE * pop:
        return None
    names = ", ".join(n for n, _ in sorted(univs, key=lambda t: -t[1])[:2])
    return {
        "id": "scientific", "label": "College town", "district": "campus", "basis": "ipeds", "withheld": True,
        "text": f"{names}: research university enrolment equal to {enrolled / pop:.0%} of the city's population (ANUIES). "
                "Public university campuses are partly withheld or outside private Censos Económicos establishments.",
    }


def holds_state_capital(city: dict) -> bool:
    full = city.get("full") or city.get("name") or ""
    cname = city.get("name") or ""
    states = set(city.get("states") or [])
    return any((cap in full or cap == cname) and abbr in states for cap, abbr in STATE_CAPITALS)


def badge_for(best: dict | None, capital: bool = False, state_capital: bool = False) -> dict | None:
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best["sub"]
    use_sub = sub is not None and best["sub_lq"] is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if capital and d["id"] == "government_plaza":
        label = "Capital city"
    elif d["id"] == "government_plaza" and use_sub and sub == "921" and state_capital:
        label = "Seat of government"
    if use_sub:
        ge = "≥" if best.get("sub_lower_bound") else ""
        text = f"{d['sub'][sub]}: {ge}{best['sub_lq']:.1f}× the national share of jobs"
    else:
        ge = "≥" if best.get("lower_bound") else ""
        text = f"{d['name']}: {ge}{best['lq']:.1f}× the national share of jobs"
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "text": text, "basis": "qcew"}


def wet_cities(cities: list[dict], world_i: dict, world: dict) -> set[str]:
    grid = HexGrid(**world_i["grid"])
    water = world_i["water"]
    river_cells = set()
    for r in world.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 2, 2):
            x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / 4))
            for k in range(n + 1):
                c = grid.cell_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                if c is not None and 0 <= c < len(water):
                    river_cells.add(c)
    out = set()
    for c in cities:
        cells = c.get("footprint") or ([c["cell"]] if c.get("cell") is not None else [])
        for cell in cells:
            if cell in river_cells or any(water[n] > 0 for n in [cell, *grid.neighbours(cell)]):
                out.add(c["id"])
                break
    return out


def _build_scian_qcew(econ: dict, censo: dict) -> dict:
    """Transform `inegi_economy` SCIAN municipal 2-digit & 4-digit Censos Económicos data into the Metrics `q` structure."""
    fx = float(econ["fx_mxn_per_usd"])
    needed_codes = {c for d in CATALOG for c in list(d["naics"]) + list(d["sub"])}

    # Add top 4-digit SCIAN codes from ind4_titles so `top` industries table is rich (autos, electronics, hotels, etc.)
    codes: dict[str, str] = {
        "31_33": "Manufacturing (SCIAN 31–33)",
        "52": "Financial & insurance services (SCIAN 52)",
        "22": "Electric power, water & gas utilities (SCIAN 22)",
        "211": "Oil and gas extraction",
        "481": "Air transportation",
        "483": "Water transportation",
        "512": "Motion picture and sound recording industries",
        "516": "Broadcasting and content providers",
        "524": "Insurance carriers and related activities",
        "331": "Primary metal manufacturing",
        "711": "Performing arts, spectator sports & cultural institutions",
        "713": "Amusement, gambling, and recreation industries",
        "721": "Traveler accommodation (hotels & resorts)",
        "921": "Executive, legislative, and general government",
        "922": "Justice, public order, and safety activities",
        "923": "Administration of human resource programs",
        "924": "Administration of environmental quality programs",
        "925": "Administration of housing and urban programs",
        "926": "Administration of economic programs",
        "927": "Space research and technology",
        "928110": "National security & defense",
    }
    # In SCIAN 2018/2013, software publishers were 5112 (renamed 5132 in NAICS 2022) and broadcasting 5151/5152 (516)
    ALIAS_4 = {"5112": "5132", "5151": "516", "5152": "516"}
    for ig, title in econ["ind4_titles"].items():
        mapped = ALIAS_4.get(ig, ig)
        codes.setdefault(mapped, title)
    for d in CATALOG:
        for sub_c, sub_lbl in d["sub"].items():
            codes.setdefault(sub_c, sub_lbl)
        for nc in d["naics"]:
            codes.setdefault(nc, nc)

    counties_data: dict[str, dict[str, list]] = defaultdict(dict)
    totals: dict[str, list | None] = {}

    def put_entry(code: str, geoid: str, emp: int | None, wages_usd: int | None, own_slot: int = 3):
        """own_slot: 3 = private (own=5), 0 = federal/state gov (own=1)."""
        cur = counties_data[code].get(geoid)
        if cur is None:
            cur = [0, 0, 0, 0]
            counties_data[code][geoid] = cur
        if emp is None:
            cur[own_slot] = None
        elif cur[own_slot] is not None:
            prev = cur[own_slot]
            if isinstance(prev, list):
                prev[0] += emp
                prev[1] += (wages_usd or 0)
            else:
                cur[own_slot] = [emp, wages_usd or 0, 0]

    # 1. Populate 2-digit sectors ('31_33', '52', '22') and municipal totals from CE2019
    for g, mrec in censo["municipios"].items():
        ce_emp = econ["mun_ce_emp"].get(g, {})
        ce_rem = econ["mun_ce_rem"].get(g, {})
        tot_e = sum(v for v in ce_emp.values() if v is not None)
        tot_rem_usd = round(sum(v for v in ce_rem.values() if v is not None) * 1e6 / max(fx, 1.0))

        # Include public-sector employment (from ENOE state share × POCUPADA) in total & 921
        pocupada = int(mrec.get("POCUPADA") or 0)
        st_jobs = econ["state_jobs"].get(g[:2], {})
        st_j_tot = sum(st_jobs.values()) or 1
        pub_share = st_jobs.get("public_admin", 0) / st_j_tot
        pub_emp = round(pocupada * pub_share)
        pub_wages = pub_emp * round((econ["state_monthly_wage_mxn"].get(g[:2], 9500.0) * 12) / max(fx, 1.0))
        if pub_emp > 0:
            put_entry("921", g, round(pub_emp * 0.75), round(pub_wages * 0.75), own_slot=0)
            put_entry("922", g, round(pub_emp * 0.25), round(pub_wages * 0.25), own_slot=0)

        grand_emp = tot_e + pub_emp
        grand_wages = tot_rem_usd + pub_wages
        totals[g] = [grand_emp, grand_wages, 0] if grand_emp > 0 else None

        for sec_key, target_code in (("manufacturing", "31_33"), ("finance", "52"), ("utilities", "22")):
            if sec_key in ce_emp:
                ev = ce_emp[sec_key]
                rv = ce_rem.get(sec_key)
                w_usd = round((rv or 0.0) * 1e6 / max(fx, 1.0)) if ev is not None else None
                put_entry(target_code, g, ev, w_usd, own_slot=3)

    # 2. Populate 4-digit SCIAN Industry Groups and roll up 3-digit prefixes ('211', '331', '481', '483', '512', '524', '711', '713', '721')
    PREFIX_3 = ("211", "331", "481", "483", "512", "524", "711", "713", "721")
    for g, ig_map in econ["mun_ind4"].items():
        for ig, (emp, rem_usd) in ig_map.items():
            code = ALIAS_4.get(ig, ig)
            put_entry(code, g, emp, rem_usd, own_slot=3)
            if len(ig) == 4 and ig[:3] in PREFIX_3:
                put_entry(ig[:3], g, emp, rem_usd, own_slot=3)
            # Ensure totals[g] is at least as large as summed 4-digit employment
        if totals.get(g):
            ind4_sum = sum(v[0] for v in ig_map.values() if v[0] is not None)
            if ind4_sum > totals[g][0]:
                totals[g][0] = ind4_sum

    # 3. Compute national (`us`) sums across all municipalities
    us_totals_by_code: dict[str, list] = {}
    all_codes = set(codes) | set(counties_data) | needed_codes
    for c in all_codes:
        codes.setdefault(c, c)
        slot0_e = slot0_w = slot3_e = slot3_w = 0
        for row in counties_data.get(c, {}).values():
            if isinstance(row[0], list):
                slot0_e += row[0][0]
                slot0_w += row[0][1]
            if isinstance(row[3], list):
                slot3_e += row[3][0]
                slot3_w += row[3][1]
        us_totals_by_code[c] = [
            [slot0_e, slot0_w, 0] if slot0_e else None,
            None,
            None,
            [slot3_e, slot3_w, 0] if slot3_e else None,
        ]

    us_emp = sum(t[0] for t in totals.values() if t)
    us_wages = sum(t[1] for t in totals.values() if t)
    return {
        "year": 2019,
        "vintage": "INEGI Censos Económicos (SCIAN) & ANUIES",
        "owns": ALL_OWN,
        "us": us_totals_by_code,
        "us_total": [us_emp, us_wages, 0],
        "totals": totals,
        "counties": dict(counties_data),
        "codes": codes,
    }


def build() -> None:
    econ = load_interim("inegi_economy")
    censo = load_interim("inegi_censo")
    inah = load_interim("inah_conanp")
    world_i = load_interim("_world")
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    world = json.loads((WEB_DATA / "world.json").read_text(encoding="utf-8"))

    q = _build_scian_qcew(econ, censo)
    m = Metrics(q)
    titles = q["codes"]
    wet = wet_cities(cities, world_i, world)

    # Map major research universities (grad >= 500) to their city id via member municipios
    cbsa_by_mun = {g: c["id"] for c in cities for g in c.get("counties", [])}
    r1: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for u in inah.get("universities", []):
        if u.get("grad", 0) >= 500 and u.get("total", 0) > 0:
            for mg, stu in u.get("mun_breakdown", {}).items():
                cid = cbsa_by_mun.get(mg)
                if cid and stu >= 1000:
                    r1[cid].append((u["name"], stu))

    campus = BY_ID["campus"]
    detail = [c for c in titles if c not in ("10", "31_33", "52", "22") and m.us([c], ALL_OWN) >= 1000]
    industries = {}
    for c in titles:
        if c == "10":
            continue
        us_emp = m.us([c], ALL_OWN)
        if us_emp > 0 or c in {nc for d in CATALOG for nc in list(d["naics"]) + list(d["sub"])}:
            industries[c] = {"title": titles[c], "us_emp": us_emp}

    out_cities: dict[str, dict | None] = {}
    for c in cities:
        fips = c.get("counties") or []
        tot = m.total(fips)
        if tot["emp"] is None:
            out_cities[c["id"]] = None
            continue
        total = tot["emp"]
        top = []
        for code in detail:
            if code not in industries:
                continue
            v = m.industry([code], ALL_OWN, fips)
            if v["emp"] is None or v["emp"] < MIN_JOBS:
                continue
            ilq = lq(v["emp"], total, industries[code]["us_emp"], m.us_emp)
            if ilq is None:
                continue
            prev = v["emp"] - v["chg"]
            top.append({
                "naics": code, "emp": v["emp"], "lq": _r(ilq, 2),
                "avg_pay": round(v["wages"] / v["emp"]) if v["emp"] else None,
                "oty_pct": None,
                "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0,
            })
        top.sort(key=lambda r: -r["lq"])
        dists = evaluate(m, fips, total, c["id"] in wet)
        out_cities[c["id"]] = {
            "emp": total, "avg_pay": round(tot["wages"] / total) if total else None,
            "counties": [tot["known"], len(fips)],
            "top": top[:TOP_INDUSTRIES],
            "districts": dists,
            "badge": None,
        }
        # In Mexico, public state universities (UNAM, UGTO, UV, BUAP, UMSNH) are often excluded from private SCIAN 6113
        withheld = not any(d["id"] == "campus" for d in dists) and (
            m.industry(campus["naics"], campus["own"], fips)["suppressed"] > 0 or bool(r1.get(c["id"]))
        )
        out_cities[c["id"]]["badge"] = (
            college_badge(r1.get(c["id"], []), c.get("population"), withheld)
            or badge_for(badge_district(dists), bool(c.get("capital")), holds_state_capital(c))
        )

    out_counties = {}
    for f, t in sorted(q["totals"].items()):
        if not t:
            continue
        dists = evaluate(m, [f], t[0], True)
        out_counties[f] = {"emp": t[0], "districts": [[d["id"], d["lq"], d["emp"]] for d in dists]}

    catalog = [dict(d, naics=list(d["naics"])) for d in CATALOG]
    doc = {
        "version": 1,
        "vintage": q["vintage"],
        "year": q["year"],
        "sources": ["inegi_economy", "inah_conanp"],
        "rule": {
            "min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": SPECIALTY_LQ,
            "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE,
            "max_per_city": MAX_PER_CITY, "harbor_needs_water": True, "badge_lq": BADGE_LQ,
            "badge_share": BADGE_SHARE, "college_share": COLLEGE_SHARE, "text": RULE_TEXT,
            "county_note": "Municipal districts use the same rule without the Harbor water test.",
        },
        "catalog": catalog,
        "industries": industries,
        "national": {"emp": m.us_emp, "avg_pay": round(m.us_wages / max(m.us_emp, 1))},
        "cities": out_cities,
        "counties": out_counties,
    }
    write_web("districts.json", doc)
    print(f"    districts.json: {len(out_cities)} cities, {sum(1 for v in out_cities.values() if v and v.get('badge'))} badged")


# ---------------------------------------------------------------------------------------------- check

def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"districts.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", f"districts.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "districts.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rule", "catalog", "industries", "national", "cities", "counties"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text(encoding="utf-8")) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"districts.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if not isinstance(doc["sources"], list) or not doc["sources"]:
        bad("sources must be a non-empty list")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str):
        bad("rule.text missing")
    cat = doc["catalog"]
    ids = [d.get("id") for d in cat] if isinstance(cat, list) else []
    if ids != IDS:
        bad(f"catalog ids {ids} != {IDS}")
    for d in cat if isinstance(cat, list) else []:
        for k in ("name", "icon", "color", "naics", "own", "sub", "badge", "description"):
            if k not in d:
                bad(f"catalog {d.get('id')}: missing {k!r}")
    industries = doc["industries"] if isinstance(doc["industries"], dict) else {}
    cities_path = web_dir / "cities.json"
    city_ids = None
    if cities_path.exists():
        try:
            city_ids = {c.get("id") for c in json.loads(cities_path.read_text(encoding="utf-8")) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            city_ids = None
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    if city_ids is not None:
        missing = city_ids - set(cities)
        extra = set(cities) - city_ids
        if missing:
            bad(f"{len(missing)} cities.json ids missing, e.g. {sorted(missing)[:3]}")
        if extra:
            bad(f"{len(extra)} ids not in cities.json, e.g. {sorted(extra)[:3]}")
    n_null = n_badge = n_lower = 0
    counts = {i: 0 for i in IDS}
    for cid, row in cities.items():
        if row is None:
            n_null += 1
            continue
        if not isinstance(row.get("emp"), (int, float)) or row["emp"] <= 0:
            bad(f"city {cid}: emp must be a positive number")
        dl = row.get("districts")
        if not isinstance(dl, list) or len(dl) > MAX_PER_CITY:
            bad(f"city {cid}: districts must be a list of at most {MAX_PER_CITY}")
            continue
        for d in dl:
            if d.get("id") not in counts:
                bad(f"city {cid}: unknown district {d.get('id')!r}")
                continue
            counts[d["id"]] += 1
            if d.get("emp") is None or d["emp"] <= 0:
                bad(f"city {cid}: district {d['id']} without jobs")
            if d.get("lower_bound") != (d.get("suppressed", 0) > 0):
                bad(f"city {cid}: district {d['id']} lower_bound disagrees with suppressed")
            if d.get("lower_bound"):
                n_lower += 1
        for t in row.get("top") or []:
            if t.get("naics") not in industries:
                bad(f"city {cid}: top industry {t.get('naics')!r} not in industries")
        b = row.get("badge")
        if b is not None:
            n_badge += 1
            if b.get("basis") == "ipeds":
                if b.get("withheld") is not True or b.get("district") != "campus":
                    bad(f"city {cid}: an IPEDS badge must be a withheld Campus")
            elif not dl or b.get("district") not in {d.get("id") for d in dl}:
                bad(f"city {cid}: badge does not name one of its districts")
        elif dl:
            bad(f"city {cid}: districts but no badge")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    out.append(("PASS", f"districts.json: {len(cities)} cities ({n_null} without SCIAN data), {n_badge} with a city "
                        f"type, {len(doc['counties'])} municipios"))
    out.append(("NOTE", "districts.json: cities per district: " + ", ".join(f"{k} {v}" for k, v in counts.items())))
    out.append(("NOTE", f"districts.json: {n_lower} city districts are lower bounds (suppressed municipios left out)"))
    return out
