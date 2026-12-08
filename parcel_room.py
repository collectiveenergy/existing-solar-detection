"""Open ground on each site's parcel for an outdoor battery.

    python parcel_room.py results/<regrid owners>.csv results/<out>.csv

Reads the parcel outlines saved by regrid_owner.py, takes every Overture building that touches the parcel,
and measures the ground left over:
  - open_sqft: parcel minus all buildings (parking and lawns count as open: Overture has no pavement layer)
  - usable_sqft: the largest single open piece once 10 ft (3.05 m) is kept clear of every building and of
    the lot line (IFC 1207.8.3 / NFPA 855 default separation for outdoor battery systems; barriers can
    shorten it, so this is on the cautious side)
  - widest_ft: diameter of the largest circle that fits in that usable piece (a long narrow strip can have
    a big area but no room for a cabinet)
"""
import json, math, sys
import duckdb, pandas as pd, shapely
from shapely import wkb
from shapely.geometry import shape
from tenant_check import latest_release, file_extents, near, log

CLEAR_M = 3.048


def main(src, out):
    rows = pd.read_csv(src, dtype=str).fillna("")
    rel = latest_release()
    con = duckdb.connect()
    for s in ["INSTALL httpfs", "LOAD httpfs", "SET s3_region='us-west-2'", "SET enable_object_cache=true",
              "SET enable_geoparquet_conversion=false"]:
        try:
            con.execute(s)
        except duckdb.Error:
            pass
    root = f"s3://overturemaps-us-west-2/release/{rel}"
    bfiles = [f for (f,) in con.execute(f"SELECT file FROM glob('{root}/theme=buildings/type=building/*')").fetchall()]
    bext = file_extents(con, bfiles)
    log(f"Overture release {rel}: {len(bfiles)} building files")
    res = []
    for i, r in enumerate(rows.itertuples()):
        rec = {"site_id": r.site_id}
        if not r.geometry:
            rec["room_note"] = "no parcel outline"
            res.append(rec); continue
        try:
            parcel = shapely.make_valid(shape(json.loads(r.geometry)))
        except Exception as e:
            rec["room_note"] = f"bad parcel outline: {e}"
            res.append(rec); continue
        x0, y0, x1, y1 = parcel.bounds
        lon, lat = (x0 + x1) / 2, (y0 + y1) / 2
        kx, ky = 111320 * math.cos(math.radians(lat)), 110540
        loc = lambda g: shapely.transform(g, lambda c: (c - [lon, lat]) * [kx, ky])
        p = loc(parcel)
        d = max(x1 - x0, y1 - y0) / 2 + 0.0005
        blds = []
        cand = near(bext, lon, lat, d)
        if cand:
            q = f"""SELECT geometry FROM read_parquet({cand!r}) WHERE bbox.xmin < {x1 + 0.0002} AND bbox.xmax > {x0 - 0.0002}
                    AND bbox.ymin < {y1 + 0.0002} AND bbox.ymax > {y0 - 0.0002}"""
            for (g,) in con.execute(q).fetchall():
                try:
                    b = loc(wkb.loads(bytes(g)))
                except Exception:
                    continue
                if b.intersects(p.buffer(CLEAR_M)):
                    blds.append(shapely.make_valid(b))
        bu = shapely.union_all(blds) if blds else shapely.Polygon()
        open_ = p.difference(bu)
        usable = p.buffer(-CLEAR_M).difference(bu.buffer(CLEAR_M))
        pieces = [g for g in getattr(usable, "geoms", [usable]) if g.area > 0]
        big = max(pieces, key=lambda g: g.area) if pieces else None
        widest = 0.0
        if big is not None:
            try:
                widest = 2 * shapely.maximum_inscribed_circle(big, tolerance=0.2).length
            except Exception:
                widest = 0.0
        rec.update(parcel_sqft_measured=round(p.area * 10.7639), buildings_on_parcel=len(blds),
                   building_sqft=round(bu.intersection(p).area * 10.7639), open_sqft=round(open_.area * 10.7639),
                   usable_sqft=round(big.area * 10.7639) if big is not None else 0,
                   widest_ft=round(widest * 3.28084, 1), room_note="")
        res.append(rec)
        if i % 25 == 0:
            log(f"{i + 1}/{len(rows)}")
    pd.DataFrame(res).to_csv(out, index=False)
    log(f"saved {out}: {len(res)} sites")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
