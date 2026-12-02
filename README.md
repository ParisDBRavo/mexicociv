# mexicociv: Mexico as a strategy game, built from real public data

**Live on GitHub Pages:** https://parisdbravo.github.io/mexicociv/

Forked from Andrej Karpathy's **[usaciv](https://karpathy.ai/usaciv/)** ([usaciv.net](https://usaciv.net/)) and adapted
end-to-end for **México** — all 32 federal entities, 2,453 mapped municipalities, and 343 Sistema Urbano Nacional (SUN)
metropolitan and urban areas — with a live **EN | ES** bilingual toggle, **USD (`$`)** international currency, and custom
Mexican layers including **177 Pueblos Mágicos**, **Indigenous Languages**, and **CONAGUA Water Stress**.

![MexicoCiv preview](web/og-image.png)

A data atlas and visualizer (not a game) that renders **real** Mexico like a turn-based 4X strategy map:

- **16 km hex terrain** built from NOAA ETOPO1 relief, INEGI Marco Geoestadístico state/municipal borders, INEGI Uso del
  Suelo y Vegetación (USV Serie VII) land cover, and Natural Earth rivers & coastlines — featuring painted Sierra Madre
  ranges, Altiplano Mexicano mesas, Bolsón de Mapimí desert basins, tropical selvas, and irrigated valleys.
- **5 Yields in USD & workers**: Food, Production, Gold (`$1.83T` current USD GDP from INEGI PIBEF / World Bank),
  Science, and Culture across every state and metro.
- **Live Bilingual Toggle (`EN | ES`)**: Switch instantaneously between English and Español (`#lang=es`) across top-bar
  yields, map lenses, legends, hover tooltips, panels, City View, Advisors, Wonders, Pueblos Mágicos, and the Almanac.
- **177 Pueblos Mágicos (`pueblos.json`)**: Every official SECTUR Pueblo Mágico placed on the hex map with custom
  hand-painted viceregal dome & bell-tower sprites, zoomed-in plaques, Map-menu toggle, and bilingual descriptions.
- **25 Data Lenses (`lenses.json`)**: Including custom Mexican lenses for **Indigenous speakers** (`%` age 3+, INEGI
  Censo), **Indigenous language** (categorical 13 families across 72 INEGI languages — Náhuatl, Maya, Tseltal, Zapoteco,
  Mixteco, Tsotsil, Otomí, Totonaco, Purépecha, Rarámuri…), **Water stress** (CONAGUA hydrological basin pressure across
  757 basins), **No piped water** (`VPH_AGUAFV`), **Remittances** (Banxico), **Poverty & Extreme poverty** (CONEVAL), and
  **Gini inequality**, with 100.00% municipal-to-hex population conservation.
- **54 Wonders (`wonders.json`)**: 14 CONANP National Parks & Biosphere Reserves (with protected-land hex footprints),
  15 INAH pre-Hispanic archaeological zones ranked by 2025 visitors (drawn with custom stepped Mesoamerican pyramid
  sprites — Chichén Itzá, Teotihuacán, Tulum, Monte Albán, Palenque, Tajín, Uxmal…), 15 ANUIES research universities
  (UNAM, IPN, Tecnológico de Monterrey, UdeG, UANL, BUAP…), and 10 historic landmarks.
- **144 Resources (`resources.json`)**: CFE power plants (Laguna Verde nuclear, Chicoasén / Malpaso / Infiernillo /
  Aguamilpa hydro dams, Cerro Prieto & Los Azufres geothermal, Istmo de Tehuantepec wind, Puerto Peñasco & Villanueva
  solar, combined-cycle gas & coal), SGM / CAMIMEX silver, gold, copper, iron, lead-zinc & coal mines, Sonora lithium
  clay deposits, and CNH oil & gas provinces (Sonda de Campeche, Tampico-Misantla, Burgos, Sabinas, Sureste).
- **Infrastructure, Freight & Defense**: SICT/Natural Earth autopistas, federal highways & main rail lines, 18 SEMAR
  ports, 34 AFAC airports, 40 interstate freight corridors (`trade.json`), SEDENA/FAM/SEMAR installations & ranges
  (`military.json`), and CENAPRED disaster declarations (`disasters.json`).
- **City View & Council of Advisors**: Click any city for person-icon **Citizens**, SCIAN location-quotient **Districts**
  & badges, and GDP breakdowns; open **Advisors** (`Consejeros`) for 9 linked dashboards plus the full slice-and-dice
  **Explorer** over states, metros, and 2,453 municipalities.

It remains a zero-dependency static site: plain ES modules + HTML5 Canvas 2D (no framework, no npm, no bundler) backed by
a Python 3.11+ standard-library-only data pipeline.

## Quick start

```bash
uv run python -m pipeline serve --port 8765   # http://127.0.0.1:8765
```

All generated JSON files (`web/data/`, ~4.9 MB) are already built, so `serve` works immediately.

### Rebuild & validate

