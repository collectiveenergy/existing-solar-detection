"""Overture places whose name matches a pattern inside a bounding box.

    python overture_places.py "kaiser permanente" -79.9 36.5 -74.9 39.8 sites/kaiser_midatlantic.csv
Writes site_id, site_name, category, address, city, state, zip, lat, lon, place_id.
"""
import sys
import duckdb, pandas as pd
from tenant_check import latest_release, log

pat, x0, y0, x1, y1, out = sys.argv[1].lower(), *map(float, sys.argv[2:6]), sys.argv[6]
rel = latest_release()
con = duckdb.connect()
for s in ["INSTALL httpfs", "LOAD httpfs", "SET s3_region='us-west-2'"]:
    con.execute(s)
q = f"""SELECT id, names.primary AS name, categories.primary AS category,
          addresses[1].freeform AS address, addresses[1].locality AS city, addresses[1].region AS state,
          addresses[1].postcode AS zip, ST_Y(ST_GeomFromWKB(geometry)) AS lat, ST_X(ST_GeomFromWKB(geometry)) AS lon
        FROM read_parquet('s3://overturemaps-us-west-2/release/{rel}/theme=places/type=place/*', hive_partitioning=1)
        WHERE bbox.xmin BETWEEN {x0} AND {x1} AND bbox.ymin BETWEEN {y0} AND {y1}
          AND lower(names.primary) LIKE '%{pat}%'"""
con.execute("INSTALL spatial"); con.execute("LOAD spatial")
d = con.execute(q).df()
log(f"{len(d)} places")
d.insert(0, "site_id", ["KP%03d" % i for i in range(len(d))])
d = d.rename(columns={"name": "site_name", "id": "place_id"})
d.to_csv(out, index=False)
print(d[["site_name", "category", "address", "city", "state"]].to_string())
