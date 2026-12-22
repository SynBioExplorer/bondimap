"""The three landmarks as separate metal-filament parts ("jewels").

Each is modelled from its real plan (Overture building parts, metres relative to
a fixed lon/lat) and printed on its own plate, then set into a pocket in the
tile. That keeps the accent filament out of the tiles, so a tile never swaps
colours inside a layer, and lets the small parts run at a finer layer height.

Every generator returns a Jewel in *piece* millimetres with its flat underside
on `z0`; `pockets` are (polygon, floor_z) recesses the tile must leave for it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import trimesh
from shapely.affinity import affine_transform, scale as shp_scale
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

CLEARANCE = 0.20          # mm per side between a jewel and its pocket

# Where they stand (lat, lon), read off the mapped shells, pylons and tower.
OPERA_AT = (-33.857110, 151.214973)                                  # Concert Hall, foot of the main ridge
BRIDGE_AT = ((-33.854547, 151.209263), (-33.850025, 151.212078))     # centre of each pylon pair
TOWER_AT = (-33.870450, 151.208780)
REACH = 5.6               # mm of golden approach span beyond each pylon pair


@dataclass
class Jewel:
    name: str
    mesh: trimesh.Trimesh
    pockets: list = field(default_factory=list)   # [(polygon, floor_z)]
    clear: Polygon | None = None                  # no buildings in here
    land: Polygon | None = None                   # shoreline is widened to hold it
    fills: list = field(default_factory=list)     # [(polygon, top_z)] ground raised to meet it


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


def _shell(xp, w, xt, h, xb, wall, recess, nu=14, nv=16):
    """One roof shell (metres): two mirrored spherical triangles whose ribs fan
    from the pedestal to the ridge, plus a core standing in for the glass wall,
    set back from the mouth so the lip throws a shadow."""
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

    def patch(r):
        # ribs from the ridge (kept in the y=0 plane, so the halves meet cleanly) to the pedestal
        rr = math.sqrt(r ** 2 - C[1] ** 2)
        dq = np.column_stack([rr * np.cos(ang), np.full(nu + 1, -C[1]), rr * np.sin(ang)]) / r
        om = np.arccos(np.clip(dq @ dp, -1, 1))[:, None]
        d = (np.sin((1 - v) * om)[..., None] * dq[:, None, :]
             + np.sin(v * om)[..., None] * dp[None, None, :]) / np.sin(om)[..., None]
        return (C + r * d).reshape(-1, 3)

    outer, inner = patch(SPHERE_R), patch(SPHERE_R - wall)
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
    core = trimesh.intersections.slice_mesh_plane(
        core, [-math.cos(lean), 0, math.sin(lean)], [xp - recess, 0, 0], cap=False)
    core = trimesh.convex.convex_hull(core.vertices)
    return [half, mirror, core]


def opera_house(k, xy, z0, enlarge=2.0):
    """k = mm per metre; xy = piece position of the Concert Hall's ridge foot."""
    s = k * enlarge
    wall, recess = 0.45 / s, 0.55 / s         # one nozzle line of shell, deep reveal
    plate, step = 0.6, 0.6                    # mm: flush plate, then the raised podium
    podium = Polygon(_PODIUM).buffer(-4, join_style=1).buffer(4, join_style=1)

    parts = []
    for (ox, oy), bearing, harbour, city in _HALLS:
        for shell, flip in [(q, 0.0) for q in harbour] + [(city, 180.0)]:
            fr = _frame((ox, oy), bearing + flip)
            parts += [_place(m, fr) for m in _shell(*shell, wall, recess)]
    m = trimesh.util.concatenate(parts)
    m.apply_scale(s)
    m.apply_translation([0, 0, plate + step])

    out = shp_scale(podium, s, s, origin=(0, 0))
    m = trimesh.util.concatenate([_extrude(out, 0.0, plate),
                                  _extrude(out.buffer(-0.45), plate - 0.1, plate + step), m])
    m.apply_translation([xy[0], xy[1], z0])
    foot = affine_transform(out, [1, 0, 0, 1, xy[0], xy[1]])
    return Jewel("opera_house", m, [(foot.buffer(CLEARANCE), z0)],
                 clear=foot.buffer(0.5), land=foot.buffer(1.1))


