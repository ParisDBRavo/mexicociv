"""Pueblos Mágicos layer: contract validation and built-dataset checks."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import pueblos
from test_check import dataset


def good_pueblos_doc():
    return {
        "version": 1,
        "vintage": "SECTUR Programa Pueblos Mágicos (177 localidades)",
        "sources": ["pueblos_magicos"],
        "rule": "All 177 official Pueblos Mágicos designated by SECTUR.",
        "national": {"total": 1, "states_with_pueblos": 1, "first_year": 2001, "latest_year": 2001},
        "pueblos": [
            {
                "id": "huasca-de-ocampo-hgo",
                "name": "Huasca de Ocampo",
                "state": "AL",
                "state_name": "Alabama",
                "county": "01001",
                "cbsa": "10000",
                "year": 2001,
                "Highlight": "Basalt prisms",
                "description_en": "Mexico's first Pueblo Mágico.",
                "description_es": "El primer Pueblo Mágico de México.",
                "lat": 20.2,
                "lon": -98.5,
                "x": 5.0,
                "y": 5.0,
                "cell": 0,
            }
        ],
    }


class PueblosCheckTest(unittest.TestCase):
    def run_check(self, doc):
        web, _ = dataset()
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("world.json", "cities.json"):
                (Path(tmp) / name).write_text(json.dumps(web[name]), encoding="utf-8")
            if doc is not None:
                (Path(tmp) / "pueblos.json").write_text(json.dumps(doc), encoding="utf-8")
            return pueblos.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid_file_passes(self):
        lines = self.run_check(good_pueblos_doc())
        self.assertFalse([m for lv, m in lines if lv in ("FAIL", "WARN")], lines)

    def test_violations_fail(self):
        cases = {
            "ocean cell": lambda d: d["pueblos"][0].update(cell=2),
            "bad county": lambda d: d["pueblos"][0].update(county="99999"),
            "bad cbsa": lambda d: d["pueblos"][0].update(cbsa="99999"),
            "missing en": lambda d: d["pueblos"][0].update(description_en=""),
            "missing es": lambda d: d["pueblos"][0].update(description_es=""),
            "bad year": lambda d: d["pueblos"][0].update(year=1990),
            "dup id": lambda d: d["pueblos"].append(dict(d["pueblos"][0])),
        }
        for what, change in cases.items():
            doc = copy.deepcopy(good_pueblos_doc())
            change(doc)
            with self.subTest(what=what):
                self.assertTrue([m for lv, m in self.run_check(doc) if lv == "FAIL"], what)

    def test_built_pueblos_dataset(self):
        path = Path(__file__).resolve().parents[1] / "web" / "data" / "pueblos.json"
        if not path.exists():
            self.skipTest("web/data/pueblos.json not built")
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(doc["pueblos"]), 177)
        self.assertEqual(doc["count"], 177)
        self.assertGreaterEqual(len(doc["by_state"]), 31)
        for p in doc["pueblos"]:
            self.assertTrue(p.get("description_en"))
            self.assertTrue(p.get("description_es"))


if __name__ == "__main__":
    unittest.main()
