// Bilingual (EN / ES) hover tooltips for MexicoCiv's map-art layers.
import { esc, compact, int, pct } from "../../format.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";
import { isEs, tr } from "../../i18n.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const num = (n) => (n == null || !Number.isFinite(n) ? "–" : compact(n));
const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");

function usd(n) {
  if (n == null || !Number.isFinite(n)) return "–";
  const a = Math.abs(n);
  if (a >= 1e12) return `$${(n / 1e12).toFixed(2)} ${tr("trillion", "billones USD")}`;
  if (a >= 1e9) return `$${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} ${tr("billion", "mil millones USD")}`;
  if (a >= 1e6) return `$${(n / 1e6).toFixed(1)} ${tr("million", "millones USD")}`;
  return `$${int(n)}`;
}

const HUB_EN = { L: "Large hub airport", M: "Medium hub airport", S: "Small hub airport", N: "Regional commercial airport" };
const HUB_ES = { L: "Aeropuerto hub principal", M: "Aeropuerto hub mediano", S: "Aeropuerto comercial regional", N: "Aeropuerto comercial" };
const WONDER_KIND_ES = {
  natural: "Maravilla natural (CONANP)",
  monument: "Zona arqueológica (INAH)",
  university: "Gran universidad de investigación",
  landmark: "Monumento y museo histórico",
};

