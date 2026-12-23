"""The three landmarks as separate gold parts ("jewels").

Each is modelled from its real plan (Overture building parts, metres relative to
a fixed lon/lat) and printed on its own plate, then set into the tile. That keeps
the gold out of the tiles, so a tile never swaps colours inside a layer.

Parts this small fail when members get thinner than a nozzle line or a layer has no
time to cool, so the shapes and the plate (see for_plate) are built around that.
Every generator returns a Jewel in *piece* millimetres. With `rich` they carry all the
detail a 0.4 mm nozzle can draw; without it they are calm and simple.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import trimesh
from shapely.affinity import affine_transform, scale as shp_scale
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

CLEARANCE = 0.20          # mm per side between a jewel and its pocket

# Where they stand (lat, lon), read off the mapped shells, pylons and tower.
OPERA_AT = (-33.857110, 151.214973)                                  # Concert Hall, foot of the main ridge
BRIDGE_AT = ((-33.854547, 151.209263), (-33.850025, 151.212078))     # centre of each pylon pair
TOWER_AT = (-33.870450, 151.208780)
FINE = 0.08               # layer height of the landmarks plate; its first layer is 0.2
SETTINGS = {              # and how it is printed: finer and much slower than the tiles
    "layer_height": FINE, "bottom_shell_layers": 7, "top_shell_layers": 9,
    "outer_wall_speed": "40,40", "inner_wall_speed": "50,50", "small_perimeter_speed": "25,25",
    "top_surface_speed": "40,40", "internal_solid_infill_speed": "60,60", "sparse_infill_speed": "60,60",
    "gap_infill_speed": "30,30", "overhang_1_4_speed": "40,40", "overhang_2_4_speed": "30,30",
    "overhang_3_4_speed": "10,10", "overhang_totally_speed": "10,10"}


@dataclass
class Jewel:
    name: str
    mesh: trimesh.Trimesh                         # where it stands in the piece
    pockets: list = field(default_factory=list)   # [(polygon, floor_z)] cut out of the tile
    clear: Polygon | None = None                  # no buildings in here
    land: Polygon | None = None                   # shoreline is widened to hold it
    adds: list = field(default_factory=list)      # [(polygon, bottom_z or None for the water, top_z)] built into the tile
    lying: trimesh.Trimesh | None = None          # the part as it is printed, if not upright


def _parts(g):
    return [p for p in getattr(g, "geoms", [g]) if not p.is_empty]


def _extrude(poly, z0, z1):
    m = trimesh.creation.extrude_polygon(poly, z1 - z0, engine="earcut")
    m.apply_translation([0, 0, z0])
    return m


def _frame(origin_xy, bearing_deg):
    """2D affine (shapely order) from local x-forward/y-left to east/north,
    where forward points along `bearing_deg` (clockwise from north)."""
    a = math.radians(90.0 - bearing_deg)
    c, s = math.cos(a), math.sin(a)
    return [c, -s, s, c, origin_xy[0], origin_xy[1]]


def _place(mesh, frame):
    a, b, d, e, x, y = frame
    m = mesh.copy()
    m.apply_transform(np.array([[a, b, 0, x], [d, e, 0, y], [0, 0, 1, 0], [0, 0, 0, 1.0]]))
    return m


# --------------------------------------------------------------------------- #
# Opera House
# --------------------------------------------------------------------------- #
SPHERE_R = 75.2           # m: every shell is cut from the same sphere (Utzon, 1961)

# Plan in metres, x forward along the hall axis: (pedestal x, half width,
# ridge peak x, peak height above podium, ridge foot x). Plan positions are the
# mapped shells; heights are proportioned from the 67 m main shell.
_HALLS = [
    # origin (east, north), bearing, shells facing the harbour, shell facing the city
    ((0.0, 0.0), 1.0,
     [(26, 25.0, 44, 54, 0), (47, 26.5, 62, 44, 24), (67, 24.5, 86, 29, 52)],
     (20, 15.5, 38, 33, -4)),
    ((41.0, 1.0), 25.2,
     [(21, 18.4, 35, 44, 0), (39, 20.0, 49, 36, 17), (53, 17.9, 68, 24, 40)],
     (16, 11.0, 27, 26, -3)),
    ((-25.0, -41.0), 11.5,
     [(5, 11.0, 15, 14, -2)],
     (9, 14.5, 28, 19, -2)),
]
_PODIUM = [(-48, -72), (35, -91), (40, -69), (50, -71), (84, 62), (70, 78),
           (48, 72), (34, 90), (-24, 92), (-30, 70)]


def _shell(xp, w, xt, h, xb, wall, recess, rib=0.0, bars=0.0, nu=14, nv=16):
    """One roof shell (metres): two mirrored spherical triangles whose ribs fan
    from the pedestal to the ridge, plus a core standing in for the glass wall,
    set back from the mouth so the lip throws a shadow. `rib` is how far the ribs
    stand proud, `bars` the thickness of the mullions in front of the glass."""
    P, T, B = np.array([xp, w, 0.0]), np.array([xt, 0.0, h]), np.array([xb, 0.0, 0.0])
    # sphere of radius R through pedestal, peak and ridge foot
    a, b = T - P, B - P
    n = np.cross(a, b)
    cc = P + (np.cross(n, a) * (b @ b) + np.cross(b, n) * (a @ a)) / (2 * (n @ n))
    n = n / np.linalg.norm(n)
    n = n if n[1] > 0 else -n
    C = cc - n * math.sqrt(SPHERE_R ** 2 - np.sum((cc - P) ** 2))

    t0, t1 = (math.atan2(q[2] - C[2], q[0] - C[0]) for q in (T, B))
    ang = np.linspace(t0, t1, nu + 1)
    v = np.linspace(0, 1, nv + 1)[None, :]
    dp = (P - C) / SPHERE_R

    def patch(r, proud=0.0):
        # ribs from the ridge (kept in the y=0 plane, so the halves meet cleanly) to the pedestal
        proud = proud * np.array([0, 0.6, 1, 0.6])[np.arange(nu + 1) % 4]      # and fade out where they meet there
        fade, r = proud[:, None, None] * np.maximum(0, 1 - 3 * (1 - v)[..., None]), r + proud
        rr = np.sqrt(r ** 2 - C[1] ** 2)
        dq = np.column_stack([rr * np.cos(ang), np.full(nu + 1, -C[1]), rr * np.sin(ang)]) / r[:, None]
        om = np.arccos(np.clip(dq @ dp, -1, 1))[:, None]
        d = (np.sin((1 - v) * om)[..., None] * dq[:, None, :]
             + np.sin(v * om)[..., None] * dp[None, None, :]) / np.sin(om)[..., None]
        return (C + (r[:, None, None] - fade) * d).reshape(-1, 3)

    outer, inner = patch(SPHERE_R, rib), patch(SPHERE_R - wall)
    N, idx = len(outer), np.arange((nu + 1) * (nv + 1)).reshape(nu + 1, nv + 1)
    q00, q10, q01, q11 = (s.ravel() for s in (idx[:-1, :-1], idx[1:, :-1], idx[:-1, 1:], idx[1:, 1:]))
    f = np.vstack([np.column_stack([q00, q10, q11]), np.column_stack([q00, q11, q01])])
    rim = np.concatenate([idx[:, 0], idx[-1, 1:], idx[::-1, -1][1:], idx[0, ::-1][1:-1]])
    rn = np.roll(rim, -1)
    faces = np.vstack([f, f[:, ::-1] + N, np.column_stack([rn, rim, rim + N]),
                       np.column_stack([rn, rim + N, rn + N])])
    half = trimesh.Trimesh(np.vstack([outer, inner]), faces, process=True)
    half.update_faces(half.nondegenerate_faces())
    half.remove_unreferenced_vertices()
    half.fix_normals()
    mirror = half.copy()
    mirror.apply_transform(np.diag([1.0, -1.0, 1.0, 1.0]))

    mid = patch(SPHERE_R - 0.5 * wall)
    pts = np.vstack([mid, mid * [1, -1, 1], [[xb, 0, 0]]])
    pts[:, 2] = np.maximum(pts[:, 2], 0.0)
    core = trimesh.convex.convex_hull(np.vstack([pts, pts * [1, 1, 0]]))
    lean = math.atan2(xt - xp, h)
    recess = min(recess, 0.5 * (xp - xb))

    def cut(solid, normal, at):                             # what is left of a convex solid is convex
        return trimesh.convex.convex_hull(trimesh.intersections.slice_mesh_plane(solid, normal, at, cap=False).vertices)

    glass = lambda deep: cut(core, [-math.cos(lean), 0, math.sin(lean)], [xp - deep, 0, 0])
    if not bars:
        return [half, mirror, glass(recess)]
    front, n = glass(0.45 * recess), int(0.75 * w / (2.1 * bars))
    mullions = [cut(cut(front, [0, 1, 0], [0, y - bars / 2, 0]), [0, -1, 0], [0, y + bars / 2, 0])
                for y in np.arange(-n, n + 1) * 2.1 * bars]
    return [half, mirror, glass(1.5 * recess), *mullions]


def opera_house(k, xy, z0, plate, rich, enlarge=2.0):
    """k = mm per metre; xy = piece position of the Concert Hall's ridge foot; plate = mm of
    podium that is level with the land around it."""
    s = k * enlarge
    wall, recess = 0.45 / s, 0.55 / s         # one nozzle line of shell, deep reveal
    step = 0.72 if rich else 0.6              # mm: height of the raised podium
    podium = Polygon(_PODIUM).buffer(-4, join_style=1).buffer(4, join_style=1)

    parts = []
    for (ox, oy), bearing, harbour, city in _HALLS:
        for shell, flip in [(q, 0.0) for q in harbour] + [(city, 180.0)]:
            fr = _frame((ox, oy), bearing + flip)
            finer = {"rib": 0.07 / s, "bars": 0.42 / s, "nu": 4 * round(shell[3] * s / 0.5) + 4} if rich else {}
            parts += [_place(m, fr) for m in _shell(*shell, wall, recess, **finer)]
    m = trimesh.util.concatenate(parts)
    m.apply_scale(s)
    m.apply_translation([0, 0, plate + step])

    out = shp_scale(podium, s, s, origin=(0, 0))
    raised = [(out.buffer(-0.45), plate - 0.1, plate + step)]
    if rich:                                  # grand stairs up from the city, a shadow line, and a terrace for the halls
        south, flights = out.bounds[1] + 0.45, 6
        upto = lambda g, y: g.intersection(box(-99, y, 99, 99))
        body = out.buffer(-0.45)
        stairs = [(upto(body, south + 0.42 * i), plate - 0.1, plate + step * (i + 1) / flights) for i in range(flights - 1)]
        top = upto(body, south + 0.42 * (flights - 1))
        raised = stairs + [(top, plate - 0.1, plate + 0.24), (top.buffer(-0.16), plate, plate + 0.48),
                           (top, plate + 0.48, plate + step)]
    m = trimesh.util.concatenate([_extrude(out, 0.0, plate), *(_extrude(*r) for r in raised), m])
    m.apply_translation([xy[0], xy[1], z0])
    foot = affine_transform(out, [1, 0, 0, 1, xy[0], xy[1]])
    return Jewel("opera_house", m, [(foot.buffer(CLEARANCE), z0)],
                 clear=foot.buffer(0.5), land=foot.buffer(1.1))


# --------------------------------------------------------------------------- #
# Harbour Bridge
# --------------------------------------------------------------------------- #
def harbour_bridge(k, south_xy, north_xy, ground, shore_z, deck_z, rich, z_exag=1.6):
    """Through-arch on its true axis between the four mapped pylons.

    Steel is gold, granite is white. Arch, hangers and deck are one part printed
    lying on its side: every member is then a line drawn on the bed, with nothing
    to bridge and nothing to support. The pylons, the abutments the deck ends rest
    on and the approach roads are built into the tile.

    south_xy / north_xy are the pylon-pair centres in piece mm, `ground(x, y)` the
    terrace height there, `deck_z` the road surface.
    """
    (ax, ay), (bx, by) = south_xy, north_xy
    D = math.hypot(bx - ax, by - ay)                      # pylon to pylon
    ux, uy = (bx - ax) / D, (by - ay) / D
    zk = k * z_exag
    w = 1.8                                               # the 49 m deck, to scale
    lane = w / 2 + CLEARANCE                              # half the gap between the pylons
    deck_b = deck_z - 0.8
    crown = shore_z + 134 * zk                            # 134 m arch crown
    face = D / 2 - 0.75                                   # inner face of the pylons
    end = D / 2 + 1.2                                     # the deck runs out onto the abutments

    # Side view (x along the bridge, z up): deck, hangers and an arch that deepens towards its feet.
    half = face - CLEARANCE
    x = np.linspace(-half, half, 81)
    q = np.abs(x) / half
    low = shore_z + 0.6 + (crown - (1.5 if rich else 1.0) - shore_z - 0.6) * (1 - q ** 2)
    high = np.maximum(crown - (crown - deck_z - 1.4) * q ** 2.2, low + (1.5 if rich else 0.9))
    deck = box(-end, deck_b, end, deck_z)
    hangers = unary_union([box(xh - 0.25, deck_z - 0.1, xh + 0.25, zl + 0.2)
                           for xh in np.linspace(-0.84 * half, 0.84 * half, 13)
                           if (zl := np.interp(xh, x, low)) > deck_z + 0.5])
    struts = np.linspace(-0.8 * half, 0.8 * half, 9)      # cross bracing between the two ribs
    # The truss is deep enough near its feet to be drawn open, with members one line wide.
    panels = []
    for a in np.arange(0.56 * half, half - 1.3, 1.45):
        t = np.linspace(a, a + 0.95, 6)
        lo, hi = np.interp(t, x, low) + 0.5, np.interp(t, x, high) - 0.95
        if (hi - lo).min() > 0.6:
            hole = Polygon(np.vstack([np.column_stack([t, hi]), np.column_stack([t, lo])[::-1]]))
            panels += [hole, shp_scale(hole, -1, 1, origin=(0, 0))]
    panels = unary_union(panels)
    if rich:                                              # an open truss: chords, posts and one diagonal per panel
        x = np.linspace(-half, half, 401)
        low, high = (np.interp(x, np.linspace(-half, half, 81), v) for v in (low, high))
        web, posts = 0.21, np.linspace(-half, half, 15)
        inner = Polygon(np.vstack([np.column_stack([x, high]), np.column_stack([x, low])[::-1]])).buffer(-0.45)
        bars = []
        for a, b in zip(posts, posts[1:]):
            out, into = (a, b) if a + b < 0 else (b, a)     # diagonals lean towards the crown, as on the real arch
            bars += [box(a - web, 0, a + web, 99)]
            if np.interp((a + b) / 2, x, high - low) > 2.1:
                bars.append(LineString([(out, np.interp(out, x, high)), (into, np.interp(into, x, low))]).buffer(web))
        panels = unary_union([p for p in _parts(inner.difference(unary_union(bars))) if not p.buffer(-0.2).is_empty])
        hangers = unary_union([box(xh - web, deck_z - 0.3, xh + web, zl + 0.2)
                               for xh in posts[1:-1] if (zl := np.interp(xh, x, low)) > deck_z + 0.5])

    def side(y):
        """Outline at height y off the bed. A groove along the crown parts the arch into two ribs."""
        if not rich:
            dip = max(0.0, 0.45 - abs(y - w / 2))         # 45 degrees, so it prints without sagging
            dip = np.where(np.min(np.abs(x[:, None] - struts), axis=1) < 0.35, 0.0, dip)
            road = deck
        else:
            dip = min(0.55, max(0.0, w - 0.4 - y)) if y > 0.4 else 0.0
            across = np.clip((y - 0.4) / (w - 0.8), 0, 1) * (posts[1] - posts[0])
            cross = np.concatenate([posts, posts + across, posts[1:] - across])      # posts and crossed braces
            dip = np.where(np.min(np.abs(x[:, None] - cross), axis=1) < 0.2, 0.0, dip)
            sunk = 0.0 if y < 0.28 or y > w - 0.28 or abs(y - w / 2) < 0.1 else 0.2  # parapets and a median
            road = box(-end, deck_b, end, deck_z - sunk)
        arch = Polygon(np.vstack([np.column_stack([x, high - dip]), np.column_stack([x, low])[::-1]])).difference(panels)
        return unary_union([road, arch] + ([hangers] if y < 0.55 * w else []))     # slim hangers let light through

    steps = [0.0, *np.arange(0.2, w + 1e-6, FINE)]
    lying = trimesh.util.concatenate([_extrude(p, a, b) for a, b in zip(steps, steps[1:])
                                      for p in _parts(side((a + b) / 2))])
    stand = lying.copy()                                  # from its side onto its feet
    stand.apply_transform(np.array([[1, 0, 0, 0], [0, 0, -1, w / 2], [0, 1, 0, 0], [0, 0, 0, 1.0]]))
    fr = _frame(((ax + bx) / 2, (ay + by) / 2), math.degrees(math.atan2(ux, uy)))

    adds, clear = [], [box(-end, -lane, end, lane)]
    for sx, px, py in ((-1, ax, ay), (1, bx, by)):
        for sy in (-1, 1):                                # four granite pylons in two steps
            c, tip = (sx * D / 2, sy * (lane + 0.55)), shore_z + 89 * zk
            block = lambda a, b: box(c[0] - a, c[1] - b, c[0] + a, c[1] + b)
            if rich:                                      # plinth, shaft, cornice and cap
                adds += [(block(0.75, 0.55), None, deck_z - 0.3), (block(0.7, 0.5), None, deck_z + 0.4),
                         (block(0.58, 0.43), None, tip), (block(0.68, 0.53), tip - 0.72, tip - 0.4)]
            else:
                adds += [(block(0.75, 0.55), None, deck_z + 0.4), (block(0.6, 0.45), None, tip)]
        a, b = sorted((sx * face, sx * (end + 0.4)))
        adds.append((box(a, -lane, b, lane), None, deck_b))     # abutment under each end of the deck
        inland = next((d for d in np.arange(2.0, 14.0, 0.1)
                       if ground(px + sx * ux * d, py + sx * uy * d) >= deck_z - 1e-6), 2.0) + 0.6
        a, b = sorted((sx * (end + CLEARANCE), sx * (D / 2 + inland)))
        adds.append((box(a, -lane, b, lane), None, deck_z))     # road, level until the terraces meet it
    clear = unary_union(clear + [p for p, *_ in adds]).buffer(0.5)
    rest = box(-end - CLEARANCE, -lane, end + CLEARANCE, lane)
    return Jewel("harbour_bridge", _place(stand, fr),
                 pockets=[(affine_transform(box(-face, -lane, face, lane), fr), shore_z),
                          (affine_transform(rest, fr), deck_b)],
                 clear=affine_transform(clear, fr), adds=[(affine_transform(p, fr), *z) for p, *z in adds], lying=lying)


# --------------------------------------------------------------------------- #
# Sydney Tower
# --------------------------------------------------------------------------- #
def sydney_tower(k, xy, z_ground, peg, rich, z_exag=1.6):
    """309 m tower turned as one solid of revolution on a peg. The shaft follows the
    waisted net of cables around the real one, which also makes it strong enough to handle."""
    H = 309 * k * z_exag
    prof = [(0.0, -peg), (1.1, -peg), (1.1, 0.02 * H), (0.95, 0.10 * H), (0.8, 0.40 * H), (0.95, 0.71 * H),
            (1.6, 0.80 * H), (1.6, 0.86 * H), (0.6, 0.90 * H), (0.45, H), (0.0, H)]
    if rich:                                              # ringed turret and a stepped spire
        z = np.arange(0.03, 0.70, 0.012)                    # rings close enough to carry the cables
        prof[2:5] = [(np.interp(t, (0.02, 0.10, 0.40, 0.71), (1.1, 0.95, 0.8, 0.95)), t * H) for t in (0.02, *z)]
        prof[len(z) + 3:] = [(r, t * H) for r, t in (
            (0.95, 0.715), (1.5, 0.775), (1.72, 0.78), (1.72, 0.80), (1.54, 0.802), (1.54, 0.816), (1.72, 0.82),
            (1.72, 0.84), (1.54, 0.842), (1.54, 0.856), (1.4, 0.858), (1.4, 0.872), (0.95, 0.878), (0.95, 0.893),
            (0.62, 0.90), (0.62, 0.935), (0.45, 0.945), (0.45, 1), (0.0, 1))]
    m = trimesh.creation.revolve(np.array(prof), sections=96 if rich else 48)
    if rich:                                              # the net of cables, crossing as it climbs the shaft
        up, a = m.vertices[:, 2] / H, np.arctan2(m.vertices[:, 1], m.vertices[:, 0])
        net = np.maximum(np.cos(6 * (a + 2.2 * up)), np.cos(6 * (a - 2.2 * up))) > 0.8
        m.vertices[:, :2] *= 1 + 0.17 * (net & (up > 0.025) & (up < 0.705))[:, None]
    m.apply_translation([xy[0], xy[1], z_ground])
    c = Point(xy)
    return Jewel("sydney_tower", m, [(c.buffer(1.1 + CLEARANCE), z_ground - peg)],
                 clear=c.buffer(1.8))


# --------------------------------------------------------------------------- #
# Print plate
# --------------------------------------------------------------------------- #
def cooler(x, y):
    """-> outlines of a throwaway post, 7 mm square: a tube within a tube, for the most wall per layer."""
    tube = lambda a: box(x + a, y + a, x + 7 - a, y + 7 - a).difference(
        box(x + a + 0.9, y + a + 0.9, x + 6.1 - a, y + 6.1 - a))
    return [tube(0.0), tube(1.8)]


def for_plate(gems, copies=3, gap=7.0):
    """-> [(name, mesh as printed)]. Three of each: small layers need company to cool, and
    small parts get lost. A post as tall as the tallest keeps the nozzle away from the tips."""
    out, y = [], 0.0
    for n in range(copies):
        x, deep = 0.0, 0.0
        for j in gems:
            m = (j.mesh if j.lying is None else j.lying).copy()
            lo, hi = m.bounds
            m.apply_translation([x - lo[0], y - lo[1], -lo[2]])
            x, deep = x + hi[0] - lo[0] + gap, max(deep, hi[1] - lo[1])
            out.append((f"{j.name}_{n + 1}", m))
        y += deep + gap
    tall = max(m.bounds[1][2] for _, m in out)
    out.append(("cooling_post", trimesh.util.concatenate([_extrude(p, 0.0, tall) for p in cooler(x, (y - gap) / 2 - 3.5)])))
    return out
