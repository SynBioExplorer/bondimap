"""Life in the black water, seen from straight above like in drone footage off Bondi.

A humpback and her calf head north, dolphins play off Manly and at the Heads. A great
white has come up under a surfer off Bondi. All are far larger than life, as on old
charts. What is above the water is white: of the shark that is its fin and its head, which
it has thrown back to bite, so that from above you look past the snout into the open mouth.

They come in two styles: `stacked`, built up in even steps like the land, and `sculpted`,
rounded bodies that use every print layer. Whales and dolphins are white all over, their
mouths and blowholes just creases; only the surfer has lines cut through to the black.
"""

from __future__ import annotations

import math
from itertools import count

import contourpy
import numpy as np
import shapely
from scipy.interpolate import splev, splprep
from scipy import sparse
from scipy.sparse.linalg import spsolve
from shapely import transform
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from .build import _poly_parts
from .waves import filled

# Right half of each outline, nose to tail: (half width, distance from the tail), in body lengths.
_WHALE = [(0, 1.0), (.045, .985), (.078, .93), (.098, .85), (.108, .76), (.112, .70), (.175, .655), (.265, .555),
          (.335, .42), (.29, .435), (.21, .53), (.135, .595), (.118, .56), (.118, .47), (.105, .36), (.08, .25),
          (.05, .15), (.034, .10), (.07, .085), (.14, .055), (.20, -.005), (.15, .012), (.08, .022), (.03, .022), (0, .045)]
_DOLPHIN = [(0, 1.0), (.026, .985), (.034, .93), (.066, .88), (.092, .80), (.104, .71), (.106, .66), (.165, .60),
            (.215, .49), (.165, .515), (.108, .57), (.104, .48), (.09, .36), (.068, .24), (.045, .14), (.036, .095),
            (.07, .08), (.13, .045), (.17, -.01), (.12, .005), (.05, .022), (0, .04)]
_SHARK = [(0, 1.0), (.018, .99), (.043, .955), (.066, .90), (.083, .83), (.094, .76), (.101, .69), (.155, .64), (.225, .57),
          (.285, .487), (.302, .45), (.262, .472), (.205, .512), (.15, .55), (.108, .572), (.104, .50), (.094, .41),
          (.082, .33), (.112, .287), (.124, .26), (.10, .262), (.069, .275), (.054, .20), (.040, .13), (.029, .075),
          (.034, .052), (.024, .01), (.02, -.03), (.012, -.075), (0, -.09)]

# Where they are: (length in mm, piece x, piece y, heading in degrees clockwise from north, curl in degrees)
WHALES = [(44.0, 450.0, 306.0, 6.0, 24.0), (20.0, 474.0, 287.0, 12.0, -24.0)]
DOLPHINS = [(13.5, 463.0, 437.0, 205.0, 34.0), (14.0, 473.0, 424.0, 212.0, -20.0), (12.5, 457.0, 419.0, 198.0, 26.0),
            (13.0, 339.0, 300.0, 318.0, 30.0), (12.5, 330.0, 290.0, 306.0, -28.0)]
SHARK = (48.0, 437.0, 188.0, 347.0, 20.0)


def _place(points, length, x, y, heading, curl):
    """Points given in body lengths (right of the spine, forward from the tail) -> piece mm, the spine curled."""
    p = np.asarray(points, float)
    s = np.linspace(-0.2, 1.5, 600)                          # along the spine: angle, then position
    a = math.radians(heading) + math.radians(curl) * (np.clip(s, 0, 1) - 0.5)
    sx, sy = (np.cumsum(f(a)) * (s[1] - s[0]) for f in (np.sin, np.cos))
    t, cx, cy = (np.interp(p[:, 1], s, v) for v in (a, sx, sy))
    mid = np.interp(0.5, s, sx), np.interp(0.5, s, sy)
    return np.column_stack([cx + p[:, 0] * np.cos(t) - mid[0], cy - p[:, 0] * np.sin(t) - mid[1]]) * length + (x, y)


def _outline(half):
    """The whole mirrored outline as a smooth ring, in body lengths."""
    ring = np.array(half + [(-a, b) for a, b in half[-2:0:-1]])
    spline = splprep(np.vstack([ring, ring[:1]]).T, s=0, per=True, k=3)[0]
    return np.column_stack(splev(np.linspace(0, 1, 400, endpoint=False), spline))


def _animal(half, *where):
    """The outline in place, with no fin thinner than the nozzle can draw."""
    return Polygon(_place(_outline(half), *where)).buffer(0).buffer(0.12)


