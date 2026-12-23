# bondimap — 3D-printable city relief from Overture + Mapterhorn

Generates a tiled, multi-colour `.3mf` wall-art relief map (Bondi / Sydney by
default) sized for a Bambu Lab X1E (256 mm plate). Detail comes from
[Overture Maps](https://overturemaps.org) (buildings, roads, water, parks),
elevation from [Mapterhorn](https://mapterhorn.com) terrain tiles with an AWS
Mapzen fallback. It does the heavy lifting locally and streams only the data it
needs, so it doesn't hit the out-of-memory wall that the browser tool does.

Each map category is exported as a **separate, pre-coloured object** in the
`.3mf`, so in Bambu Studio you just assign an AMS filament per object.

![Top-down preview of the default Sydney Harbour / Bondi model](docs/preview.png)

*Hillshaded top-down preview (auto-generated alongside the `.3mf`). Default
scheme is the black-water / matte-white-relief look above — water and frame
black, land/buildings/parks/streets white, with 4× vertical exaggeration so the
topography carries the detail. All of this is just `colors` and
`vertical_exaggeration` in `config.json`.*

There is also an art edition of Sydney, designed as a finished piece for the wall:
see [Strata](#strata-the-art-edition).

## Setup

```bash
conda env create -f environment.yml
conda activate bondimap
```

## Use

1. Edit `config.json` — at minimum `area.center_lat` / `center_lon` / `span_m`
   (or set `area.bbox` to `[west, south, east, north]`). Tweak `colors` to taste.
2. Generate:
   ```bash
   python run.py config.json
   ```
3. Output: `output/sydney_r0c0.3mf … r1c1.3mf` (one per tile) plus
   `output/sydney_tiles.json` (per-tile global offsets).

A tiny, fast smoke-test config is included: `python run.py test_config.json`.

### Interactive 3D viewer (HTML)

```bash
python make_viewer.py output/sydney_r0c0.3mf config.json
```

Writes a self-contained `output/sydney_r0c0.html` — double-click to orbit the
model in any browser (Three.js loads from a CDN; the geometry is embedded as a
base64 GLB, so no server or local-file fetch is needed). The terrain is
decimated to keep the file reasonable; colours follow `config.json`.

### Placing landmarks interactively

```bash
python make_placer.py output/sydney_r0c0.3mf config.json   # writes output/placer.html
```

Open it, **click a landmark** to select, switch **Move / Rotate / Scale** (W/E/R),
drag the gizmo to position it on the map, and the panel shows a live, config-ready
`landmarks.items` JSON (lat / lon / size_mm / rotation_deg). Copy that into
`config.json`, set `landmarks.enabled: true`, and rerun `run.py`. (Reuses the
viewer's map GLB, so it builds in seconds.)

### Landmarks

The `landmarks` block places real models (or procedural icons) at their
coordinates and is **enabled by default**. Each item:

- `"type": "file"` — load an STL/3MF (`up` = which model axis points up; the
  loader re-orients to Z-up, aligns the long axis to +X and scales so the
  longest horizontal extent = `size_mm`).
- `"type": "opera_house"` / `"harbour_bridge"` / `"sydney_tower"` — built-in
  procedural icons (`size_mm` = length for the first two, total height for the
  tower).
- Position with `lat`/`lon` (+ `rotation_deg`), or span a bridge between
  `end_a`/`end_b` `[lat, lon]` (auto-oriented along the bearing). Spans
  **snap to the shoreline** by default: the water gap is measured along the
  line in the actual water polygons and the bridge is re-centred and re-sized
  so its pylons land just past the waterline (`"snap_to_shore": false` to
  disable). Point landmarks with `"clear_buildings": true` remove the data
  footprints beneath them (the Opera House does this - its Overture extrusion
  would clash with the shells).

Defaults: the **bridge** is the procedural true-proportioned through-arch
(1149 m long / 49 m deck / 134 m arch scaled honestly, vertical ×1.6 to match
the building height scale). The supplied `habourbridge.stl` is a toy-proportion
model (~L/3 wide — 400+ m equivalent) that blankets the foreshore at any
spanning length; swap back via `{"type": "file", "file": "habourbridge.stl", ...}`
if you prefer it. The **Opera House** is procedural: ridged spherical-section
shells (intersecting-spheres geometry, like Utzon's) in two nested rows over a
stepped podium - the supplied `operahouse.stl` read as a featureless block at
map scale. **Sydney Tower** is procedural because Overture carries no height
for its shaft. Landmarks that
straddle a tile seam (the bridge does) are sliced at the seam, each tile
getting its half. All export as a `landmarks` object you can colour or
filament-assign independently.

## Strata: the art edition

![Strata seen from the south-east, swell running out from Bondi](docs/strata.jpg)

White Sydney over black water, gold landmarks, and a swell running out from Bondi.
500 x 500 mm in four tiles that snap together and hang on a single nail.

```bash
python run.py strata.json
```

The first run spends a few minutes downloading map data; after that a build takes about
a minute. It writes a Bambu Studio project, `output/strata_sculpted.3mf`, and an
interactive viewer, `output/strata.html`.

| From the front | Bondi |
|---|---|
| ![Front](docs/strata_front.jpg) | ![Bondi](docs/strata_bondi.jpg) |
| **The harbour** | **Off Bondi** |
| ![Harbour](docs/strata_harbour.jpg) | ![A great white and a surfer](docs/strata_shark.jpg) |

- **Land** rises in 0.64 mm terraces, each 4.3 m of real height, so the contour lines
  are the drawing. Houses merge into rows a 0.4 mm nozzle can print, and streets and
  parks are the gaps between them. The detailed version draws a contour every 0.54 m and
  gives every roof its own height.
- **The swell** is a 12 s groundswell leaving Bondi Beach, drawn to scale: 225 m
  between crests in deep water (8.3 mm at this scale), less where the seabed shoals. It bends
  over the surveyed seabed, around the headlands and through the Heads. Near Bondi the
  crests are tall enough to reach the white filament; further out they sink into the black.
- **Sea life** is larger than life: a humpback and her calf heading north, dolphins off
  Manly and at the Heads, and a great white that has found a surfer off Bondi. What is
  above the water is white: of the shark that is its fin and the head it bites with.
- **Colour follows height**, so each tile changes filament once and needs no prime tower.
- **Landmarks** are separate gold parts that drop into the tile. The Harbour Bridge is
  printed lying on its side, so every member is a line drawn on the bed; its granite
  pylons are part of the white city. The Opera House is drawn at twice its size in plan.

Where building heights are missing from the map (about half of them) they are estimated
from type and size, and so is the height of a podium that a mapped tower stands on.

### Versions

![The three versions side by side](docs/strata_versions.jpg)

| Project | Land and city | Landmarks and sea life |
|---|---|---|
| `strata_sculpted.3mf` | bold terraces, stepped roofs | all the detail that prints |
| `strata_stacked.3mf` | bold terraces, stepped roofs | built up in even steps |
| `strata_detailed.3mf` | contours and roofs in every 0.08 mm layer | all the detail that prints |

The sculpted one is the default. To build others, name them in `versions` in
`strata.json`; the viewer then switches between them.

### Print

The project has twelve plates:

| Plate | What | Time | PLA |
|---|---|---|---|
| 1 | a joint to test, with a clip of every size | 0 h 31 | 10 g black |
| 2 to 7 | the clips for the whole piece and 2 spares, in sizes 1 to 6; **print only one of these** | 0 h 53 | 15 g black |
| 8 | bridge, Opera House, Sydney Tower, three of each | 1 h 04 | 2 g gold |
| 9 to 12 | the tiles: south-west, south-east, north-west, north-east | see below | |

| Tile | sculpted | stacked | detailed | PLA |
|---|---|---|---|---|
| 9 south-west: city and bridge | 18 h 02 | 18 h 03 | 19 h 20 | 144 g black, 128 g white |
| 10 south-east: Bondi | 12 h 22 | 12 h 18 | 13 h 12 | 171 g black, 82 g white |
| 11 north-west | 19 h 22 | 19 h 23 | 20 h 56 | 137 g black, 193 g white |
| 12 north-east | 10 h 37 | 10 h 30 | 11 h 08 | 173 g black, 64 g white |
| **All four** | **60 h** | **60 h** | **65 h** | 1092 g |

Times are Bambu Studio's for an X1C with a 0.4 mm nozzle (the X1E has the same bed).
The projects carry all settings: Textured PEI plate, Arachne walls, prime tower off, PLA
Matte Charcoal and Ivory White, PLA Silk+ Gold. Tiles print their plain base in 0.20 mm
layers and everything from the water up in 0.08 mm layers, the finest a 0.4 mm nozzle
does; visible surfaces use the speeds of Bambu's 0.08 mm High Quality profile.

1. **Test the joint first** (plate 1). How far a clip reaches depends on how fat your
   printer prints, so there are six sizes, marked with dots like a die. Start with six dots,
   the loosest, and work down. The right one is the tightest that still clicks in fully at
   both ends and lets the blocks touch.
   - Push the joint together on a kitchen scale. If one clip needs more than 2 kg, the last
     joint, which closes eight at once, is out of reach by hand. Set *X-Y contour
     compensation* to -0.05 mm for the clips and try again.
   - Pull the blocks apart firmly, with about 3 kg: they must hold, with no more than a hair
     of a gap. Then push them lightly sideways along the joint, with about 100 g. A give of
     0.3 mm is fine; under a firm push the clip's springy fingers flex up to half a millimetre.
   - If a clip scrapes, pick loose strings off the ceiling of the slot.
   - To take the joint apart, spread both arms at one end together, through the window in the
     block, with circlip pliers or two small screwdrivers.
2. **Clips** in that size (one of the plates 2 to 7).
3. **Landmarks** (plate 8). There are three of each because parts this small need company to
   cool, and get lost. Peel off the brim before fitting them.
4. **Tiles.** Wash the plate, and leave the printer's lid or door ajar. When sending, turn
   **flow dynamics calibration off**: its test lines are drawn where the tile goes. The
   priming line runs under one front corner and leaves a small tab there; trim it off.
5. **Check the first tile** before going on. It should lie flat on a table; a corner
   that lifts means a cleaner plate or less draught. Then check it with a square: if the
   corner that meets the other three is out by more than 0.2 mm over 200 mm, calibrate the
   printer first, because the error adds up in the middle of the piece.
6. **Then its neighbour.** Print plates 9 and 10 first and join them before starting the other
   two. It is the first time four clips close together, and they stay together anyway.

The slim post on the landmarks plate and beside the round corner of every tile gives thin
layers time to cool. Throw it away.

### Assemble and hang

![The four tiles apart, with the clips picked out in red](docs/strata_joint.jpg)

1. Lay a rigid board a little larger than the piece on a table, and the tiles face up on it.
   Each joint between two tiles takes four clips. Join each left tile to its right
   neighbour, then push the two halves together. Press on the black rim only; the towers
   are fragile.
2. Set the landmarks with a small drop of superglue. The bridge goes between the white
   pylons, with the ends of its deck on the abutments.
3. Tilt the board up with the piece still on it, until the piece stands on its lower edge.
   Never lift it flat by two edges, and never lay it on its face: that bends the joints.
   From here on keep it upright and carry it by its lower edge.
4. Hang it on one nail with a flat head up to 9 mm wide, left standing 4 mm out of the
   wall. The hook is sunk into the back, 28 mm below the top edge and 17 mm left of the
   middle seen from the front. That is above the centre of mass, so the piece hangs
   straight; its teeth trim the level, half a degree each.

![The hook in the back, cut from the side and seen from behind](docs/strata_hook.svg)

The finished piece weighs about 1.1 kg. Keep it out of direct sun: PLA goes soft from about
55 °C, and a black panel gets there sooner than the room does. The clips are meant to stay
in. Should a tile ever have to come off, saw through them along the seam from the back.

## What it produces

- **Size**: `model.size_mm` across (default 500 mm), split into
  `tiling.rows × tiling.cols` tiles (default 2×2 → four 250 mm tiles). Bambu
  Studio refuses a plain 250 mm square on X1 and P1 printers, because its corner reaches the
  18 × 28 mm no-print zone at the front left; the Strata tiles have a rounded outer
  corner for that reason. The black **frame** is added only on the outer edges of the
  assembled piece; interior tile edges are flush butt joints. Each tile's `.3mf`
  is exported at its **own origin** so it lands on the slicer plate directly;
  `output/<name>_tiles.json` records each tile's global offset (the placer
  reads it automatically).
- **Seven objects per tile**: `terrain` (relief base, ≥ `base_thickness_mm`
  thick), `water` (flat sea with optional waves), `trees` (parks/forest/grass),
  `buildings` (extruded), `streets`, `frame`, `landmarks`.
- Elevation is exaggerated `vertical_exaggeration`× and lightly smoothed;
  building heights use `building_height_scale`×.
- **Building heights**: real heights (or 3.2 m × floors) where Overture has
  them (~34% here); the rest get a deterministic estimate from subtype +
  footprint area with a stable per-building jitter, so suburbs read as varied
  rooflines instead of one uniform slab. Buildings sit on the lowest terrain
  under their footprint and rise above the highest (no floaters on cliff
  edges), and needle towers are height-capped at `buildings.max_aspect` ×
  footprint width so nothing snaps off the print.

## Printing workflow (Bambu Studio / OrcaSlicer)

1. Import all tile `.3mf` files (not on X1 and P1 printers, see the note on tile size
   above; drag in one at a time; each tile prints
   separately on the 256 mm plate and now imports centred on it).
2. Each tile shows up to 7 objects with the colours from `config.json`. Assign
   an AMS filament slot to each colour (Objects/Filament panel). The geometry
   already carries the colours, so this is a one-click-per-object mapping.
3. Slice and print each tile with the 0.4 mm nozzle. Use **0.12 mm layers (or
   adaptive)** rather than 0.2 mm — suburban building heights differ by
   fractions of a millimetre and coarse layers quantise that variety away.
   Paint a spot of tree support on the Harbour Bridge arch crown (the last
   ~4 mm of the arch is shallower than 45°); everything else prints
   support-free.
4. **Assemble**: butt the four tiles together. For wall mounting, glue the
   assembled piece to a 500 mm backing board (plywood/3 mm acrylic) and hang the
   board with a French cleat — cleanest for a tiled art piece and spreads the
   load. (Per-tile hanging hardware would show seams under stress.)

## Tuning detail

The single biggest lever is **`area.span_m` vs `model.size_mm`** — that ratio is
the scale. The default bbox spans ~12.8 km over 500 mm ≈ 1 mm per 25.6 m.

- **More building detail** → smaller `span_m` (e.g. 5000) or larger `size_mm`.
- **Streets**: `min_feature_mm` is at 0.42 (≈ one nozzle line) and
  residential/unclassified roads are widened to an 11 m reserve so the whole
  suburban street grid survives; only service lanes and footpaths are dropped.
- **Finer terrain relief** → `elevation.zoom` 14 (≈ 4 m/px here, which already
  saturates print resolution at this scale).
- **Smoother / rougher terrain** → `model.terrain_smoothing_sigma_px` (0.7:
  keeps the Bondi–Vaucluse sea cliffs crisp; raise if noisy).
- **Heavier/lighter mesh** → `model.terrain_grid_per_side` (2401 default =
  0.21 mm/cell, the print-resolution limit; use `rows × k + 1` so tile seams
  fall exactly on a shared grid column).

## Notes

- **Why 3MF, not STEP**: STEP is a B-rep CAD format. A multi-million-triangle
  city mesh has no clean B-rep representation — it would be a faceted shell with
  no native colour and a huge file. 3MF is the correct, colour-aware,
  slicer-native format for this. (If you ever truly need STEP, the meshes are
  plain `trimesh` objects and can be re-exported, but it isn't recommended.)
- **Overture data quirks**: occasional missing building heights (a
  `default_height_m` is applied) or footprint glitches. Water polygons may not
  extend to the very edge of open ocean; the grey datum base shows through there.
- **Attribution**: Overture Maps (ODbL/CDLA per layer); Mapterhorn terrain
  (see https://mapterhorn.com/attribution); Sydney Harbour seabed, Wilson & Power 2018,
  [doi:10.1594/PANGAEA.885014](https://doi.org/10.1594/PANGAEA.885014), CC BY 3.0.
  Fine for personal art; check terms before redistribution.

## Layout

```
config.json          # edit this
strata.json          # the art edition
run.py               # python run.py config.json | strata.json
bondimap/
  config.py          # coords -> UTM, bbox, mm-per-metre scale
  elevation.py       # terrarium tiles -> smoothed height field
  overture.py        # DuckDB -> buildings/roads/water/green (model mm) + height estimation
  mesh.py            # terrain solid, building extrusions, draped slabs, frame
  landmarks.py       # procedural icons (opera house, harbour bridge, sydney tower) + STL loader
  export.py          # multi-object coloured .3mf writer
  build.py           # orchestration + tiling + landmark seam-slicing
  strata.py          # art edition: terraces, city, caption, tiles
  waves.py           # art edition: swell from Bondi over the surveyed seabed
  jewels.py          # art edition: landmarks as separate parts, and their pockets
  sealife.py         # art edition: whales, dolphins, and a shark with a surfer
  fixings.py         # art edition: snap clips in six sizes, a joint to test them, and the nail hook
  viewer.py, .html   # art edition: interactive viewer of the exact print geometry
  presets/           # Bambu Studio settings written into the art edition's projects
```