# --------------------------------------------------------------------------- #
# Harbour Bridge
# --------------------------------------------------------------------------- #
def harbour_bridge(k, south_xy, north_xy, ground, z0, shore_z, deck_z, z_exag=1.6):
    """Through-arch on its true axis between the four mapped pylons.

    south_xy / north_xy are the pylon-pair centres in piece mm, `ground(x, y)`
    the terrace height there. Everything stands on the pocket floor `z0` and the
    deck top is `deck_z`. The steel ends REACH mm inland; from there the tile
    carries the road on, level, until the terraces have climbed to meet it.
    """
    (ax, ay), (bx, by) = south_xy, north_xy
    D = math.hypot(bx - ax, by - ay)                      # pylon to pylon
    ux, uy = (bx - ax) / D, (by - ay) / D
    zk = k * z_exag
    deck_t = 0.8
    deck_b = deck_z - deck_t
    crown = shore_z + 134 * zk                            # 134 m arch crown
    pyl_h = shore_z + 89 * zk                             # 89 m pylons
    w = 2.2                                               # 49 m deck -> printable width
    rib = 0.6
    half = D / 2 - 0.55                                   # arch springs at the pylon face
    foot = shore_z + 0.6
    parts = []

    end = D / 2 + REACH
    fills = []
    for sx, x, y in ((-1, ax, ay), (1, bx, by)):
        d = next((d for d in np.arange(REACH, 14.0, 0.1)
                  if ground(x + sx * ux * d, y + sx * uy * d) >= deck_z - 1e-6), REACH)
        far = sx * (D / 2 + d + 0.6)
        fills.append(box(min(sx * end, far), -w / 2, max(sx * end, far), w / 2))

    # Arch: two flat ribs, upper chord flaring at the ends like the real truss.
    x = np.linspace(-half, half, 61)
    q = np.abs(x) / half
    low = foot + (crown - 1.0 - foot) * (1 - q ** 2)
    high = np.maximum(crown - (crown - deck_z - 1.4) * q ** 2.2, low + 0.9)
    side = Polygon(np.vstack([np.column_stack([x, high]), np.column_stack([x, low])[::-1]]))
    for y in (-(w - rib) / 2, (w - rib) / 2):
        m = trimesh.creation.extrude_polygon(side, rib, engine="earcut")
        m.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
        m.apply_translation([0, y + rib / 2, 0])
        parts.append(m)
    for xb in np.linspace(-0.5 * half, 0.5 * half, 5):    # lateral bracing over the deck
        zt = np.interp(xb, x, high)
        parts.append(_extrude(box(xb - 0.3, -w / 2 + 0.1, xb + 0.3, w / 2 - 0.1), zt - 0.7, zt - 0.1))

    # Hangers: slats rather than posts, because a post this small never gets drawn.
    # They also carry the arch while it prints.
    for xh in np.linspace(-0.78 * half, 0.78 * half, 9):
        zl = np.interp(xh, x, low)
        if zl > deck_z + 0.3:
            for y in (-(w - rib) / 2, (w - rib) / 2):
                parts.append(_extrude(box(xh - 0.45, y - rib / 2, xh + 0.45, y + rib / 2),
                                      deck_b + 0.1, zl + 0.3))

    parts.append(_extrude(box(-end, -w / 2, end, w / 2), deck_b, deck_z))

    # Four granite pylons, tapering in two steps, tied under the deck.
    feet = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            c = (sx * D / 2, sy * (w / 2 + 0.45))
            base = box(c[0] - 0.75, c[1] - 0.55, c[0] + 0.75, c[1] + 0.55)
            cap = box(c[0] - 0.6, c[1] - 0.43, c[0] + 0.6, c[1] + 0.43)
            parts += [_extrude(base, z0, deck_z + 0.3), _extrude(cap, deck_b, pyl_h)]
            feet.append(base)
        tie = box(sx * D / 2 - 0.6, -w / 2 - 0.2, sx * D / 2 + 0.6, w / 2 + 0.2)
        e = sx * (end - 0.6)
        pier = box(e - 0.6, -w / 2, e + 0.6, w / 2)
        for f in (tie, pier):
            parts.append(_extrude(f, z0, deck_b + 0.1))
            feet.append(f)

    fr = _frame(((ax + bx) / 2, (ay + by) / 2), math.degrees(math.atan2(ux, uy)))
    m = _place(trimesh.util.concatenate(parts), fr)
    holes = unary_union([f.buffer(CLEARANCE, join_style=2) for f in feet])
    span = box(-D / 2, -w / 2, D / 2, w / 2).buffer(0.3, join_style=2)
    deck = box(-end, -w / 2, end, w / 2).buffer(CLEARANCE, join_style=2)
    pockets = [(affine_transform(g, fr), z) for g, z in
               ((holes, z0), (span, shore_z), (deck, deck_b))]
    return Jewel("harbour_bridge", m, pockets,
                 clear=affine_transform(unary_union([holes, span, deck, *fills]).buffer(0.5), fr),
                 fills=[(affine_transform(f, fr), deck_z) for f in fills])


# --------------------------------------------------------------------------- #
# Sydney Tower
# --------------------------------------------------------------------------- #
def sydney_tower(k, xy, z_ground, z_exag=1.6, peg=1.8):
    """309 m tower turned as one solid of revolution on a peg."""
    H = 309 * k * z_exag
    prof = [(0.0, -peg), (1.1, -peg), (1.1, 0.05 * H), (0.7, 0.08 * H), (0.7, 0.71 * H),
            (1.6, 0.80 * H), (1.6, 0.86 * H), (0.55, 0.90 * H), (0.42, H), (0.0, H)]
    m = trimesh.creation.revolve(np.array(prof), sections=48)
    m.apply_translation([xy[0], xy[1], z_ground])
    c = Point(xy)
    return Jewel("sydney_tower", m, [(c.buffer(1.1 + CLEARANCE), z_ground - peg)],
                 clear=c.buffer(1.7))


def for_plate(gems, gap=6.0):
    """-> [(name, mesh standing on z=0)], side by side for their own print plate."""
    out, x = [], 0.0
    for j in gems:
        lo, hi = j.mesh.bounds
        m = j.mesh.copy()
        m.apply_translation([x - lo[0], -(lo[1] + hi[1]) / 2, -lo[2]])
        x += hi[0] - lo[0] + gap
        out.append((j.name, m))
    return out