def _surfer():
    """The unlucky one, in mm from the middle of the shark's mouth: (arms and body; his head; his board, bitten)."""
    limbs = [([(0, 4.4), (-2.7, 6.7)], .5), ([(0, 4.4), (2.6, 7.0)], .5), ([(0, -.6), (0, 4.6)], .95)]
    body = unary_union([LineString(line).buffer(r) for line, r in limbs])
    board = Polygon([(0, 4.8), (.75, 3.4), (1.2, 1.4), (1.25, -.6), (1.0, -2.9), (.5, -3.9), (-.5, -3.9), (-1.0, -2.9),
                     (-1.25, -.6), (-1.2, 1.4), (-.75, 3.4)]).buffer(.15).difference(Point(1.7, .3).buffer(1.35))
    turn = math.radians(-38)
    board = transform(board, lambda p: p @ [[math.cos(turn), math.sin(turn)], [-math.sin(turn), math.cos(turn)]] + (8.8, 2.4))
    return body, Point(0, 6.4).buffer(1.15), board


MOUTH = .905              # middle of the shark's open mouth, in body lengths from the tail
# Right half of its raised head, from the chin back over the jaw and along the neck, in mm. The water
# closes over it along a curve, NECK mm behind the mouth in the middle and less at the sides.
_HEAD = [(0, 4.15), (1.5, 3.95), (2.75, 3.2), (3.8, 1.6), (4.3, -.4), (4.4, -2.4), (4.25, -5), (4.35, -8),
         (4.5, -11), (3, -14), (0, -15)]
NECK = 8.0
TEETH = 16


def _head(victim):
    """-> (what is white, the whole head, throat), in mm from the middle of the mouth: snout behind the
    mouth, lower jaw in front of it, teeth square to the gums, and a gap around `victim`."""
    x = np.linspace(-6, 6, 61)
    dry = Polygon([*zip(x, 0.15 * x ** 2 - NECK), (6, 9), (-6, 9)])
    head = Polygon(_outline(_HEAD)).intersection(dry)
    throat = Polygon([(3.35 * math.cos(a), 3.0 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 145)[:-1]])
    teeth = []
    for t in (np.arange(TEETH) + 0.5) / TEETH:
        p, q = (np.array(throat.exterior.interpolate((t + d) % 1, normalized=True).coords[0]) for d in (-.01, .01))
        along = (q - p) / np.hypot(*(q - p))
        at = lambda x, y: (p + q) / 2 + x * along + y * np.array([-along[1], along[0]])
        teeth.append(Polygon([at(-.5, -.3), at(-.5, 0), at(0, 1.25), at(.5, 0), at(.5, -.3)]))
    white = head.difference(throat).union(unary_union(teeth)).difference(victim.buffer(.4)).buffer(-.1).buffer(.1)
    return MultiPolygon([p for p in _poly_parts(white) if p.area > 2]), head, throat


def _stacked(water, swap, layer, cover):
    """-> ([(is white, polygon, z0, z1)], calm water around each of them)."""
    out, calm = [], []

    def white(shape, tiers=()):
        """Black up to the filament change, then white: `cover` layers of it, and two for every tier on top."""
        out.append((False, shape, water, swap))
        z = swap + cover * layer
        out.append((True, shape, swap, z))
        for g in tiers:
            out.append((True, g, z, z + 2 * layer))
            z += 2 * layer
        return z

    for half, pod, inset, tiers in ((_WHALE, WHALES, .0115, 8), (_DOLPHIN, DOLPHINS, .018, 4)):
        for where in pod:
            body = _animal(half, *where)
            calm.append(body)
            back = white(body, [body.buffer(-inset * where[0] * n) for n in range(1, tiers)])
            if half is _DOLPHIN:                             # a dorsal fin, two lines wide
                fin = Polygon(_place([(0, .56), (.034, .47), (0, .40), (-.034, .47)], *where)).buffer(.12)
                out.append((True, fin, swap + cover * layer, back + 5 * layer))

    length = SHARK[0]
    local = lambda g: transform(g, lambda p: _place(p / length + (0, MOUTH), *SHARK))
    man, head, board = _surfer()
    jaws, skull, throat = _head(man.union(head))
    body = _animal(_SHARK, *SHARK).difference(local(throat.union(box(-9, 0, 9, 9))))
    for n, (a, b) in enumerate(((0, 4), (4, 6), (6, 8), (8, 10))):       # stays below the filament change
        out.append((False, body.buffer(-.75 * n), water + a * layer, water + b * layer))
    rises = 22
    for n in range(rises):                                   # the fin leans back as it rises
        up = n / (rises - 1)
        front, back, half = .615 - .135 * up ** .85, .44 - .02 * up, .024 - .011 * up
        t = np.linspace(0, 1, 14)                            # blunt in front, thin at the back
        blade = list(zip(half * np.sin(math.pi * t ** .75), front + (back - front) * t))
        blade = Polygon(_place(blade + [(-a, b) for a, b in blade[-2:0:-1]], *SHARK)).buffer(.15)
        if n == 0:
            out.append((False, blade, water, swap))
        out.append((True, blade, swap + 2 * n * layer, swap + 2 * (n + 1) * layer))
    man, head, board = local(man), local(head), local(board)
    white(local(jaws), [local(jaws.difference(throat).intersection(skull.buffer(-.45 * n))) for n in range(1, 7)])
    white(man.union(head), [man.union(head)] * 3 + [head, head.buffer(-.12), head.buffer(-.24)])
    white(board, [board.buffer(-.4), board.buffer(-.7)])
    calm += [body, local(jaws), man, head, board]
    return [(w, g, round(a, 3), round(b, 3)) for w, g, a, b in out if not g.is_empty], calm


