"""Strata: Sydney as white terraces over black water, with swell running out from Bondi.

Land climbs from the shore in equal contour terraces; the water is a flat black plane
crossed by waves (waves.py), with some life in it (sealife.py). Colour depends on height
alone, so a tile changes filament exactly once and needs no purge tower. The landmarks
are separate gold parts set into pockets (jewels.py); hidden clips snap the four tiles
together, and a hook in the back takes one nail (fixings.py).

Everything is a stack of flat layers, one polygon per terrace, and every horizontal
face sits on the print's own layer grid, so what is modelled is what prints.

It comes in three versions, see VERSIONS: how much of it builds up in bold steps, and how
much uses every layer the printer can lay.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path

import contourpy
import numpy as np
import shapely
import trimesh
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter
from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from . import config, elevation, fixings, jewels, mesh, overture, sealife, viewer, waves
from .build import _poly_parts
from .export import write_project

WATER = 4.8               # still water, level with the plinth around the map; below it 0.2 mm layers will do
LAYER = 0.08              # print layer height from there up; every height is a whole number of layers
SWAP = 5.6                # black below, white above: the one filament change in a tile
COVER = 8                 # layers of white that hide the black below
STEP = 0.64               # height of one land terrace
VERSIONS = {              # name: (sculpted landmarks and sea life, land and roofs in every layer)
    "stacked": (False, False), "sculpted": (True, False), "detailed": (True, True)}
REVEAL = 0.1              # above the base every tile stops this far short of a seam, so only the base touches
ROOFS = range(5, 16, 2)   # layers: heights of low roofs, which are drawn as rows
SLIM = 7                  # a tower may be this many times taller than wide


def top(i, step=STEP):
    """Height of land terrace i; the first one is 0."""
    return round(SWAP + STEP + step * i, 3)


def snap(z):
    """The nearest height a layer ends at."""
    return round(WATER + round((z - WATER) / LAYER) * LAYER, 3)


# --------------------------------------------------------------------------- #
# Polygon helpers
# --------------------------------------------------------------------------- #
def _soft(g, r):
    """Round g so that neither the shape nor its gaps get narrower than 2r."""
    return g.buffer(-r).buffer(2 * r).buffer(-r).simplify(0.03)


def _tidy(g, area):
    """Drop specks and fill pinholes smaller than `area` mm2."""
    return MultiPolygon([Polygon(p.exterior, [h for h in p.interiors if Polygon(h).area >= area])
                         for p in _poly_parts(g) if p.area >= area])


def _rounded(lo, hi, r):
    return box(lo + r, lo + r, hi - r, hi - r).buffer(r, quad_segs=90)


def _raster(g, n, origin, pitch):
    """Boolean grid of g; big polygons first so islands inside holes survive."""
    img = Image.new("1", (n, n))
    d = ImageDraw.Draw(img)
    for p in sorted(_poly_parts(g), key=lambda q: -q.area):
        for ring, fill in [(p.exterior, 1)] + [(h, 0) for h in p.interiors]:
            d.polygon([tuple(v) for v in (np.asarray(ring.coords) - origin) / pitch], fill=fill)
    return np.asarray(img)


# --------------------------------------------------------------------------- #
# Land: one nested polygon per terrace
# --------------------------------------------------------------------------- #
def shoreline(water, around):
    """-> (land, inland ponds). The sea is whatever connects to the ocean."""
    bodies = _poly_parts(unary_union([w.buffer(0.02) for w in water]))
    sea = max(bodies, key=lambda p: p.area)
    land = _tidy(_soft(around.difference(sea), 0.3), 1.0)
    ponds = _tidy(_soft(unary_union([p for p in bodies if p is not sea]), 0.3), 3.0)
    return land, ponds


def land_steps(relief, axis, land, ponds, fine):
    """Contour terraces of the relief (mm), each resting inside the one below."""
    step, blur, soft, speck = (LAYER, 1.5, 0.22, 0.5) if fine else (STEP, 3.0, 0.35, 1.5)
    pitch = axis[1] - axis[0]
    m = _raster(land, len(axis), axis[0], pitch).astype(float)
    # Smooth with land cells only, so the sea does not drag the cliff tops down.
    relief = gaussian_filter(relief * m, blur) / np.maximum(gaussian_filter(m, blur), 1e-3)
    gen = contourpy.contour_generator(axis, axis, relief, fill_type="OuterOffset")
    out = [land]
    for n in count(1):
        g = _tidy(_tidy(_soft(waves.filled(gen, n * step), soft), speck).intersection(out[-1]), 0.5)
        if g.is_empty:
            break
        out.append(g)
    # Ponds sink a little into whichever terrace holds them.
    for pond in _poly_parts(ponds):
        held = [i for i, g in enumerate(out) if g.contains(pond.centroid)]
        if held:
            for i in range(max(0, held[-1] - 3) if fine else held[-1], len(out)):
                out[i] = out[i].difference(pond)
    return out


# --------------------------------------------------------------------------- #
# City
# --------------------------------------------------------------------------- #
def _rows(footprints, terrace):
    """Merge neighbours closer than one nozzle line into rows and drop what is
    still too thin to print. Streets and yards stay open as the drawing's lines,
    and a row ends where its terrace does, so slopes keep their clean contours."""
    g = shapely.union_all(footprints).buffer(0.15, join_style="mitre", mitre_limit=2)
    g = g.intersection(terrace).buffer(-0.35, join_style="mitre", mitre_limit=2)
    return _tidy(g.buffer(0.24, join_style="mitre", mitre_limit=2).simplify(0.02), 0.3)


def _width(p):
    """Short side of the tightest box around p."""
    return min(np.hypot(*np.diff(np.asarray(p.minimum_rotated_rectangle.exterior.coords)[:3], axis=0).T))


def city(buildings, k, level_at, terraces, fine):
    """-> [(polygon, z0, z1)]. Low roofs become rows, stepped by height; anything
    taller than those stands as its own tower."""
    foot = np.array([g for g, _ in buildings], dtype=object)
    h = np.array([v for _, v in buildings], dtype=float)
    # Low buildings are lifted a little so a cottage still stands out.
    layers = np.maximum(ROOFS[0], np.round(h * k * (1 + 0.5 * np.exp(-h / 15)) / LAYER)).astype(int)
    level = level_at(shapely.get_coordinates(shapely.centroid(foot)))
    ok = (level >= 0) & (shapely.area(foot) > 0.05)         # drops sheds and garages
    foot, layers, level = foot[ok], layers[ok], level[ok]
    out = (_roofs if fine else _steps)(foot, layers, level, level_at, terraces)
    step = LAYER if fine else STEP
    for p, lv, q in zip(*(a[layers > ROOFS[-1]] for a in (foot, level, layers))):
        p = p.buffer(0.04, join_style="mitre", mitre_limit=2)     # flush with the rows below
        w, tall = _width(p), q * LAYER
        want = min(max(1.0, tall / SLIM), max(1.0, w) + 0.6)      # a slim tower gains girth before it loses height
        if w < want:
            p = p.buffer((want - w) / 2, join_style="mitre", mitre_limit=2)
        for part in _poly_parts(p.intersection(terraces[0])):
            if part.area > 0.8:                             # stands on the lowest terrace it overhangs, and a step deeper
                low = max(0, min(lv, int(level_at(np.asarray(part.exterior.coords)).min())))
                high = min(top(lv, step) + tall, top(low, step) + SLIM * _width(part))
                out.append((part, max(top(0), snap(top(low, step) - STEP)), snap(high)))
    return out


def _steps(foot, layers, level, level_at, terraces):
    """Rows of low roofs, terrace by terrace, in even steps."""
    groups = [(lv, q) for lv in np.unique(level) for q in ROOFS]
    with ThreadPoolExecutor() as pool:                     # shapely works outside the GIL
        rows = pool.map(lambda g: _rows(foot[(level == g[0]) & (layers >= g[1])], terraces[g[0]]), groups)
        out, below = [], None
        for (lv, q), g in zip(groups, rows):
            if q > ROOFS[0]:
                g = _tidy(g.intersection(below), 0.3)      # no roof reaches out past the one under it
            out += [(p, top(lv) + (0 if q == ROOFS[0] else q - ROOFS.step) * LAYER, top(lv) + q * LAYER)
                    for p in _poly_parts(g)]
            below = g
    return out


def _roofs(foot, layers, level, level_at, terraces):
    """Every roof at its own height above the ground it stands on, neighbours joined where both exist."""
    roof = level + np.minimum(layers, ROOFS[-1])            # in layers above the lowest land
    blocks = np.array(_poly_parts(shapely.union_all(shapely.buffer(foot, 0.15, join_style="mitre", mitre_limit=2))), dtype=object)
    home = np.full(len(foot), -1)
    i, j = shapely.STRtree(blocks).query(shapely.point_on_surface(foot), predicate="within")
    home[i] = j
    order = np.argsort(home, kind="stable")
    order = order[home[order] >= 0]

    def block(mine):
        """One street block, from its highest roof down; each prism is the part of a roof that shows."""
        out, above = [], None
        for z in np.unique(roof[mine])[::-1]:
            g = _rows(foot[mine[roof[mine] >= z]], terraces[0]).buffer(0)      # simplifying can make pieces touch
            if above is not None:
                g = unary_union([g, above])
                show = g.difference(above.buffer(-0.05, join_style="mitre", mitre_limit=2).buffer(0)).simplify(0.02).buffer(0)
            else:
                show = g
            for p in _poly_parts(show):
                if not p.buffer(-0.04).is_empty:
                    low = level_at(np.asarray(p.exterior.coords)).min()
                    out.append((p, max(top(0), snap(top(low, LAYER) - STEP)), top(z, LAYER)))
            above = g
        return out

    with ThreadPoolExecutor() as pool:
        return [s for part in pool.map(block, np.split(order, np.flatnonzero(np.diff(home[order])) + 1)) for s in part]


def with_parts(buildings, parts):
    """Swap the outline of a building for its mapped parts. What they leave open is its podium,
    whose height is not mapped: 20 m, or half the building if that is less."""
    foot = np.array([g for g, _ in buildings], dtype=object)
    g = np.array([p for p, _ in parts], dtype=object)
    i, j = shapely.STRtree(foot).query(shapely.point_on_surface(g), predicate="within")
    out, own = [], {}
    for part, whole in zip(i, j):
        own.setdefault(whole, []).append(part)
    for n, (p, h) in enumerate(buildings):
        if n not in own:
            out.append((p, h))
            continue
        tops = [parts[m][1] or h for m in own[n]]
        out += [(parts[m][0], t) for m, t in zip(own[n], tops)]
        rest = p.difference(unary_union([parts[m][0].buffer(0.02) for m in own[n]]))
        out += [(q, min(20.0, h, max(tops) / 2)) for q in _poly_parts(rest) if q.area > 0.1 * p.area]
    return out


# --------------------------------------------------------------------------- #
# Lettering
# --------------------------------------------------------------------------- #
def lettering(text, cap, gap, right, base):
    """A line of widely set capitals ending at `right`."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    font = FontProperties(family=["Futura", "Avenir Next", "DejaVu Sans"])
    size = cap / TextPath((0, 0), "E", 100, prop=font).get_extents().height * 100
    out, x = [], right
    for ch in reversed(text):
        if ch == " ":
            x -= cap / 2
            continue
        g = Polygon()
        rings = [Polygon(r) for r in TextPath((0, 0), ch, size, prop=font).to_polygons() if len(r) > 3]
        for r in sorted(rings, key=lambda q: -q.area):
            g = g.symmetric_difference(r)
        out.append(shapely.transform(g, lambda p, dx=x - g.bounds[2]: p + (dx, base)))
        x -= g.bounds[2] - g.bounds[0] + gap
    return unary_union(out).buffer(0.06)


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #
def design(cfg, water, buildings, parts, relief, bed, version):
    """-> (slabs [(tone, polygon, z0, z1)], jewels), in piece millimetres."""
    rich, fine = VERSIONS[version]
    buildings = with_parts(buildings, parts)
    m, size = float(cfg["model"]["margin_mm"]), cfg.size_mm
    full, r = size + 2 * m, float(cfg["model"]["corner_radius_mm"])
    plate, sheet = _rounded(0, full, r), _rounded(m, full - m, r - m)
    k = cfg.scale
    kz = k * float(cfg["model"]["building_height_scale"])

    def at(lat, lon):
        x, y = cfg.utm_to_model(*cfg.to_utm.transform(lon, lat))
        return float(x) + m, float(y) + m

    water = shapely.transform(np.array(water, dtype=object), lambda p: p + m)
    buildings = list(zip(shapely.transform(np.array([g for g, _ in buildings], dtype=object),
                                           lambda p: p + m), [h for _, h in buildings]))
    land, ponds = shoreline(water, box(-waves.OVER, -waves.OVER, full + waves.OVER, full + waves.OVER))

    opera = jewels.opera_house(k, at(*jewels.OPERA_AT), SWAP, STEP, rich)
    land = _soft(land.union(opera.land), 0.3)
    axis = np.linspace(m, m + size, relief.shape[0])
    terraces, step = land_steps(relief, axis, land.intersection(sheet), ponds, fine), LAYER if fine else STEP
    print(f"Land      : {len(terraces)} terraces of "
          f"{step / k / float(cfg['model']['vertical_exaggeration']):.2f} m, top {top(len(terraces) - 1, step)} mm")

    pitch = axis[1] - axis[0]
    grid = sum(_raster(g, len(axis), m, pitch).astype(np.int16) for g in terraces) - 1     # -1 is water

    def level_at(xy):
        i = np.clip(np.round((np.atleast_2d(xy) - m) / pitch).astype(int), 0, len(axis) - 1)
        return grid[i[:, 1], i[:, 0]]

    def ground(x, y):
        i = int(level_at((x, y))[0])
        return top(i, step) if i >= 0 else WATER

    bridge = jewels.harbour_bridge(k, at(*jewels.BRIDGE_AT[0]), at(*jewels.BRIDGE_AT[1]), ground,
                                   top(0), top(0) + 5 * STEP, rich)
    spot = at(*jewels.TOWER_AT)
    gems = [opera, bridge, jewels.sydney_tower(k, spot, ground(*spot), 3 * STEP, rich)]

    slabs = []

    def lay(tone, area, z0, z1):
        for hole, floor in (h for j in gems for h in j.pockets):
            if floor < z1 - 1e-6:
                area = area.difference(hole)
        slabs.extend((tone, p, z0, z1) for p in _poly_parts(area))

    # Black: the base, hollowed for the clips and the nail.
    cuts = fixings.cuts(full)
    heights = sorted({0.0, WATER, *(z for _, *span in cuts for z in span)})
    for z0, z1 in zip(heights, heights[1:]):
        lay("sea", plate.difference(unary_union([g for g, a, b in cuts if a < z1 and b > z0])), z0, z1)
    swell = waves.crests(*waves.phase(cfg, bed, land, m, full), sheet.difference(terraces[0]), sheet, LAYER,
                         round((SWAP - WATER) / LAYER), COVER)
    life, calm = sealife.animals(WATER, SWAP, LAYER, COVER, rich)
    calm = unary_union(calm).buffer(4).buffer(-2.8)         # the swell leaves room around every animal
    for p, z0, z1 in swell:
        if p.intersects(calm):                              # and no stubs between fins
            p = MultiPolygon([q for q in _poly_parts(p.difference(calm)) if q.area > 4])
        lay("sea" if WATER + z1 <= SWAP + 1e-6 else "land", p, round(WATER + z0, 3), round(WATER + z1, 3))
    for white, g, z0, z1 in life:
        lay("land" if white else "sea", g, z0, z1)
    title = lettering(cfg["title"], 4.0, 1.7, full - r - 2, m / 2 - 2)
    lay("sea", title, WATER, SWAP)

    # White: the terraces, the city, the title's face (and the crests that got this high).
    lay("land", title, SWAP, SWAP + COVER * LAYER)
    lay("sea", terraces[0], WATER, SWAP)
    for i, g in enumerate(terraces):
        lay("land", g, SWAP if i == 0 else top(i - 1, step), top(i, step))
    for area, z0, z1 in (a for j in gems for a in j.adds):  # stonework that belongs to a landmark
        if z0 is None:
            lay("sea", area, WATER, SWAP)
        lay("land", area, SWAP if z0 is None else snap(z0), snap(z1))
    clear = unary_union([j.clear for j in gems])
    blocks = [(p, z0, z1) for g, z0, z1 in city(buildings, kz, level_at, terraces, fine)
              for p in ([g] if not g.intersects(clear) else _poly_parts(g.difference(clear)))
              if p.area > 0.2]
    print(f"City      : {len(buildings):,} footprints -> {len(blocks):,} printable blocks")
    print(f"Swell     : {len(swell):,} wave layers")
    slabs += [("land", p, z0, z1) for p, z0, z1 in blocks]
    return slabs, gems


