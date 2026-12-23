"""What holds the piece together and on the wall: snap clips and a hook for one nail.

A clip is a flat part that lies inside the black base, in slots cut into the seam
faces, so nothing shows and no tile grows past the print bed. Its two jobs are kept
apart. Short fingers press a pad against each wall of the slot and stop the tiles
sliding along the seam: on the wall, the clips of the upright seam carry the weight of
the right half. They give way when a print turns out fat or two slots are a little out
of line, which a solid clip would not: eight of those close at once, by hand. Long
arms spread over the arrow head of a post in the slot and hook in behind it, which
keeps the tiles from coming apart. Clips are printed lying down, so all of this bends
along the layers and not across them.

How far a hook has to reach depends on how fat a printer prints, more than any one
clip can take up. So clips come in SIZES, to be tried in a test joint.

The hook is a slot in the back with a toothed upper edge that sits on the nail,
in front of a chamber for the nail head. It is placed over the centre of mass, so
the piece hangs straight, and the teeth allow the level to be trimmed.
"""

from __future__ import annotations

import math

from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

SEAM = 0.05                        # every tile stops this far short of a seam
SETBACK = 0.35                     # and its first two layers this far, so a squashed edge cannot hold it open
AT = (11.0, 79.0, 147.0, 215.0)    # clip positions along every seam, mm from the outer edge
FLOOR, ROOF = 0.8, 3.4             # the slot, mm above the back
THICK = 2.4                        # the clip

NECK, HEAD = 1.1, 2.6              # half widths of the post and of its arrow head
CATCH = 21.5                       # mm from the seam to the back of the head
ARM = 2.2
PLAY = 0.15                        # sideways, between arm and head and between hook and neck
SLOPE = math.tan(math.radians(87))  # of the faces that meet: nearly square, so a pull hardly spreads the arms
LEAD = math.tan(math.radians(30))  # of the faces that do spread them, on the way in
FINGER, RELIEF = 0.9, 0.35         # thickness, and how far it stays clear of the wall apart from its pad
PAD, PRESS = (5.3, 6.3), 0.05      # where the pad sits, mm from the seam, and how much too wide it is drawn
SIZES = (-0.08, 0.0, 0.08, 0.16, 0.24, 0.32)    # mm between hook and head once two tiles touch, as drawn

HOOK = (233.1, 472.0)              # tooth line, above the centre of mass (from the sliced tiles, 15% infill)
LIP, CHAMBER = 1.8, 4.8            # mm above the back: the lip on the nail, then room for its head

_INNER, _TIP = HEAD + PLAY, NECK + PLAY     # half widths of the clip: inside the arms, and between the hooks
_OUTER = _INNER + ARM
_ROOM = _OUTER + 1.4 * (HEAD - _TIP) + 0.35                 # half width of the slot: a spread arm swings free


def _both(half):
    """An outline given for y >= 0, and its mirror image."""
    return unary_union([half, scale(half, 1, -1, origin=(0, 0))])


def clip(size=3):
    """Outline of one clip, lying along x and centred on the seam."""
    back = CATCH - SEAM - PLAY / SLOPE + SIZES[size - 1]        # hook face where it leaves the arm
    deep = back + (_INNER - _TIP) / SLOPE
    end = deep + 0.5 + (_INNER - _TIP) / LEAD
    side = _ROOM
    arm = Polygon([(-1, 0), (1.5, 0), (1.5, _INNER), (back, _INNER), (deep, _TIP), (deep + 0.5, _TIP),
                   (end, _INNER), (end, _OUTER), (1.5, _OUTER), (1.5, side - RELIEF), (-1, side - RELIEF)])
    low, a, b = side - RELIEF, *PAD
    finger = Polygon([(-1, low - FINGER), (b + 1.0, low - FINGER), (b + 1.0, low), (b, side + PRESS), (a, side + PRESS),
                      (a - 0.6, low), (-1, low)])
    half = arm.buffer(0.6).buffer(-0.6).union(finger)
    half = half.buffer(0.4).buffer(-0.4)                        # rounded roots do not crack
    # The bump sits in the chamfered mouth of the slots. The slicer starts its walls there, not on a pad or hook
    # (but for the top two layers, where the lowered middle leaves half the clip without a bump).
    half = _both(half.intersection(box(-0.1, -9, 99, 99)).union(
        Polygon([(-0.5, low), (0, low - 0.1), (0.5, low), (0, side + 0.25)])))
    return unary_union([half, scale(half, -1, 1, origin=(0, 0))]).buffer(0)


