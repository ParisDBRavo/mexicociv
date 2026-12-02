// Map-art extension: Mexican Autopistas & Federal Highways, Railroads, SEMAR Ports & AFAC Airports,
// SEDENA/SEMAR Forts & Ranges, Wonders & CONANP Protected Land, SECTUR Pueblos Mágicos (177 towns), and Freight Trade Routes.
import { createModel } from "./model.js";
import { makeLayers } from "./layers.js";
import { tips } from "./tips.js";
import { tr, onLangChange } from "../../i18n.js";

const TOGGLES = [
  {
    id: "pueblos", icon: "✨", def: true, layers: ["pueblos", "plates"],
    en: ["Pueblos Mágicos", "All 177 SECTUR Pueblos Mágicos cultural & historic towns"],
    es: ["Pueblos Mágicos", "Los 177 Pueblos Mágicos oficiales de SECTUR (2001–2023)"],
  },
  {
    id: "wonders", icon: "w-landmark", def: true, layers: ["wonders", "protected", "plates"],
    en: ["Wonders", "CONANP parks, INAH archaeological pyramids, research universities & landmarks"],
    es: ["Maravillas", "Parques CONANP, zonas arqueológicas INAH, universidades y monumentos"],
  },
  {
    id: "roads", icon: "t-road", def: true, layers: ["roads"],
    en: ["Autopistas & highways", "Mexican toll autopistas and federal highways (Natural Earth)"],
    es: ["Autopistas y carreteras", "Autopistas de cuota y carreteras federales (Natural Earth)"],
  },
  {
    id: "rail", icon: "t-rail", def: true, layers: ["rail"],
    en: ["Railroads", "Mexican main and secondary rail lines (Natural Earth)"],
    es: ["Ferrocarriles", "Vías férreas principales y secundarias de México"],
  },
  {
    id: "hubs", icon: "d-harbor", def: true, layers: ["hubs"],
    en: ["Ports & airports", "SEMAR principal seaports and AFAC commercial/cargo airports"],
    es: ["Puertos y aeropuertos", "Puertos marítimos SEMAR y aeropuertos comerciales/carga AFAC"],
  },
  {
    id: "military", icon: "m-army", def: true, layers: ["forts", "restricted", "plates"],
    en: ["Military", "SEDENA, FAM & SEMAR commands and restricted training ranges"],
    es: ["Fuerzas Armadas", "Instalaciones SEDENA, FAM y SEMAR y campos de adiestramiento"],
  },
  {
    id: "trade", icon: "t-trade", def: false, layers: ["trade"],
    en: ["Trade corridors", "Top 40 interstate & USMCA freight corridors"],
    es: ["Rutas comerciales", "Los 40 mayores corredores interestatales de carga"],
  },
];

export function install(app) {
  const model = createModel(app.w);
  const on = Object.fromEntries(TOGGLES.map((t) => [t.id, t.def]));
  const layers = makeLayers(model, on, { tips, app });
  for (const l of layers) app.registerStaticLayer(l);

  const registerToggles = () => {
    for (const t of TOGGLES) {
      const [label, title] = tr(t.en, t.es);
      app.ui.addMapToggle({
        id: t.id, label, icon: t.icon, title, default: t.def,
        get: () => on[t.id],
        set: (v) => {
          on[t.id] = !!v;
          app.requestDraw();
        },
      });
    }
  };
  registerToggles();
  onLangChange(() => registerToggles());

  const apply = (name, data) => {
    model.setData(name, data);
    app.requestDraw();
  };
  for (const name of ["infrastructure", "military", "wonders", "pueblos", "trade"]) {
    if (app.data[name] !== undefined) apply(name, app.data[name]);
    else app.loadData(name).then((d) => apply(name, d), (err) => console.warn(`map layers: ${name} failed to load`, err));
  }

  // Clicking a Pueblo Mágico or Wonder zooms smoothly to it and selects its city or state
  app.on("mapclick", ({ x, y }) => {
    const Rpx = app.w.grid.R * app.cam.scale;
    const hitLayer = (lid) => layers.find((l) => l.id === lid && l.visible?.() && Rpx >= (l.minRpx || 0))?.hit?.(x, y, Rpx);
    const pHit = hitLayer("pueblos");
    if (pHit?.data) {
      const p = pHit.data;
      app.flyTo(p.x, p.y, Math.max(app.cam.scale, 1.55));
      app.ui.toast(`✨ ${p.name} (${p.state_name || p.state})`);
      return true;
    }
    return false;
  });

  app.mapArt = { model, on, layers };
}
