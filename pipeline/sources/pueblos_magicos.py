"""SECTUR's 177 Pueblos Mágicos dataset (via Puebloteca open data, CC BY 4.0)."""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

URL = "https://puebloteca.com/datasets/pueblos.json"
FILE = "pueblos.json"


class PueblosMagicos(Source):
    info = SourceInfo(
        id="pueblos_magicos",
        title="Mexico's 177 Pueblos Mágicos Open Dataset (SECTUR designations)",
        publisher="SECTUR designations compiled by Puebloteca (puebloteca.com)",
        homepage="https://puebloteca.com/stats#datasets",
        license="CC BY 4.0 (Attribution: Puebloteca — https://puebloteca.com)",
        description="All 177 Mexican towns holding SECTUR's Pueblo Mágico cultural heritage designation (2001–2023), "
        "with coordinates, state, designation year, elevation, population, tags, and English & Spanish descriptions.",
        used_for=["Pueblos Mágicos map layer & toggle", "Culture Advisor & municipal Pueblos Mágicos count"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        raw = json.loads((self.raw_dir / FILE).read_text(encoding="utf-8"))
        items = raw.get("pueblos") or []
        pueblos = []
        for p in items:
            lat, lon = p.get("latitude"), p.get("longitude")
            if lat is None or lon is None:
                continue
            pueblos.append({
                "slug": p.get("slug"),
                "name": (p.get("name") or "").strip(),
                "state_name": (p.get("state") or "").strip(),
                "state_abbr_raw": (p.get("state_abbreviation") or "").strip(),
                "lat": round(float(lat), 5),
                "lon": round(float(lon), 5),
                "year": int(p["year_designated"]) if p.get("year_designated") else None,
                "population": int(p["population"]) if p.get("population") else None,
                "elevation_m": int(p["elevation_m"]) if p.get("elevation_m") is not None else None,
                "tags": list(p.get("tags") or [])[:5],
                "description_en": (p.get("description_en") or "").strip(),
                "description_es": (p.get("description_es") or "").strip(),
                "url": p.get("url") or f"https://puebloteca.com/{p.get('slug', '')}",
            })
        pueblos.sort(key=lambda x: (x["year"] or 9999, x["name"]))
        print(f"    Pueblos Mágicos: {len(pueblos)} towns")
        return {
            "vintage": "SECTUR 177 Pueblos Mágicos (2001–2023, via Puebloteca CC BY 4.0)",
            "_files": [FILE],
            "pueblos": pueblos,
        }
