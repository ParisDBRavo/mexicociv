// City View "Citizens" rows: the metro's people as rows of small figures (citizens.json, ACS 1-year).
//
//   citizensHtml(m, data) → HTML      the rows (placeholders for the figure canvases)
//   mountCitizens(host, m, data)       paints the figures and wires the hover / focus read-out
//
// Each row: N figures (workforce 20, ages 10, commute 10 from the file; education and origins 10, rounded here with
// the same largest-remainder method), a caption ("each figure ≈ 72K workers"), a read-out line that a hovered or
// focused figure fills ("1 in 7 workers in San Jose is an engineer, coder or scientist (US: 1 in 14)"), and a thin
// U.S. bar for comparison. A row Census left out is said so, never drawn as zeros.
import { esc, int, pct } from "../../format.js";
import { compact } from "./fmt.js";
import { CATEGORY_COLOR, figureCanvas, loadPainter } from "./figures.js";
import { tr } from "../../i18n.js";

const getRows = () => [
  { id: "workforce", title: tr("Workforce", "Ocupación"), sub: tr("by occupation", "por tipo de ocupación"), noun: [tr("worker", "trabajador"), tr("workers", "trabajadores")], n: null },
  { id: "age", title: tr("Generations", "Generaciones"), sub: tr("by age", "por edad"), noun: [tr("resident", "habitante"), tr("residents", "habitantes")], n: null },
  { id: "commute", title: tr("Commute", "Traslado"), sub: tr("how workers get to work", "medio de transporte al trabajo"), noun: [tr("worker", "trabajador"), tr("workers", "trabajadores")], n: null },
  { id: "education", title: tr("Education", "Escolaridad"), sub: tr("educated adults", "adultos escolarizados"), noun: [tr("adult", "adulto"), tr("adults", "adultos")], n: 10 },
  { id: "nativity", title: tr("Origins", "Origen"), sub: tr("where residents were born", "lugar de nacimiento"), noun: [tr("resident", "habitante"), tr("residents", "habitantes")], n: 10 },
];

// [singular verb phrase, plural verb phrase] per category, for "1 in 7 workers in X is …" / "7 in 10 … are …".
const PHRASE = {
  workforce: {
    executive: ["is an executive or manager", "are executives or managers"],
    engineer: ["is an engineer, coder or scientist", "are engineers, coders or scientists"],
    scholar: ["is a teacher, lawyer, artist or media worker", "are teachers, lawyers, artists or media workers"],
    healer: ["works in health care", "work in health care"],
    service: ["works in food, cleaning, care or protective service", "work in food, cleaning, care or protective service"],
    clerk: ["works in sales or an office", "work in sales or offices"],
    farmer: ["farms, fishes or works in forestry", "farm, fish or work in forestry"],
    builder: ["builds, installs or repairs", "build, install or repair"],
    maker: ["works in a factory, transport or a warehouse", "work in factories, transport or warehouses"],
  },
  age: {
    child: ["is a child (under 18)", "are children (under 18)"],
    young: ["is a young adult (18–34)", "are young adults (18–34)"],
    midlife: ["is middle-aged (35–64)", "are middle-aged (35–64)"],
    elder: ["is 65 or older", "are 65 or older"],
  },
  commute: {
    drove_alone: ["drives to work alone", "drive to work alone"],
    carpool: ["carpools to work", "carpool to work"],
    transit: ["takes public transit to work", "take public transit to work"],
    walk: ["walks to work", "walk to work"],
    other: ["bikes or takes a taxi, motorcycle or other way to work", "bike or take a taxi, motorcycle or other way to work"],
    home: ["works from home", "work from home"],
  },
  education: {
    less_than_hs: ["has no high-school diploma", "have no high-school diploma"],
    high_school: ["finished high school (or a GED) but no college", "finished high school (or a GED) but no college"],
    some_college: ["has some college or an associate's degree", "have some college or an associate's degree"],
    bachelors: ["has a bachelor's degree (and no higher)", "have a bachelor's degree (and no higher)"],
    graduate: ["has a master's, professional degree or doctorate", "have a master's, professional degree or doctorate"],
  },
  nativity: {
    born_in_state: ["was born in the state they live in", "were born in the state they live in"],
    other_state: ["was born in another Mexican state", "were born in another Mexican state"],
    native_abroad: ["was born abroad to Mexican parents", "were born abroad to Mexican parents"],
    foreign_born: ["was born in another country", "were born in another country"],
  },
};

