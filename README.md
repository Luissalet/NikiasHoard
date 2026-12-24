# Nikias's Hoard

Colouring studio for multi-colour 3D printing. It colours finished STL figures and exports painted 3MF files. [Español](README.es.md)

![Nikias's Hoard](app-icon.png)

## What it is

Colouring studio of the Hoard family. It opens a finished, single-colour print figure (an STL sculpt) and decides which
of a few colours (four by default) every triangle takes, from a textured model of the same figure or from pictures of
the character. Vision-based colouring tries to look up a picture when the project has no references and web lookup
is enabled. The result is a painted 3MF
the slicer opens with its colours. The person printing chooses the material for each colour. The figure itself is
untouched. Region and patch thresholds and the browser brush size are measured relative to the figure.

## What it does

- **Colouring to go through part by part.** What an agent or the vision model proposes for a figure waits under **Proposed changes**, beside the palette: switch between the colours it has and the proposed ones, step through the parts it changes with the old and the new colour beside each, and keep or discard them one by one or all together. Nothing is painted until you keep it, and it can be undone.
- **Library.** Set the folders where you keep your figures. The library groups STL figures by folder and lets you
  search by name or filter by collection. Every figure has its picture, also those never opened. It skips `Multicolor` folders. With the default suffixes, files named
  `<figure> flat.stl` and `<figure> pivot.stl` are variants. `<figure> base.stl` and other matching pieces appear under
  the main figure when they belong to it.
- **Open and batch.** Import an STL, a painted 3MF, a GLB or an OBJ into the studio, or drop it there, and keep editing its palette and face colours. Queue a selection or a whole collection, let it run across restarts, review every result on a grid with its four sides, accept it, correct it by hand or repeat it with another instruction, and export the accepted ones together. **View** turns the figure to its front, side or back, and **Sizes** draws over it the measurements it prints at.
- **Print setup.** Set the height a figure is printed at and its loose pieces (base, glasses), each in a palette colour: they go in the same 3MF beside the figure. Sizes are then shown in millimetres of the printed figure.
- **Smooth borders.** On coarse meshes the export cuts the triangles on a colour border so the line runs smooth without moving the surface.
- **Project a picture.** Nikias finds the view of the figure whose outline matches a cut-out reference picture, shows it, and paints the faces seen from there: spots, logos or eyes that no fold marks.
- **Bench.** Versions coloured by hand measure the vision model: the share of the surface it colours right, figure by figure.
- **Project.** Opening a figure welds its triangles, measures it and cuts it into regions. Nikias stores the project
  separately and reopens it when you choose the same STL again. It accepts up to six million triangles after welding. Search projects by name or collection, and reopen variants directly from the results.
- **Regions**: a fused figure has no materials, but where two parts meet (a sleeve against an arm, a glove against
  its cuff, an engraved line) the surface folds inwards. Those folds separate the regions. An engraved outline
  rarely closes all the way round (it fades where it meets another), so the folds are widened until narrow gaps shut
  before segmentation. This can separate areas such as an eye or a headband even when the engraved outline has
  breaks. Small regions with a mostly unmarked shared border can merge again. The detail control (1–5, default 4)
  lets you recut regions while keeping the paint on the triangles.
- **Colour from a textured model.** Add an OBJ, GLB, glTF or DAE. FBX and `.blend` references use a local converter and retain the saved pose.
  Nikias aligns the model to the figure and measures the fit. It samples nearby texture colours for each triangle,
  reduces them to the print palette and reports whether that palette covers the dominant reference colours.
  **Colour** uses direct transfer when a model fits and vision-based colouring otherwise. It becomes available
  after you add a reference or when a vision model is running.
- **Character references.** Drop, paste or upload pictures. **In my folders** finds models and images
  in your reference folders. **By path** accepts a model, image or folder. **Look for the character online** searches the web by the
  figure's name and collection. Depending on the collection, it uses official artwork, the lead image on the
  collection's wiki or an encyclopedia. The project keeps the source page URL and you can remove the reference.
  **Colour** can use the references or the vision model, accepts instructions, and can start without references when
  that model is available. It tries a web lookup if enabled in **Settings**.
  Use a reference image to build a palette and remap the colours already painted.
- **Colour directed by the vision model**: the model looks at the references, chooses the palette, writes down which
  colour each part of the character takes (hair, each piece of clothing, skin, eyes, soles, what it holds), and is
  then shown the figure in batches of up to twelve regions. Each tile shows the figure in clay with one region
  marked from the side where it shows most, with a close-up for small regions. The model uses its table to name
  and colour each region. Regions it finds mixed or that may contain an unused palette colour are cut finer and
  shown again. It also checks small areas that clash with their surroundings. The model receives up to three
  separate reference images, with your own references first. It then reviews its work using views with region
  numbers. It can reassign colours to regions and adjust palette colours. The project records those decisions.
  It retries an unreadable answer once. If a review fails, the job keeps the colouring. The studio shows progress
  and lets you cancel.
- **Palette**: colours are compared in CIELAB and reduced with a weighted clustering that lets a small distinct
  colour keep its own. You can change a colour or its name, add or merge colours and choose which one is the
  object's own (colour 1, used for unpainted triangles on export). The palette supports up to 16 colours.
  Vision-based colouring drops colours left on no triangle at the end of the job.
- **Painting by hand.** With **Part**, the piece under the cursor lights up and a click fills it. The studio selects
  it when you open a coloured figure in orbit mode. Drag to turn the figure, use keys 1–9 to choose a colour, or
  Shift + click to fill just the patch. **Patch** fills the patch of a single colour. With **Brush**, drag to paint.
  The brush size is a percentage of the figure’s diagonal. Alt + click picks a colour. Undo keeps up to 20 changes
  to triangle colour assignments per open project in memory.
- **Clean-up.** Nikias smooths colour borders and merges small patches into the colour they share the longest border
  with. The default area threshold is the square of 1.2% of the figure's diagonal. The palette shows the surface
  share and patch count for each colour.
- **Views.** The 3D view shows colours, regions or clay, turns to four fixed sides and draws the printed size of the figure in millimetres. The `figure_look` tool can also render fixed views or a close-up,
  compare clay and colour, show colours before palette reduction or show the references.
- **Export.** Write painted 3MF (`bambu` or `prusa`), a painted 3MF for slicing with external presets (`orca`),
  a standard-colour 3MF (`color`), an OBJ with one material per colour, or one STL surface per colour. The export
  includes a text palette. Flat and pivot variants that align with the figure can inherit its colours. Files go
  to `Multicolor` next to the figure, or to a collection subfolder under the configured export folder.
  Set a print height in millimetres to scale the output uniformly and preview its dimensions.
  The export dialog reopens each 3MF and compares materials per painted triangle or per solid. Expand a file
  to see counts by colour, including unpainted faces that use colour 1. Review any mismatches before slicing.
  This checks digital assignments. Filament presets and slicer behaviour still depend on the printing setup.
- **Colouring versions.** Save and restore named palettes and face colours, or reuse a palette from another project. Compare the original and painted figure before exporting. Create an independent variant with the same mesh and regions, switch between the source and current colours, and send the variant to the model library or the print planner.
- **Separate meshes by colour.** The 3MF export can write a mesh per colour as objects (`parts`), parts of one
  object (`parts-bambu`), or volumes of one object (`parts-prusa`). The colour with the largest surface area
  forms the core. The other colours form skins with an adjustable depth that tapers in thin areas.
  The export checks and reports whether each mesh is closed. Closure depends on the input geometry and the
  `repair` option.
- **Printability**: the figure is checked for open edges, edges shared by more than two faces, faces turned the
  wrong way, shells pointing inwards, repeated and empty faces and dust, and its loose pieces are listed with
  those that would hang in the air. By default, exporting solids repairs the surface (repeated and empty faces and
  dust dropped, inverted outer shells reoriented, recognised open rims closed). The export dialog can preview
  the repair report before writing files. When the main mesh has multiple separate pieces of at least 20
  triangles, **Export** can also write each of those pieces as its own STL standing on the plate.

## Connection with Faustus and Hoard Hub

**Materials.** Other apps can show a coloured figure turning, take it as 3MF, GLB, STL or picture, use its palette as a style, and send Nikias meshes, reference pictures and palettes. The figures of the library can be used the same way before opening them. Space previews any figure, Ctrl K gives the commands of the open one.

**Family addresses.** The Hub can open an exact library figure, project, reference or export. An old export address opens the latest export when available. Arrival focuses and marks the destination. An opened project shows **Related across the family** using the stored name and collection.
Find a shared file from the project picker and open it as a figure or add it as a reference. The studio keeps the original family address.
Copy a project or export address and save its palette and dimensions to central memory from the studio.
Send a painted 3MF to a shared project or the model library and open the returned address from export history.
Export history opens and downloads the saved files directly.

The production handoff takes a closed print mesh and produces a coloured 3MF. For slicing through the Hub,
use `result_export` with `formats=["orca"]` and give the slicer filament presets in palette order.

`faustus-plugin.json` (id `nikias`) registers the app as a Faustus plugin: Hoard Hub starts it on demand on port 5252
by default and checks `GET /api/health`. The studio and the MCP stdio bridge (`mcp_server.py`) share the tool
catalogue. `figure_look` and `source_look` return images through MCP.

The manifest's `x-knowledge` block tells the family's central memory what this app knows: the kinds it writes (`project`, `export`); it emits no event. See the Hub's docs/KNOWLEDGE.md.

| Group | Tools |
| --- | --- |
| Library and projects | `status`, `library_scan`, `project_create`, `project_list`, `project_get`, `project_rename`, `project_delete` |
| References | `source_find`, `source_fetch`, `source_add`, `source_remove`, `source_look`, `source_project` |
| Colouring | `regions_set`, `color_start`, `job_status`, `job_cancel` |
| Batches | `batch_start`, `batch_list`, `batch_status`, `batch_review`, `batch_retry`, `batch_cancel`, `batch_export`, `batch_delete` |
| Print | `print_setup`, `print_check` |
| Bench | `bench_list`, `bench_set`, `bench_run`, `bench_result` |
| Versions and palettes | `version_list`, `version_save`, `version_compare`, `version_restore`, `palette_copy` |
| Family | `family_import`, `family_send_export`, `publish_to_memory` |
| Palette and paint | `palette_set`, `palette_apply`, `paint`, `paint_undo`, `clean` |
| Proposals | `proposal_add`, `proposal_decide`, `proposal_get`, `proposal_list`, `proposal_open`, `proposal_ready`, `proposal_undo` |
| Views and files | `figure_look`, `result_export` |
| Settings | `settings_get`, `settings_set` |
| Skills, when available on the shelf | `skills_list`, `skill_read`, `skills_refresh`, `skills_library`, `skills_assign` |

**Procedures for agents**, in the ⋯ menu, opens the app's shelf of procedures from the family library. Agents can read available
procedures via MCP, including as prompts. The Faustus icon opens the shared assistant panel when enabled.

For HTTP integration, use `GET /api/agent/tools` for schemas and `POST /api/agent/call` with the app's bearer
token to call a tool. The app also exposes `GET /api/status`, reference image upload and 3MF download.
See [FAUSTUS.md](FAUSTUS.md#can) for the routes and bridge settings.

## Run

Use Python 3.11 or later.

Windows:

```powershell
git clone https://github.com/Luissalet/NikiasHoard.git
cd NikiasHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m nikias_hoard   # http://127.0.0.1:5252
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/NikiasHoard.git
cd NikiasHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m nikias_hoard   # http://127.0.0.1:5252
```

Open http://127.0.0.1:5252 by default. Use the URL printed at startup if the preferred port is occupied.
Set the port with `--port` or `NIKIAS_PORT` and move data from `data/` with `--data-dir` or `NIKIAS_DATA_DIR`.
Use `--browser` to open the studio at startup. The studio is in Spanish and English.

Set the figure, reference and photo folders in **Settings**. FBX and `.blend` references need the optional local
converter. Set its executable path in **Settings**, or use `NIKIAS_BLENDER` (`BLENDER` if `NIKIAS_BLENDER` is unset).
Hoard Link resolves the family's vision model by default. In **Settings** you can supply a compatible chat API
endpoint and model. See [FAUSTUS.md](FAUSTUS.md#can) for integration settings.

Install the `dev` extra with `.venv\Scripts\python -m pip install -e ".[dev]"` and run the tests with
`.venv\Scripts\python -m pytest`.

## Limits

- Colours are per triangle: a border between two colours follows the figure's own triangles, so its sharpness is
  that of the mesh.
- Direct transfer is intended for a textured model that fits the figure in the same pose. A different pose can be
  used as a visual reference.
- The vision model decides by regions. A colour change that no fold or engraved line marks (a pattern on a smooth
  surface) is not a region: it is painted with the brush or comes from a model that fits.
- Painted 3MF assigns colour slots per triangle. Choose the matching filament presets in the slicer using the
  exported palette. The separate solid-parts formats use a single-colour core and coloured outer skins.
- The web search uses the figure's name and collection. Check the image under **References** and remove it if it
  shows the wrong character.
- Vision-based colouring makes several requests to the model. Runtime varies with the number of regions,
  review rounds and the model's response times.

## Project layout

- `nikias_hoard/engine/`: `mesh.py` (STL, welding, neighbours), `regions.py` (folds and regions), `source.py`
  (sampling a textured model, laying it over the figure, passing colours), `palette.py` (CIELAB, reduction),
  `labels.py` (smoothing, islands, brush), `render.py` (pictures), `export.py` (3MF, OBJ, STL), `printable.py` (check and repair), `solids.py` (separation by colour), `export_parts.py` (the separate meshes as 3MF), `modelio.py` (textured
  model readers), `pose.py` (part-by-part transfer for a model in another pose; not wired in yet), `blender.py` + `blender_export.py` (FBX and `.blend`).
- `nikias_hoard/director.py` (the vision model's direction), `llm.py` (its client), `references.py` (web image lookup).
- `nikias_hoard/services.py` (library, projects, references, jobs, palette, paint, export), `agent_tools.py` (the
  catalogue), `api/` (routes), `static/` (the studio), `store.py` (projects on disk).
- Data: `data/settings.json`, `data/projects/<id>/` (`project.json`, welded mesh, regions, colours, reference
  pictures), `data/mcp-token`.
- `tests/` includes engine and HTTP tests, plus reference lookup, printability, export, 3MF reading and pose tests.

## Licence

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).

The read-only `nikias_link_health` tool takes no arguments. Its authenticated HTTP call returns the app ID and version without reading the figure library or checking vision and rendering engines.
