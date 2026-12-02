from ..core.geo import bbox_intersects, geojson_lines, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

# Pinned to a release tag so the content (and sha256) cannot change under the same URL.
TAG = "v5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
BBOX = (-121.5, 11.5, -83.5, 35.5)  # lon/lat window around Mexico and the map margin


class NaturalEarth(Source):
    info = SourceInfo(
        id="natural_earth",
        title="Natural Earth 1:50m & 1:10m (neighbouring countries, lakes, rivers)",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Neighbouring countries (United States, Guatemala, Belize, Cuba, Honduras, El Salvador; shown fogged), "
        f"Mexican lakes (Chapala, Cuitzeo, Pátzcuaro, Bacalar, Catemaco…) and major rivers. Pinned to {TAG}.",
        used_for=["Foreign land (USA, Central America, Caribbean)", "Lakes", "Rivers"],
    )

    FILES = [
        "ne_50m_admin_0_countries",
        "ne_10m_lakes",
        "ne_10m_rivers_lake_centerlines",
    ]

    def _path(self, name):
        return f"{TAG}/{name}.geojson"

    def fetch(self, force=False):
        for name in self.FILES:
            self.download(f"{BASE}/{name}.geojson", self._path(name), force=force)

    def _features(self, name):
        return load_geojson(self.raw_dir / self._path(name))

    def process(self):
        countries = []
        for f in self._features("ne_50m_admin_0_countries"):
            if f["properties"].get("ADM0_A3") == "MEX":
                continue
            rings = [r for r in geojson_rings(f["geometry"]) if bbox_intersects(r, BBOX)]
            if rings:
                countries.append({"name": f["properties"]["ADMIN"], "rings": rings})
        lakes = []
        for f in self._features("ne_10m_lakes"):
            rings = geojson_rings(f["geometry"])
            if rings and any(bbox_intersects(r, BBOX) for r in rings):
                lakes.append({"name": f["properties"].get("name_es") or f["properties"].get("name"), "rings": rings})
        rivers = []
        for f in self._features("ne_10m_rivers_lake_centerlines"):
            p = f["properties"]
            name = p.get("name_es") or p.get("name")
            for line in geojson_lines(f["geometry"]):
                if bbox_intersects(line, BBOX):
                    rivers.append(
                        {"name": name, "rank": p.get("scalerank", 10), "featurecla": p.get("featurecla"), "line": line}
                    )
        return {
            "vintage": f"Natural Earth {TAG} (1:50m countries, 1:10m lakes & rivers)",
            "_files": [self._path(n) for n in self.FILES],
            "countries": countries,
            "lakes": lakes,
            "rivers": rivers,
        }


class NaturalEarthRoads(Source):
    """Natural Earth 1:10m Mexican federal highways and railroads (tile improvements)."""

    info = SourceInfo(
        id="natural_earth_roads",
        title="Natural Earth 1:10m Mexican roads and railroads",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Mexican toll highways (autopistas de cuota), federal trunk highways (carreteras federales) and "
        f"main rail lines, as 1:10m line work. Pinned to {TAG}.",
        used_for=["Autopistas and federal highways on the map", "Railroads on the map"],
    )

    FILES = ["ne_10m_roads", "ne_10m_railroads"]

    def _path(self, name):
        return f"{TAG}/{name}.geojson"

    def fetch(self, force=False):
        for name in self.FILES:
            self.download(f"{BASE}/{name}.geojson", self._path(name), force=force)

    def process(self):
        roads, rail, types = [], [], {}
        for f in load_geojson(self.raw_dir / self._path("ne_10m_roads")):
            p = f["properties"]
            if p.get("sov_a3") != "MEX" or p.get("featurecla") == "Ferry":
                continue
            types[p.get("type")] = types.get(p.get("type"), 0) + 1
            if p.get("type") == "Ferry Route":
                continue
            lines = [ln for ln in geojson_lines(f["geometry"]) if bbox_intersects(ln, BBOX)]
            if not lines:
                continue
            raw_name = (str(p.get("name")).strip() or None) if p.get("name") not in (None, "") else None
            roads.append({
                "level": p.get("level") or None,
                "type": p.get("type") or None,
                "name": f"MEX-{raw_name}" if raw_name and raw_name[0].isdigit() else raw_name,
                "expressway": 1 if p.get("expressway") == 1 or p.get("type") in ("Major Highway", "Beltway") and p.get("toll") == 1 else (1 if p.get("expressway") == 1 else 0),
                "toll": 1 if p.get("toll") == 1 else 0,
                "scalerank": p.get("scalerank"),
                "lines": [[(round(x, 4), round(y, 4)) for x, y in ln] for ln in lines],
            })
        for f in load_geojson(self.raw_dir / self._path("ne_10m_railroads")):
            p = f["properties"]
            lines = [ln for ln in geojson_lines(f["geometry"]) if bbox_intersects(ln, BBOX)]
            if lines:
                rail.append({"scalerank": p.get("scalerank"), "category": p.get("category"),
                             "lines": [[(round(x, 4), round(y, 4)) for x, y in ln] for ln in lines]})
        print(f"    {len(roads)} Mexican road features ({types}), {len(rail)} rail features in the map window")
        return {
            "vintage": f"Natural Earth {TAG} (1:10m)",
            "_files": [self._path(n) for n in self.FILES],
            "roads": roads,
            "rail": rail,
        }
