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
# Opera House: ridged spherical-section shells on a podium
# --------------------------------------------------------------------------- #
def _vesica(e=0.74, n_y=25, n_a=36):
    """Watertight intersection-of-two-spheres solid (unit R), built directly.

    Spheres centred (0, -e, 0) and (0, +e, 0): the surfaces meet in a sharp
    circle in the xz-plane - exactly the crested ridge of an Opera House
    shell (Utzon's spherical scheme), with billowing flanks either side.
    """
    ys, rings = [], []
    ymax = 1.0 - e
    for t in np.linspace(-1.0, 1.0, 2 * n_y + 1):
        y = t * ymax
        r = math.sqrt(max(1.0 - (abs(y) + e) ** 2, 0.0))
        ys.append(y)
        rings.append(r)
    ang = np.linspace(0, 2 * math.pi, n_a, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)

    verts = [np.array([0.0, ys[0], 0.0])]
    for y, r in zip(ys[1:-1], rings[1:-1]):
        verts.extend(np.column_stack([r * ca, np.full(n_a, y), r * sa]))
    verts.append(np.array([0.0, ys[-1], 0.0]))
    verts = np.vstack(verts)

    faces = []
    for k in range(n_a):                      # south fan
        faces.append([0, 1 + k, 1 + (k + 1) % n_a])
    n_rings = len(ys) - 2
    for i in range(n_rings - 1):              # ring bands
        a0 = 1 + i * n_a
        b0 = a0 + n_a
        for k in range(n_a):
            k1 = (k + 1) % n_a
            faces.append([a0 + k, b0 + k, b0 + k1])
            faces.append([a0 + k, b0 + k1, a0 + k1])
    top = len(verts) - 1                      # north fan
    a0 = 1 + (n_rings - 1) * n_a
    for k in range(n_a):
        faces.append([top, a0 + (k + 1) % n_a, a0 + k])
    return trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)


def _shell(length, height, width, lean_deg=27.0, mouth_tilt_deg=30.0, flip=False):
    """One shell: vesica solid scaled to size, crest leaning toward +x, cut
    with a flat leaning mouth face at +x and a flat base at z=0."""
    e = 0.74
    m = _vesica(e)
    rho = math.sqrt(1.0 - e ** 2)             # crease-circle radius of _vesica
    m.apply_scale([length / (2 * rho), width / (2 * (1 - e)), height / rho])
    m.apply_transform(T.rotation_matrix(math.radians(-lean_deg), [0, 1, 0]))

    a = math.radians(mouth_tilt_deg)
    xf = 0.11 * length                        # mouth plane offset from centre
    m = trimesh.intersections.slice_mesh_plane(
        m, plane_normal=[-math.cos(a), 0.0, math.sin(a)],
        plane_origin=[xf, 0.0, 0.0], cap=True)
    m = trimesh.intersections.slice_mesh_plane(
        m, plane_normal=[0.0, 0.0, 1.0], plane_origin=[0.0, 0.0, 0.0], cap=True)
    if flip:
        m.apply_transform(T.rotation_matrix(math.pi, [0, 0, 1]))
    return m


def opera_house(size_mm):
    """Nested ridged shells in two rows over a stepped podium; long axis +X,
    shell mouths opening toward +x (the harbour end of Bennelong Point)."""
    s = size_mm
    parts = []

    podium = trimesh.creation.box(extents=[1.00 * s, 0.52 * s, 0.030 * s])
    podium.apply_translation([0, 0, 0.015 * s])
    step = trimesh.creation.box(extents=[0.90 * s, 0.44 * s, 0.030 * s])
    step.apply_translation([-0.02 * s, 0, 0.045 * s])
    parts += [podium, step]
    top = 0.06 * s

    def put(shell, x, y):
        shell.apply_translation([x, y, top])
        parts.append(shell)

    # Concert-hall row (bigger) and opera-theatre row, mouths cresting toward
    # +x, each row closed by a small counter-facing shell.
    for y, f in ((+0.115 * s, 1.00), (-0.135 * s, 0.80)):
        h1, h2, h3 = 0.150 * s * f, 0.235 * s * f, 0.330 * s * f
        put(_shell(1.05 * h1, h1, 0.68 * h1), -0.295 * s, y)
        put(_shell(1.05 * h2, h2, 0.68 * h2), -0.150 * s, y)
        put(_shell(1.10 * h3, h3, 0.64 * h3), +0.050 * s, y)
        h4 = 0.15 * s * f
        put(_shell(1.0 * h4, h4, 0.75 * h4, flip=True), +0.215 * s, y)

    # Bennelong restaurant: one small shell off the south-west corner.
    hr = 0.10 * s
    put(_shell(1.05 * hr, hr, 0.75 * hr), -0.42 * s, -0.16 * s)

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


