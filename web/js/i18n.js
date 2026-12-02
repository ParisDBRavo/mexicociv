// Bilingual support (EN / ES) for MexicoCiv.
// Persists to localStorage ("mexicociv.lang") and syncs with the URL hash (#lang=es).

const STORAGE_KEY = "mexicociv.lang";
const listeners = new Set();

function detectInitialLang() {
  try {
    const hashParams = new URLSearchParams(String(location.hash || "").replace(/^#/, ""));
    const hl = (hashParams.get("lang") || "").toLowerCase();
    if (hl === "es" || hl === "en") return hl;
  } catch { /* ignore */ }
  try {
    const saved = (localStorage.getItem(STORAGE_KEY) || "").toLowerCase();
    if (saved === "es" || saved === "en") return saved;
  } catch { /* ignore */ }
  return "en";
}

let currentLang = detectInitialLang();
if (typeof document !== "undefined") {
  document.documentElement.lang = currentLang;
}

export const getLang = () => currentLang;
export const isEs = () => currentLang === "es";
export const tr = (en, es) => (currentLang === "es" ? es : en);

export function setLang(next, { silent = false } = {}) {
  const norm = String(next || "").toLowerCase() === "es" ? "es" : "en";
  if (norm === currentLang) return false;
  currentLang = norm;
  if (typeof document !== "undefined") {
    document.documentElement.lang = currentLang;
  }
  try {
    localStorage.setItem(STORAGE_KEY, currentLang);
  } catch { /* private mode */ }
  if (!silent) {
    for (const fn of [...listeners]) {
      try { fn(currentLang); } catch (err) { console.error("i18n listener failed", err); }
    }
  }
  return true;
}

export function toggleLang() {
  setLang(currentLang === "es" ? "en" : "es");
  return currentLang;
}

export function onLangChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// --- Spanish translations for runtime JSON metadata (nation.json, lenses.json, resources.json, world.json) ---

const YIELD_ES = {
  food: {
    label: "Alimentos",
    description: "Trabajadores en agricultura, ganadería, silvicultura, pesca y caza (SCIAN 11), de INEGI Censo 2020 y ENOE.",
  },
  production: {
    label: "Producción",
    description: "Trabajadores en manufactura (SCIAN 31–33), construcción (23) y minería/petróleo y gas (21), de INEGI Censo 2020, Censos Económicos y ENOE.",
  },
  gold: {
    label: "Oro",
    description: "Producto Interno Bruto anual en dólares estadounidenses corrientes (USD), distribuyendo el PIB oficial del Banco Mundial entre estados y municipios según el Valor Agregado Censal Bruto (INEGI Censos Económicos).",
  },
  science: {
    label: "Ciencia",
    description: "Trabajadores en servicios profesionales, científicos y técnicos (SCIAN 54), información y software (51), y educación e investigación (61).",
  },
  culture: {
    label: "Cultura",
    description: "Trabajadores en servicios culturales, artísticos y recreativos (SCIAN 71) y alojamiento temporal y gastronomía (SCIAN 72).",
  },
};

const INDUSTRY_ES = {
  agriculture: "Agricultura, ganadería, silvicultura, pesca y caza",
  mining: "Minería, extracción de petróleo y gas",
  construction: "Construcción",
  manufacturing: "Industrias manufactureras",
  wholesale: "Comercio al por mayor",
  retail: "Comercio al por menor",
  transportation: "Transporte, correos y almacenamiento",
  utilities: "Generación eléctrica, agua y gas por ductos",
  information: "Medios masivos e información en línea",
  finance: "Servicios financieros y de seguros",
  real_estate: "Servicios inmobiliarios y de alquiler",
  professional: "Servicios profesionales, científicos y técnicos",
  management: "Corporativos y dirección de empresas",
  admin: "Apoyo a los negocios y manejo de residuos",
  education: "Servicios educativos",
  health: "Servicios de salud y asistencia social",
  arts: "Servicios culturales, deportivos y recreativos",
  accommodation: "Hoteles, restaurantes y gastronomía",
  other: "Otros servicios excepto actividades gubernamentales",
  public_admin: "Actividades legislativas, gubernamentales y de justicia",
  government: "Actividades gubernamentales y sector público",
};

const GROUP_ES = {
  people: "Población y Lenguas",
  prosperity: "Prosperidad y Remesas",
  knowledge: "Conocimiento",
  life: "Vida Diaria y Agua",
  faith: "Religión",
  hazards: "Estrés Hídrico y Riesgos",
  land: "Tierra y Biomas",
};

const LENS_ES = {
  density: {
    name: "Población", unit: "hab. / km²",
    description: "Habitantes por km² de superficie terrestre (INEGI Censo 2020 POBTOT distribuido en las muestras hexagonales de cada municipio). Los colores abarcan los percentiles 2 al 98.",
  },
  income: {
    name: "Ingreso", unit: "ingreso familiar estimado, USD/año",
    description: "Ingreso anual estimado por hogar en dólares estadounidenses (USD) de los municipios en cada hexágono, ponderado por población (salarios ENOE y remuneraciones Censos Económicos al tipo de cambio del Banco Mundial).",
  },
  poverty: {
    name: "Pobreza", unit: "proporción de personas en pobreza multidimensional",
    description: "Porcentaje de la población en situación de pobreza multidimensional (CONEVAL 2020: ingreso inferior a la línea de bienestar y al menos una carencia social).",
  },
  extreme_poverty: {
    name: "Pobreza extrema", unit: "proporción de personas en pobreza extrema",
    description: "Porcentaje de habitantes en pobreza multidimensional extrema (CONEVAL 2020: ingreso inferior a la canasta alimentaria mínima y 3 o más carencias sociales).",
  },
  gini: {
    name: "Desigualdad (Gini)", unit: "coeficiente de Gini (0 = igualdad, 1 = desigualdad)",
    description: "Coeficiente de Gini de desigualdad de ingresos municipal medido por CONEVAL (2020).",
  },
  remittances: {
    name: "Remesas", unit: "USD por habitante / año",
    description: "Remesas familiares anuales recibidas del extranjero en dólares estadounidenses por habitante (Banco de México 2025 ÷ población municipal).",
  },
  indigenous: {
    name: "Lenguas indígenas (%)", unit: "habitantes de 3+ años hablantes de lengua indígena",
    description: "Porcentaje de residentes de 3 años y más que hablan alguna de las 68+ lenguas indígenas de México (INEGI Censo 2020, P3YM_HLI ÷ P_3YMAS).",
  },
  indigenous_lang: {
    name: "Lengua indígena", unit: "lengua indígena predominante (donde ≥1% habla alguna)",
    note: "Muestra la familia o lengua indígena más hablada en hexágonos donde al menos 1% de los habitantes habla una lengua indígena (INEGI Censo 2020 en 72 lenguas). Haz clic en una categoría para aislarla.",
    description: "Lengua indígena con mayor número de hablantes en el hexágono (INEGI Censo 2020, agrupando 72 lenguas indígenas en 12 grandes familias lingüísticas de México).",
  },
  age: {
    name: "Edad mediana", unit: "años",
    description: "Edad mediana de los residentes interpolada a partir de los rangos de edad municipales del Censo 2020 de INEGI.",
  },
  foreign_born: {
    name: "Nacidos en el extranjero", unit: "proporción de residentes nacidos fuera de México",
    description: "Porcentaje de residentes nacidos en otro país (INEGI Censo 2020: concentraciones destacadas en la frontera norte, Baja California, Los Cabos, San Miguel de Allende, Chapala y regiones menonitas).",
  },
  bachelors: {
    name: "Licenciatura+", unit: "adultos con licenciatura o posgrado",
    description: "Porcentaje de adultos escolarizados con título de licenciatura, especialidad, maestría o doctorado (INEGI Censo 2020).",
  },
  broadband: {
    name: "Internet en casa", unit: "viviendas habitadas con acceso a internet",
    description: "Porcentaje de viviendas particulares habitadas que disponen de internet (INEGI Censo 2020, VPH_INTER ÷ TVIVPARHAB).",
  },
  commute: {
    name: "Traslado al trabajo", unit: "minutos promedio de traslado (sencillo)",
    description: "Tiempo promedio de traslado sencillo al trabajo entre trabajadores ocupados que salen de casa (INEGI Censo 2020 Cuestionario Ampliado).",
  },
  water_lack: {
    name: "Sin agua entubada", unit: "viviendas sin agua entubada en la propiedad",
    description: "Porcentaje de viviendas habitadas que carecen de agua entubada dentro de la vivienda o terreno (1 − VPH_AGUADV ÷ TVIVPARHAB, INEGI Censo 2020).",
  },
  homeownership: {
    name: "Piso firme", unit: "viviendas con piso de cemento, mosaico o madera",
    description: "Porcentaje de viviendas habitadas construidas con piso firme (cemento, mosaico, madera) en lugar de piso de tierra (INEGI Censo 2020, VPH_PISODT ÷ TVIVPARHAB).",
  },
  uninsured: {
    name: "Sin afiliación médica", unit: "habitantes sin afiliación a servicios de salud",
    description: "Porcentaje de residentes no afiliados a IMSS, ISSSTE, Pemex, Defensa/Marina ni instituciones de salud públicas o privadas (INEGI Censo 2020, PSINDER ÷ POBTOT).",
  },
  water_stress: {
    name: "Estrés hídrico", unit: "índice de estrés de cuenca hidrológica (0–100)",
    note: "Derivado de los acuerdos de disponibilidad media anual de agua de CONAGUA (DOF, NOM-011-CONAGUA): 70–100 indica cuencas en déficit oficial o veda; <20 indica cuencas con abundancia hídrica.",
    description: "Índice de estrés hídrico (0–100) calculado a partir de la disponibilidad oficial de agua en las 757 cuencas hidrológicas de México (CONAGUA). Valores de 70–100 marcan cuencas en déficit (Valle de México, Lerma-Chapala, Río Bravo, Sonora, Baja California); valores menores a 20 marcan cuencas abundantes del sur-sureste.",
  },
  forest: {
    name: "Bosque y selva", unit: "proporción del suelo",
    description: "Proporción de la tierra del hexágono cubierta por bosques templados (pino, encino, mesófilo) o selvas tropicales (INEGI Uso del Suelo y Vegetación Serie VII).",
  },
  farmland: {
    name: "Tierras agrícolas", unit: "proporción del suelo",
    description: "Proporción del suelo dedicada a agricultura de riego/temporal o pastizal cultivado (INEGI Serie VII).",
  },
  matorral: {
    name: "Desierto y matorral", unit: "proporción del suelo",
    description: "Proporción del suelo cubierta por matorral xerófilo y vegetación árida (INEGI Serie VII).",
  },
  developed: {
    name: "Zona urbana", unit: "proporción del suelo",
    description: "Proporción del suelo ocupada por asentamientos humanos urbanos (INEGI Serie VII y manchas urbanas Natural Earth 1:10m).",
  },
  faith: {
    name: "Afiliación religiosa", unit: "creyentes por cada 100 habitantes",
    note: "Religión declarada directamente por los habitantes en el Censo 2020 de INEGI (~8.1% de la población declara no tener religión, superando 15% en Quintana Roo, Baja California y partes de Chiapas).",
    description: "Habitantes que declaran pertenecer a alguna religión por cada 100 personas en el Censo 2020 de INEGI.",
  },
  faith_tradition: {
    name: "Tradición mayoritaria", unit: "tradición religiosa con más fieles",
    note: "Religión declarada en el Censo 2020 de INEGI: el catolicismo predomina en la mayor parte del país, mientras que comunidades protestantes/evangélicas lideran en diversos municipios de Chiapas y el sureste.",
    description: "Grupo religioso con mayor número de creyentes en cada hexágono (INEGI Censo 2020).",
  },
  amenities: {
    name: "Bienestar social", unit: "índice (100 = municipio promedio)",
    note: "Índice compuesto de bienestar social (100 = municipio promedio; mayor = menores carencias) elaborado con los indicadores municipales de CONEVAL 2020 de acceso a salud, calidad de vivienda, servicios básicos y alimentación.",
    description: "Índice de bienestar social basado en las cuatro carencias de necesidades básicas municipales de CONEVAL 2020.",
  },
  disasters: {
    name: "Desastres naturales", unit: "declaratorias mayores de desastre",
    note: "Cuenta declaratorias federales de desastre natural (CENAPRED / SINAPROC) que afectaron al municipio desde 2005; es un indicador administrativo de frecuencia, no daño monetario directo.",
    description: "Declaratorias mayores de desastre natural (huracanes, inundaciones, sismos, sequías e incendios, 2005–2026) que afectaron a los municipios del hexágono.",
  },
};

const CAT_ES = {
  spanish_majority: "Mayoría hispanohablante (<1% indígena)",
  nahuatl: "Náhuatl",
  maya: "Maya yucateco",
  tseltal_tsotsil: "Tseltal y Tsotsil",
  mixteco: "Mixteco (Tu'un Savi)",
  zapoteco: "Zapoteco (Diidxazá)",
  otomi_mazahua: "Otomí y Mazahua",
  totonaco_huasteco: "Totonaco y Teenek (Huasteco)",
  chol_maya: "Ch'ol y Chontal",
  mazateco_chinanteco: "Mazateco, Chinanteco y Mixe",
  purepecha: "Purépecha (Tarasco)",
  raramuri_north: "Rarámuri, Yaqui, Mayo y Wixárika",
  other_indigenous: "Tlapaneco, Amuzgo y otras lenguas",
  evangelical: "Protestante y Evangélico",
  mainline: "Protestante histórico",
  black_protestant: "Protestante afrodescendiente",
  catholic: "Católico",
  orthodox: "Cristiano ortodoxo",
  lds: "Santos de los Últimos Días",
  other: "Otras religiones / Sin religión",
};

const RESOURCE_ES = {
  nuclear: "Central nuclear",
  hydro: "Presa hidroeléctrica",
  coal_mine: "Mina de carbón",
  silver: "Mina de plata",
  gold: "Mina de oro",
  copper: "Mina de cobre",
  iron: "Mina de hierro",
  lead_zinc: "Mina de plomo y zinc",
  lithium: "Yacimiento de litio",
  coal_plant: "Termoeléctrica de carbón",
  gas_plant: "Ciclo combinado y térmica",
  geothermal: "Campo geotérmico",
  wind: "Parque eólico",
  solar: "Parque solar",
  oil: "Provincia petrolera",
  gas: "Cuenca de gas natural",
};

const TABLE_ES = {
  water: { 0: "Tierra", 1: "Océano", 2: "Costa", 3: "Lago" },
  relief: { 0: "Planicie", 1: "Lomeríos", 2: "Montañas", 3: "Cumbres altas" },
  cover: {
    none: "Sin cubierta",
    forest_deciduous: "Selva / bosque caducifolio",
    forest_evergreen: "Bosque de pino-encino / selva alta",
    forest_mixed: "Bosque mixto y mesófilo",
    scrub: "Matorral xerófilo",
    grassland: "Pastizal natural",
    pasture: "Pastizal cultivado",
    cropland: "Agricultura",
    wetland: "Humedal y manglar",
    urban: "Zona urbana",
    barren: "Suelo desnudo / dunas",
    ice: "Nieve perpetua",
  },
};

function snap(obj, keys) {
  if (!obj || obj._en) return;
  obj._en = {};
  for (const k of keys) obj._en[k] = obj[k];
}

/** Mutates in-memory metadata labels/descriptions to match currentLang ("en" or "es") cleanly and reversibly. */
export function localizeData({ nation, lenses, resources, w } = {}) {
  const es = isEs();

  if (nation) {
    for (const y of nation.yields || []) {
      snap(y, ["label", "description"]);
      const t = YIELD_ES[y.key];
      y.label = es && t?.label ? t.label : y._en.label;
      y.description = es && t?.description ? t.description : y._en.description;
    }
    if (nation.industries) {
      nation._indEn ??= { ...nation.industries };
      for (const k of Object.keys(nation._indEn)) {
        nation.industries[k] = es && INDUSTRY_ES[k] ? INDUSTRY_ES[k] : nation._indEn[k];
      }
    }
    if (nation.gdp_industries) {
      nation._gdpIndEn ??= { ...nation.gdp_industries };
      for (const k of Object.keys(nation._gdpIndEn)) {
        nation.gdp_industries[k] = es && INDUSTRY_ES[k] ? INDUSTRY_ES[k] : nation._gdpIndEn[k];
      }
    }
  }

  if (lenses) {
    for (const g of lenses.groups || []) {
      snap(g, ["name"]);
      g.name = es && GROUP_ES[g.id] ? GROUP_ES[g.id] : g._en.name;
    }
    for (const l of lenses.lenses || []) {
      snap(l, ["name", "unit", "description", "note"]);
      const t = LENS_ES[l.id];
      l.name = es && t?.name ? t.name : l._en.name;
      l.unit = es && t?.unit ? t.unit : l._en.unit;
      l.description = es && t?.description ? t.description : l._en.description;
      if (l._en.note !== undefined) l.note = es && t?.note ? t.note : l._en.note;
      for (const c of l.categories || []) {
        snap(c, ["name"]);
        c.name = es && CAT_ES[c.id] ? CAT_ES[c.id] : c._en.name;
      }
    }
  }

  if (resources?.types) {
    for (const rt of resources.types) {
      snap(rt, ["name"]);
      rt.name = es && RESOURCE_ES[rt.id] ? RESOURCE_ES[rt.id] : rt._en.name;
    }
    if (w?.resources?.typeById) {
      for (const rt of resources.types) {
        const entry = w.resources.typeById.get(rt.id);
        if (entry) entry.name = rt.name;
      }
    }
  }

  const tables = w?.tables;
  if (tables) {
    for (const x of tables.water || []) {
      snap(x, ["name"]);
      x.name = es && TABLE_ES.water[x.id] ? TABLE_ES.water[x.id] : x._en.name;
    }
    for (const x of tables.relief || []) {
      snap(x, ["name"]);
      x.name = es && TABLE_ES.relief[x.id] ? TABLE_ES.relief[x.id] : x._en.name;
    }
    for (const x of tables.cover || []) {
      snap(x, ["name"]);
      x.name = es && TABLE_ES.cover[x.key] ? TABLE_ES.cover[x.key] : x._en.name;
    }
  }
}
