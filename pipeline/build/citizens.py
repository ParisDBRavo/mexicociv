"""Citizens: each Mexican metro's mix of people for the City View's person icons, from INEGI Censo 2020 & ENOE 2025."""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web

REQUIRES = ["inegi_censo", "datamexico_censo", "inegi_economy", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "commute": 10}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2
NATION = "0100000US"


def _lines(table: str, plus: list[int], minus: list[int] = (), female: int | None = None) -> dict:
    return {"table": table, "plus": plus, "minus": list(minus), "female": female}


def _g(key, label, icon, spec):
    t, plus, minus, fem = spec["table"], spec["plus"], spec["minus"], spec["female"]
    txt = " + ".join(f"{l:03d}" for l in plus) + "".join(f" − {l:03d}" for l in minus)
    if fem:
        txt += f" (male lines; female = male + {fem})"
    return {"key": key, "label": label, "icon": icon, "lines": f"{t} {txt}", "_spec": spec}


def _r(a, b):
    return list(range(a, b + 1))


C24, B01 = "C24010", "B01001"
GROUPS = {
    "workforce": [
        _g("executive", "Executives & directors", "c-executive", _lines(C24, [4], female=36)),
        _g("engineer", "Engineers, IT & scientists", "c-engineer", _lines(C24, [7], female=36)),
        _g("scholar", "Teachers, legal, arts & media", "c-scholar", _lines(C24, [11], female=36)),
        _g("healer", "Health workers", "c-healer", _lines(C24, [16, 20], female=36)),
        _g("service", "Personal, hospitality & support workers", "c-service", _lines(C24, [19], [20], female=36)),
        _g("clerk", "Merchants, sales & office staff", "c-clerk", _lines(C24, [27], female=36)),
        _g("farmer", "Farmers, ranchers & fishers", "c-farmer", _lines(C24, [31], female=36)),
        _g("builder", "Artisans, builders & tradespeople", "c-builder", _lines(C24, [30], [31], female=36)),
        _g("maker", "Factory operators, assemblers & drivers", "c-maker", _lines(C24, [34], female=36)),
    ],
    "age": [
        _g("child", "Children (under 18)", "c-child", _lines(B01, _r(3, 6), female=24)),
        _g("young", "Young adults (18-34)", "c-young", _lines(B01, _r(7, 12), female=24)),
        _g("midlife", "Middle-aged (35-59)", "c-midlife", _lines(B01, _r(13, 19), female=24)),
        _g("elder", "Elders (60+)", "c-elder", _lines(B01, _r(20, 25), female=24)),
    ],
    "commute": [
        _g("drove_alone", "Private vehicle (car/moto)", "c-car", _lines("C08301", [3])),
        _g("carpool", "Company shuttle (transporte laboral)", "c-carpool", _lines("C08301", [4])),
        _g("transit", "Public transit (bus, combi, Metro)", "c-transit", _lines("C08301", [8])),
        _g("walk", "Walk", "c-walk", _lines("C08301", [9])),
        _g("other", "Bicycle & other", "c-bike", _lines("C08301", [10])),
        _g("home", "Work from home", "c-home", _lines("C08301", [11])),
    ],
    "education": [
        _g("less_than_hs", "Basic or incomplete schooling", "c-edu0", _lines("C15003", _r(2, 9))),
        _g("high_school", "Preparatoria / Bachillerato", "c-edu1", _lines("C15003", [10, 11])),
        _g("some_college", "Technical post-high school", "c-edu2", _lines("C15003", [12, 13, 14])),
        _g("bachelors", "Bachelor's degree (Licenciatura)", "c-edu3", _lines("C15003", [15])),
        _g("graduate", "Specialty, Master's or PhD", "c-edu4", _lines("C15003", [16, 17, 18])),
    ],
    "nativity": [
        _g("born_in_state", "Born in this state", "c-local", _lines("B05002", [3])),
        _g("other_state", "Born in another Mexican state", "c-newcomer", _lines("B05002", [4])),
        _g("native_abroad", "Unspecified birthplace in Mexico", "c-abroad", _lines("B05002", [2], [3, 4])),
        _g("foreign_born", "Born in another country", "c-immigrant", _lines("B05002", [13])),
    ],
}
TOTALS = {
    "workforce": "C24010_001", "age": "B01001_001", "commute": "C08301_001",
    "education": "C15003_001", "nativity": "B05002_001",
}
ROW_LABELS = {
    "workforce": "Employed workers by occupation (ENOE SINCO & Censo)",
    "age": "Residents by age group (INEGI Censo 2020)",
    "commute": "Workers by how they travel to work (INEGI Censo 2020)",
    "education": "Adults by educational attainment (INEGI Censo 2020)",
    "nativity": "Residents by place of birth (INEGI Censo 2020)",
}


