"""Swell radiating from Bondi Beach across the black water.

The pattern is a 12 s groundswell leaving the sand, drawn to scale: crests lie
225 m apart in deep water (8.3 mm at this scale) and bunch up where the seabed
shoals. They start out following the beach, bend over the surveyed seabed, wrap
around the headlands and run through the Heads into the harbour. Near Bondi a
crest is tall enough to reach the white filament; further out it sinks back into
the black and finally dies away.
"""

from __future__ import annotations

import io
import math
import zipfile
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path

import contourpy
import numpy as np
import requests
import shapely
from scipy import sparse
from scipy.ndimage import distance_transform_edt, gaussian_filter, label, map_coordinates
from scipy.sparse.linalg import spsolve
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .build import _poly_parts

# Seamless 10 m seabed and land heights, Wilson & Power 2018, doi:10.1594/PANGAEA.885014 (CC BY 3.0)
SEABED = "https://store.pangaea.de/Publications/WilsonK_etal_2018/Sydney.zip"
BEACH = ((-33.89401, 151.27419), (-33.89107, 151.28336))   # south and north end of the sand (lat, lon)

PERIOD = 12.0             # s
CREST = 1.45              # mm, height of a crest at the beach
FADE = 57.0               # crests until that height has dropped to 1/e
GRID = 0.5                # mm between solver nodes
OVER = 30.0               # mm the solver reaches past the piece, so its own edge stays out of sight
SMOOTH = 0.35             # wavelengths over which meeting wavefronts blend instead of creasing


def seabed(cfg):
    """-> (heights in m, west, north, cell size) of the 10 m grid around the map."""
    local = Path(cfg.path.parent, "cache", "seabed.npz")
    if not local.exists():
        z = zipfile.ZipFile(io.BytesIO(requests.get(SEABED, timeout=300).content))
        with z.open(next(n for n in z.namelist() if n.endswith("_10m_utm56.txt"))) as f:
            cols, rows, west, south, cell, nodata = (float(f.readline().split()[1]) for _ in range(6))
            grid = np.array(f.read().split(), dtype=np.float32).reshape(int(rows), int(cols))
        grid[grid == nodata] = np.nan
        reach = 2 * OVER / cfg.scale                        # a little more than the solver needs
        (e, n), north = cfg.origin_utm, south + rows * cell
        i0, i1 = (int((e + d - west) / cell) for d in (-reach, cfg.span_m + reach))
        j0, j1 = (int((north - n - d) / cell) for d in (cfg.span_m + reach, -reach))
        local.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(local, z=grid[j0:j1, i0:i1], west=west + i0 * cell, north=north - j0 * cell, cell=cell)
    d = np.load(local)
    return d["z"].astype(float), float(d["west"]), float(d["north"]), float(d["cell"])


def phase(cfg, bed, land, margin, full):
    """-> (axis, waves travelled from the beach to every node), in piece mm.

    Solves u - div((SMOOTH L)^2 grad u) = source for the local wavelength L; then
    -SMOOTH log u counts wavelengths along the quickest way round, without creases.
    """
    ax = np.arange(-OVER, full + OVER + GRID / 2, GRID)
    x, y = np.meshgrid(ax, ax)
    z, west, north, cell = bed
    z = z[tuple(distance_transform_edt(np.isnan(z), return_distances=False, return_indices=True))]
    e, n = ((v - margin) / cfg.scale + o for v, o in zip((x, y), cfg.origin_utm))
    depth = -map_coordinates(z, [(north - n) / cell - 0.5, (e - west) / cell - 0.5], order=1, mode="nearest")
    depth = np.maximum(gaussian_filter(np.maximum(depth, 0), 1 / GRID), 1.5)

    deep = 9.81 * PERIOD ** 2 / (2 * math.pi)               # linear waves: L = deep tanh(2 pi depth / L)
    length = np.full_like(depth, deep)
    for _ in range(60):
        length = (length + deep * np.tanh(2 * math.pi * depth / length)) / 2

    a, b = (np.array(cfg.utm_to_model(*cfg.to_utm.transform(lon, lat))) + margin for lat, lon in BEACH)
    mid, half = (a + b) / 2, np.hypot(*(b - a)) / 2
    wet, _ = label(~shapely.contains_xy(land, x, y))
    wet = wet == np.bincount(wet[wet > 0]).argmax()
    shore = wet & (distance_transform_edt(wet) * GRID <= 0.8)
    inland = (b[0] - a[0]) * (y - a[1]) > (b[1] - a[1]) * (x - a[0])      # the sand bows landward of its chord
    source = shore & inland & (np.hypot(x - mid[0], y - mid[1]) < half + 2)

    node = np.full(wet.shape, -1)
    node[wet] = np.arange(wet.sum())
    k = (SMOOTH * length * cfg.scale / GRID) ** 2
    main, rows, cols, vals = np.ones(wet.sum()), [], [], []
    for p, q in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        ok = wet[p] & wet[q]
        i, j, w = node[p][ok], node[q][ok], 2 / (1 / k[p][ok] + 1 / k[q][ok])
        rows, cols, vals = rows + [i, j], cols + [j, i], vals + [-w, -w]
        np.add.at(main, i, w)
        np.add.at(main, j, w)
    rhs, pin = np.zeros(len(main)), node[source]
    main[pin] += 1e9
    rhs[pin] = 1e9
    m = sparse.diags(main, format="csc") + sparse.csc_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(len(main),) * 2)
    out = np.zeros(wet.shape)
    out[wet] = -SMOOTH * np.log(np.maximum(spsolve(m, rhs, permc_spec="MMD_AT_PLUS_A"), 1e-300))
    # Carry the count onto the land, so crests can be cut to the shoreline exactly.
    return ax, out[tuple(distance_transform_edt(~wet, return_distances=False, return_indices=True))]


def filled(lines, low, high=1e6):
    """The area between two levels of a contourpy generator (outer rings with holes)."""
    pts, offs = lines.filled(low, high)
    return unary_union([Polygon(p[o[0]:o[1]], [p[a:b] for a, b in zip(o[1:-1], o[2:])]).buffer(0)
                        for p, o in zip(pts, offs)])


def crests(ax, count_, sea, sheet, layer, black, white):
    """-> [(polygon, z0, z1)] above still water: each crest a stack of ever narrower layers,
    `black` of them below the filament change and at least `white` above it."""
    lines = contourpy.contour_generator(ax, ax, count_, fill_type="OuterOffset")

    def cut(job):
        at, half, j = job
        g = filled(lines, at - half, at + half)
        # Every black layer stops a little shorter of the frame, and nothing thinner than a line survives.
        g = g.intersection(sea).intersection(sheet.buffer(-4 * min(j, black) * layer)).buffer(-0.21).buffer(0.21).simplify(0.015)
        return [(p, round(j * layer, 3), round((j + 1) * layer, 3)) for p in _poly_parts(g) if p.area > 0.8]

    jobs = []
    for n in count(1):
        high = CREST * math.exp(-n / FADE)
        if high < 0.1:
            break
        # Sharp crests and long flat troughs, like the real thing: height falls off as cos^4.
        half = [math.acos(((j + 0.5) * layer / high) ** 0.25) / math.pi for j in range(round(high / layer))]
        if len(half) > black:                               # thinner white would let the black through
            half[black:] = half[black:black + 1] * white
        jobs += [(n - 0.4, h, j) for j, h in enumerate(half)]
    with ThreadPoolExecutor() as pool:
        return [s for part in pool.map(cut, jobs) for s in part]
