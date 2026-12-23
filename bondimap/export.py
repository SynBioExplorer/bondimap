"""Write a multi-object, multi-colour .3mf.

One <object> per category, each tied to a <base> material whose displaycolor is
the category colour. Bambu Studio / OrcaSlicer import these as separate coloured
objects; assign an AMS filament to each. Pure-stdlib (zipfile + XML strings) so
colours are guaranteed to survive, unlike trimesh's generic 3MF export.
"""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path

import numpy as np

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


def _hex_to_3mf(color: str) -> str:
    c = color.lstrip("#")
    if len(c) == 6:
        c += "FF"
    return "#" + c.upper()


def _mesh_xml(mesh) -> str:
    v = np.asarray(mesh.vertices, dtype=np.float64)
    f = np.asarray(mesh.faces, dtype=np.int64)
    # 3 decimals = 1 µm, far below print resolution; keeps big tiles smaller.
    verts = "".join(f'<vertex x="{x:.3f}" y="{y:.3f}" z="{z:.3f}"/>' for x, y, z in v)
    tris = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
    return f"<mesh><vertices>{verts}</vertices><triangles>{tris}</triangles></mesh>"


def write_3mf(path, named_meshes: dict, colors: dict):
    """named_meshes: {category: trimesh}. colors: {category: '#RRGGBB'}."""
    path = Path(path)
    items = [(name, m) for name, m in named_meshes.items() if m is not None and len(m.faces)]
    if not items:
        print(f"  (empty, skipped {path.name})")
        return

    bases = "".join(
        f'<base name="{name}" displaycolor="{_hex_to_3mf(colors.get(name, "#CCCCCC"))}"/>'
        for name, _ in items
    )
    objects, build = [], []
    for i, (name, mesh) in enumerate(items):
        oid = i + 2  # 1 is the basematerials resource
        objects.append(
            f'<object id="{oid}" name="{name}" type="model" pid="1" pindex="{i}">'
            f'{_mesh_xml(mesh)}</object>'
        )
        build.append(f'<item objectid="{oid}"/>')

    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">'
        f'<resources><basematerials id="1">{bases}</basematerials>'
        f'{"".join(objects)}</resources>'
        f'<build>{"".join(build)}</build></model>'
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", model)

    tris = sum(len(m.faces) for _, m in items)
    print(f"  wrote {path.name}  ({len(items)} objects, {tris:,} triangles)")


def write_project(path, plates: list, preset: str, colors: list):
    """Write one Bambu Studio project with a plate per entry, ready to slice.

    plates: [(title, {part name: (trimesh, filament number)}, (x, y) on the bed, {setting: value},
    [(from z, to z, {setting: value})])], the last one optional. The parts of a plate form one
    object, so they keep their places, and the settings apply to that object, or to those
    heights, alone. preset: a settings export in presets/, holding the printer, the process
    and one filament per entry of `colors`.
    """
    settings = json.loads(Path(__file__).with_name("presets").joinpath(f"{preset}.json").read_text())
    settings["filament_colour"] = colors
    pitch = 1.2 * float(settings["printable_area"][2].split("x")[0])       # how Bambu Studio lays out its plates:
    across = math.ceil(math.sqrt(len(plates)))                             # in a square, a fifth of a bed apart
    meta = '<metadata key="{}" value="{}"/>'.format

    items, objects, layout, heights, last = [], [], [], [], 0
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        with z.open("3D/3dmodel.model", "w", force_zip64=True) as f:
            f.write((
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<model unit="millimeter" xml:lang="en-US" '
                'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
                'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">'
                f'<metadata name="Application">BambuStudio-{settings["version"]}</metadata>'
                '<metadata name="BambuStudio:3mfVersion">1</metadata><resources>').encode())
            for n, (title, parts, (x, y), changes, *ranges) in enumerate(plates):
                ids = range(last + 1, last + 1 + len(parts))
                last = whole = ids[-1] + 1
                for i, (mesh, _) in zip(ids, parts.values()):
                    f.write(f'<object id="{i}" type="model">{_mesh_xml(mesh)}</object>'.encode())
                f.write((f'<object id="{whole}" type="model"><components>'
                         + "".join(f'<component objectid="{i}"/>' for i in ids)
                         + "</components></object>").encode())
                items.append(f'<item objectid="{whole}" transform="1 0 0 0 1 0 0 0 1 '
                             f'{x + n % across * pitch:.3f} {y - n // across * pitch:.3f} 0" printable="1"/>')
                objects.append(
                    f'<object id="{whole}">' + meta("name", title) + meta("extruder", 1)
                    + "".join(meta(k, v) for k, v in changes.items())
                    + "".join(f'<part id="{i}" subtype="normal_part">{meta("name", name)}{meta("extruder", filament)}</part>'
                              for i, (name, (_, filament)) in zip(ids, parts.items())) + "</object>")
                layout.append(f'<plate>{meta("plater_id", n + 1)}{meta("plater_name", title)}<model_instance>'
                              f'{meta("object_id", whole)}{meta("instance_id", 0)}</model_instance></plate>')
                heights += [f'<object id="{n + 1}">' + "".join(
                    f'<range min_z="{a}" max_z="{b}"><option opt_key="extruder">0</option>'
                    + "".join(f'<option opt_key="{k}">{v}</option>' for k, v in values.items()) + "</range>"
                    for a, b, values in ranges[0]) + "</object>"] if ranges else []
            f.write(f'</resources><build>{"".join(items)}</build></model>'.encode())
        z.writestr("Metadata/model_settings.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>'
                   + "".join(objects + layout) + "</config>")
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=1))
        if heights:
            z.writestr("Metadata/layer_config_ranges.xml",
                       f'<?xml version="1.0" encoding="utf-8"?>\n<objects>{"".join(heights)}</objects>')
    total = sum(len(m.faces) for _, parts, *_ in plates for m, _ in parts.values())
    print(f"  wrote {path.name}  ({len(plates)} plates, {total:,} triangles)")