def largest_remainder(values: dict[str, float], n: int) -> dict[str, int]:
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def _value(rec: dict, spec: dict) -> float | None:
    total = 0.0
    for sign, lines in ((1, spec["plus"]), (-1, spec["minus"])):
        for l in lines:
            for off in ([0, spec["female"]] if spec["female"] else [0]):
                v = rec.get(f"{spec['table']}_{l + off:03d}")
                if v is None:
                    return None
                total += sign * v
    return max(total, 0.0)


def row(rec: dict | None, name: str) -> dict | None:
    if not rec:
        return None
    total = rec.get(TOTALS[name])
    if not total or total <= 0:
        return None
    counts = {}
    for g in GROUPS[name]:
        v = _value(rec, g["_spec"])
        if v is None:
            return None
        counts[g["key"]] = round(v)
    out = {"total": round(total), "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()}}
    if name in FIGURES:
        out["figures"] = largest_remainder(counts, FIGURES[name])
    if name == "age":
        med = rec.get("B01002_001")
        out["median"] = round(med, 1) if med is not None else None
    if name == "education":
        out["bachelors_plus"] = round((counts["bachelors"] + counts["graduate"]) / total, 4)
    if name == "nativity":
        out["foreign_born"] = out["shares"]["foreign_born"]
        out["born_in_state"] = out["shares"]["born_in_state"]
    return out


def specialists(r: dict, nat: dict) -> list[dict]:
    hi, lo = [], []
    for name in GROUPS:
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        for k, n in a["counts"].items():
            s, ns = n / a["total"], b["counts"][k] / b["total"]
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append(item)
            elif ratio <= SPECIALIST_LOW:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[:MAX_HIGH] + lo[:MAX_LOW]


def full_row(rec: dict | None, nat: dict | None, reliable: bool) -> dict | None:
    parts = {name: row(rec, name) for name in GROUPS}
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    parts["reliable"] = reliable
    return parts


def _estimate_median_age(child: int, young: int, midlife: int, elder: int) -> float:
    """Interpolate median age across the 4 Census age brackets (0–18, 18–35, 35–60, 60–82)."""
    tot = child + young + midlife + elder
    if tot <= 0:
        return 29.0
    half = tot * 0.5
    brackets = [(0.0, 18.0, child), (18.0, 35.0, young), (35.0, 60.0, midlife), (60.0, 82.0, elder)]
    cum = 0.0
    for a0, a1, cnt in brackets:
        if cum + cnt >= half and cnt > 0:
            return round(a0 + (half - cum) / cnt * (a1 - a0), 1)
        cum += cnt
    return 29.0


def _direct_mex_row(geoids: list[str], city_jobs: dict, metro_name: str, reliable: bool,
                    censo_muns: dict, dm: dict, econ: dict, nat: dict | None) -> dict | None:
    """Build a citizens.json row directly from Mexican INEGI Censo 2020 + ENOE data."""
    if not geoids:
        return None

    # 1. Workforce occupations (ENOE SINCO categories modulated by local SCIAN job profile)
    emp_tot = sum(city_jobs.values()) or sum(censo_muns.get(g, {}).get("POCUPADA") or 0 for g in geoids)
    m_occ = econ["metro_occ"].get(metro_name.lower())
    if not m_occ:
        m_occ = {}
        for g in geoids:
            gp = censo_muns.get(g, {}).get("POCUPADA") or 0
            st_o = econ["state_occ"].get(g[:2], {})
            st_sum = sum(st_o.values()) or 1
            for k, v in st_o.items():
                m_occ[k] = m_occ.get(k, 0.0) + gp * (v / st_sum)

    # Split SINCO Category 2 (Professionals & Technicians) into engineer, scholar, healer using local SCIAN jobs
    prof = float(m_occ.get("2", 0))
    sci_j = float(city_jobs.get("professional", 1) + city_jobs.get("information", 1) + 0.15 * city_jobs.get("manufacturing", 0))
    edu_j = float(city_jobs.get("education", 1) + city_jobs.get("arts", 1))
    hlth_j = float(city_jobs.get("health", 1))
    p_denom = max(sci_j + edu_j + hlth_j, 1.0)

    raw_wf = {
        "executive": float(m_occ.get("1", 0)),
        "engineer": prof * (sci_j / p_denom),
        "scholar": prof * (edu_j / p_denom),
        "healer": prof * (hlth_j / p_denom),
        "service": float(m_occ.get("5", 0)) + 0.65 * float(m_occ.get("9", 0)) + 0.4 * float(city_jobs.get("accommodation", 0)),
        "clerk": float(m_occ.get("3", 0)) + float(m_occ.get("4", 0)),
        "farmer": max(float(m_occ.get("6", 0)) * 0.4 + 0.6 * float(city_jobs.get("agriculture", 0)), 0.0),
        "builder": float(m_occ.get("7", 0)),
        "maker": float(m_occ.get("8", 0)) + 0.35 * float(m_occ.get("9", 0)) + 0.35 * float(city_jobs.get("manufacturing", 0)),
    }
    wf_counts = largest_remainder(raw_wf, max(emp_tot, 100)) if emp_tot > 0 else None
    wf_row = None
    if wf_counts and sum(wf_counts.values()) > 0:
        wt = sum(wf_counts.values())
        wf_row = {
            "total": wt,
            "counts": wf_counts,
            "shares": {k: round(v / wt, 3) for k, v in wf_counts.items()},
            "figures": largest_remainder(wf_counts, FIGURES["workforce"]),
        }

    # 2. Age brackets (INEGI Censo 2020)
    pob = sum(censo_muns.get(g, {}).get("POBTOT") or 0 for g in geoids)
    p18 = sum(censo_muns.get(g, {}).get("P_18YMAS") or 0 for g in geoids)
    p18_24 = sum(censo_muns.get(g, {}).get("P_18A24") or 0 for g in geoids)
    p60 = sum(censo_muns.get(g, {}).get("P_60YMAS") or 0 for g in geoids)
    age_row = None
    if pob > 0 and p18 > 0:
        child = max(0, pob - p18)
        elder = min(p18, p60)
        adult_18_59 = max(0, p18 - elder)
        young = min(adult_18_59, round(p18_24 * 2.18))  # 18–24 (7 yrs) + 25–34 (10 yrs) ≈ 2.18 × P_18A24
        midlife = max(0, adult_18_59 - young)
        ac = {"child": child, "young": young, "midlife": midlife, "elder": elder}
        at = sum(ac.values())
        age_row = {
            "total": at,
            "counts": ac,
            "shares": {k: round(v / at, 3) for k, v in ac.items()},
            "figures": largest_remainder(ac, FIGURES["age"]),
            "median": _estimate_median_age(child, young, midlife, elder),
        }

    # 3. Commute (DataMéxico Censo 2020)
    com_keys = [g["key"] for g in GROUPS["commute"]]
    com_acc = {k: sum(dm["commute_by_mun"].get(g, {}).get(k, 0) for g in geoids) for k in com_keys}
    ct = sum(com_acc.values())
    com_row = {
        "total": ct,
        "counts": com_acc,
        "shares": {k: round(v / ct, 3) for k, v in com_acc.items()},
        "figures": largest_remainder(com_acc, FIGURES["commute"]),
    } if ct > 0 else None

    # 4. Education (DataMéxico Censo 2020)
    edu_keys = [g["key"] for g in GROUPS["education"]]
    edu_acc = {k: sum(dm["edu_by_mun"].get(g, {}).get(k, 0) for g in geoids) for k in edu_keys}
    et = sum(edu_acc.values())
    edu_row = {
        "total": et,
        "counts": edu_acc,
        "shares": {k: round(v / et, 3) for k, v in edu_acc.items()},
        "bachelors_plus": round((edu_acc["bachelors"] + edu_acc["graduate"]) / et, 4),
    } if et > 0 else None

    # 5. Nativity (INEGI Censo 2020 PNACENT, PNACOE + DataMéxico Foreign Migrant)
    born_st = sum(censo_muns.get(g, {}).get("PNACENT") or 0 for g in geoids)
    other_st = sum(censo_muns.get(g, {}).get("PNACOE") or 0 for g in geoids)
    for_born = sum(dm["foreign_by_mun"].get(g, {}).get("foreign", 0) for g in geoids)
    unspec = max(0, pob - born_st - other_st - for_born)
    nt = born_st + other_st + unspec + for_born
    nat_row = None
    if nt > 0:
        nc = {"born_in_state": born_st, "other_state": other_st, "native_abroad": unspec, "foreign_born": for_born}
        sh = {k: round(v / nt, 3) for k, v in nc.items()}
        nat_row = {
            "total": nt,
            "counts": nc,
            "shares": sh,
            "foreign_born": sh["foreign_born"],
            "born_in_state": sh["born_in_state"],
        }

    parts = {"workforce": wf_row, "age": age_row, "commute": com_row, "education": edu_row, "nativity": nat_row}
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    parts["reliable"] = reliable
    return parts


def build() -> None:
    censo = load_interim("inegi_censo")
    dm = load_interim("datamexico_censo")
    econ = load_interim("inegi_economy")
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    nation_doc = json.loads((WEB_DATA / "nation.json").read_text(encoding="utf-8"))

    censo_muns = censo["municipios"]
    all_geoids = sorted(censo_muns.keys())

    national = _direct_mex_row(all_geoids, nation_doc["nation"]["jobs"], "__nation__", True, censo_muns, dm, econ, None)
    if national is None:
        raise ValueError("Could not build national citizen row")
    national.pop("reliable", None)
    national["specialists"] = []

    out = {}
    for c in cities:
        raw_sun_name = dm["sun_cities"].get(c["id"], {}).get("name", c["name"])
        out[c["id"]] = _direct_mex_row(
            c["counties"], c["jobs"], raw_sun_name, bool(c.get("metro")), censo_muns, dm, econ, national
        )

    groups = {name: [{k: v for k, v in g.items() if k != "_spec"} for g in gs] for name, gs in GROUPS.items()}
    doc = {
        "version": 1,
        "vintage": "INEGI Censo 2020 & ENOE 2025",
        "year": 2025,
        "sources": ["inegi_censo", "datamexico_censo", "inegi_economy"],
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": groups,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so each row adds up exactly. A "
                    f"specialist is a category whose share is at least {SPECIALIST_HIGH:g}× or at most "
                    f"{SPECIALIST_LOW:g}× the national share (categories under {MIN_SHARE:.0%} both here and "
                    f"nationally are skipped); up to {MAX_HIGH} over- and {MAX_LOW} under-represented are listed. "
                    f"Smaller non-metropolitan urban centres are marked less reliable for sample-survey occupations.",
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)
    print(f"    citizens.json: {len(out)} Mexican cities")


# ---------------------------------------------------------------------------------------------- check

def _check_row(cid: str, r: dict, bad) -> None:
    for name in GROUPS:
        if name not in r:
            bad(f"{cid}: missing row {name!r}")
            continue
        v = r[name]
        if v is None:
            continue
        keys = [g["key"] for g in GROUPS[name]]
        if list(v.get("counts", {})) != keys or list(v.get("shares", {})) != keys:
            bad(f"{cid}: {name} categories differ from groups")
            continue
        if any(x is None or x < 0 for x in v["counts"].values()):
            bad(f"{cid}: {name} has negative or null counts")
        if abs(sum(v["counts"].values()) - v["total"]) > max(2, 0.001 * v["total"]):
            bad(f"{cid}: {name} counts sum {sum(v['counts'].values())} != total {v['total']}")
        if name in FIGURES:
            f = v.get("figures") or {}
            if list(f) != keys or sum(f.values()) != FIGURES[name]:
                bad(f"{cid}: {name} figures must cover every category and sum to {FIGURES[name]}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"citizens.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", f"citizens.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "citizens.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "figures", "groups", "national", "cities"):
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
            out.append(("WARN", f"citizens.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["figures"] != FIGURES:
        bad(f"figures {doc['figures']} != {FIGURES}")
    for name, gs in GROUPS.items():
        got = [g.get("key") for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad(f"groups.{name} keys {got} differ from the contract")
        for g in doc["groups"].get(name, []):
            if not g.get("label") or not g.get("lines"):
                bad(f"groups.{name}.{g.get('key')}: label and lines are required")
    if not isinstance(doc["national"], dict):
        bad("national row missing")
    else:
        _check_row("national", doc["national"], bad)
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            ids = {c.get("id") for c in json.loads(cp.read_text(encoding="utf-8")) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            ids = None
        if ids is not None:
            if ids - set(cities):
                bad(f"{len(ids - set(cities))} cities.json ids missing, e.g. {sorted(ids - set(cities))[:3]}")
            if set(cities) - ids:
                bad(f"{len(set(cities) - ids)} ids not in cities.json")
    n_null = 0
    row_null = {name: 0 for name in GROUPS}
    for cid, r in cities.items():
        if r is None:
            n_null += 1
            continue
        _check_row(cid, r, bad)
        for name in GROUPS:
            if r.get(name) is None:
                row_null[name] += 1
        if not isinstance(r.get("reliable"), bool):
            bad(f"{cid}: reliable must be a boolean")
    if any(lv == "FAIL" for lv, _ in out[:50]):
        return out[:50]
    out.append(("PASS", f"citizens.json: {len(cities)} cities, {n_null} with no citizen tables"))
    out.append(("NOTE", "citizens.json: cities without a row: " + ", ".join(f"{k} {v}" for k, v in row_null.items())))
    return out
