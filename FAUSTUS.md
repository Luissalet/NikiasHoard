# Nikias's Hoard — what it can and cannot do

App id `nikias`, service `nikias-hoard`, port 5252, MCP stdio bridge `mcp_server.py` (`figure_look` and `source_look`
return MCP images). Connector preset: its own `faustus-plugin.json`.

## Can

- Skills shelf (`hoard_link/skills.py`, wired in `api/agent.py`): the `skills` block of `faustus-plugin.json` names the
  library skills this app wants, including `studio-nikias-print-color` and `studio-figure-print-and-slice`.
  The closed-mesh handoff points to `studio-nikias-print-color`. The shelf also carries the general asset and
  verification skills and fills spare slots by the `3d` and `print` tags, up to six skills. They are copied
  to `data/skills/`, appended to the agent instructions, served by the skills tools of the agent router and
  shown on the page behind "Procedimientos para agentes" (⋯ menu). When the shelf has skills, the agent catalogue adds
  `skills_list`, `skill_read`, `skills_refresh`, `skills_library` and `skills_assign`. Available procedures
  also appear in MCP as `skill-<slug>` prompts.
- HTTP integration. `GET /api/health` identifies the service, and `GET /api/status` reports its status.
  `GET /api/agent/tools` lists tool schemas and instructions. `POST /api/agent/call` takes `name` and `arguments`
  and requires the app's bearer token. `POST /api/projects/{pid}/sources/upload?name=...` accepts a raw image body.
  `GET /api/projects/{pid}/look.png` renders a view and `GET /api/projects/{pid}/sources/{sid}.png` renders a
  reference. `GET /api/library/photo?name=...` serves a library thumbnail.
- Bridge and launch settings. Set `NIKIAS_URL` to point the stdio bridge at a local HTTP server.
  `NIKIAS_TOKEN` supplies the app token directly and `NIKIAS_TOKEN_FILE` overrides its file path. Set
  `NIKIAS_BRIDGE_AUTOSTART=0` to disable the bridge's own app launch. The app accepts `--host` (loopback by
  default) and `NIKIAS_ALLOWED_HOSTS` for additional allowed host names. For an exact port, use `PORT_STRICT=1`.
project_create abre STL o 3MF. El 3MF pintado conserva malla, paleta y etiquetas por cara. La pintura subdividida se aproxima a un color por triángulo.
- Proposals (`branch.py`, `family_proposals.py`): a call that carries a proposal, or `color_start` with `review=true`, works on a
  copy of the colouring and leaves one change per part and per palette colour, to keep or discard on the figure. A change to a
  figure that was cut again afterwards is marked as stale. `GET /api/projects/{pid}/branch` and `/faces/branch.bin` give the
  palette and the face colours with everything still to be decided applied.
- Materials (`family_materials.py`): `project` gives 3MF, GLB, STL, PNG and `style/json` with a turning preview; `figure`, a file
  of the library not opened yet, gives STL and PNG. It accepts STL, 3MF, GLB and OBJ (`project_create`), pictures and textured
  models as references (`source_add`) and palettes (`palette_apply`).
- Pictures for lists (`thumbs.py`): `GET /api/projects/{pid}/thumb.png` and `GET /api/library/thumb.png?id=`, transparent, kept
  until the figure changes. `GET /api/health` says `busy` while a job runs.
- Batches (`batches.py`, kept in `data/batches/<id>.json`): `batch_start` queues a list of figures or a whole collection
  (`group`, `query`) with one instruction for all; a collection leaves out the figures that already have colours.
  The queue goes on after a restart. `batch_status` gives the state, job, review and export of each figure and
  `batch_list` the batches with their counts. `batch_review` accepts or rejects a result, `batch_retry` colours a
  figure again with another instruction (the colouring it had stays as a version) or queues every failed one,
  `batch_cancel` stops, `batch_export` writes the accepted figures in the background and `batch_delete` forgets the
  batch and keeps its projects. `GET /api/projects/{pid}/review.jpg` is the four-sided picture the review grid shows.