def _fit_span_to_shore(ax, ay, bx, by, water_polys, search_mm=4.0):
    """Fit a crossing as the narrowest passage between the two shores.

    The endpoints only say *which* shore each abutment is near; the crossing
    itself is measured from the data: take the water boundary within
    search_mm of each endpoint (the two local shore arcs) and find the
    shortest line between them. That is where and how a bridge crosses -
    perpendicular over the narrows - immune to endpoints that sit a few
    dozen metres off in the water. Returns (centre_x, centre_y, gap_mm,
    bearing_rad) or None.
    """
    import shapely
    from shapely.geometry import Point
    from shapely.ops import unary_union

    d = math.hypot(bx - ax, by - ay)
    if d <= 0 or not water_polys:
        return None
    ux, uy = (bx - ax) / d, (by - ay) / d         # fixed crossing bearing
    mid = Point((ax + bx) / 2.0, (ay + by) / 2.0)
    near = [p for p in water_polys if p.distance(mid) < 2.0 * d]
    if not near:
        return None
    boundary = unary_union(near).boundary
    arc_a = boundary.intersection(Point(ax, ay).buffer(search_mm))
    arc_b = boundary.intersection(Point(bx, by).buffer(search_mm))
    if arc_a.is_empty or arc_b.is_empty:
        return None

    def _pts(geom):
        geoms = getattr(geom, "geoms", [geom])
        out = []
        for g in geoms:
            if g.length > 0:
                g = shapely.segmentize(g, max_segment_length=0.15)
                out.extend(g.coords)
        return np.asarray(out) if out else None

    A, B = _pts(arc_a), _pts(arc_b)
    if A is None or B is None:
        return None
    # along-bearing (t) and lateral (o) coordinates of each shore sample;
    # the crossing = the closest a/b pair that lies on one bearing line
    ta, oa = A @ (ux, uy), A @ (-uy, ux)
    tb, ob = B @ (ux, uy), B @ (-uy, ux)
    gaps = tb[:, None] - ta[None, :]
    valid = (np.abs(ob[:, None] - oa[None, :]) < 1.0) & (gaps > 0)
    if not valid.any():
        return None
    gaps = np.where(valid, gaps, np.inf)
    j, i = np.unravel_index(np.argmin(gaps), gaps.shape)
    gap = float(gaps[j, i])
    if not (0.25 * d <= gap <= 1.6 * d):          # arcs on one shore / wrong bay
        return None
    tc = (ta[i] + tb[j]) / 2.0
    o = (oa[i] + ob[j]) / 2.0
    return (tc * ux - o * uy, tc * uy + o * ux, gap, math.atan2(uy, ux))


def clear_zones(cfg):
    """(x, y, radius) discs where building footprints make way for a landmark
    (items opting in via clear_buildings, e.g. the Opera House, whose Overture
    extrusion would clash with the procedural shells)."""
    lcfg = cfg.raw.get("landmarks", {})
    if not lcfg.get("enabled"):
        return []
    zones = []
    for item in lcfg.get("items", []):
        if item.get("clear_buildings") and "lat" in item:
            mx, my = _model_xy(cfg, item["lon"], item["lat"])
            r = float(item.get("clear_radius_mm", 0.45 * float(item["size_mm"])))
            zones.append((mx, my, r))
    return zones


def build_landmarks(cfg, sampler, color, water_polys=None):
    lcfg = cfg.raw.get("landmarks", {})
    if not lcfg.get("enabled"):
        return None
    water_level = float(cfg["features"]["water"]["level_mm"])

    meshes = []
    for item in lcfg.get("items", []):
        kind = item["type"]
        size = float(item["size_mm"])

        # --- placement first: spans may re-fit their size to the shoreline ---
        if "end_a" in item and "end_b" in item:           # span between two points
            ax, ay = _model_xy(cfg, item["end_a"][1], item["end_a"][0])
            bx, by = _model_xy(cfg, item["end_b"][1], item["end_b"][0])
            mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
            angle = math.atan2(by - ay, bx - ax) + math.radians(float(item.get("rotation_deg", 0.0)))
            base_z = float(item.get("base_z_mm", water_level))
            if item.get("snap_to_shore", True):
                fit = _fit_span_to_shore(ax, ay, bx, by, water_polys)
                if fit:
                    mx, my, gap, bearing = fit
                    angle = bearing + math.radians(float(item.get("rotation_deg", 0.0)))
                    if kind == "harbour_bridge":
                        # pylon centres sit at +-0.247 L; land them 0.6 mm past
                        # the waterline so the bridge connects, not hovers
                        size = (gap + 1.2) / 0.494
                    else:
                        size = 2.3 * gap   # real bridge: total/arch ~ 2.3
                    print(f"Landmark  : {kind} snapped to shore, water gap "
                          f"{gap:.1f} mm, bearing {math.degrees(bearing):.1f} deg "
                          f"-> length {size:.1f} mm")
        else:                                              # point landmark
            mx, my = _model_xy(cfg, item["lon"], item["lat"])
            angle = math.radians(float(item.get("rotation_deg", 0.0)))
            ground = float(sampler(mx, my)[0])
            base_z = float(item.get("base_z_mm", ground)) - 0.4   # sink to fuse

        # --- build the mesh at its final size ---
        if kind == "file":
            mesh = _from_file(cfg.path.parent / item["file"], size, item.get("up", "z"))
        elif kind in _GENERATORS:
            mesh = _GENERATORS[kind](size)
        else:
            print(f"Landmark  : unknown type '{kind}', skipped")
            continue

        mesh.apply_transform(T.rotation_matrix(angle, [0, 0, 1]))
        mesh.apply_translation([mx, my, base_z])
        meshes.append(mesh)
        print(f"Landmark  : {kind} at model ({mx:.0f}, {my:.0f}) mm, base z={base_z:.1f}")

    if not meshes:
        return None
    out = trimesh.util.concatenate(meshes)
    out.visual.face_colors = color
    return out
