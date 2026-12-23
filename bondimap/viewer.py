"""Single-file HTML viewer showing the exact print geometry, undecimated.
The page loads three.js from a CDN, so it needs a connection the first time."""

from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

import numpy as np

UNIT = 125.0        # quantisation steps per mm (8 um)
TONES = ("sea", "land")


def _pack(a):
    """Delta-code along rows and split into byte planes, which gzip squeezes well."""
    d = np.diff(a.astype(np.int32), axis=0, prepend=0)
    return d.astype("<i4").T.copy().view(np.uint8).reshape(a.shape[1], -1, 4).transpose(0, 2, 1).tobytes()


def write(path, versions, colors):
    """versions: {name: [(tile label, part name, vertices in piece mm, faces)]}. The flat
    undersides of the stacked layers are never seen, so the tiles leave them out."""
    blob, index, at = [], [], 0
    for version, tile, name, v, f in ((k, *g) for k, groups in versions.items() for g in groups):
        v, f = np.asarray(v, float), np.asarray(f)
        if name in TONES:
            e1, e2 = v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]
            f = f[e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0] > -1e-9]
        pos, idx = _pack(np.round(v * UNIT)), _pack(f)
        index.append({"version": version, "tile": tile, "name": name, "at": at, "nv": len(v), "nf": len(f)})
        blob += [pos, idx]
        at += len(pos) + len(idx)
    data = base64.b64encode(gzip.compress(b"".join(blob), 6)).decode()
    html = Path(__file__).with_name("viewer.html").read_text()
    for key, value in (("__INDEX__", json.dumps(index)), ("__COLORS__", json.dumps(colors)),
                       ("__UNIT__", str(UNIT)), ("__DATA__", data)):
        html = html.replace(key, value)
    Path(path).write_text(html)
    print(f"  wrote {Path(path).name}  ({len(html) / 1e6:.1f} MB, "
          f"{sum(i['nf'] for i in index):,} triangles)")
