// Keyboard & mouse cheat-sheet (bilingual EN / ES).
import { icon } from "../ui/icon.js";
import { tr } from "../i18n.js";

const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
const MOD = isMac ? "⌘" : "Ctrl";

function getRows() {
  return [
    [tr("Move", "Navegar"), [
      [[tr("Drag", "Arrastrar"), "←↑→↓", "WASD"], tr("Pan the map", "Mover el mapa")],
      [[tr("Scroll", "Rueda"), "+", "–"], tr("Zoom in and out", "Acercar y alejar")],
      [[tr("Double-click", "Doble clic")], tr("Zoom in on a spot", "Acercar un punto")],
      [[tr("Two fingers", "Dos dedos")], tr("Pinch to zoom, drag to pan (touch)", "Pellizcar y arrastrar (táctil)")],
      [[tr("Minimap", "Minimapa")], tr("Click or drag to jump", "Clic o arrastrar para saltar")],
    ]],
    [tr("Explore", "Explorar"), [
      [[tr("Click city", "Clic ciudad")], tr("Open the City View", "Abrir Vista de Ciudad")],
      [[tr("Click land", "Clic estado")], tr("Open that state's panel", "Abrir ficha del estado")],
      [["/", `${MOD} K`], tr("Search cities and states", "Buscar ciudades y estados")],
      [["L", "Shift L"], tr("Next / previous lens", "Siguiente / anterior lente")],
      [[tr("Legend", "Leyenda")], tr("Hover or drag the scale to isolate a range", "Arrastrar escala para filtrar valores")],
      [["R"], tr("Show or hide resources", "Mostrar u ocultar recursos")],
      [["EN | ES"], tr("Switch English / Español live", "Cambiar Inglés / Español al instante")],
    ]],
    [tr("Panels", "Paneles"), [
      [["?"], tr("This help", "Esta ayuda")],
      [["Esc"], tr("Close help, search, Almanac, then the panel", "Cerrar ayuda, búsqueda, Almanaque o panel")],
    ]],
  ];
}

export function initHelp() {
  const modal = document.getElementById("help");
  if (!modal) return { open() {}, close() {}, toggle() {}, refresh() {}, get isOpen() { return false; } };
  const card = modal.querySelector(".help-card");
  let restore = null;

  function render() {
    card.innerHTML = `
      <button class="icon-btn help-close" data-close aria-label="${tr("Close help", "Cerrar ayuda")}">${icon("close", "✕", { size: 13 })}</button>
      <h2 id="help-title">${icon("help", "?", { size: 22 })}<span>${tr("Controls", "Controles")}</span></h2>
      <div class="help-cols">${getRows().map(([title, rows]) => `
        <section><h3>${title}</h3>${rows.map(([keys, what]) => `
          <div class="help-row"><span class="keys">${keys.map((k) => `<kbd>${k}</kbd>`).join("")}</span><span>${what}</span></div>`).join("")}
        </section>`).join("")}</div>
      <p class="help-foot">${tr(
        'Every number traces back to public Mexican &amp; international data: open the <b>Almanac</b> for full sources. Source code: <a href="mexicociv-source.zip" download>mexicociv-source.zip</a> (MIT; forked from usaciv).',
        'Cada cifra proviene de datos públicos oficiales de México: abre el <b>Almanaque</b> para ver las fuentes completas. Código fuente: <a href="mexicociv-source.zip" download>mexicociv-source.zip</a> (MIT; fork de usaciv).',
      )}</p>`;
  }
  render();

  const close = () => {
    if (modal.hidden) return;
    modal.hidden = true;
    if (restore && document.contains(restore)) restore.focus();
    restore = null;
  };
  modal.addEventListener("click", (e) => {
    if (e.target === modal || e.target.closest("[data-close]")) close();
  });
  modal.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    e.preventDefault();
    card.querySelector("[data-close]").focus();
  });

  return {
    open() {
      if (!modal.hidden) return;
      render();
      restore = document.activeElement;
      modal.hidden = false;
      card.querySelector("[data-close]").focus();
    },
    refresh: render,
    close,
    toggle() { modal.hidden ? this.open() : close(); },
    get isOpen() { return !modal.hidden; },
  };
}