// Short legend labels (the file's labels are long).
const SHORT = {
  workforce: { executive: "Executives", engineer: "Engineers", scholar: "Teachers & arts", healer: "Health", service: "Service",
    clerk: "Sales & office", farmer: "Farm", builder: "Builders", maker: "Makers & movers" },
  age: { child: "Under 18", young: "18–34", midlife: "35–64", elder: "60+" },
  commute: { drove_alone: "Auto / Moto", carpool: "Carpool", transit: "Transit", walk: "Walk", other: "Bike & taxi", home: "From home" },
  education: { less_than_hs: "Basic", high_school: "High school", some_college: "Technical", bachelors: "Bachelor's", graduate: "Graduate" },
  nativity: { born_in_state: "This state", other_state: "Other MX state", native_abroad: "MX abroad", foreign_born: "Foreign-born" },
};

/** Largest-remainder rounding of counts into n figures (the pipeline's method, for rows without figures). */
export function largestRemainder(counts, keys, n) {
  const tot = keys.reduce((a, k) => a + (counts[k] || 0), 0);
  if (!(tot > 0)) return null;
  const raw = keys.map((k) => ((counts[k] || 0) / tot) * n);
  const out = raw.map(Math.floor);
  let left = n - out.reduce((a, v) => a + v, 0);
  const order = raw.map((v, j) => [v - Math.floor(v), j]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  for (let k = 0; k < left; k++) out[order[k][1]]++;
  return Object.fromEntries(keys.map((k, j) => [k, out[j]]));
}

/** "1 in 7", "3 in 10", "fewer than 1 in 1,000". */
export function oneIn(share) {
  if (share == null || !Number.isFinite(share)) return null;
  if (share <= 0) return { text: "none", plural: true };
  if (share < 0.001) return { text: "fewer than 1 in 1,000", plural: false };
  if (share >= 0.3) {
    const k = Math.round(share * 10);
    return k >= 10 ? { text: "nearly all", plural: true } : { text: `${k} in 10`, plural: k !== 1 };
  }
  const n = Math.round(1 / share);
  return { text: `1 in ${int(n)}`, plural: false };
}

function sentence(rowId, key, share, natShare, cityName, noun) {
  const a = oneIn(share);
  if (!a) return "";
  const ph = PHRASE[rowId]?.[key] || ["is in this group", "are in this group"];
  const us = oneIn(natShare);
  const lead = a.text.charAt(0).toUpperCase() + a.text.slice(1);
  return `${lead} ${noun[1]} in ${cityName} ${a.plural ? ph[1] : ph[0]}${us ? ` (MX: ${us.text})` : ""}`;
}

function rowModel(rowDef, row, nat, groups, figuresN) {
  const keys = (groups[rowDef.id] || []).map((g) => g.key);
  const n = figuresN[rowDef.id] ?? rowDef.n ?? 10;
  const figs = row.figures || largestRemainder(row.counts || {}, keys, n);
  const natFigs = nat?.figures || (nat ? largestRemainder(nat.counts || {}, keys, n) : null);
  return { keys, n, figs, natFigs };
}

// Specialists by row/key from the file (ratios from unrounded shares).
function specMap(city) {
  const m = new Map();
  for (const s of city?.specialists || []) m.set(`${s.row}|${s.key}`, s);
  return m;
}

/** The Citizens rows. data = citizens.json (or null / undefined while loading). */
export function citizensHtml(m, data) {
  const c = m.city;
  if (data === undefined) return `<p class="muted cv-note">Loading the citizen mix…</p>`;
  if (!data || !data.cities) return `<p class="muted cv-note">The citizen mix is not available.</p>`;
  const row0 = data.cities[c.id];
  if (!row0) {
    return `<p class="muted cv-note">Census published none of the citizen tables for ${esc(c.name)} in the ${esc(data.vintage || "ACS 1-year")} release (it leaves out small areas), so there are no citizen figures here.</p>`;
  }
  const nat = data.national || {};
  const groups = data.groups || {};
  const specs = specMap(row0);
  const label = Object.fromEntries(Object.entries(groups).map(([r, gs]) => [r, Object.fromEntries(gs.map((g) => [g.key, g.label]))]));

  const ROWS = getRows();
  // Headline: median age, degrees, foreign-born, and the "great person" call-out (the strongest specialist).
  const med = row0.age?.median, usMed = nat.age?.median;
  const ba = row0.education?.bachelors_plus, usBa = nat.education?.bachelors_plus;
  const fb = row0.nativity?.foreign_born ?? row0.nativity?.shares?.foreign_born;
  const usFb = nat.nativity?.foreign_born ?? nat.nativity?.shares?.foreign_born;
  const chip = (v, us, fmt, lbl, tip) => (v == null ? "" : `<div class="cv-cz-chip" title="${esc(tip)}"><b>${fmt(v)}</b><span>${esc(lbl)}</span>${us != null ? `<small>MX ${fmt(us)}</small>` : ""}</div>`);
  const top = (row0.specialists || []).find((s) => s.ratio >= (data.rule?.specialist_high ?? 1.5));
  const topRow = ROWS.find((r) => r.id === top?.row);
  const great = top && topRow ? `<div class="cv-great" style="--fc:${esc(CATEGORY_COLOR[top.row]?.[top.key] || "#c9a45c")}">
      <span class="cv-great-fig" data-great="${esc(top.row)}|${esc(top.key)}" aria-hidden="true"></span>
      <div><small>${tr("Standout citizens", "Ciudadanos destacados")}</small><b>${esc(label[top.row]?.[top.key] || top.key)}</b>
      <span>${pct(top.share, 1)} ${tr("here vs", "aquí vs")} ${pct(top.national, 1)} ${tr("nationally", "nacional")}: ${top.ratio.toFixed(1)}× ${tr("Mexico's share.", "la media de México.")}</span></div></div>` : "";

  const rows = ROWS.map((rd) => {
    const row = row0[rd.id];
    const head = `<div class="cv-cz-h"><b>${esc(rd.title)}</b><span>${esc(rd.sub)}</span></div>`;
    if (!row) {
      return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}
        <p class="muted cv-note">${tr("No table published for this area.", "Sin datos disponibles para esta zona.")}</p></div>`;
    }
    const { keys, n, figs } = rowModel(rd, row, nat[rd.id], groups, data.figures || {});
    if (!figs) return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}<p class="muted cv-note">No counts for this row.</p></div>`;
    const per = row.total / n;
    const cells = [];
    for (const k of keys) {
      for (let j = 0; j < (figs[k] || 0); j++) {
        const sp = specs.get(`${rd.id}|${k}`);
        const mark = sp ? (sp.ratio >= 1 ? "up" : "down") : "";
        cells.push(`<span class="cv-fig${mark ? ` ${mark}` : ""}" tabindex="${j ? -1 : 0}" role="img" data-k="${esc(k)}" aria-label="${esc(label[rd.id]?.[k] || k)}"></span>`);
      }
    }
    const legend = keys.map((k) => {
      const sh = row.shares?.[k], us = nat[rd.id]?.shares?.[k];
      const sp = specs.get(`${rd.id}|${k}`);
      const chev = sp ? `<em class="${sp.ratio >= 1 ? "up" : "down"}" title="${sp.ratio.toFixed(1)}× MX">${sp.ratio >= 1 ? "▲" : "▼"}</em>` : "";
      return `<span class="cv-cz-k${figs[k] ? "" : " zero"}" data-k="${esc(k)}" title="${esc(label[rd.id]?.[k] || k)}: ${sh != null ? pct(sh, 1) : "–"}${us != null ? ` (MX ${pct(us, 1)})` : ""}"><i style="background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}"></i>${esc(SHORT[rd.id]?.[k] || k)} <small>${sh != null ? pct(sh, 0) : "–"}</small>${chev}</span>`;
    }).join("");
    const usBar = nat[rd.id]?.shares ? `<div class="cv-cz-us" title="Mexico national mix"><span>MX</span><div>${keys.map((k) => {
      const s = nat[rd.id].shares[k] || 0;
      return s > 0 ? `<i style="flex:${s};background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}" title="${esc(SHORT[rd.id]?.[k] || k)}: ${pct(s, 1)} in Mexico"></i>` : "";
    }).join("")}</div></div>` : "";
    const cap = `${tr("Each figure", "Cada figura")} ≈ ${compact(per)} ${rd.noun[1]} · ${compact(row.total)} ${tr("in all", "en total")}`;
    const extra = rd.id === "age" && med != null ? ` · ${tr("median age", "edad mediana")} ${med.toFixed(1)}${usMed != null ? ` (MX ${usMed.toFixed(1)})` : ""}` : "";
    return `<div class="cv-cz-row" data-row="${rd.id}" style="--n:${n}">${head}
      <div class="cv-figs" role="group" aria-label="${esc(rd.title)}: ${keys.filter((k) => figs[k]).map((k) => `${figs[k]} of ${n} ${SHORT[rd.id]?.[k] || k}`).join(", ")}">${cells.join("")}</div>
      ${usBar}
      <div class="cv-cz-out" aria-live="polite" data-default="${esc(cap + extra)}">${esc(cap + extra)}</div>
      <div class="cv-cz-legend">${legend}</div>
    </div>`;
  }).join("");

  return `
    <div class="cv-cz-top">
      ${chip(med, usMed, (v) => v.toFixed(1), tr("median age", "edad mediana"), "INEGI Censo 2020")}
      ${chip(ba, usBa, (v) => pct(v, 0), tr("have a degree", "licenciatura+"), "INEGI Censo 2020")}
      ${chip(fb, usFb, (v) => pct(v, 0), tr("born abroad", "extranjeros"), "INEGI Censo 2020")}
    </div>
    ${great}
    <div class="cv-cz">${rows}</div>
    <p class="cv-note">${esc(data.vintage || "INEGI Censo 2020 & ENOE 2025")}. ${tr("Figures rounded via largest remainder; hover or tap a figure for its share. ▲▼ = ≥1.5× or ≤0.67× Mexico's national share.", "Figuras redondeadas por resto mayor; pasa el cursor o toca una figura para ver su proporción. ▲▼ = ≥1.5× o ≤0.67× la media nacional.")}</p>`;
}

/** Paint the figure canvases and wire the read-outs. */
export function mountCitizens(host, m, data) {
  if (!host || !data?.cities?.[m.city.id]) return;
  const row0 = data.cities[m.city.id];
  const nat = data.national || {};
  const dpr = Math.min(3, Math.max(1, Math.round((devicePixelRatio || 1) * 2) / 2));
  const paintAll = () => {
    host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
      const rid = rowEl.dataset.row;
      rowEl.querySelectorAll(".cv-fig").forEach((el) => {
        const src = figureCanvas(rid, el.dataset.k, 36, dpr);
        const cv = document.createElement("canvas");
        cv.width = src.width;
        cv.height = src.height;
        cv.getContext("2d").drawImage(src, 0, 0);
        el.replaceChildren(cv);
      });
    });
    const g = host.querySelector("[data-great]");
    if (g) {
      const [rid, k] = g.dataset.great.split("|");
      const src = figureCanvas(rid, k, 36, dpr);
      const cv = document.createElement("canvas");
      cv.width = src.width;
      cv.height = src.height;
      cv.getContext("2d").drawImage(src, 0, 0);
      g.replaceChildren(cv);
    }
  };
  paintAll();
  // Once the citizen painter (render/art/people.js) loads, repaint the figures.
  loadPainter().then(() => { if (host.isConnected) paintAll(); });

  const ROWS = getRows();
  host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
    const rid = rowEl.dataset.row;
    const rd = ROWS.find((r) => r.id === rid);
    const row = row0[rid];
    const out = rowEl.querySelector(".cv-cz-out");
    if (!row || !out) return;
    const show = (k) => {
      rowEl.querySelectorAll("[data-k]").forEach((el) => el.classList.toggle("lit", el.dataset.k === k));
      rowEl.classList.toggle("focus", !!k);
      if (!k) {
        out.textContent = out.dataset.default;
        out.classList.remove("on");
        return;
      }
      const sh = row.shares?.[k], us = nat[rid]?.shares?.[k];
      out.innerHTML = `${esc(sentence(rid, k, sh, us, m.city.name, rd.noun))}<small>${sh != null ? pct(sh, 1) : "–"} ${tr("here", "aquí")}${us != null ? ` · ${pct(us, 1)} ${tr("in Mexico", "en México")}` : ""}${row.counts?.[k] != null ? ` · ≈${compact(row.counts[k])} ${tr("people", "hab.")}` : ""}</small>`;
      out.classList.add("on");
    };
    let pinned = null;
    rowEl.addEventListener("pointerover", (e) => {
      const el = e.target.closest("[data-k]");
      if (el && rowEl.contains(el)) show(el.dataset.k);
    });
    rowEl.addEventListener("pointerleave", () => show(pinned));
    rowEl.addEventListener("focusin", (e) => {
      const el = e.target.closest("[data-k]");
      if (el) show(el.dataset.k);
    });
    rowEl.addEventListener("focusout", () => show(pinned));
    // A tap pins the category (phones have no hover); another tap on it lets go.
    rowEl.addEventListener("click", (e) => {
      const el = e.target.closest("[data-k]");
      if (!el) return;
      pinned = pinned === el.dataset.k ? null : el.dataset.k;
      show(pinned);
    });
  });
}
