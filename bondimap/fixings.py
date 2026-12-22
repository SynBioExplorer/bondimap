"""What holds the piece together and on the wall: snap clips and a hook for one nail.

A clip is a flat H with four springy arms. It lies inside the black base, in slots
cut into the seam faces, so nothing shows and no tile grows past the print bed. A
post with an arrow head stands in every slot; the arms spread over the head and snap
in behind it. A pull on the joint draws the hooks inwards, onto the post, so the
hold does not hang on friction, and the slope of the hooks takes up the play.
Windows in the back give access to the arms, should a tile ever have to come off.
Clips are printed lying down, so the arms bend along their layers.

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
CATCH = 19.5                       # mm from the seam to the back of the head
ARM = 1.8
PLAY = 0.15                        # sideways, between arm and head and between hook and neck
SLOPE = math.tan(math.radians(75))  # of the faces that meet
LEAD = math.tan(math.radians(30))  # of the faces that spread the arms
SLACK = 0.08                       # mm a hook can still travel once two tiles touch. Clips only, so if they do
                                   # not click, or leave a gap, change this and reprint them, not the tiles

HOOK = (233.7, 474.0)              # tooth line, above the centre of mass (from the sliced tiles, 15% infill)
LIP, CHAMBER = 1.8, 4.8            # mm above the back: the lip on the nail, then room for its head

_INNER, _TIP = HEAD + PLAY, NECK + PLAY     # half widths of the clip: inside the arms, and between the hooks
_OUTER = _INNER + ARM


def _both(half):
    """An outline given for y >= 0, and its mirror image."""
    return unary_union([half, scale(half, 1, -1, origin=(0, 0))])


def clip(slack=SLACK, holes=0):
    """Outline of one clip, lying along x and centred on the seam. `holes` mark a test clip."""
    back = CATCH - SEAM - PLAY / SLOPE + slack                  # hook face where it leaves the arm
    deep = back + (_INNER - _TIP) / SLOPE
    end = deep + 0.5 + (_INNER - _TIP) / LEAD
    gap = box(1.5, -_INNER, end + 5, _INNER).buffer(-1).buffer(1)              # rounded roots do not crack
    hooks = _both(Polygon([(back, _INNER + 0.1), (back, _INNER), (deep, _TIP), (deep + 0.5, _TIP),
                           (end, _INNER), (end, _INNER + 0.1)]))
    half = unary_union([box(0, -_OUTER, end, _OUTER).difference(gap), hooks])
    whole = unary_union([half, scale(half, -1, 1, origin=(0, 0))]).buffer(0)
    # A nick in each flank: the slicer starts its walls in a sharp corner, better here than on a hook.
    nick = _both(Polygon([(-0.4, _OUTER + 0.1), (0, _OUTER - 0.4), (0.4, _OUTER + 0.1)]))
    dots = unary_union([Point(0, 1.6 * i - 0.8 * (holes - 1)).buffer(0.45) for i in range(holes)])
    return whole.difference(nick).difference(dots)


def slot():
    """Outline of the slot one end goes into, with its post; the seam is at x = 0."""
    room, deep = _OUTER + (HEAD - _TIP) + 0.3, clip().bounds[2] + 0.7
    hole = _both(Polygon([(-0.1, 0), (-0.1, room + 0.6), (0, room + 0.5), (0.5, room), (deep, room), (deep, 0)]))
    post = _both(Polygon([(2.6, 0), (2.6, NECK), (CATCH - 0.6 - (HEAD - NECK) / LEAD, NECK), (CATCH - 0.6, HEAD),
                          (CATCH, HEAD), (CATCH + (HEAD - NECK) / SLOPE, NECK), (deep + 1, NECK), (deep + 1, 0)]))
    return hole.difference(post)


def window():
    """Openings through the back beside each post, wide enough to turn a 2.5 mm screwdriver
    and push an arm clear of the head."""
    deep = clip().bounds[2] + 0.7
    return _both(box(deep - 3.3, NECK, deep, _INNER + 1.25))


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
    return [(seams(full).buffer(SETBACK, cap_style="flat"), 0.0, 0.4), (_along(window(), full), 0.0, FLOOR),
            (_along(slot(), full), FLOOR, ROOF), *hook()]


def plate(height, spares=2):
    """-> [(polygon, z0, z1)]: the clips, and a joint to try first: two blocks with a slot each,
    and two more clips, tighter (one hole) and looser (two holes)."""
    kinds = [(SLACK, 0)] * (4 * len(AT) + spares) + [(SLACK - 0.15, 1), (SLACK + 0.15, 2)]
    out = [(translate(clip(s, h), 25 + 50 * (i // 10), 6 + 11.5 * (i % 10)), 0.0, THICK) for i, (s, h) in enumerate(kinds)]
    for side in (1, -1):
        def put(g):
            return translate(scale(g, side, 1, origin=(0, 0)), 134 + side * 3, 14)
        block = box(SEAM, -10, 30, 10)
        out += [(put(block.difference(box(0, -10, SETBACK, 10)).difference(window())), 0.0, 0.4),
                (put(block.difference(window())), 0.4, FLOOR),
                (put(block.difference(slot())), FLOOR, ROOF), (put(block), ROOF, height)]
    return out