# --------------------------------------------------------------------------- #
# Sculpted
# --------------------------------------------------------------------------- #
CUT = 0.4                 # mm, width of a drawn line
SCULPTED_DOLPHINS = [(17.0, 464.0, 441.0, 205.0, 34.0), (17.5, 475.0, 424.0, 212.0, -20.0), (16.0, 458.0, 419.0, 198.0, 26.0),
                     (15.5, 340.0, 301.0, 318.0, 30.0), (15.0, 329.0, 289.0, 306.0, -28.0)]


def _hill(shape, pitch=0.06):
    """-> (x, y, h): a rounded hill over `shape`, as high in the middle of a limb as that limb is half
    wide. It is the skin that a little pressure blows up over the outline, squared off to a dome."""
    x0, y0, x1, y1 = shape.buffer(2 * pitch).bounds
    x, y = np.arange(x0, x1, pitch), np.arange(y0, y1, pitch)
    inside = shapely.contains_xy(shape, *np.meshgrid(x, y))
    node = np.full(inside.shape, -1)
    node[inside] = np.arange(inside.sum())
    n, pairs = inside.sum(), [(node[:, 1:], node[:, :-1]), (node[1:], node[:-1])]
    a, b = (np.concatenate([p[k].ravel() for p in pairs]) for k in (0, 1))
    a, b = a[(a >= 0) & (b >= 0)], b[(a >= 0) & (b >= 0)]
    link = sparse.csc_matrix((np.ones(len(a)), (a, b)), shape=(n, n))
    h = np.zeros(inside.shape)
    h[inside] = np.sqrt(2 * spsolve(4 * sparse.identity(n, format="csc") - link - link.T, np.full(n, pitch ** 2),
                                    permc_spec="MMD_AT_PLUS_A"))
    return x, y, h


def _slices(x, y, h, shape, layer, cover, cuts=()):
    """Cut a hill into print layers, each resting on the one below -> [(polygon, first layer, last)].
    Its foot is a plinth of `cover` layers; `cuts` go all the way through."""
    lines = contourpy.contour_generator(x=x, y=y, z=h, fill_type="OuterOffset")
    below = shape.difference(unary_union(list(cuts)))
    out = [(below, 0, cover)]
    for n in count(cover):
        g = filled(lines, (n - cover + 0.5) * layer).intersection(below).buffer(-0.2).buffer(0.2).simplify(0.01)
        below = MultiPolygon([p for p in _poly_parts(g.intersection(below)) if p.area > 0.25])
        if below.is_empty:
            return out
        out.append((below, n, n + 1))


def _fin(length, front, back, half, lean, n):
    """Outlines of `n` layers of a fin that leans back as it rises, blunt in front and thin behind.
    Everything in body lengths; the result in mm."""
    t = np.sin(np.linspace(0, np.pi / 2, 16))
    for up in np.linspace(0, 1, n):
        f, b, w = front - lean * up ** 0.85, back - 0.15 * lean * up, half * (1 - 0.5 * up)
        edge = np.column_stack([w * np.sin(np.pi * t ** 0.75), f + (b - f) * t]) * length
        yield Polygon(np.vstack([edge, edge[-2:0:-1] * (-1, 1)])).buffer(0.15)


