"""Write a multi-object, multi-colour .3mf.

One <object> per category, each tied to a <base> material whose displaycolor is
the category colour. Bambu Studio / OrcaSlicer import these as separate coloured
objects; assign an AMS filament to each. Pure-stdlib (zipfile + XML strings) so
colours are guaranteed to survive, unlike trimesh's generic 3MF export.
"""

from __future__ import annotations

import json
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


def write_project(path, parts: dict, preset: str, colors: list, at=(0.0, 0.0), **changes):
    """Write a Bambu Studio project that opens ready to slice.

    parts: {name: (trimesh, filament number)}, kept together as one object and
    shifted by `at` on the plate. preset: a settings export in presets/ (printer,
    process and one filament per entry of `colors`, with colours filled in here);
    `changes` are process settings that differ for this one plate.
    """
    settings = json.loads(Path(__file__).with_name("presets").joinpath(f"{preset}.json").read_text())
    settings.update(changes, filament_colour=colors)
    settings["different_settings_to_system"][0] = ";".join(
        sorted({*settings["different_settings_to_system"][0].split(";"), *changes} - {""}))
    whole = len(parts) + 1
    meshes = "".join(f'<object id="{i}" type="model">{_mesh_xml(m)}</object>'
                     for i, (m, _) in enumerate(parts.values(), 1))
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">'
        f'<metadata name="Application">BambuStudio-{settings["version"]}</metadata>'
        '<metadata name="BambuStudio:3mfVersion">1</metadata>'
        f'<resources>{meshes}<object id="{whole}" type="model"><components>'
        + "".join(f'<component objectid="{i}"/>' for i in range(1, whole)) +
        f'</components></object></resources><build><item objectid="{whole}" '
        f'transform="1 0 0 0 1 0 0 0 1 {at[0]} {at[1]} 0" printable="1"/></build></model>'
    )
    meta = '<metadata key="{}" value="{}"/>'.format
    config = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<config><object id="{whole}">'
        + meta("name", Path(path).stem) + meta("extruder", 1)
        + "".join(f'<part id="{i}" subtype="normal_part">{meta("name", name)}{meta("extruder", filament)}</part>'
                  for i, (name, (_, filament)) in enumerate(parts.items(), 1))
        + f'</object><plate>{meta("plater_id", 1)}<model_instance>{meta("object_id", whole)}'
        f'{meta("instance_id", 0)}</model_instance></plate></config>'
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", config)
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=1))
    print(f"  wrote {path.name}  ({len(parts)} parts, {sum(len(m.faces) for m, _ in parts.values()):,} triangles)")
