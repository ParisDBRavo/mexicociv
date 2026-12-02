// The Almanac / Almanaque: what every number means and exactly where it comes from (bilingual EN / ES).
import { resolveTables } from "../terrain.js";
import { esc } from "../format.js";
import { parseHex, luminance } from "../color.js";
import { icon, glyph } from "./icon.js";
import { tr } from "../i18n.js";

const COVER_ICON = { forest_deciduous: "l-forest", forest_evergreen: "l-forest", forest_mixed: "l-forest", cropland: "l-farmland", pasture: "l-farmland", urban: "l-developed" };
const inkOn = (hex) => {
  try { return /^#[0-9a-f]{6}$/i.test(hex || "") && luminance(parseHex(hex)) > 0.4 ? "#1c1710" : "#f8f0d8"; } catch { return "#f8f0d8"; }
};

export function initPedia(data) {
  const modal = document.getElementById("pedia");
  const card = modal.querySelector(".modal-card");
  const nav = document.getElementById("pedia-nav");
  const body = document.getElementById("pedia-body");
  const srcName = (id) => data.sources?.find((s) => s.id === id)?.title || id || "";
  let restoreFocus = null;
  let currentKey = "About this map";

  const h2 = (ic, fb, text) => `<h2>${icon(ic, fb, { size: 24 })}<span>${esc(text)}</span></h2>`;
  const PAGE_LABELS = () => ({
    "About this map": tr("About this map", "Sobre este mapa"),
    Yields: tr("Yields", "Rendimientos"),
    States: tr("States", "Estados"),
    Terrain: tr("Terrain", "Terreno"),
    Lenses: tr("Lenses", "Lentes"),
    Resources: tr("Resources", "Recursos"),
    Sources: tr("Sources", "Fuentes"),
  });

  const pages = {
    "About this map": () => tr(`
      ${h2("pedia", "📖", "About MexicoCiv")}
      <p>This is real Mexico, drawn like a 4X strategy game. Nothing is invented: every hex tile, city, yield,
      language, hydrological basin, Pueblo Mágico and wonder traces directly to public datasets listed under <i>Sources</i>.</p>
      <h4>How it's built</h4>
      <p>All 32 Mexican federal entities (31 states + Ciudad de México) are projected with INEGI's Albers equal-area conic
      parallels (17.5°N, 29.5°N, centred at 102°W) and tessellated into ${data.world.grid.cols}×${data.world.grid.rows}
      hexes, each ${data.world.grid.radius * 2} km corner to corner. Each hex belongs to the state and municipio under its centre.</p>
      <p><b>Cities</b> are the 343 metropolitan areas (Zonas Metropolitanas), conurbations and urban centres of Mexico's
      Sistema Urbano Nacional (SEDATU / CONAPO / INEGI), placed at their principal city. All monetary figures use current
      US dollars ($) calibrated to World Bank current-USD GDP and official exchange rates.</p>
      <p><b>Mexican Cultural &amp; Environmental Layers</b> include all <b>177 SECTUR Pueblos Mágicos</b>, <b>INAH pre-Hispanic
      Archaeological Zones &amp; Museums</b>, <b>CONANP Protected Areas</b>, <b>Indigenous Languages</b> (72 INEGI languages),
      <b>CONAGUA Hydrological Water Stress</b> across 757 basins, and <b>Banxico Family Remittances</b>.</p>
      <h4>Controls</h4>
      <p>Drag or arrow keys / WASD to pan · scroll, +/– or double-click to zoom · click a city or state to inspect it ·
      <b>EN | ES</b> in the top bar switches English / Español live · / or Ctrl+K to search · L to cycle lenses · R for resources · Esc to close.</p>`,
      `
      ${h2("pedia", "📖", "Sobre MexicoCiv")}
      <p>Este es el México real dibujado como un juego de estrategia 4X. Nada es inventado: cada hexágono, ciudad, rendimiento,
      lengua indígena, cuenca hidrológica, Pueblo Mágico y maravilla proviene de datos públicos oficiales listados en <i>Fuentes</i>.</p>
      <h4>Cómo está construido</h4>
      <p>Las 32 entidades federativas de México (31 estados y la Ciudad de México) se proyectan con la cónica equivalente de Albers
      de INEGI (paralelos 17.5°N y 29.5°N, meridiano central 102°W) en una malla de ${data.world.grid.cols}×${data.world.grid.rows}
      hexágonos (${data.world.grid.radius * 2} km de vértice a vértice). Cada hexágono pertenece al estado y municipio bajo su centro.</p>
      <p><b>Ciudades</b>: las 343 Zonas Metropolitanas, conurbaciones y centros urbanos del Sistema Urbano Nacional (SEDATU / CONAPO / INEGI).
      Todas las cifras monetarias se expresan en dólares estadounidenses corrientes (USD, $) como moneda internacional de referencia.</p>
      <p><b>Capas de México</b>: incluye los <b>177 Pueblos Mágicos de SECTUR</b>, <b>Zonas Arqueológicas y Museos del INAH</b>,
      <b>Áreas Naturales Protegidas de CONANP</b>, <b>Lenguas Indígenas</b> (72 lenguas del Censo INEGI), <b>Estrés Hídrico</b> en las
      757 cuencas de CONAGUA y <b>Remesas Familiares</b> de Banco de México.</p>
      <h4>Controles</h4>
      <p>Arrastra o usa flechas / WASD para mover · rueda, +/– o doble clic para acercar · clic en ciudad o estado para abrir su ficha ·
      <b>EN | ES</b> arriba cambia entre Inglés y Español al instante · / o Ctrl+K buscar · L cambiar lente · R recursos · Esc cerrar.</p>`),
    Yields: () => `
      ${h2("y-production", "⚙️", tr("Yields", "Rendimientos"))}
      <p>${tr(
        "Civilization's five yields mapped onto real Mexican statistics. Job-based yields count employed residents by SCIAN sector (INEGI Censo 2020 & ENOE). <b>Gold is GDP in current US dollars ($)</b>, allocating Mexico's World Bank current-USD GDP across states and municipalities via INEGI Censos Económicos Gross Value Added.",
        "Los cinco rendimientos de Civilization mapeados a estadísticas oficiales de México. Alimentos, Producción, Ciencia y Cultura cuentan residentes ocupados por sector SCIAN (INEGI Censo 2020 y ENOE). <b>Oro es el PIB anual en dólares (USD, $)</b>, distribuido mediante el Valor Agregado Censal Bruto de los Censos Económicos de INEGI.",
      )}</p>
      <table>${data.nation.yields.map((y) => `<tr><td class="ic" style="color:${esc(y.color)}">${glyph(y, 26)}</td><td><b style="color:${esc(y.color)}">${esc(y.label)}${y.key === "gold" ? ` (${tr("GDP", "PIB")})` : ""}</b><br>${esc(y.description)}</td></tr>`).join("")}</table>`,
    States: () => `
      ${h2("terrain", "🗺️", tr("States", "Estados"))}
      <p>${tr(
        `Click any Mexican land hex without a city to open its state panel. All 32 federal entities (Aguascalientes through Zacatecas, including Ciudad de México) are mapped and ranked (#1 to #32).`,
        `Haz clic en cualquier hexágono terrestre sin ciudad para abrir el panel de su entidad federativa. Las 32 entidades federativas están representadas y clasificadas (#1 a #32).`,
      )}</p>
      <p>${tr(
        "Interstate metropolitan areas (Valle de México across CDMX, Edomex & Hidalgo; La Laguna across Coahuila & Durango; Puebla-Tlaxcala; Tampico; Puerto Vallarta) appear under every state they span.",
        "Las Zonas Metropolitanas interestatales (Valle de México, La Laguna, Puebla-Tlaxcala, Tampico, Puerto Vallarta-Bahía de Banderas) aparecen listadas en cada estado que abarcan.",
      )}</p>`,
    Terrain: () => {
      const t = data.w?.tables || resolveTables(data.world.tables);
      const hasCover = Array.isArray(data.world.cover);
      const row = (x) => `<tr><td class="nm">${x.color ? `<span class="swatch" style="background:${esc(x.color)}"></span>` : ""}${
        COVER_ICON[x.key] ? icon(COVER_ICON[x.key], "", { size: 15 }) + " " : ""}<b>${esc(x.name)}</b></td><td>${esc(x.rule || "")}</td></tr>`;
      return `
      ${h2("terrain", "🗺️", tr("Terrain", "Terreno"))}
      <p>${tr(
        "Each hex averages NOAA ETOPO1 elevation samples inside it (from Sea of Cortez trenches to Pico de Orizaba at 5,636 m) and INEGI Uso del Suelo y Vegetación Serie VII land-cover plots.",
        "Cada hexágono promedia muestras de altitud NOAA ETOPO1 (desde fosas marinas hasta el Pico de Orizaba) y parcelas de INEGI Uso del Suelo y Vegetación Serie VII.",
      )}</p>
      <h4>${icon("l-forest", "🌲", { size: 16 })} ${tr("Land cover", "Cobertura del suelo")}</h4>
      ${hasCover ? `<table>${t.cover.filter((x) => x.id > 0).map(row).join("")}</table>` : ""}
      <h4>${tr("Relief", "Relieve")}</h4>
      <table>${t.relief.map(row).join("")}</table>
      <h4>${icon("r-hydro", "💧", { size: 16 })} ${tr("Water", "Agua")}</h4>
      <table>${t.water.filter((x) => x.id > 0).map(row).join("")}</table>`;
    },
    Lenses: () => `
      ${h2("layers", "▤", tr("Lenses", "Lentes"))}
      <p>${tr(
        `Lenses recolour Mexico's 2,941 land hexes across 25 socioeconomic, linguistic, hydrological and environmental indicators (${esc(data.lenses.vintage)}). Hover or drag the legend histogram (or click a category swatch) to isolate any range on the map.`,
        `Los lentes recolorean los 2,941 hexágonos terrestres de México con 25 indicadores socioeconómicos, lingüísticos, hídricos y ambientales (${esc(data.lenses.vintage)}). Pasa el cursor o arrastra sobre el histograma para filtrar rangos en el mapa.`,
      )}</p>
      ${(data.lenses.groups || [{ id: null, name: "" }]).map((g) => {
        const ls = data.lenses.lenses.filter((l) => !g.id || l.group === g.id);
        if (!ls.length) return "";
        return `${g.name ? `<h3 class="grp">${icon(`g-${g.id}`, "", { size: 16 })} ${esc(g.name)}</h3>` : ""}${ls.map((l) => `
          <div class="lens-entry"><div class="le-ic">${glyph(l, 26)}</div><div>
          <h4>${esc(l.name)}</h4><p>${esc(l.description)}<br>
          <i class="le-ramp" style="background:linear-gradient(90deg, ${(l.ramp || []).map(esc).join(",")})"></i>
          <span class="muted">${esc(l.scale)}, ${l.domain[0].toLocaleString()}–${l.domain[1].toLocaleString()} ${esc(l.unit)}${l.source ? " · " + esc(srcName(l.source)) : ""}</span></p></div></div>`).join("")}`;
      }).join("")}`,
    Resources: () => {
      const r = data.resources;
      if (!r?.types?.length) return `${h2("resources", "⛏️", tr("Resources", "Recursos"))}<p class="muted">No resources layer.</p>`;
      const count = new Map();
      for (const it of r.items || []) count.set(it.type, (count.get(it.type) || 0) + 1);
      const catLabel = { energy: tr("Energy", "Energía"), mineral: tr("Minerals & Mining", "Minería"), agri: tr("Agriculture", "Agricultura") };
      const cats = [...new Set(r.types.map((t) => t.category || "other"))];
      return `
      ${h2("resources", "⛏️", tr("Resources", "Recursos"))}
      <p>${tr(
        "Resources mark Mexico's major CFE/IPP power stations, SGM/CAMIMEX flagship mines (world #1 in silver), Sonora lithium, and CNH oil & gas provinces. Press R to toggle.",
        "Los recursos marcan las grandes centrales eléctricas (CFE/PIE), minas emblemáticas (SGM/CAMIMEX, #1 mundial en plata), litio en Sonora y provincias petroleras/gasíferas (CNH). Pulsa R para mostrar u ocultar.",
      )}</p>
      ${cats.map((c) => `<h4>${esc(catLabel[c] || c)}</h4><table class="res-table">
        <tr><th></th><th>${tr("Type", "Tipo")}</th><th>${tr("Criteria", "Criterio")}</th><th>${tr("Sites", "Sitios")}</th></tr>
        ${r.types.filter((t) => (t.category || "other") === c).map((t) => `<tr>
          <td class="ic"><span class="res-ic" style="background:${esc(t.color || "#24384f")};color:${inkOn(t.color)}">${glyph(t, 20)}</span></td>
          <td class="nm"><b>${esc(t.name)}</b>${t.unit ? `<br><span class="muted">${esc(t.unit)}</span>` : ""}</td>
          <td>${esc(t.description || "")}<br><span class="muted">${tr("Source", "Fuente")}: ${esc(srcName(t.source))}</span></td>
          <td class="num">${count.get(t.id) || 0}</td></tr>`).join("")}</table>`).join("")}`;
    },
    Sources: () => `
      ${h2("pedia", "📖", tr("Sources", "Fuentes de datos"))}
      ${data.sources.map((s) => `
        <h4>${esc(s.title)}</h4>
        <p>${esc(s.description)}<br>
        <span class="muted">${esc(s.publisher)} · ${esc(s.license)}${s.vintage ? " · " + esc(s.vintage) : ""} ·
        <a href="${esc(s.homepage)}" target="_blank" rel="noopener">homepage</a></span></p>
        <table>${(s.files || []).map((f) => `<tr><td><code>${esc(f.url)}</code></td><td class="muted" style="white-space:nowrap">${esc((f.retrieved || "").slice(0, 10))}<br>${((f.bytes || 0) / 1e6).toFixed(1)} MB</td></tr>`).join("")}</table>`).join("")}`,
  };

  function renderNav() {
    const labels = PAGE_LABELS();
    nav.innerHTML = `<div class="hd">${tr("Almanac", "Almanaque")}</div>` +
      Object.keys(pages).map((p) => `<button data-page="${esc(p)}">${esc(labels[p] || p)}</button>`).join("");
  }

  const show = (name) => {
    if (!pages[name]) name = "About this map";
    currentKey = name;
    renderNav();
    body.innerHTML = pages[name]();
    body.scrollTop = 0;
    nav.querySelectorAll("button").forEach((b) => {
      const on = b.dataset.page === name;
      b.classList.toggle("active", on);
      b.setAttribute("aria-current", on ? "page" : "false");
    });
  };
  renderNav();
  nav.onclick = (e) => {
    const b = e.target.closest("button[data-page]");
    if (b) show(b.dataset.page);
  };
  const close = () => {
    if (modal.hidden) return;
    modal.hidden = true;
    if (restoreFocus && document.contains(restoreFocus)) restoreFocus.focus();
    restoreFocus = null;
  };
  modal.onclick = (e) => {
    if (e.target === modal || e.target.closest("[data-close]")) close();
  };
  modal.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const f = [...card.querySelectorAll("button, a[href], [tabindex]:not([tabindex='-1'])")].filter((x) => x.offsetParent);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });

  return {
    open(page = "About this map") {
      if (modal.hidden) restoreFocus = document.activeElement;
      show(page);
      modal.hidden = false;
      (nav.querySelector("button.active") || card.querySelector("[data-close]"))?.focus();
    },
    refresh() {
      renderNav();
      if (!modal.hidden) show(currentKey);
    },
    close,
    get isOpen() {
      return !modal.hidden;
    },
  };
}
