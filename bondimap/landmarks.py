"""Procedural, print-ready stylized landmark models, placed by lat/lon.

Auto-download of real STLs is blocked (every host gates it behind a login), and
at map scale a high-poly replica's detail is sub-nozzle anyway, so these are
clean parametric icons sized to be recognisable on the finished piece. Each is
built centred on the origin, long axis +X, Z up, resting on z=0, then scaled and
placed at the landmark's real coordinates.
"""

from __future__ import annotations

import math

import numpy as np
import trimesh
from shapely.geometry import Polygon

T = trimesh.transformations


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _bezier(p0, p1, p2, n):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2 = map(np.asarray, (p0, p1, p2))
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2


def _tube(p0, p1, r):
    return trimesh.creation.cylinder(radius=r, segment=[p0, p1], sections=10)


# --------------------------------------------------------------------------- #
# Opera House: a podium under clusters of curved "sail" shells
# --------------------------------------------------------------------------- #
def _sail(height, radius):
    """A curved shell: the front half of a tall cone (flat back at y=0, curved
    bulge toward +y, pointed top). Reads as a billowing Opera House sail; rows
    of them overlap into the iconic shells."""
    c = trimesh.creation.cone(radius=radius, height=height, sections=28)
    c = trimesh.intersections.slice_mesh_plane(
        c, plane_normal=[0, 1, 0], plane_origin=[0, 0, 0], cap=True)
    c.apply_scale([0.78, 1.0, 1.0])   # narrow it a touch -> less conical, more sail
    return c


def opera_house(size_mm):
    s = size_mm                       # building length (x)
    parts = []

    podium = trimesh.creation.box(extents=[0.95 * s, 0.50 * s, 0.08 * s])
    podium.apply_translation([0, 0, 0.04 * s])
    parts.append(podium)

    top = 0.08 * s
    # Curved shells with their flat backs at y=0 bulging toward +y, set in a row
    # along x and overlapping. Each cluster rises then falls (like the real
    # vaults); a slight backward lean tips the points over the shells behind.
    clusters = [(-0.34 * s, [0.30, 0.46, 0.38, 0.24]),   # main vault
                (0.04 * s, [0.26, 0.40, 0.32, 0.20])]     # second vault
    for cx, heights in clusters:
        x = cx
        for h in heights:
            sail = _sail(h * s, 0.20 * s)
            sail.apply_transform(T.rotation_matrix(math.radians(-8), [1, 0, 0]))  # lean back
            sail.apply_translation([x, -0.04 * s, top])
            parts.append(sail)
            x += 0.13 * s
    # small restaurant shell set apart
    sm = _sail(0.16 * s, 0.15 * s)
    sm.apply_transform(T.rotation_matrix(math.radians(-8), [1, 0, 0]))
    sm.apply_translation([0.44 * s, -0.10 * s, top])
    parts.append(sm)

    house = trimesh.util.concatenate(parts)
    house.apply_translation([0, 0, -house.bounds[0][2]])   # rest on z=0
    return house