def _whale(length):
    """-> (height field, outline, fin, where the fin sits) of a humpback seen from above, in mm;
    y runs forward from the tail."""
    s = length / 44
    shape = Polygon(_outline(_WHALE) * length).buffer(0).buffer(0.12)
    if s > 0.8:                                             # knobs along the leading edge of the flippers
        edge = LineString([(.185, .652), (.262, .566), (.312, .480), (.332, .425)])
        for side in (1, -1):
            for t in np.linspace(0.05, 0.98, 9):
                p = edge.interpolate(t, normalized=True)
                shape = shape.union(Point(side * p.x * length, p.y * length).buffer(0.66 - 0.2 * t))
    x, y, h = _hill(shape)
    X, Y = np.meshgrid(x, y)
    h *= 0.62 - 0.12 * np.clip((Y / length - 0.78) / 0.2, 0, 1)                   # the head is flatter
    dome = lambda x, y, rx, ry, high: high * np.sqrt(np.clip(1 - ((X - x) / rx) ** 2 - ((Y - y) / ry) ** 2, 0, None))
    for cy in np.linspace(.10, .28, 7):                     # knuckles along the tail stock
        h += dome(0, cy * length, .5 * s + .1, .014 * length, .22 * s)
    h += dome(0, .80 * length, 1.5 * s, 2.0 * s, .45 * s)                         # splash guard around the blowholes
    h += dome(0, .90 * length, .55 * s, 4.2 * s, .28 * s)                         # ridge along the snout
    if s > 0.8:                                             # and the rows of bumps on either side of it
        for cy, cx in ((.965, .9), (.94, 1.35), (.912, 1.65), (.884, 1.85), (.856, 2.0), (.828, 2.1)):
            h += dome(cx, cy * length, .45, .45, .3) + dome(-cx, cy * length, .45, .45, .3)
    # The mouth follows the outline round the snout.
    creases = [shape.buffer(-0.85 * max(s, .75)).exterior.intersection(box(-99, .765 * length, 99, 2 * length))]
    if s > 0.8:
        for side in (1, -1):
            creases.append(LineString([(side * .32, .80 * length + .9), (side * .78, .80 * length - .8)]))
    else:
        creases.append(LineString([(0, .80 * length + .4), (0, .80 * length - .4)]))
    h = np.where(shapely.contains_xy(unary_union(creases).buffer(CUT / 2), X, Y), np.maximum(h - 0.3, 0), h)
    return (x, y, h), shape, list(_fin(length, .375, .325, .011 + .002 / s, .03, round(9 * s) + 3)), .35


def _dolphin(length):
    shape = Polygon(_outline(_DOLPHIN) * length).buffer(0).buffer(0.12)
    x, y, h = _hill(shape)
    return (x, y, h * 0.85), shape, list(_fin(length, .575, .435, .034, .10, 16)), .50


def _shark(length, layer, rise, throat):
    """Black on black, in the `rise` layers below the filament change, with gills and an open throat."""
    shape = Polygon(_outline(_SHARK) * length).buffer(0).buffer(0.12).intersection(box(-99, -99, 99, MOUTH * length))
    x, y, h = _hill(shape)
    h = (h / h.max()) ** 0.7 * (rise - 1.6) * layer
    cuts = [transform(throat, lambda p: p + (0, MOUTH * length))]
    for side in (1, -1):
        for k in range(5):                                                                    # gill slits
            cy = (.725 - .0165 * k) * length
            cuts.append(LineString([(side * .056 * length, cy + .25), (side * .078 * length, cy),
                                    (side * .094 * length, cy - .55)]).buffer(.18))
    return (x, y, h), shape, cuts


def _victim():
    """The little guy from the waist up, arms in the air, in mm from the middle of the shark's mouth."""
    parts = [Polygon([(-1.3, -1.7), (-1.25, .9), (-1.85, 3.3), (-1.5, 4.0), (1.5, 4.0), (1.85, 3.3), (1.25, .9), (1.3, -1.7)]),
             box(-.5, 3.8, .5, 4.8)]
    head = transform(Point(0, 0).buffer(1.0, quad_segs=24), lambda p: p * (1.4, 1.6) + (0, 5.9))
    for side, elbow, hand in ((-1, (3.3, 4.7), (4.1, 7.2)), (1, (3.4, 4.2), (4.7, 6.4))):
        arm = np.array([(1.45, 3.5), elbow, hand]) * (side, 1)
        reach = (arm[2] - arm[1]) / np.hypot(*(arm[2] - arm[1]))
        parts += [LineString(arm).buffer(.52), Point(arm[2]).buffer(.66)]
        for spread in np.radians((-52, -8, 36)):            # three fingers read as a hand, five would fuse
            c, s = math.cos(spread), math.sin(spread)
            parts.append(LineString([arm[2], arm[2] + reach @ [[c, s], [-s, c]] * 1.45]).buffer(.25))
    face = [Point(-.52, 6.15).buffer(.27), Point(.52, 6.15).buffer(.27),
            transform(Point(0, 0).buffer(1.0), lambda p: p * (.36, .46) + (0, 5.12))]
    belt = LineString([(-1.6, .75), (1.6, .75)]).buffer(.18)
    return unary_union(parts + [head]), face + [belt]