version_save, version_list, version_compare y version_restore conservan la paleta y la pintura por proyecto.
palette_copy reutiliza colores y nombres. version_compare dice además qué parte de la superficie coincide.
El control de comparación del estudio usa figure_look con what=compare y permite cambiar la vista.

- Print setup (`print_setup.py`, tool `print_setup`; `project_get` returns it as `print_setup`): the height a figure is
  printed at (the project's, else the setting `print_height_mm`, else the size of its file) scales every export, and
  `clean min_detail_mm` and brushes `at_print_size` take millimetres of the printed figure. Loose pieces (the
  figure's own or any STL) given a palette colour go in every 3MF as objects of that colour, scaled with the figure
  and in a row beside it on the plate (`engine/loose_parts.py`).
- Colour borders that cut triangles (`engine/borders.py`): the points near a border get a weight per colour evened over
  `border_rounds` rings, and the triangles on it are cut where two weights are equal, with the new points on the old
  edges. The surface, its area and its closed edges do not change, faces away from a border keep their colour and
  small patches hold. Setting `borders`: auto (meshes whose edges are over 0.35 % of the figure's size, not imported
  3MF), always, never; `result_export smooth_borders` decides for one export and `figure_look what=print` shows it.
- Projection of a reference picture (`engine/projection.py`, tool `source_project`): cuts the character out of its
  background (transparency, or a plain ground), looks for the camera (turn, tilt, roll, size, place) whose outline of
  the figure agrees with it, and gives the faces seen from there the nearest palette colour. `camera.agreement` is the
  share both outlines have in common, trusted from 0.86. `yaw` says the side for figures that look alike from several.
  Faces out of sight keep their colour. The reference window shows the outline over the picture before painting.
- Bench (`bench.py`, tools `bench_list`, `bench_set`, `bench_run`, `bench_result`): saved versions coloured by hand are
  the truth; a run colours a copy of each figure with the vision model and reports the share of the surface with the
  right colour, per figure and per colour, so models and instructions can be compared.

- Library (`library_scan`): walks `library_dirs` for STL files, grouped by folder (`group` is the path inside the
  library folder). `<name> <suffix>.stl` with a suffix of `variant_suffixes` (flat, pivot) is a variant of `<name>`;
  with one of `part_suffixes` (base), or any other `<name> <words>.stl` that has no variants of its own, a loose
  piece. `photo` says whether a picture of the same name exists under `photo_dirs` (`GET /api/library/photo`).
  Filters: `query`, `group` (prefix), `limit`, `offset`. A `Multicolor` folder is never read as figures.
- Project (`project_create`, `project_list`, `project_get`, `project_rename`, `project_delete`): opening an STL
  (binary or ASCII) welds its corners, drops degenerate faces, stores `mesh.npz`, cuts regions and writes
  `figure.bin` for the 3-D view. Opening the same file again returns its project. `project_get` adds per colour
  the area, share, patches and smallest patch, the coloured share and how many undo steps exist. Up to 6 million
  triangles.
- Regions (`regions_set`): face normals are averaged over a distance tied to the figure's size and faces where they
  turn inwards faster than a threshold are folds. The folds are widened by as many face rings as close a gap of a set
  share of the figure's diagonal (an engraved outline left open still separates), the connected components of the rest
  are the seeds (specks dropped), the seeds grow back ring by ring until they meet, two regions whose common border
  has under half its length on a fold become one when together they stay under 1.5 % of the surface, regions under a share of the
  surface join the neighbour they share the longest border with, and the count is capped by `max_regions` (150).
  `detail` 1-5 (default 4) sets distance, threshold, smallest share and gap. Every size is a share of the figure, so
  the thresholds scale with the figure. Without a new detail level or region cap, the tool lists the
  regions with their share, centre, height and current colour. Recutting keeps the paint.
- References (`source_find`, `source_fetch`, `source_add`, `source_remove`, `source_look`): `source_add` takes a picture (kept as a
  PNG of at most 1400 px), a textured model or a folder (its best model, else up to 8 pictures); the page also takes
  dropped, pasted and uploaded pictures (`POST /api/projects/<id>/sources/upload`). A model (OBJ+MTL, GLB/glTF, DAE;
  FBX and `.blend` converted with Blender to a GLB with modifiers and the saved pose applied) is sampled into
  `samples` coloured points, laid over the figure (24 upright turns, any units, then point-to-point refinement with
  scale) and gets `fit` = median gap as a share of the figure's diagonal, `good` when under `fit_good`. Its picture is
  the model from four sides in its colours. `source_find` lists files under `reference_dirs` named like the figure. `source_fetch` (`references.py`) looks the
  character up on the web by the figure's name (catalogue number stripped) and collection: a collection named Pokémon
  asks the Pokémon artwork set (slug with -alola, -galar, -hisui, -paldea, -gmax, -mega from the name or folder, then
  the plain form); a collection with a wiki (built-in table plus the setting `wikis`) asks that wiki for the page of
  that title, following redirects, then its search; anything else asks the encyclopedia's search. The lead picture is
  downloaded (with the wiki as referer) and kept as an image source with `web: true` and the page as `path`.
- Colouring (`color_start`, `job_status`, `job_cancel`), one job per project in a background worker:
  - `mode: model` can explicitly transfer from a selected textured model, or from the best-fitting model when
    none is selected. Each face takes the commonest colour among its 4 nearest samples of the model, the colours are
    reduced to `colors` (CIELAB k-means on colour bins with dampened weights, `accent`), borders are smoothed and
    small patches absorbed. The result reports the fit, how many colours the texture asks for and the share of
    faces far from the model. `palette_set count` chooses the colours again from the stored face colours.
  - `mode: ai`: a project with no sources first runs `source_fetch` (setting `web_references`). References go to the model one picture
    each (up to three, the user's own first, the looked-up one last). The vision model (the family's, or
    `llm_url`/`llm_model`) chooses the palette from the references and the clay figure and lists the
    character's parts with the palette index of each (the chart); is shown every region as a tile (figure in clay,
    that region in a marker colour, from the best of nine views, close-up for parts under 3 % of the tile), twelve
    per question in three pictures, and answers which part each is and its colour, with the chart in the question;
    regions flagged mixed, and the parts it says hold colours nobody received, are cut at a finer detail and asked
    again in close-up; small regions (under 1.2 % of the surface) whose border is 80 % or more with one other colour
    get a second look in close-up (feature of its own, or part of what surrounds it); then it reviews the coloured figure, plain and with region numbers (`rounds`, default
    `director_rounds`) and names the parts to change; colours left on no face are dropped. An answer that is not JSON
    is asked for once more. A failed review ends the review rounds and lets the job keep the colouring.
    `wish` gives the model optional colouring instructions. The log is `project.director`.
  - `mode: auto`: model when a source is `good`, else ai.
- Palette (`palette_set`): edit colours by position (hex, name), add colours, `count` (merge the most alike or add
  spare colours; from a model, re-reduce), `merge [keep, remove]`, `base` (swap with index 0). Up to 16 colours.
  Colours are not matched to materials: the app writes the digital file only.
- Paint (`paint`, `paint_undo`, `clean`): fill regions, the same-colour patch around faces, brush spots (points,
  radius in the figure's units, optional normals so the back of a thin part is not painted) or everything; `only_unset` limits it to
  faces without colour for region, brush and whole-figure fills. Undo keeps 20 changes per project on disk (face colours, palette and
  method), also after the app restarts. `clean` smooths borders and absorbs patches whose area is under the
  square of `min_patch` % of the figure's diagonal (1.2 by default).
- Pictures (`figure_look`): `what` color, regions (numbered), clay, model (colours before reducing),
  compare (clay next to colour), sources; a named view, several views in a grid, `yaw`/`pitch`, or a close-up
  `region` [x, y, z, radius]. Rendered on the CPU by sampling the surface; back faces are culled on closed figures.
- `result_export` reopens each written 3MF and returns `material_checks` in the UI call and over MCP.
  Inspect `verified`, `problems` and `colors` per file. One-based slots show expected and actual face or solid
  counts. For faces, `painted` excludes `unpainted_faces` assigned to slot 1. Up to five `examples` identify
  changed assignments by one-based position in the file, even when counts agree. A failed check leaves the
  files available. This checks digital assignments at export time without running a slicer.
- Export (`result_export`): `bambu` (3MF laid out as Bambu Studio and OrcaSlicer save a project: the object as a
  component, its mesh in `3D/Objects/object_1.model` with `paint_color` per triangle, `Metadata/model_settings.config`),
  `orca` (native triangle painting with external filament presets), `prusa` (3MF with `slic3rpe:mmu_segmentation`), `color` (3MF materials extension colour group), `obj` (OBJ + MTL), `stl` (one STL of
  open surfaces per colour), plus `<figure> colores.txt`. Palette index 0 is colour 1 and carries no tag. The figure
  stands on the plate. Variants are read, each face takes the colour of the nearest face of
  the figure, faces the cut created take the colour around them. Default folder: `Multicolor` next to the figure, or
  `export_dir/<group>`. `GET /api/projects/{pid}/download/{fmt}` generates and returns a single 3MF for the
  main figure. Supported values are `bambu`, `orca`, `prusa`, `color`, `parts`, `parts-bambu` and `parts-prusa`.
- One solid per colour (`result_export` formats `parts`, `parts-bambu`, `parts-prusa`; `engine/solids.py`,
  `engine/export_parts.py`): the core is the colour with most surface (`core` = its palette index + 1 in the report);
  every other colour is a skin made of its faces, the same faces moved inwards along the surface normal by `skin_depth`
  (setting or argument, % of the figure's diagonal, default 2). Nearby surfaces can reduce it to one fifth of
  the requested depth. A wall closes each edge where the patch ends. The core and skins share the
  internal walls. The export reports for each mesh whether it is closed, its volume, its typical and thinnest depth
  and the share of it under `min_solid_mm` (`printability[].solids`), and the volume of all of them against the figure's.
  `parts-stl` writes each solid as its own STL in place, read back and measured (`solid_stls`).
  `parts` is plain 3MF (a mesh object per colour with its colour as base material, one assembly object);
  `parts-bambu` is the layout Bambu Studio / OrcaSlicer save for an object with parts, each part with `extruder` =
  palette index + 1; `parts-prusa` is one object whose volumes are the solids, each with its extruder. Files
  `<name> partes.3mf`, `<name> partes Bambu-Orca.3mf`, `<name> partes Prusa.3mf`, for the figure and its variants.
- For Hub slicing, export `formats=["orca"]` and supply the filament presets in palette order. It opens as a model
  with native triangle painting and records the slots, RGB colours and face counts that the figure actually uses.
  `bambu` opens as a painted project. The standard `color` 3MF carries colour groups for interchange.
- Printability (`print_check`, and the `repair`/`split` arguments of `result_export`; `engine/printable.py`):
  `print_check` counts open edges, edges with more than two faces, neighbouring faces that walk their shared edge the
  same way, repeated and empty faces, dust (under 20 faces and 0.02 % of the surface) and shells pointing inwards,
  and lists the loose pieces (faces, shares, box, `on_plate`, `floating`: not the main piece and not on the plate).
  With `repair` it also says what the repair leaves, without writing. The export repairs the surface first (setting
  `repair`, on by default; only for the parts files, the other formats are written from the figure as it is): drops
  empty and repeated faces and dust, makes the faces of every shell agree, turns inside-out shells round (a shell
  inside another stays: a cavity), and closes recognised open boundary loops with a fan around each centre,
  using the commonest colour on its rim.
  This leaves the stored project mesh unchanged. When the main figure has multiple separate pieces of at least
  20 triangles, `split` writes each of them as `<name> pieza N.stl` standing on z = 0.
- Studio (`static/`): library and projects with a picture of each figure, the 3-D view (`view3d.js`) with one colour per face,
  fixed sides and printed sizes, a bar with the tools (orbit; part, with the one under the cursor lit; patch; brush in
  millimetres; keys 1-9 choose the colour; Alt + click picks it; undo) and the inks, and a side panel with the palette and the
  parts, the references with what the model decided, and the figure with its versions, exports and related items. `review.js`
  shows what was proposed on the figure (J, K move; A keeps, X discards, Z undoes). Files dropped anywhere open a figure or add
  a reference. Dark and light, desktop and phone.

## Cannot

- Transfer colours by matching parts across different poses. Automatic mode uses a poorly fitting model
  as a visual reference for vision-based colouring. `engine/pose.py` has a part-matching routine exercised
  by synthetic tests and currently unused by the app.
- Find a colour border that no fold marks (a pattern on a smooth surface): that needs the brush or a fitting model.
- Project a picture in another pose than the figure: its outline does not agree and the tool says so.
- Bundle filament presets in painted 3MF. Supply the slicer's presets separately in palette order.
- Cut the solids deeper than the skin: the inside is one colour. Close a large, curved hole faithfully: a rim is closed with a fan
  around its centre, which suits flat bottoms and small holes and is only watertight, not sculpted, elsewhere.
- Choose between several web pictures of a character (it takes the lead one of the page), or read reference models
  inside archives.
- Leave clearance between the solids of each colour: they share their walls exactly.
- Open figures that are not STL.

## Where things are

- `nikias_hoard/engine/`: `mesh.py`, `regions.py`, `source.py`, `palette.py`, `labels.py`, `render.py`, `export.py`,
  `export_parts.py`, `printable.py`, `solids.py`,
  `modelio.py`, `blender.py`, `blender_export.py`.
- `nikias_hoard/director.py`, `references.py`, `llm.py`, `services.py`, `agent_tools.py`, `api/`, `static/`, `store.py`, `config.py`.
- Data: `data/settings.json`, `data/projects/<id>/` (`project.json`, `mesh.npz`, `regions.npy`, `labels.npy`,
  `rgb.npy`, `figure.bin`, `src_<id>.png|npz|glb`), `data/thumbs/`, `data/skills/`, `data/mcp-token`.
- Tests: `tests/test_engine.py` (engine on a figure built by code), `tests/test_app.py` (the app over HTTP with a
  stand-in for the vision model).

Las direcciones de familia abren una figura, un proyecto, una referencia o una exportación concreta. El panel «Relacionado» consulta por el nombre y la colección guardados del proyecto. Las direcciones antiguas de exportación siguen resolviendo al proyecto y muestran su última exportación cuando existe.
family_import abre un archivo compartido por su dirección estable o lo añade como referencia si se indica un proyecto. Conserva la dirección y revisión de origen.
publish_to_memory publica metadatos de un proyecto o una exportación con su dirección de familia. Si el servicio está temporalmente indisponible, indica si la escritura sigue pendiente.
family_send_export envía un 3MF a un proyecto compartido o a la biblioteca de modelos y guarda el destino devuelto en el historial.
palette_from_image extrae una paleta de la imagen de referencia y conserva el área pintada. family_find lista proyectos compartidos y sus archivos compatibles, que se abren con family_import.
variant_create conserva la geometría y las regiones con una captura de los colores de origen. colour_mesh recibe una revisión de malla y devuelve el proyecto. variant_catalogue registra geometría y vista previa. variant_plan envía piezas, cantidad y fecha. figure_look admite original.
La ruta de descarga del historial sirve el archivo guardado. result_export devuelve los archivos y la dirección que abre esa exportación.