def slot():
    """Outline of the slot one end goes into, with its post; the seam is at x = 0."""
    deep = clip(len(SIZES)).bounds[2] + 0.7
    hole = _both(Polygon([(-0.1, 0), (-0.1, _ROOM + 0.6), (0, _ROOM + 0.5), (0.5, _ROOM), (deep, _ROOM), (deep, 0)]))
    post = _both(Polygon([(2.4, 0), (2.4, NECK), (CATCH - 0.6 - (HEAD - NECK) / LEAD, NECK), (CATCH - 0.6, HEAD),
                          (CATCH, HEAD), (CATCH + (HEAD - NECK) / SLOPE, NECK), (deep + 1, NECK), (deep + 1, 0)]))
    return hole.difference(post)


def _along(shape, full):
    """`shape`, given for one side of a seam, on both sides at every clip position."""
    pair, half = unary_union([shape, scale(shape, -1, 1, origin=(0, 0))]), full / 2
    spots = [*AT, *(full - a for a in AT)]
    return unary_union([translate(pair, half, a) for a in spots]
                       + [translate(rotate(pair, 90, origin=(0, 0)), a, half) for a in spots])


def seams(full):
    half = full / 2
    return unary_union([LineString([(half, -1), (half, full + 1)]), LineString([(-1, half), (full + 1, half)])])


def hook():
    """-> [(hole, z0, z1)] cut into the back: the toothed opening and the chamber behind it."""
    teeth = [(x, 0.9 * ((x + 1) % 2)) for x in range(-8, 9)]                   # notches 2 mm apart, one in the middle
    return [(translate(Polygon([(-8, -11), *teeth, (8, -11)]), *HOOK), 0.0, LIP),
            (translate(box(-12, -11, 12, 6), *HOOK), LIP, CHAMBER)]


def cuts(full):
    """-> [(hole, z0, z1)]: everything the black base has to leave out."""
    return [(seams(full).buffer(SETBACK, cap_style="flat"), 0.0, 0.4), (_along(slot(), full), FLOOR, ROOF), *hook()]


def _marked(size, x, y):
    """-> [(polygon, z0, z1)]: one clip, its size shown like on a die. The middle stays two layers
    lower, because the roof of the slot sags most over its mouth."""
    spots = {1: [(0, 0)], 2: [(-1, -1), (1, 1)], 3: [(-1, -1), (0, 0), (1, 1)], 4: [(a, b) for a in (-1, 1) for b in (-1, 1)]}
    spots[5], spots[6] = spots[4] + [(0, 0)], spots[4] + [(-1, 0), (1, 0)]
    pips = unary_union([Point(0.75 * a, 1.6 * b).buffer(0.42) for a, b in spots[size]])
    whole = clip(size)
    return [(translate(g, x, y), a, b) for g, a, b in ((whole, 0.0, 1.2), (whole.difference(pips), 1.2, THICK - 0.4),
                                                       (whole.difference(box(-3, -4.2, 3, 4.2)), THICK - 0.4, THICK))]


def clip_plate(size, spares=2):
    """Clips of one size for the whole piece."""
    n = 4 * len(AT) + spares
    return [part for i in range(n) for part in _marked(size, 26 + 53 * (i % 2), 8 + 16.5 * (i // 2))]


def test_plate(height):
    """Two blocks that join like two tiles, open above the hooks to watch and release them, and a clip of each
    size. One slot lies along the printer's x and one along its y, like at every seam of the piece."""
    out = [part for i in range(len(SIZES)) for part in _marked(i + 1, 26 + 53 * (i % 2), 8 + 16.5 * (i // 2))]
    deep = clip(len(SIZES)).bounds[2] + 0.7
    block, view = box(SEAM, -12, deep + 2.5, 12), box(CATCH - 1.5, -_ROOM, deep, _ROOM)
    for turn, x, y in ((180, 48.5, 72), (90, 72, 58)):
        def put(g):
            return translate(rotate(g, turn, origin=(0, 0)), x, y)
        out += [(put(block.difference(box(0, -12, SETBACK, 12))), 0.0, 0.4), (put(block), 0.4, FLOOR),
                (put(block.difference(slot())), FLOOR, ROOF), (put(block.difference(view)), ROOF, height)]
    return out
