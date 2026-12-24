# Nikias's Hoard

Estudio de coloreado para impresión 3D multicolor. Colorea figuras STL terminadas y exporta archivos 3MF pintados. [English](README.md)

![Nikias's Hoard](app-icon.png)

## Qué es

El estudio de coloreado de la familia Hoard. Abre una figura de impresión terminada y de un solo color (un STL) y
decide en cuál de unos pocos colores (cuatro por defecto) va cada triángulo, a partir de un modelo con texturas de la
misma figura o de imágenes del personaje. El coloreado con un modelo de visión intenta buscar una imagen cuando el
proyecto no tiene referencias y la búsqueda en internet está activada. El laminador abre el 3MF con sus colores.
Quien imprime elige el material de cada color. La figura original se conserva. Los umbrales de regiones y manchas y el tamaño del pincel del navegador
se miden en proporción a la figura.

## Qué hace

- **Biblioteca.** Indica las carpetas con las figuras. La biblioteca agrupa las figuras STL por carpeta y permite
  buscar por nombre o filtrar por colección. Omite las carpetas `Multicolor` y muestra la foto si hay una con el mismo nombre en las carpetas de fotos. Con los sufijos
  predeterminados, `<figura> flat.stl` y `<figura> pivot.stl` son variantes. `<figura> base.stl` y las demás piezas
  que reconoce como sueltas aparecen dentro de su figura principal.
- **Abrir y lotes.** Importa o suelta en el estudio un STL, un 3MF pintado, un GLB o un OBJ y conserva su paleta y pintura. Pon en cola una selección o una colección entera, que sigue aunque reinicies la app, revisa cada resultado en una rejilla con sus cuatro lados, acéptalo, corrígelo a mano o repítelo con otra indicación y exporta juntas las aceptadas. **Vista** pone la figura de frente, de lado o de espalda y **Cotas** le dibuja encima las medidas con las que se imprime.
- **Impresión.** Indica la altura a la que se imprime la figura y sus piezas sueltas (peana, gafas), cada una en un color de la paleta: van en el mismo 3MF, junto a la figura. Los tamaños se muestran entonces en milímetros de la figura impresa.
- **Bordes alisados.** En mallas gruesas, la exportación corta los triángulos del borde entre dos colores para que la línea salga suave sin mover la superficie.
- **Proyectar una imagen.** Nikias busca la vista de la figura cuya silueta coincide con una imagen de referencia recortada, la enseña y pinta las caras que se ven desde ese lado: manchas, logotipos u ojos que no siguen ningún pliegue.
- **Banco.** Las versiones coloreadas a mano miden al modelo de visión: qué parte de la superficie acierta, figura a figura.
- **Proyecto.** Al abrir una figura, Nikias suelda sus triángulos, la mide y la corta en regiones. Guarda el proyecto
  por separado y vuelve a abrirlo al elegir el mismo STL. Admite hasta seis millones de triángulos después del soldado. Busca proyectos por nombre o colección y vuelve a abrir una variante desde los resultados.
- **Coloreado para revisar pieza a pieza.** Lo que un agente o el modelo de visión propone para una figura espera en **Cambios propuestos**, junto a la paleta: alterna entre los colores que tiene y los propuestos, recorre las piezas que cambian con el color de antes y el nuevo al lado de cada una, y conserva o descarta una a una o todas juntas. No se pinta nada hasta que lo conservas, y se puede deshacer.
- **Regiones**: una figura fundida no tiene materiales, pero donde se juntan dos partes (una manga con un brazo, un
  guante con su puño, una línea grabada) la superficie se pliega hacia dentro. Esos pliegues separan las regiones.
  Un contorno grabado casi nunca cierra del todo (se desvanece al tocar otro), así que los pliegues se ensanchan hasta
  cerrar los huecos estrechos antes de cortar. Así pueden separarse zonas como un ojo o una cinta aunque su
  contorno grabado tenga cortes. Las regiones pequeñas cuyo borde común apenas está marcado pueden volver a
  unirse. El control de detalle (1–5, 4 por defecto) permite volver a cortar las regiones conservando la pintura
  de los triángulos.
- **Color desde un modelo con texturas.** Añade un OBJ, GLB, glTF o DAE. Las referencias FBX y `.blend` usan un conversor local que conserva la pose guardada. Nikias alinea el modelo con la figura y mide el encaje. Toma muestras de color
  de la textura cerca de cada triángulo, las reduce a la paleta de impresión e indica si la paleta cubre los
  colores dominantes de la referencia. **Colorear** usa la transferencia directa cuando un modelo encaja y recurre
  al modelo de visión en los demás casos. El botón se activa al añadir una referencia o con un modelo de visión en marcha.
- **Referencias del personaje.** Suelta, pega o sube imágenes. **En mis carpetas** encuentra modelos e imágenes
  en tus carpetas de referencias. **Por ruta** admite un modelo, una imagen o una carpeta. **Buscar el personaje en internet** busca
  por el nombre y la colección de la figura. Según la colección, usa ilustraciones oficiales, la imagen principal
  de la wiki de la colección o una enciclopedia. El proyecto conserva la URL de origen y puedes quitar la
  referencia. **Colorear** puede usar las referencias o el modelo de visión, admite indicaciones y puede empezar sin referencias cuando hay un
  modelo de visión disponible. Si la búsqueda está activada en **Ajustes**, intenta encontrar una imagen en internet.
  Extrae una paleta a partir de una imagen y reasigna al color más parecido la pintura existente.
- **Color dirigido por el modelo de visión**: el modelo mira las referencias, elige la paleta, escribe qué color lleva
  cada parte del personaje (pelo, cada prenda, piel, ojos, suelas, lo que sostiene) y después ve la figura en tandas
  de hasta doce regiones. Cada recuadro muestra la figura en arcilla con una región marcada desde el lado donde
  más se ve, con un primer plano para las regiones pequeñas. El modelo usa su tabla para identificar y colorear
  cada región. Las regiones que encuentra mezcladas o que podrían contener un color de la paleta aún sin usar se
  cortan más fino y se vuelven a enseñar. También comprueba las zonas pequeñas que desentonan con lo que las rodea.
  El modelo recibe hasta tres imágenes de referencia por separado, con prioridad para las tuyas. Luego revisa su
  trabajo con vistas que numeran las regiones. Puede reasignar colores a las regiones y ajustar los colores de la
  paleta. El proyecto guarda esas decisiones. Si una respuesta es ilegible, se pide una vez más. Si falla una
  revisión, se conserva el coloreado. El estudio muestra el progreso y permite cancelar.
- **Paleta**: los colores se comparan en CIELAB y se reducen con un agrupamiento ponderado que deja a un color
  pequeño pero distinto conservar el suyo. Se puede cambiar un color o su nombre, añadir o fundir colores y elegir
  cuál es el de la pieza (el color 1, que toman los triángulos sin pintar al exportar). La paleta admite hasta 16
  colores. El coloreado con el modelo de visión quita los colores que se quedan sin triángulos al terminar.
- **Pintar a mano.** Con **Pieza**, la pieza bajo el cursor se ilumina y un clic la pinta entera. Se selecciona al
  abrir una figura coloreada si está activo **Girar**. Arrastra para girar la figura, usa las teclas 1–9 para elegir
  el color o pulsa Mayús + clic para rellenar solo la mancha. **Mancha** rellena la mancha de un solo color. Con
  **Pincel**, arrastra para pintar. El tamaño del pincel es un porcentaje de la diagonal de la figura. Alt + clic
  recoge un color. Deshacer guarda en memoria hasta 20 cambios en la asignación de colores a los triángulos de
  cada proyecto abierto.
- **Limpieza.** Nikias suaviza los bordes y funde las manchas pequeñas con el color con el que comparten el borde
  más largo. El umbral de superficie predeterminado es el cuadrado del 1,2 % de la diagonal de la figura. La paleta
  muestra la proporción de superficie y el número de manchas de cada color.
- **Vistas.** La vista 3D muestra colores, regiones o arcilla, se coloca en cuatro lados fijos y dibuja las cotas de la figura impresa en milímetros. La herramienta `figure_look` también puede generar
  imágenes desde vistas fijas o de un detalle, comparar arcilla y color, mostrar los colores anteriores a la reducción
  de paleta o mostrar las referencias.
- **Exportación.** Genera un 3MF pintado (`bambu` o `prusa`), un 3MF pintado para laminar con perfiles externos
  (`orca`), un 3MF de color estándar (`color`), un OBJ con un material por color o una superficie STL por color.
  La exportación incluye la paleta en texto. Las variantes flat y pivot que encajan con la figura pueden heredar
  sus colores. Los archivos se guardan en `Multicolor` junto a la figura o en una subcarpeta de su colección
  dentro de la carpeta de exportación configurada.
  Indica la altura en milímetros para escalar la salida de forma uniforme y ver sus dimensiones.
  Al exportar se vuelve a abrir cada 3MF y se comparan los materiales por triángulo pintado o por sólido.
  Despliega un archivo para ver los recuentos por color, incluidas las caras sin pintar que toman el color 1.
  Revisa las diferencias antes de laminar. La comprobación cubre las asignaciones digitales. Los perfiles de
  filamento y el comportamiento del laminador dependen de la configuración de impresión.
- **Versiones del coloreado.** Guarda versiones de la paleta y la pintura o usa la paleta de otro proyecto. Compara la figura original y la coloreada antes de exportar. Crea una variante independiente con la misma malla y regiones, alterna entre los colores de origen y los actuales y envía el resultado al catálogo o al planificador de impresión.
- **Mallas separadas por color.** La exportación 3MF puede guardar una malla por color como objetos (`parts`),
  piezas de un objeto (`parts-bambu`) o volúmenes de un objeto (`parts-prusa`). El color con más superficie forma
  el núcleo. Los demás colores forman capas exteriores de grosor configurable, que se reducen en zonas finas.
  La exportación comprueba e indica si cada malla está cerrada. El cierre depende de la geometría de origen
  y de la opción `repair`.
- **Imprimibilidad**: se comprueba si la figura tiene aristas abiertas, aristas compartidas por más de dos caras,
  caras con la normal al revés, piezas con las normales hacia dentro, caras repetidas o sin área y motas, y se
  listan sus piezas sueltas con las que quedarían en el aire. Por defecto, al exportar los sólidos se repara la superficie
  (se quitan caras repetidas, sin área y motas, se corrige la orientación de las superficies exteriores invertidas
  y se cierran los contornos abiertos que se reconocen). El diálogo de exportación permite ver el informe de
  reparación antes de escribir archivos. Si la malla principal tiene varias piezas separadas de al menos
  20 triángulos, **Exportar** también puede guardar cada una como un STL apoyado en la plataforma.

## Conexión con Faustus y Hoard Hub

**Direcciones de familia.** El Hub puede abrir una figura, proyecto, referencia o exportación concretos. Una dirección de exportación antigua abre la última exportación cuando existe. La llegada enfoca y marca el destino. Un proyecto abierto consulta **Relacionado en la familia** a partir de su nombre y colección.
Busca un archivo en el selector de proyectos compartidos y ábrelo como figura o referencia. El estudio conserva su dirección de origen.
Copia la dirección de un proyecto o exportación y guarda su paleta y dimensiones en la memoria central.
Envía un 3MF pintado a un proyecto compartido o a la biblioteca de modelos y abre la dirección devuelta desde el historial de exportaciones.
El historial permite abrir y descargar directamente cada archivo guardado.

El relevo de producción parte de una malla cerrada y genera un 3MF coloreado. Para laminar a través del Hub,
usa `result_export` con `formats=["orca"]` e indica al laminador los perfiles de filamento en el orden de la paleta.

`faustus-plugin.json` (id `nikias`) registra la app como plugin de Faustus: Hoard Hub la arranca cuando hace falta en
el puerto 5252 por defecto y comprueba `GET /api/health`. El estudio y el puente MCP por stdio
(`mcp_server.py`) comparten el catálogo de herramientas. `figure_look` y `source_look` devuelven imágenes por MCP.

El bloque `x-knowledge` del manifiesto dice a la memoria central de la familia qué sabe esta app: los tipos que escribe (`project`, `export`); no emite eventos. Ver docs/KNOWLEDGE.md del Hub.

| Grupo | Herramientas |
| --- | --- |
| Biblioteca y proyectos | `status`, `library_scan`, `project_create`, `project_list`, `project_get`, `project_rename`, `project_delete` |
| Referencias | `source_find`, `source_fetch`, `source_add`, `source_remove`, `source_look`, `source_project` |
| Coloreado | `regions_set`, `color_start`, `job_status`, `job_cancel` |
| Lotes | `batch_start`, `batch_list`, `batch_status`, `batch_review`, `batch_retry`, `batch_cancel`, `batch_export`, `batch_delete` |
| Impresión | `print_setup`, `print_check` |
| Banco | `bench_list`, `bench_set`, `bench_run`, `bench_result` |
| Versiones y paletas | `version_list`, `version_save`, `version_compare`, `version_restore`, `palette_copy` |
| Familia | `family_import`, `family_send_export`, `publish_to_memory` |
| Paleta y pintura | `palette_set`, `palette_apply`, `paint`, `paint_undo`, `clean` |
| Propuestas | `proposal_add`, `proposal_decide`, `proposal_get`, `proposal_list`, `proposal_open`, `proposal_ready`, `proposal_undo` |
| Vistas y archivos | `figure_look`, `result_export` |
| Ajustes | `settings_get`, `settings_set` |
| Skills, cuando están disponibles en la estantería | `skills_list`, `skill_read`, `skills_refresh`, `skills_library`, `skills_assign` |

**Procedimientos para agentes**, en el menú ⋯, abre la estantería de procedimientos de la aplicación, que vienen de la biblioteca de la familia.
Los agentes pueden leer los procedimientos disponibles por MCP, también como prompts. El icono de Faustus abre
el panel compartido del asistente cuando está activado.

Para integrar por HTTP, usa `GET /api/agent/tools` para consultar los esquemas y `POST /api/agent/call` con
el token de la aplicación para llamar a una herramienta. La aplicación también ofrece `GET /api/status`,
subida de imágenes de referencia y descarga de 3MF. Las rutas y los ajustes del puente se describen en
[FAUSTUS.md](FAUSTUS.md#can).

## Arrancar

Usa Python 3.11 o posterior.

Windows:

```powershell
git clone https://github.com/Luissalet/NikiasHoard.git
cd NikiasHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m nikias_hoard   # http://127.0.0.1:5252
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/NikiasHoard.git
cd NikiasHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m nikias_hoard   # http://127.0.0.1:5252
```

Abre http://127.0.0.1:5252 por defecto. Si el puerto preferido está ocupado, usa la URL que aparece al arrancar.
Configura el puerto con `--port` o `NIKIAS_PORT` y cambia la carpeta de datos `data/` con `--data-dir` o
`NIKIAS_DATA_DIR`. Usa `--browser` para abrir el estudio al arrancar. El estudio está en castellano y en inglés.

Indica las carpetas de figuras, referencias y fotos en **Ajustes**. Las referencias FBX y `.blend` necesitan el
conversor local opcional. Indica la ruta de su ejecutable en **Ajustes** o usa `NIKIAS_BLENDER` (`BLENDER`
si `NIKIAS_BLENDER` no está definida). Hoard Link resuelve el modelo de visión de la familia por defecto. En **Ajustes**
puedes indicar una API de chat compatible y su modelo. Los ajustes de integración se describen en
[FAUSTUS.md](FAUSTUS.md#can).

Instala el extra `dev` con `.venv\Scripts\python -m pip install -e ".[dev]"` y ejecuta las pruebas con
`.venv\Scripts\python -m pytest`.

## Límites

- El color va por triángulo: el borde entre dos colores sigue los triángulos de la figura, así que es tan fino como
  la malla.
- La transferencia directa está pensada para un modelo con texturas que encaje con la figura en la misma pose.
  Un modelo en otra pose puede servir de referencia visual.
- El modelo de visión decide por regiones. Un cambio de color que ningún pliegue ni línea grabada marca (un dibujo
  sobre una superficie lisa) no es una región: se pinta con el pincel o sale de un modelo que encaje.
- El 3MF pintado asigna un número de color a cada triángulo. Elige los perfiles de filamento correspondientes en
  el laminador con la paleta exportada. Los formatos de sólidos separados usan un núcleo de un solo color y capas
  exteriores coloreadas.
- La búsqueda en internet usa el nombre y la colección de la figura. Comprueba la imagen en **Referencias** y
  quítala si muestra a otro personaje.
- El coloreado con el modelo de visión requiere varias peticiones. El tiempo depende de la cantidad de regiones,
  las rondas de revisión y lo que tarde en responder el modelo.

## Dónde está cada cosa

- `nikias_hoard/engine/`: `mesh.py` (STL, soldado, vecinos), `regions.py` (pliegues y regiones), `source.py`
  (muestreo de un modelo con texturas, colocación sobre la figura, paso de color), `palette.py` (CIELAB, reducción), `labels.py` (suavizado, islas, pincel), `render.py` (imágenes), `export.py` (3MF, OBJ, STL), `printable.py` (comprobar y reparar), `solids.py` (separación por color), `export_parts.py` (las mallas separadas como 3MF),
  `modelio.py` (lectores de modelos con texturas), `pose.py` (paso de color parte a parte para un modelo en otra pose;
  todavía sin conectar), `blender.py` + `blender_export.py` (FBX y `.blend`).
- `nikias_hoard/director.py` (la dirección del modelo de visión), `llm.py` (su cliente), `references.py` (la imagen
  del personaje buscada por nombre).
- `nikias_hoard/services.py` (biblioteca, proyectos, referencias, trabajos, paleta, pintura, exportación),
  `agent_tools.py` (el catálogo), `api/` (rutas), `static/` (el estudio), `store.py` (proyectos en disco).
- Datos: `data/settings.json`, `data/projects/<id>/` (`project.json`, malla soldada, regiones, colores, imágenes de
  referencia), `data/mcp-token`.
- `tests/` incluye pruebas del motor y de HTTP, además de búsqueda de referencias, imprimibilidad, exportación,
  lectura de 3MF y poses.

## Licencia

[MIT](LICENSE). Consulta los [avisos de terceros](THIRD_PARTY_NOTICES.md).

La herramienta de solo lectura `nikias_link_health` acepta una llamada HTTP autenticada sin argumentos. Devuelve el ID y la versión de la app sin leer la biblioteca de figuras ni consultar los motores de visión o renderizado.
