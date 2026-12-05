"""Overture building for each site: footprint, height and floor count.

    python building_floors.py sites/<name>.csv results/<name>_buildings.csv

Same building pick as tenant_check.py and detect_solar.py: the Overture building that contains the point,
otherwise the largest one within 40 m. num_floors is Overture's floor count (mostly from OpenStreetMap
building:levels); it is blank where no source gives one.
"""
import math, sys
import duckdb, pandas as pd, shapely
from shapely import wkb
from shapely.geometry import Point
from tenant_check import latest_release, file_extents, near, log, NEAR_M


def main(sites_path, out_path):
    sites = pd.read_csv(sites_path, dtype={"site_id": str})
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
    out, d = [], 0.0012
    for i, r in enumerate(sites.itertuples()):
        lat, lon = float(r.lat), float(r.lon)
        kx, ky = 111320 * math.cos(math.radians(lat)), 110540
        loc = lambda g: shapely.transform(g, lambda c: (c - [lon, lat]) * [kx, ky])
        rec = {"site_id": r.site_id, "site_name": r.site_name, "building_rule": "no building within 40 m"}
        cand = near(bext, lon, lat, d)
        if cand:
            bs = []
            q = f"""SELECT id, height, num_floors, num_floors_underground, sources[1].dataset, geometry
                    FROM read_parquet({cand!r}) WHERE bbox.xmin < {lon + d} AND bbox.xmax > {lon - d}
                    AND bbox.ymin < {lat + d} AND bbox.ymax > {lat - d}"""
            for bid, h, nf, nfu, src, g in con.execute(q).fetchall():
                try:
                    lg = loc(wkb.loads(bytes(g)))
                except Exception:
                    continue
                bs.append(dict(id=bid, height_m=h, num_floors=nf, num_floors_underground=nfu, source=src,
                               area=lg.area, dist=lg.distance(Point(0, 0)), inside=lg.contains(Point(0, 0))))
            cont = sorted([b for b in bs if b["inside"]], key=lambda b: -b["area"])
            nr = sorted([b for b in bs if b["dist"] <= NEAR_M], key=lambda b: -b["area"])
            b = cont[0] if cont else nr[0] if nr else None
            if b:
                rec.update(building_rule="contains the point" if cont else f"largest within {NEAR_M} m",
                           building_id=b["id"], footprint_sqft=round(b["area"] * 10.7639), height_m=b["height_m"],
                           num_floors=b["num_floors"], num_floors_underground=b["num_floors_underground"],
                           footprint_source=b["source"])
        out.append(rec)
        if i % 50 == 0:
            log(f"{i + 1}/{len(sites)}")
    df = pd.DataFrame(out)
    df.to_csv(out_path, index=False)
    log(f"saved {out_path}: {len(df)} sites, num_floors present for {df.get('num_floors', pd.Series()).notna().sum()}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
