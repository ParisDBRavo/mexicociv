import { css } from "../color.js";
import { esc } from "../format.js";
import { isCapital } from "../world.js";
import { yieldGrid, amenities, industries, gdpRow, popLine, growthSpan, showPanel, hidePanel } from "./infoPanel.js";
import { tr } from "../i18n.js";

export function openCityPanel(city, ctx) {
  const { w, nation } = ctx;
  const n = nation.nation;
  const owner = city.cell != null ? w.raw.owner[city.cell] : -1;
  const col = css(w.stateColor[owner] || [190, 190, 190]);

  const states = (city.states || [])
    .map((abbr) => ({ abbr, i: w.raw.states.findIndex((s) => s.abbr === abbr) }))
    .map(({ abbr, i }) => (i >= 0 && ctx.onState
      ? `<button class="chip" data-state="${i}" title="${esc(w.raw.states[i].name)}">${esc(abbr)}</button>`
      : `<span class="chip">${esc(abbr)}</span>`))
    .join("");

  const growth = growthSpan(city, n);

  showPanel({
    kind: "city",
    stripe: col,
    title: city.name,
    titleHtml: `${isCapital(city) ? `<span class="cap" title="${tr("National capital", "Capital nacional")}">★</span> ` : ""}${esc(city.name)}`,
    sub: `${esc(city.full || "")}${states ? `<div class="chips">${states}</div>` : ""}`,
    headExtra: popLine(city, growth),
    sections: [
      { title: tr("Yields", "Rendimientos"), html: `<div class="yield-grid">${yieldGrid(nation, city.yields)}</div>` },
      { title: tr("Economy & Income (USD)", "Economía e Ingreso (USD)"), html: amenities(city, n) + gdpRow(city) },
      { title: tr("Districts · where people work", "Distritos · sectores de empleo"), html: industries(city, nation) },
    ],
    foot: `${tr("Source", "Fuente")}: ${esc(nation.vintage)}${nation.gdp_vintage ? `; ${tr("GDP", "PIB")}: ${esc(nation.gdp_vintage)}` : ""}.
      ${tr("Green ×N = industry share is N× Mexico's national share.", "Verde ×N = la proporción de empleo es N× la media nacional de México.")}`,
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelectorAll("[data-state]").forEach((b) => (b.onclick = () => ctx.onState(+b.dataset.state)));
    },
  });
}

export const closeCityPanel = hidePanel;