# From the water up: Bambu's 0.08 mm High Quality speeds for all that shows. Infill keeps its normal speed.
FINE = {"layer_height": LAYER, "outer_wall_speed": "60,60", "inner_wall_speed": "120,120",
        "top_surface_speed": "150,150", "gap_infill_speed": "100,100"}


def turn(v, quarters, origin):
    """Piece xyz -> plate xyz: move `origin` to 0,0, then rotate by quarter turns."""
    x, y, z = (np.asarray(v, dtype=float) - (*origin, 0)).T
    for _ in range(quarters):
        x, y = -y, x
    return np.column_stack([x, y, z])


def solid(slabs):
    """One mesh from [(polygon, z0, z1)]: a stack of closed prisms."""
    # Clockwise rings give mesh._prism outward-facing walls.
    parts = [mesh._prism(shapely.orient_polygons(p, exterior_cw=True), z0, z1)
             for g, z0, z1 in slabs for p in _poly_parts(g)]
    start = np.cumsum([0] + [len(v) for v, _ in parts])
    return trimesh.Trimesh(np.vstack([v for v, _ in parts]),
                           np.vstack([f + n for (_, f), n in zip(parts, start)]), process=False)


def tiles(slabs, full):
    """Yield (row, col, {tone: mesh in piece mm}) for the 2x2 tiles."""
    geoms = np.array([s[1] for s in slabs], dtype=object)
    half = full / 2
    # The slicer starts its walls in a corner. Taking the tip off keeps that blob out of the joint.
    nicks = unary_union([Point(x, y).buffer(0.5, quad_segs=1)
                         for x, y in ((half, half), (half, 0), (half, full), (0, half), (full, half))])
    for r in (0, 1):
        for c in (0, 1):
            quarter = [box(half + gap if c else 0, half + gap if r else 0,
                           full if c else half - gap, full if r else half - gap).difference(nicks)
                       for gap in (fixings.SEAM, REVEAL)]
            own = np.array(quarter, dtype=object)[[int(s[3] > WATER + 1e-6) for s in slabs]]
            parts = {"sea": [], "land": []}
            for (tone, _, z0, z1), g in zip(slabs, shapely.intersection(geoms, own)):
                parts[tone] += [(p, z0, z1) for p in _poly_parts(g) if p.area > 0.1]   # no slivers off a seam
            yield r, c, {tone: solid(p) for tone, p in parts.items()}


