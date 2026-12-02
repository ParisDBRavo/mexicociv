"""Population growth (pipeline/build/growth.py) and offline source caching."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.build import growth
from pipeline.core import fetch
from pipeline.sources.pueblos_magicos import PueblosMagicos

YEARS = [2020, 2021, 2022, 2023, 2024, 2025]
# Chicago-Naperville-Elgin (16980), PEP vintage 2025. On the 2023 borders (Kenosha County, WI,
# is no longer part of it) the metro grew 2021→2025. Comparing ACS 2025 (9,433,437, new borders)
# with ACS 2021 (9,510,390, old borders incl. Kenosha) showed -0.81%: the bug this replaces.
CHICAGO_COUNTIES = ["17031", "17037", "17043", "17063", "17089", "17093", "17097", "17111", "17197",
                    "18073", "18089", "18111", "18127"]
PEP = {
    "year": 2025,
    "years": YEARS,
    "nation": [331578104, 332100166, 333996304, 336755052, 340003797, 341784857],
    "states": {"17": [12800000, 12700000, 12600000, 12550000, 12700000, 12710000]},
    "cbsa": {
        "16980": {"name": "Chicago-Naperville-Elgin, IL-IN", "counties": CHICAGO_COUNTIES,
                  "pop": [9435971, 9365495, 9303151, 9335921, 9411198, 9434123]},
        "99999": {"name": "Boomtown", "counties": ["48001"], "pop": [100, 100, 110, 120, 130, 140]},
    },
}


class RateTest(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(growth.rate(110, 100), 0.1)
        self.assertEqual(growth.rate(95, 100), -0.05)
        self.assertIsNone(growth.rate(None, 100))
        self.assertIsNone(growth.rate(100, 0))
        self.assertIsNone(growth.rate(126, 100), "more than 25% is an artefact, not growth")
        self.assertIsNone(growth.rate(70, 100))
        self.assertEqual(growth.rate(125, 100), 0.25)


class GrowthTest(unittest.TestCase):
    def setUp(self):
        self.g = growth.Growth(PEP, 2025)

    def test_window(self):
        self.assertEqual(self.g.years, [2021, 2025])
        self.assertEqual(self.g.nation(), 0.0292)
        self.assertEqual(self.g.state("17"), round(12710000 / 12700000 - 1, 4))
        self.assertIsNone(self.g.state("99"))

    def test_chicago_is_like_for_like(self):
        g, why = self.g.cbsa("16980", CHICAGO_COUNTIES)
        self.assertIsNone(why)
        self.assertEqual(g, 0.0073)  # growth on one footprint, not the -0.81% of mixed borders
        self.assertGreater(g, 0)

    def test_county_list_must_match_delineation(self):
        with_kenosha = CHICAGO_COUNTIES + ["55059"]
        self.assertEqual(self.g.cbsa("16980", with_kenosha), (None, "estimates use a different county list"))
        self.assertEqual(self.g.cbsa("16980", None)[0], 0.0073)  # no delineation list: trust PEP's

    def test_missing_and_capped(self):
        self.assertEqual(self.g.cbsa("12345", ["01001"]), (None, "not in population estimates"))
        g, why = self.g.cbsa("99999", ["48001"])  # +40%
        self.assertIsNone(g)
        self.assertIn("25%", why)

    def test_window_follows_acs_year(self):
        self.assertEqual(growth.Growth(PEP, 2024).years, [2021, 2024])
        with mock.patch("builtins.print"):
            g = growth.Growth(PEP, 2026)  # PEP behind ACS: ends at PEP's last year (check flags it)
        self.assertEqual(g.years, [2021, 2025])

    def test_no_estimates(self):
        g = growth.Growth(None, 2025)
        self.assertIsNone(g.years)
        self.assertIsNone(g.nation())
        self.assertEqual(g.cbsa("16980", CHICAGO_COUNTIES), (None, "no population estimates"))


class SourceTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw = Path(self.tmp.name)
        for p in (mock.patch.object(fetch, "RAW", self.raw), mock.patch("pipeline.core.source.RAW", self.raw)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel: str, text: str, encoding="utf-8"):
        f = self.raw / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode(encoding))


class MexicanSourceOfflineTest(SourceTestCase):
    def test_pueblos_magicos_process_and_offline_cache(self):
        sample = {
            "pueblos": [
                {
                    "slug": "huasca-de-ocampo",
                    "name": "Huasca de Ocampo",
                    "state": "Hidalgo",
                    "state_abbreviation": "HGO",
                    "latitude": 20.203,
                    "longitude": -98.576,
                    "year_designated": 2001,
                    "population": 17607,
                    "elevation_m": 2080,
                    "tags": ["basalt", "pioneer"],
                    "description_en": "Mexico's first Pueblo Mágico.",
                    "description_es": "El primer Pueblo Mágico de México.",
                }
            ]
        }
        import json
        self.put("pueblos_magicos/pueblos.json", json.dumps(sample))
        src = PueblosMagicos()
        with mock.patch.object(fetch, "OFFLINE", True), mock.patch("builtins.print"):
            src.fetch()
            out = src.process()
        self.assertEqual(len(out["pueblos"]), 1)
        self.assertEqual(out["pueblos"][0]["name"], "Huasca de Ocampo")
        self.assertTrue(out["pueblos"][0]["description_en"] and out["pueblos"][0]["description_es"])


if __name__ == "__main__":
    unittest.main()
