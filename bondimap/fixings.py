"""What holds the piece together and on the wall: snap clips and a hook for one nail.

A clip is a flat double-ended arrow. It lies inside the black base, in slots cut
into the seam faces, so nothing shows and no tile grows past the print bed. Push
two tiles together and the arms flex, then spring out behind a shoulder too steep
to slip back over: the joint has to carry the lower tiles on the wall, so the click
is for good. Clips are printed lying down, so the arms bend along their layers.

The hook is a slot in the back with a toothed upper edge that sits on the nail,
in front of a chamber for the nail head. It is placed over the centre of mass, so
the piece hangs straight, and the teeth allow for a nail that is slightly off.
"""

from __future__ import annotations

import math

from shapely.affinity import rotate, scale, translate
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union

AT = (11.0, 79.0, 147.0, 215.0)    # clip positions along every seam, mm from the outer edge
FLOOR, ROOF = 1.0, 3.4             # the slot, mm above the back
THICK = 2.0                        # the clip; the rest is room for a sagging slot roof

ARM = 1.6
WIDE, BARB = 3.8, 1.0              # half width over the arms, and how far a barb sticks out
PLAY = 0.15                        # per side between arms and slot
THROAT = 14.0                      # mm from the seam to the shoulder the barbs catch on
SLOPE = math.tan(math.radians(75))  # of barb and shoulder; friction locks anything this steep

HOOK = (233.7, 474.0)              # tooth line, above the centre of mass (from the sliced tiles, 15% infill)
LIP, CHAMBER = 1.8, 4.8            # mm above the back: the lip on the nail, then room for its head


def _mirrored(half):
    """Close the upper half of an outline (points with y > 0) into a symmetric polygon."""
    return Polygon(half + [(x, -y) for x, y in reversed(half)])


def clip():
    """Outline of one clip, lying along x and centred on the seam."""
    catch = THROAT - PLAY / SLOPE
    peak = catch + BARB / SLOPE
    tip = peak + 0.4 + (BARB + 0.6) / math.tan(math.radians(28))
    end = _mirrored([(0, WIDE), (catch, WIDE), (peak, WIDE + BARB), (peak + 0.4, WIDE + BARB), (tip, WIDE - 0.6)])
    gap = box(1.5, ARM - WIDE, tip + 5, WIDE - ARM).buffer(-1).buffer(1)       # rounded roots do not crack
    end = end.difference(gap)
    return unary_union([end, scale(end, -1, 1, origin=(0, 0))]).buffer(0)


def slot():
    """Outline of the slot one end goes into; the seam is at x = 0."""
    side, room = WIDE + PLAY, WIDE + BARB + 0.4
    deep = clip().bounds[2] + 0.6
    return _mirrored([(-0.1, side + 0.7), (0, side + 0.6), (0.6, side), (THROAT, side),
                      (THROAT + (room - side) / SLOPE, room), (deep, room)])


def slots(full):
    """All slots of the piece, a row of clips across each of the four half seams."""
    pair = unary_union([slot(), scale(slot(), -1, 1, origin=(0, 0))])
    half, along = full / 2, [*AT, *(full - a for a in AT)]
    return MultiPolygon([translate(pair, half, a) for a in along]
                        + [translate(rotate(pair, 90, origin=(0, 0)), a, half) for a in along])


def hook():
    """-> [(hole, z0, z1)] cut into the back: the toothed opening and the chamber behind it."""
    teeth = [(x, 0.9 * (x % 2)) for x in range(-8, 9)]                         # notches 2 mm apart
    return [(translate(Polygon([(-8, -11), *teeth, (8, -11)]), *HOOK), 0.0, LIP),
            (translate(box(-12, -11, 12, 6), *HOOK), LIP, CHAMBER)]


def plate(height, spares=2):
    """-> [(polygon, z0, z1)]: the clips, plus two blocks with one slot each to try the fit first."""
    n = 4 * len(AT) + spares
    out = [(translate(clip(), 18 + 40 * (i // 9), 6 + 12.5 * (i % 9)), 0.0, THICK) for i in range(n)]
    for side in (1, -1):
        block = translate(scale(box(0.05, -11, 26, 11), side, 1, origin=(0, 0)), 110 + side * 3, 15)
        hole = translate(scale(slot(), side, 1, origin=(0, 0)), 110 + side * 3, 15)
        out += [(block, 0.0, FLOOR), (block.difference(hole), FLOOR, ROOF), (block, ROOF, height)]
    return out