# --------------------------------------------------------------------------- #
# Harbour Bridge: true-proportioned steel through-arch + deck + pylons
# --------------------------------------------------------------------------- #
def harbour_bridge(length_mm, z_exag=1.6):
    """True Harbour Bridge proportions (1149 m long, 503 m arch, 49 m deck
    width, 134 m arch top), vertically exaggerated by z_exag to match the
    building height scale. The arch is a pair of vertical ribbons (the truss
    silhouette) rather than tubes - identical from viewing distance and far
    more printable at a 0.4 mm nozzle.
    """
    L = length_mm
    half_span = 0.219 * L                    # 503 m arch
    deck_z = 0.0426 * L * z_exag             # deck 49 m above water
    arch_top = 0.117 * L * z_exag            # arch crown 134 m
    w = max(0.0426 * L, 2.2)                 # deck width 49 m, printable floor
    rib_t = 0.55                             # arch ribbon thickness (1+ wall)
    parts = []

    def arch_z(x):
        return deck_z * 0.5 + (arch_top - deck_z * 0.5) * (1.0 - (x / half_span) ** 2)

    def rib_depth(x):
        # the truss is deepest at the springings, slimmest over the crown
        return max(0.8, 0.055 * L * z_exag * (0.35 + 0.65 * (x / half_span) ** 2))

    # arch ribbons (extruded XZ polygons at each deck edge)
    xs = np.linspace(-half_span, half_span, 40)
    top = [(float(x), arch_z(x)) for x in xs]
    bot = [(float(x), max(arch_z(x) - rib_depth(x), 0.15 * deck_z)) for x in xs[::-1]]
    ribbon2d = Polygon(top + bot)
    for side in (-(w - rib_t) / 2.0, (w - rib_t) / 2.0):
        rib = trimesh.creation.extrude_polygon(ribbon2d, height=rib_t)
        # extrude is in XY, +Z; stand it up (XY->XZ) and move to the deck edge
        rib.apply_transform(T.rotation_matrix(math.pi / 2, [1, 0, 0]))
        rib.apply_translation([0, side + rib_t / 2.0, 0])
        parts.append(rib)

    # top cross-braces
    for x in np.linspace(-0.6 * half_span, 0.6 * half_span, 5):
        b = trimesh.creation.box(extents=[0.8, w, 0.5])
        b.apply_translation([float(x), 0, arch_z(x) - 0.2])
        parts.append(b)

    # deck: full length, resting a hair below deck_z
    deck = trimesh.creation.box(extents=[L, w, max(0.06 * deck_z * 6, 0.9)])
    deck.apply_translation([0, 0, deck_z])
    parts.append(deck)

    # hangers between deck and arch underside
    for x in np.linspace(-0.85 * half_span, 0.85 * half_span, 13):
        top_z = arch_z(float(x)) - rib_depth(float(x))
        if top_z > deck_z + 0.4:
            for side in (-(w - 0.6) / 2.0, (w - 0.6) / 2.0):
                h = trimesh.creation.box(extents=[0.45, 0.45, top_z - deck_z])
                h.apply_translation([float(x), side, (top_z + deck_z) / 2.0])
                parts.append(h)

    # Piers and pylons extend below z=0 (the water surface the bridge is
    # placed at) so they anchor into the terrain/water slabs on any shore
    # profile instead of hovering above a low foreshore.
    sink = 2.6

    # granite pylons (one block per end, just outside the arch span)
    pyl_top = 0.0774 * L * z_exag + deck_z * 0.5   # 89 m pylons straddling the deck
    for sx in (-1, 1):
        p = trimesh.creation.box(extents=[0.035 * L, w * 1.35, pyl_top + sink])
        p.apply_translation([sx * (half_span + 0.028 * L), 0, (pyl_top - sink) / 2.0])
        parts.append(p)

    # approach-span piers so the deck ends anchor into the shore
    for sx in (-1, 1):
        for fx in (0.33, 0.66, 0.98):
            x = sx * (half_span + fx * (L / 2.0 - half_span))
            p = trimesh.creation.box(extents=[0.02 * L, w * 0.85, deck_z + sink])
            p.apply_translation([float(x), 0, (deck_z - sink) / 2.0])
            parts.append(p)

    # NOTE: no rest-on-z=0 normalisation - z=0 is the water surface by design;
    # everything below it is the anchorage.
    return trimesh.util.concatenate(parts)


