// The studio defaults to Spanish and follows the browser's English preference when set.
const requested = new URLSearchParams(location.search).get('lang') || navigator.language;
export const lang = /^en(?:-|$)/i.test(requested) ? 'en' : 'es';
export const tr = (es, en) => lang === 'en' ? en : es;

const english = {
  "Buscar proyectos": "Find projects",
  "Origen": "Origin",
  "Vista": "View",
  "Desde dónde se mira la figura": "Where the figure is seen from",
  "Tres cuartos": "Three quarters",
  "Frente": "Front",
  "Lado": "Side",
  "Espalda": "Back",
  "Cotas": "Sizes",
  "Las medidas con las que se imprime, sobre la figura": "The size it prints at, over the figure",
  "Planificar impresión": "Plan printing",
  "Piezas de impresión": "Print parts",
  "Catalogar modelo": "Catalogue model",
  "Crear variante": "Create variant",
  "Comparar antes y después": "Compare before and after",
  "Reintentar": "Retry",
  "Guardar en memoria central": "Save to central memory",
  "Copiar dirección": "Copy address",
  "Abrir archivo compartido": "Open shared file",
  "Añadir archivo compartido": "Add shared file",
  "Usar otra paleta": "Use another palette",
  "Versiones del coloreado": "Colouring versions",
  "Nombre de la versión": "Version name",
  "Guardar versión": "Save version",
  "Seleccionar figuras": "Select figures",
  "Colores por figura": "Colours per figure",
  "Colorear selección": "Colour selection",
  "Coloreado por lotes": "Batch colouring",
  "Indicación para todas (opcional)": "Instruction for all of them (optional)",
  "Colorear la colección entera": "Colour the whole collection",
  "Lotes anteriores": "Earlier batches",
  "Revisar": "Review",
  "Reintentar las que fallaron": "Retry the failed ones",
  "Parar": "Stop",
  "Banco de coloreado": "Colouring bench",
  "Ocultar": "Hide",
  "Importar figura": "Import figure",
  "Cancelar": "Cancel",
  "Procedimientos de la biblioteca de skills que reciben los agentes que se conectan a esta app": "Procedures from the skills library for agents connected to this app",
  "Carpetas, colores por figura y formatos de exportación": "Folders, colours per figure and export formats",
  "Ajustes": "Settings",
  "Figuras y proyectos": "Figures and projects",
  "Biblioteca": "Library",
  "Proyectos": "Projects",
  "Buscar una figura": "Find a figure",
  "Buscar en la biblioteca": "Search the library",
  "Volver a leer las carpetas": "Scan the folders again",
  "Releer": "Rescan",
  "Colección": "Collection",
  "Ver proyectos": "Browse projects",
  "Qué se ve": "View mode",
  "Los colores de la paleta": "Palette colours",
  "Regiones": "Regions",
  "Las regiones en las que está cortada la figura": "The regions of the figure",
  "Arcilla": "Clay",
  "La figura sin color": "Figure without colour",
  "Herramienta": "Tool",
  "Girar": "Orbit",
  "Girar la figura": "Orbit around the figure",
  "Pieza": "Part",
  "Cubo por pieza: al pasar se ilumina la pieza y un clic la pinta entera con el color activo. Arrastrar sigue girando la figura. Mayús + clic pinta solo la mancha": "Part fill: hover to highlight a part and click to paint it with the active colour. Drag to orbit. Shift-click fills a patch.",
  "Mancha": "Patch",
  "Cubo por mancha: un clic pinta la mancha de un solo color que tocas. Mayús + clic pinta la pieza entera": "Patch fill: click to paint one patch of a single colour. Shift-click fills the whole part.",
  "Pincel": "Brush",
  "Arrastra: pinta bajo el cursor": "Drag to paint under the pointer",
  "Tamaño del pincel, en % del tamaño de la figura": "Brush size as a percentage of the figure size",
  "Deshacer": "Undo",
  "Deshacer el último cambio de color": "Undo the last colour change",
  "Colorear": "Colour",
  "Colorea desde las referencias: pasa el color de un modelo que encaje con la figura o, si no lo hay, lo decide el modelo de visión": "Colour from references, using a matching model or the vision model",
  "Colorear con IA": "Colour with AI",
  "El modelo de visión lee las referencias, elige la paleta, reparte los colores por regiones y revisa su resultado": "The vision model reads the references, chooses a palette, assigns colours to regions and reviews the result",
  "Limpiar": "Clean up",
  "Endereza los bordes entre colores y absorbe las manchas demasiado pequeñas para imprimirse": "Smooth colour boundaries and absorb patches that are too small to print",
  "Exportar": "Export",
  "Escribe los 3MF ya pintados junto a la figura": "Write painted 3MF files next to the figure",
  "Elige una figura de la biblioteca": "Choose a figure from the library",
  "Nikias reparte unos pocos colores por la figura a partir de un modelo con texturas, de imágenes de referencia o de lo que decida el modelo de visión, y la deja en un 3MF que el laminador abre ya pintado.": "Nikias uses a textured model, reference images or a vision model to colour a figure for printing and save it as a painted 3MF.",
  "Cargando la figura…": "Loading the figure…",
  "Exportaciones": "Exports",
  "Relacionado": "Related",
  "Paleta": "Palette",
  "Añadir un color a la paleta": "Add a colour to the palette",
  "Añadir color": "Add colour",
  "Colores": "Colours",
  "Deja la paleta en este número de colores": "Use this many colours in the palette",
  "Referencias": "References",
  "Suelta o pega aquí imágenes de referencia": "Drop or paste reference images here",
  "Busca en internet una imagen del personaje por el nombre de la figura y su colección": "Look up a character image by the figure name and collection",
  "Buscar imagen del personaje": "Find character image",
  "Busca en tus carpetas de referencias modelos e imágenes con el nombre de la figura": "Find models and images named like the figure",
  "Buscar por nombre": "Find by name",
  "Añade un modelo con texturas, una imagen o una carpeta por su ruta": "Add a textured model, image or folder by path",
  "Añadir por ruta": "Add by path",
  "Subir imagen": "Upload image",
  "Detalle del corte": "Segmentation detail",
  "1 · partes grandes": "1 · large parts",
  "3 · medio": "3 · medium",
  "5 · cada línea grabada": "5 · every engraved line",
  "Lo que decidió el modelo": "Model decisions"
};

export function translateStatic() {
  document.documentElement.lang = lang;
  if (lang !== 'en') return;
  for (const element of document.body.querySelectorAll('[title], [placeholder], [aria-label]')) {
    for (const attr of ['title', 'placeholder', 'aria-label']) {
      const current = element.getAttribute(attr);
      if (Object.hasOwn(english, current)) element.setAttribute(attr, english[current]);
    }
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const current = node.textContent.trim();
    if (Object.hasOwn(english, current)) node.textContent = node.textContent.replace(current, english[current]);
  }
}
