"""Overture Maps vector layers via DuckDB, returned in model-mm coordinates.

DuckDB reads the cloud GeoParquet over HTTP range requests and the WHERE clause
on the `bbox` struct prunes row groups, so only the area of interest is
transferred. Geometry comes back as WKB, is reprojected WGS84 -> UTM -> model mm,
and cleaned with buffer(0).
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np
import shapely
from shapely import wkb
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import transform as shp_transform

from .config import Config


def _connect(cfg: Config):
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"SET s3_region='{cfg['overture']['s3_region']}';")
    for setting in ("SET http_retries=5;", "SET http_timeout=30000;"):
        try:
            con.execute(setting)
        except Exception:
            pass
    return con


def _path(cfg: Config, theme: str, type_: str) -> str:
    rel = cfg["overture"]["release"]
    return (f"s3://overturemaps-us-west-2/release/{rel}/"
            f"theme={theme}/type={type_}/*")


def _bbox_where(cfg: Config) -> str:
    w, s, e, n = cfg.wgs_bbox
    # Overlap test (not containment) so features crossing the edge are included.
    return (f"bbox.xmin <= {e} AND bbox.xmax >= {w} "
            f"AND bbox.ymin <= {n} AND bbox.ymax >= {s}")


def _to_model(cfg: Config, geom):
    """Reproject a WGS84 shapely geom into model-mm coordinates."""
    def fn(x, y, z=None):
        ux, uy = cfg.to_utm.transform(x, y)
        return cfg.utm_to_model(ux, uy)
    return shp_transform(fn, geom)


def _load_rows(con, sql, cfg, extra_cols, attempts=5):
    # Overture deletes a release about two months after publishing it, so every
    # query result is kept next to the config: rebuilds are quick and keep working
    # after the pinned release is gone.
    local = Path(cfg.path.parent, "cache", hashlib.md5(sql.encode()).hexdigest()[:16] + ".parquet")
    # Remote S3 reads occasionally hit a transient DNS / IO error; retry rather
    # than lose a multi-minute build.
    for i in range(attempts):
        if local.exists():
            break
        try:
            local.parent.mkdir(parents=True, exist_ok=True)
            part = local.with_suffix(".part")
            con.execute(f"COPY ({sql}) TO '{part}' (FORMAT parquet)")
            part.rename(local)
        except Exception as exc:
            if i == attempts - 1:
                raise
            print(f"  Overture query retry {i + 1}/{attempts - 1} after: {str(exc)[:90]}")
            time.sleep(4 * (i + 1))
    rows = con.execute(f"SELECT * FROM '{local}'").fetchall()
    out = []
    for row in rows:
        geom = wkb.loads(bytes(row[0]))
        if geom.is_empty:
            continue
        geom = _to_model(cfg, geom)
        if not geom.is_valid:
            geom = geom.buffer(0)
        if geom.is_empty:
            continue
        out.append((geom, *row[1:1 + len(extra_cols)]))
    return out


def _estimate_height(subtype, area_m2, x_mm, y_mm):
    """Deterministic height estimate (metres) for footprints with no data.

    ~66% of Sydney footprints carry no height, which used to collapse them all
    onto one default -> a uniform slab city. Storey count is inferred from
    subtype and footprint area (suburban Sydney heuristics), with a stable
    per-building jitter keyed off the footprint position so streetscapes vary
    the way real ones do, and identically on every rebuild.
    """
    import zlib

    if subtype == "outbuilding":
        base = 3.0
    elif subtype in ("industrial", "transportation", "agricultural", "military"):
        base = 7.0
    elif subtype in ("commercial", "service", "entertainment", "medical",
                     "education", "civic", "religious"):
        base = 8.0
    else:  # residential / untyped ML footprints: 1-3 storeys by size
        if area_m2 < 90:
            base = 4.0
        elif area_m2 < 220:
            base = 5.8
        elif area_m2 < 450:
            base = 7.5
        else:
            base = 10.0
    key = np.array([x_mm, y_mm]).round(1).tobytes()
    u = (zlib.crc32(key) % 1000) / 999.0
    return base * (0.8 + 0.45 * u)


def fetch_buildings(cfg: Config):
    """-> list of (polygon_model_mm, height_m)."""
    con = _connect(cfg)
    sql = f"""
        SELECT ST_AsWKB(geometry) AS wkb, height, num_floors, subtype
        FROM read_parquet('{_path(cfg, "buildings", "building")}',
                          filename=true, hive_partitioning=1)
        WHERE {_bbox_where(cfg)}
    """
    rows = _load_rows(con, sql, cfg, ["height", "num_floors", "subtype"])
    con.close()
    out, estimated = [], 0
    for geom, height, floors, sub in rows:
        h = height if height else (float(floors) * 3.2 if floors else None)
        for poly in _polys(geom):
            poly = _slim(poly)  # ML footprints are wobbly; drop sub-print detail
            if h is None:
                c = poly.centroid
                area_m2 = poly.area / (cfg.scale ** 2)
                out.append((poly, _estimate_height(sub, area_m2, c.x, c.y)))
                estimated += 1
            else:
                out.append((poly, h))
    print(f"Overture  : {len(out)} building footprint(s) "
          f"({len(out) - estimated} with height data, {estimated} estimated)")
    return out


def fetch_parts(cfg: Config):
    """-> list of (polygon_model_mm, height_m or None): the separately mapped podiums,
    setbacks and tops that some buildings consist of."""
    con = _connect(cfg)
    sql = f"""
        SELECT ST_AsWKB(geometry) AS wkb, height, num_floors
        FROM read_parquet('{_path(cfg, "buildings", "building_part")}',
                          filename=true, hive_partitioning=1)
        WHERE {_bbox_where(cfg)} AND NOT coalesce(is_underground, false)
    """
    rows = _load_rows(con, sql, cfg, ["height", "num_floors"])
    con.close()
    out = [(_slim(p), h or (float(floors) * 3.2 if floors else None))
           for geom, h, floors in rows for p in _polys(geom)]
    print(f"Overture  : {len(out)} building part(s)")
    return out


def fetch_roads(cfg: Config):
    """-> list of (linestring_model_mm, class_str)."""
    con = _connect(cfg)
    sql = f"""
        SELECT ST_AsWKB(geometry) AS wkb, class, subtype
        FROM read_parquet('{_path(cfg, "transportation", "segment")}',
                          filename=true, hive_partitioning=1)
        WHERE {_bbox_where(cfg)} AND subtype = 'road'
    """
    rows = _load_rows(con, sql, cfg, ["class", "subtype"])
    con.close()
    out = [(geom, cls or "unclassified") for geom, cls, _sub in rows
           if geom.geom_type in ("LineString", "MultiLineString")]
    print(f"Overture  : {len(out)} road segment(s)")
    return out


def fetch_water(cfg: Config):
    """-> list of polygon_model_mm."""
    con = _connect(cfg)
    sql = f"""
        SELECT ST_AsWKB(geometry) AS wkb, subtype
        FROM read_parquet('{_path(cfg, "base", "water")}',
                          filename=true, hive_partitioning=1)
        WHERE {_bbox_where(cfg)}
    """
    rows = _load_rows(con, sql, cfg, ["subtype"])
    con.close()
    out = [_slim(p) for geom, _sub in rows for p in _polys(geom)]
    print(f"Overture  : {len(out)} water polygon(s)")
    return out


def _slim(poly, tol_mm=0.04):
    """Drop vertices below print resolution; keep the polygon on any failure."""
    s = poly.simplify(tol_mm, preserve_topology=True)
    return s if (not s.is_empty and s.geom_type == "Polygon" and s.area > 0) else poly


def fetch_green(cfg: Config):
    """Parks / forest / grass etc. from base.land and base.land_use -> polygons."""
    wanted = sorted(set(cfg["overture"]["green_subtypes"]))      # a fixed order, so the cache key is too
    quoted = ", ".join(f"'{s}'" for s in wanted)
    con = _connect(cfg)
    out = []
    for type_ in ("land", "land_use"):
        try:
            sql = f"""
                SELECT ST_AsWKB(geometry) AS wkb, subtype, class
                FROM read_parquet('{_path(cfg, "base", type_)}',
                                  filename=true, hive_partitioning=1)
                WHERE {_bbox_where(cfg)}
                  AND (subtype IN ({quoted}) OR class IN ({quoted}))
            """
            rows = _load_rows(con, sql, cfg, ["subtype", "class"])
            out.extend(_slim(p) for geom, *_ in rows for p in _polys(geom))
        except Exception as exc:
            print(f"Overture  : base/{type_} skipped ({exc})")
    con.close()
    print(f"Overture  : {len(out)} green polygon(s)")
    return out


def _polys(geom):
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0 else []
    if isinstance(geom, MultiPolygon):
        return [g for g in geom.geoms if g.area > 0]
    return []