# --------------------------------------------------------------------------- #
# Sydney Tower: podium, shaft, turret (bowl + drum + roof) and spire
# --------------------------------------------------------------------------- #
def sydney_tower(height_mm):
    """size_mm is interpreted as total height (the tower is all about height;
    Overture has no height for its shaft, so the icon is placed procedurally)."""
    H = height_mm
    parts = []

    def _cyl(r, z0, z1, sections=24):
        c = trimesh.creation.cylinder(radius=r, height=z1 - z0, sections=sections)
        c.apply_translation([0, 0, (z0 + z1) / 2.0])
        return c

    podium = trimesh.creation.box(extents=[0.22 * H, 0.22 * H, 0.08 * H])
    podium.apply_translation([0, 0, 0.04 * H])
    parts.append(podium)

    parts.append(_cyl(max(0.05 * H, 0.7), 0.05 * H, 0.68 * H))     # shaft

    bowl = trimesh.creation.cone(radius=0.15 * H, height=0.14 * H, sections=28)
    bowl.apply_transform(T.rotation_matrix(math.pi, [1, 0, 0]))     # apex down
    bowl.apply_translation([0, 0, 0.76 * H])                        # 0.62-0.76 H
    parts.append(bowl)
    parts.append(_cyl(0.15 * H, 0.76 * H, 0.84 * H, sections=28))   # drum

    roof = trimesh.creation.cone(radius=0.15 * H, height=0.09 * H, sections=28)
    roof.apply_translation([0, 0, 0.84 * H])
    parts.append(roof)

    spire = trimesh.creation.cone(radius=max(0.02 * H, 0.25), height=0.16 * H,
                                  sections=12)
    spire.apply_translation([0, 0, 0.86 * H])                       # to ~1.02 H
    parts.append(spire)

    tower = trimesh.util.concatenate(parts)
    tower.apply_translation([0, 0, -tower.bounds[0][2]])            # rest on z=0
    return tower


_GENERATORS = {"opera_house": opera_house, "harbour_bridge": harbour_bridge,
               "sydney_tower": sydney_tower}


# --------------------------------------------------------------------------- #
# placement
# --------------------------------------------------------------------------- #
def _from_file(path, size_mm, up="z"):
    """Load an STL/3MF, orient Z-up, scale to size_mm (max horizontal extent),
    centre on XY and rest the base on z=0."""
    o = trimesh.load(str(path), process=False)
    m = o.to_geometry() if isinstance(o, trimesh.Scene) else o
    m = m.copy()
    if up == "y":
        m.apply_transform(T.rotation_matrix(math.pi / 2, [1, 0, 0]))
    elif up == "x":
        m.apply_transform(T.rotation_matrix(-math.pi / 2, [0, 1, 0]))
    # standardise so the longer horizontal axis is +X (matches placement/endpoints)
    if m.extents[1] > m.extents[0]:
        m.apply_transform(T.rotation_matrix(math.pi / 2, [0, 0, 1]))
    horiz = max(m.extents[0], m.extents[1])
    if horiz > 0:
        m.apply_scale(size_mm / horiz)
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0, -lo[2]])
    return m


def _model_xy(cfg, lon, lat):
    ux, uy = cfg.to_utm.transform(lon, lat)
    mx, my = cfg.utm_to_model(ux, uy)
    return float(mx), float(my)


def build_landmarks(cfg, sampler, color):
    lcfg = cfg.raw.get("landmarks", {})
    if not lcfg.get("enabled"):
        return None
    water_level = float(cfg["features"]["water"]["level_mm"])

    meshes = []
    for item in lcfg.get("items", []):
        kind = item["type"]
        if kind == "file":
            mesh = _from_file(cfg.path.parent / item["file"],
                              float(item["size_mm"]), item.get("up", "z"))
        elif kind in _GENERATORS:
            mesh = _GENERATORS[kind](float(item["size_mm"]))
        else:
            print(f"Landmark  : unknown type '{kind}', skipped")
            continue

        if "end_a" in item and "end_b" in item:           # span between two points
            ax, ay = _model_xy(cfg, item["end_a"][1], item["end_a"][0])
            bx, by = _model_xy(cfg, item["end_b"][1], item["end_b"][0])
            mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
            angle = math.atan2(by - ay, bx - ax) + math.radians(float(item.get("rotation_deg", 0.0)))
            base_z = float(item.get("base_z_mm", water_level))
        else:                                              # point landmark
            mx, my = _model_xy(cfg, item["lon"], item["lat"])
            angle = math.radians(float(item.get("rotation_deg", 0.0)))
            ground = float(sampler(mx, my)[0])
            base_z = float(item.get("base_z_mm", ground)) - 0.4   # sink to fuse

        mesh.apply_transform(T.rotation_matrix(angle, [0, 0, 1]))
        mesh.apply_translation([mx, my, base_z])
        meshes.append(mesh)
        print(f"Landmark  : {kind} at model ({mx:.0f}, {my:.0f}) mm, base z={base_z:.1f}")

    if not meshes:
        return None
    out = trimesh.util.concatenate(meshes)
    out.visual.face_colors = color
    return out