def save(cfg, slabs, gems, path):
    """Write the print project, with a plate for the clips, the landmarks and every tile.
    -> what the viewer shows of it."""
    colors, full = cfg["colors"], cfg.size_mm + 2 * float(cfg["model"]["margin_mm"])
    shown = []
    for j in gems:
        x, y, _ = j.mesh.centroid
        shown.append((f"r{int(y > full / 2)}c{int(x > full / 2)}", j.name, j.mesh.vertices, j.mesh.faces))
    start = {"seam_position": "back"}                       # walls start on the bump of a clip, not on a hook
    plates = [("1 Test joint, all clip sizes", {"test": (solid(fixings.test_plate(WATER)), 1)}, (70, 80), start)]
    plates += [(f"{size + 1} Clips size {size}, if it fits best",
                {"clips": (solid(fixings.clip_plate(size)), 1)}, (70, 60), start)
               for size in range(1, len(fixings.SIZES) + 1)]
    plates.append((f"{len(plates) + 1} Landmarks", {n: (m, 3) for n, m in jewels.for_plate(gems)}, (90, 90), jewels.SETTINGS))
    for r, c, parts in tiles(slabs, full):
        shown += [(f"r{r}c{c}", tone, m.vertices, m.faces) for tone, m in parts.items()]
        quarters = {(0, 0): 0, (0, 1): 3, (1, 1): 2, (1, 0): 1}[r, c]     # rounded corner to the printer's no-go zone
        # The last towers standing would melt under a nozzle that never leaves, so every tile
        # comes with a post in the free corner of the bed that takes up the time.
        tip = parts["land"].bounds[1][2]
        for (tone, m), z0, z1 in zip(parts.items(), (0.0, SWAP), (SWAP, tip)):
            m.vertices = turn(m.vertices, quarters, (c * full, r * full))
            parts[tone] = trimesh.util.concatenate([m, solid([(p, z0, z1) for p in jewels.cooler(24.0, 2.5)])])
        plates.append((f"{len(plates) + 1} {('South', 'North')[r]}-{('west', 'east')[c]}",
                       {t: (m, i) for i, (t, m) in enumerate(parts.items(), 1)},
                       (3.0, 5.6),                         # clear of the X1C's priming lines along the front
                       {"infill_direction": 135 if quarters % 2 else 45},      # one grain across all four tiles
                       [(0, WATER, {"layer_height": 0.2}), (WATER, 40, FINE)]))
    write_project(path, plates, "x1c", [colors["sea"], colors["land"], colors["landmarks"]])
    return shown


def run(config_path):
    t0 = time.time()
    cfg = config.load(config_path)
    with ThreadPoolExecutor() as pool:                     # the layers download independently
        layers = [pool.submit(f, cfg) for f in (overture.fetch_water, overture.fetch_buildings, overture.fetch_parts,
                                                elevation.build_terrain, waves.seabed)]
        layers = [f.result() for f in layers]
    out, name, shown = Path(cfg.path.parent, cfg["output"]["dir"]), cfg["output"]["name"], {}
    for version in cfg["versions"]:
        print(f"\n{version.capitalize()}")
        shown[version] = save(cfg, *design(cfg, *layers, version), out / f"{name}_{version}.3mf")
    viewer.write(out / f"{name}.html", shown, cfg["colors"])
    print(f"\nDone in {time.time() - t0:.0f}s -> {out}")