export const tips = {
  port(p) {
    const yr = p.year ?? "";
    const lines = [
      `<b>${esc(p.name)}</b> ${muted(`${tr("Seaport", "Puerto marítimo")}, ${esc(p.state || "")}`)}`,
      `#${esc(p.rank)} ${tr("by cargo", "por carga")} · <b>${num(p.tons)}</b> ${tr("tons", "toneladas")} (${esc(yr)})`,
    ];
    if (p.foreign != null || p.domestic != null) {
      lines.push(`${tr("Foreign trade", "Altura (exterior)")} ${num(p.foreign)} · ${tr("coastal", "cabotaje")} ${num(p.domestic)}`);
    }
    if (p.imports != null || p.exports != null) {
      lines.push(`${tr("Imports", "Importación")} ${num(p.imports)} · ${tr("exports", "exportación")} ${num(p.exports)}`);
    }
    lines.push(muted(tr(
      "SEMAR / Coordinación General de Puertos y Marina Mercante.",
      "SEMAR / Coordinación General de Puertos y Marina Mercante.",
    )));
    return lines.join("<br>");
  },
  airport(a) {
    const hubs = isEs() ? HUB_ES : HUB_EN;
    const lines = [`<b>${esc(a.id)} · ${esc(a.name)}</b> ${muted(esc([a.city, a.state].filter(Boolean).join(", ")))}`];
    lines.push(a.hub ? esc(hubs[a.hub] || a.hub) : tr("Cargo airport", "Aeropuerto de carga"));
    if (a.enplanements != null) {
      let ch = "";
      if (a.enplanements_prev > 0) {
        const r = a.enplanements / a.enplanements_prev - 1;
        ch = ` (${sign(r)}${Math.abs(r * 100).toFixed(1)}% vs ${a.year - 1})`;
      }
      lines.push(`<b>${num(a.enplanements)}</b> ${tr("boardings in", "pasajeros embarcados en")} ${esc(a.year)}${ch}`);
    }
    if (a.cargo_lbs != null) lines.push(`${tr("Air cargo", "Carga aérea")}: ${num(a.cargo_lbs)} lb`);
    lines.push(muted("AFAC Estadística Operacional Aeroportuaria."));
    return lines.join("<br>");
  },
  fort(f, m) {
    const comp = m.data.military?.components?.find((c) => c.id === f.component);
    const name = comp?.name || FORT_KINDS[fortKind(f.component)]?.name || tr("Defense site", "Instalación militar");
    const tier = (isEs()
      ? { major: "Instalación principal", base: "Base / Zona", site: "Guarnición" }
      : { major: "Major installation", base: "Base / Command", site: "Garrison site" })[f.tier] || "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(f.state || ""))}`,
      `${esc(name)}${f.joint ? ` · ${tr("joint base", "base conjunta")}` : ""} · ${esc(tier)}`,
    ];
    if (f.area_km2 != null) lines.push(`${tr("Reservation area", "Superficie")} ${int(f.area_km2)} km²`);
    lines.push(muted(tr(
      "SEDENA / FAM / SEMAR regional commands & military bases.",
      "Regiones Militares, Bases Aéreas FAM y Regiones Navales (SEDENA / SEMAR).",
    )));
    return lines.join("<br>");
  },
  range(r, m) {
    const comp = m.data.military?.components?.find((c) => c.id === r.component);
    return [
      `<b>${esc(r.name)}</b> ${muted(esc(r.state || ""))}`,
      `${tr("Restricted military ground", "Campo de adiestramiento militar")} · ${esc(comp?.name || "")} · ${int(r.area_km2)} km²`,
      muted(tr("Major SEDENA reservation, drawn on the hexes it covers.", "Reserva militar SEDENA dibujada sobre los hexágonos que cubre.")),
    ].join("<br>");
  },
  wonder(x, m) {
    const k = isEs() ? (WONDER_KIND_ES[x.kind] || "Maravilla") : (WONDER_KINDS[x.kind]?.name || "Wonder");
    const rule = m.data.wonders?.rules?.find((r) => r.id === x.rule);
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc([x.state].filter(Boolean).join("")))}`];
    if (x.kind === "university") {
      lines.push(`${esc(k)} · #${esc(x.rank)} ${tr("by research scale", "por escala de investigación")}`);
      if (mt.rd_usd != null) lines.push(`${tr("Research & graduate budget", "Investigación y posgrado")} ≈ ${usd(mt.rd_usd)} (${esc(mt.year)})`);
      if (mt.enrollment != null) lines.push(`${int(mt.enrollment)} ${tr("students enrolled", "estudiantes matriculados")} (ANUIES ${esc(mt.enrollment_year)})`);
    } else if (x.curated) {
      lines.push(`${esc(k)} · ${tr("iconic national landmark", "monumento histórico emblemático")}`);
      if (mt.visits != null) lines.push(`<b>${num(mt.visits)}</b> ${tr("INAH visitors", "visitantes INAH")} (${esc(mt.year)})`);
      if (mt.designated) lines.push(`${tr("Founded / inaugurated", "Fundado / inaugurado")}: ${esc(mt.designated)}`);
    } else if (x.kind === "monument") {
      lines.push(`${esc(k)} · #${esc(x.rank)} ${tr("most visited in Mexico", "más visitada de México")}`);
      if (mt.visits != null) {
        const ext = mt.visits_foreign ? ` (${pct(mt.visits_foreign / mt.visits, 0)} ${tr("international", "extranjeros")})` : "";
        lines.push(`<b>${num(mt.visits)}</b> ${tr("visitors in", "visitantes en")} ${esc(mt.year)}${ext}`);
      }
    } else {
      lines.push(`${esc(k)} · #${esc(x.rank)}`);
      if (mt.visits != null) lines.push(`≈ <b>${num(mt.visits)}</b> ${tr("annual visitors", "visitantes anuales")} (${esc(mt.year)})`);
      if (mt.area_km2 != null) lines.push(`${int(mt.area_km2)} km² ${tr("protected area", "de área natural protegida")}`);
    }
    if (!isEs() && rule?.text) lines.push(muted(esc(rule.text)));
    return lines.join("<br>");
  },
  pueblo(p) {
    const desc = isEs() ? (p.description_es || p.description_en) : (p.description_en || p.description_es);
    const meta = [];
    if (p.year) meta.push(tr(`Designated ${p.year}`, `Nombrado en ${p.year}`));
    if (p.elevation_m != null) meta.push(`${int(p.elevation_m)} m ${tr("elev.", "msnm")}`);
    if (p.population) meta.push(`${num(p.population)} ${tr("residents", "hab.")}`);
    const tags = Array.isArray(p.tags) && p.tags.length ? p.tags.slice(0, 4).map(esc).join(" · ") : "";
    const lines = [
      `<b>✨ ${esc(p.name)}</b> ${muted(esc(p.state_name || p.state || ""))}`,
      `<span style="color:#f4c96b">${tr("SECTUR Pueblo Mágico", "Pueblo Mágico (SECTUR)")}</span>${meta.length ? ` · ${esc(meta.join(" · "))}` : ""}`,
    ];
    if (desc) lines.push(esc(desc));
    if (tags) lines.push(muted(tags));
    return lines.join("<br>");
  },
  route(rt, m) {
    const r = rt.route;
    const t = m.data.trade || {};
    const a = rt.a?.short || rt.a?.name || r.a, b = rt.b?.short || rt.b?.name || r.b;
    const modes = Object.entries(r.modes || {}).filter(([, v]) => v >= 0.05).sort((p, q) => q[1] - p[1])
      .map(([k, v]) => `${esc(MODE_STYLE[k]?.label || k)} ${Math.round(v * 100)}%`).join(" · ");
    const com = t.commodities?.[r.top_commodity];
    const lines = [
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`${tr("freight corridor", "corredor de carga")} #${esc(r.rank)}`)}`,
      `<b>${usd(r.value_musd * 1e6)}</b> ${tr("per year", "anuales")}, ${num(r.tons_k * 1e3)} ${tr("tons", "toneladas")} (${esc(t.year ?? "")})`,
    ];
    if (modes) lines.push(modes);
    if (com) lines.push(`${tr("Leading cargo", "Carga principal")}: ${esc(com)}`);
    lines.push(muted(tr(
      "Both directions summed along Mexico's highway and rail network.",
      "Ambos sentidos sumados sobre la red carretera y ferroviaria de México.",
    )));
    return lines.join("<br>");
  },
};