```bash
uv run python -m pipeline list                        # 15 Mexican sources + 14 builders in dependency order
uv run python -m pipeline all [--offline]             # fetch → process → build web/data/*.json → check
uv run python -m pipeline check                       # validate web/data against DATA_CONTRACTS.md (0 FAIL)
uv run python -m pipeline package                     # → mexicociv.zip + dist/mexicociv/mexicociv-source.zip
uv run python -m unittest discover -s tests -v        # Python unit test suite
```

## Mexican data sources (15 sources, 48 cached files)

Every number traces back to a public source listed with URLs and SHA-256 checksums in `web/data/sources.json` (and inside
the in-app **Almanac / Almanaque**):

| Source ID | Publisher | Used for |
|---|---|---|
| `inegi_boundaries` | INEGI Marco Geoestadístico & SUN (SEDATU/CONAPO/INEGI) | 32 state borders, 2,453 municipal polygons, 343 SUN metros/cities |
| `inegi_censo` | INEGI Censo de Población y Vivienda 2020 + ENOE | Population, housing, internet, piped water, religion, indigenous speakers & 72 languages |
| `datamexico_censo` | Secretaría de Economía DataMéxico / INEGI | Employment by SCIAN sector, occupations, wages, foreign-born |
| `inegi_economy` | INEGI PIBEF / Censos Económicos / World Bank & Banxico | State & municipal GDP in current USD (`$1.83T`), SCIAN districts & remittances |
| `coneval_social` | CONEVAL Medición de la Pobreza Municipal | Municipal income poverty, extreme poverty, Gini coefficient, social deprivation |
| `conagua_water` | CONAGUA SINA Cuencas Hidrológicas | Basin water-stress index (`water_stress`) across 757 hydrological basins |
| `pueblos_magicos` | SECTUR Programa Pueblos Mágicos | All 177 official Pueblos Mágicos with coordinates, year, and EN/ES descriptions |
| `inah_conanp` | INAH Estadísticas de Visitantes, CONANP ANP & ANUIES | Archaeological pyramid wonders, national parks/biosphere reserves, research universities |
| `energy_mines` | CFE / SENER / CENACE, SGM / CAMIMEX & CNH | Power plants, silver/gold/copper/iron/lithium mines, oil & gas provinces |
| `transport_trade` | SICT, SEMAR Puertos, AFAC Aviación Civil | Ports, airports, and 40 interstate freight routes between 63 zones |
| `military_disasters` | SEDENA, SEMAR, SHCP PEF & CENAPRED | Military zones/air bases/naval sectors, state defense spending, disaster declarations |
| `inegi_usv` | INEGI Uso del Suelo y Vegetación Serie VII | Land-cover classes per hex (forests, selva, matorral, pastizal, agricultura, urbano) |
| `etopo` | NOAA NCEI ETOPO 2022 / ETOPO1 | Elevation, alpine snow peaks (Pico de Orizaba, Popocatépetl), bathymetry |
| `natural_earth` | Natural Earth 1:50m & 1:10m | Neighbouring land (US, Guatemala, Belize), lakes (Chapala, Cuitzeo), 60 rivers |
| `natural_earth_roads` | Natural Earth v5.1.2 (1:10m) | Autopistas de cuota, federal highways, and main railway hex links |

## Architecture

```
pipeline/
  core/       fetch + SHA-256 manifest, Source base class, Albers projection (17.5°N/29.5°N, -102°W), 16 km hexgrid
  sources/    15 Mexican data-source modules → data/interim/<id>.json
  build/      14 builders (world, cities, states, lenses, counties, resources, citizens, districts,
              wonders, pueblos, infrastructure, trade, military, disasters, catalog) → web/data/*.json
  check.py    validates web/data against docs/DATA_CONTRACTS.md (population conservation, ranks, nulls, schemas)
tests/        unittest suite (Python standard library only)
web/
  js/i18n.js  live EN | ES bilingual dictionary and in-memory metadata localizer (#lang=es)
  js/render/  Canvas 2D hex terrain, Mesoamerican pyramids, Pueblos Mágicos, banners, off-screen share snapshots
  js/ui/      Top bar, Lens histogram picker, City/State/Hex panels, Yield reports, Almanac
  js/ext/     City View, Council of Advisors + Explorer, and static map layers
```

## Credits and licence

- Original architecture, visual design, and `usaciv` engine by **Andrej Karpathy** ([karpathy.ai/usaciv](https://karpathy.ai/usaciv)), MIT-licensed (see [LICENSE](LICENSE)).
- Adapted for Mexico (`mexicociv`) using open public data from INEGI, CONEVAL, CONAGUA, SECTUR, INAH, CONANP, ANUIES, CFE, SGM, CNH, SEMAR, AFAC, SICT, SEDENA, CENAPRED, Banxico, World Bank, Natural Earth, and NOAA. INEGI datasets are used under the *Libre Uso MX* terms (crediting INEGI as the source).