def _board():
    """His board, with a bite taken out of it, lying along y."""
    rail = [(0, 6.6), (.55, 6.1), (1.15, 4.8), (1.6, 2.6), (1.75, 0), (1.62, -2.6), (1.25, -4.8), (.95, -5.6)]
    board = Polygon(rail + [(-a, b) for a, b in rail[:0:-1]]).buffer(-.3).buffer(.45)
    bite = [Point(2.7 + 1.95 * math.cos(a), .4 + 1.95 * math.sin(a)).buffer(.5)
            for a in np.linspace(.62 * math.pi, 1.38 * math.pi, 6)]
    board = board.difference(unary_union([Point(2.7, .4).buffer(1.95), *bite]))
    return board, [LineString([(-.3, 4.9), (-.3, -4.4)]).buffer(.18)]


def _sculpted(water, swap, layer, cover):
    """-> ([(is white, polygon, z0, z1)], calm water around each of them)."""
    out, calm = [], []

    def white(field, shape, cuts, place, fin=(), seat=0.0):
        """Black up to the filament change, then the sculpted white. A fin starts at the height of the back under it."""
        out.append((False, place(shape), water, swap))
        calm.append(place(shape))
        x, y, h = field
        out.extend((True, place(g), swap + a * layer, swap + b * layer)
                   for g, a, b in _slices(x, y, h, shape, layer, cover, cuts))
        if fin:
            foot = cover + int(h[np.argmin(abs(y - seat)), np.argmin(abs(x))] / layer) - 1
            out.extend((True, place(g), swap + (foot + n) * layer, swap + (foot + n + 1) * layer) for n, g in enumerate(fin))

    for make, pod in ((_whale, WHALES), (_dolphin, SCULPTED_DOLPHINS)):
        for where in pod:
            field, shape, fin, seat = make(where[0])
            white(field, shape, (), lambda g, at=where: transform(g, lambda p: _place(p / at[0], *at)), fin, seat * where[0])

    length, rise = SHARK[0], round((swap - water) / layer)
    place = lambda g: transform(g, lambda p: _place(p / length, *SHARK))
    man, face = _victim()
    jaws, skull, throat = _head(man)
    field, shape, cuts = _shark(length, layer, rise, throat)
    for g, a, b in _slices(*field, shape, layer, 2, cuts):
        out.append((False, place(g), water + a * layer, water + b * layer))
    calm.append(place(shape))
    for n, g in enumerate(_fin(length, .615, .44, .024, .135, 44)):
        if n == 0:
            out.append((False, place(g), water, swap))
        out.append((True, place(g), swap + n * layer, swap + (n + 1) * layer))

    bitten = lambda g: place(transform(g, lambda p: p + (0, MOUTH * length)))
    x, y, h = _hill(man)
    X, Y = np.meshgrid(x, y)                                # he hangs out over the lower jaw, his hands trail in the water
    white((x, y, h * .8 + 2.0 * np.exp(-(X / 3.2) ** 2 - ((Y - 1.8) / 4.5) ** 2)), man, face, bitten)
    x, y, h = _hill(skull)
    X, Y = np.meshgrid(x, y)
    nose = np.sqrt(np.clip(1 - (X / 1.5) ** 2 - ((Y + 4.0) / 2.6) ** 2, 0, None))
    rise = np.clip((Y + NECK - 0.15 * X ** 2) / 5, 0, 1) ** 0.8                               # out of the water
    h = np.where(shapely.contains_xy(throat, X, Y), 1.5, np.minimum(h, 3.6) * .66 * rise + .5 * nose)      # teeth all as high
    white((x, y, h), jaws, [Point(side * 2.85, -3.9).buffer(.36) for side in (1, -1)], bitten)
    shape, cuts = _board()
    c, s = math.cos(math.radians(-34)), math.sin(math.radians(-34))
    beside = lambda g: bitten(transform(g, lambda p: p @ [[c, s], [-s, c]] + (10.4, 3.6)))
    x, y, h = _hill(shape)
    white((x, y, h * .3), shape, cuts, beside)
    return [(w, g, round(a, 3), round(b, 3)) for w, g, a, b in out if not g.is_empty], calm


def animals(water, swap, layer, cover, sculpted):
    """-> ([(is white, polygon, z0, z1)], calm water around each of them)."""
    return (_sculpted if sculpted else _stacked)(water, swap, layer, cover)
