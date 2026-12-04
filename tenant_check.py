"""Who else is in the building? Overture Maps places inside each site's building outline.

    python tenant_check.py sites/<name>.csv results/<name>_tenants.csv

Sites file columns: site_id, site_name, address, lat, lon. The building is the Overture building that contains the
point, otherwise the largest one within 40 m (the same pick as detect_solar.py). Every Overture place inside that
outline (or within 30 m of the point when there is no outline) is listed and sorted into health-related or other.
Overture places come from business listings (Meta, Microsoft, Foursquare and others): they show who says they are at
an address, not who owns the building.
"""
import math
import re
import sys
import time
import urllib.request

import duckdb
import pandas as pd
import shapely
from shapely import wkb
from shapely.geometry import Point

NEAR_M = 40          # point not inside a building: largest building within this distance
NO_BLDG_M = 30       # no building: places within this distance of the point
EDGE_M = 3           # places just outside the outline still count (listing points are rough)
MIN_CONF = 0.5       # Overture place confidence below this is left out
HEALTH = re.compile(
    r"health|medic|clinic|doctor|physician|hospital|dent|orthodont|pharm|drug|pediatric|family_practice|"
    r"counsel|psych|mental|behavior|therap|rehab|chiropract|optomet|eye|vision|lab|radiol|imaging|urgent|"
    r"women|obstet|gynec|nurs|wic|social_service|community_service|non_profit|nonprofit|outpatient|surgery|surgeon|"
    r"emergency|blood|dialysis|cancer|oncolog|cardio|hospice|home_health", re.I)
CREDENTIAL = re.compile(r"\b(M\.?D|D\.?O|N\.?P|P\.?A(-C)?|DDS|DMD|RN|APRN|FNP|LCSW|LPC|PsyD|PhD|OD|DPM|PT|DPT)\.?$", re.I)
t0 = time.time()


def log(msg):
    print(f"[{time.time() - t0:6.0f}s] {msg}", flush=True)


def latest_release():
    with urllib.request.urlopen("https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
                                "?list-type=2&prefix=release/&delimiter=/", timeout=60) as r:
        return sorted(re.findall(r"<Prefix>release/([^/<]+)/</Prefix>", r.read().decode()))[-1]


def file_extents(con, files):
    meta = con.execute(f"SELECT file_name, path_in_schema, stats_min, stats_max FROM parquet_metadata({files!r})").df()
    meta["col"] = meta.path_in_schema.str.replace(" ", "")
    ext = {}
    for f, g in meta[meta.col.isin(["bbox,xmin", "bbox,xmax", "bbox,ymin", "bbox,ymax"])].groupby("file_name"):
        v = lambda c, s: pd.to_numeric(g.loc[g.col == c, s], errors="coerce")
        ext[f] = (v("bbox,xmin", "stats_min").min(), v("bbox,xmax", "stats_max").max(),
                  v("bbox,ymin", "stats_min").min(), v("bbox,ymax", "stats_max").max())
    return ext


def near(ext, lon, lat, d):
    return [f for f, (x0, x1, y0, y1) in ext.items() if x0 <= lon + d and x1 >= lon - d and y0 <= lat + d and y1 >= lat - d]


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
    pfiles = [f for (f,) in con.execute(f"SELECT file FROM glob('{root}/theme=places/type=place/*')").fetchall()]
    bext, pext = file_extents(con, bfiles), file_extents(con, pfiles)
    cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{pfiles[0]}')").fetchall()}
    cat = ("categories.primary" if "categories" in cols else
           "basic_category" if "basic_category" in cols else "NULL")
    status = "operating_status" if "operating_status" in cols else "NULL"
    log(f"Overture release {rel}: {len(bfiles)} building files, {len(pfiles)} place files; category column {cat}")

    out, d = [], 0.0012
    for i, r in enumerate(sites.itertuples()):
        lat, lon = float(r.lat), float(r.lon)
        kx, ky = 111320 * math.cos(math.radians(lat)), 110540
        loc = lambda g: shapely.transform(g, lambda c: (c - [lon, lat]) * [kx, ky])
        bldg, rule = None, "no building: within 30 m of the point"
        cand = near(bext, lon, lat, d)
        if cand:
            bs = []
            for (g,) in con.execute(f"""SELECT geometry FROM read_parquet({cand!r}) WHERE bbox.xmin < {lon + d}
                    AND bbox.xmax > {lon - d} AND bbox.ymin < {lat + d} AND bbox.ymax > {lat - d}""").fetchall():
                try:
                    lg = loc(wkb.loads(bytes(g)))
                except Exception:
                    continue
                bs.append((lg, lg.area, lg.distance(Point(0, 0)), lg.contains(Point(0, 0))))
            cont = sorted([b for b in bs if b[3]], key=lambda b: -b[1])
            nr = sorted([b for b in bs if b[2] <= NEAR_M], key=lambda b: -b[1])
            if cont:
                bldg, rule = cont[0][0], "building that contains the point"
            elif nr:
                bldg, rule = nr[0][0], f"largest building within {NEAR_M} m"
        area = loc_area = bldg.area if bldg is not None else None
        zone = bldg.buffer(EDGE_M) if bldg is not None else Point(0, 0).buffer(NO_BLDG_M)
        places = []
        cand = near(pext, lon, lat, d)
        if cand:
            q = f"""SELECT names.primary, {cat}, confidence, {status}, geometry FROM read_parquet({cand!r})
                    WHERE bbox.xmin < {lon + d} AND bbox.xmax > {lon - d} AND bbox.ymin < {lat + d} AND bbox.ymax > {lat - d}"""
            for name, c, conf, st, g in con.execute(q).fetchall():
                if conf is not None and conf < MIN_CONF or (st and str(st).lower() != "open"):
                    continue
                try:
                    if not zone.contains(loc(wkb.loads(bytes(g)))):
                        continue
                except Exception:
                    continue
                places.append((str(name or "").strip(), str(c or "")))
        places = sorted(set(places))
        health = [p for p in places if HEALTH.search(p[1]) or HEALTH.search(p[0]) or CREDENTIAL.search(p[0])]
        other = [p for p in places if p not in health]
        if not places:
            signal = "No listings found"
        elif not other:
            signal = "Only health listings"
        elif len(other) <= 2:
            signal = "A few other businesses"
        else:
            signal = "Many other businesses"
        out.append({"site_id": r.site_id, "site_name": r.site_name, "building_rule": rule,
                    "building_sqft": round(loc_area * 10.764) if area else None, "places": len(places),
                    "health_places": len(health), "other_places": len(other), "tenant_signal": signal,
                    "other_names": "; ".join(f"{n} ({c})" if c else n for n, c in other[:40]),
                    "health_names": "; ".join(f"{n} ({c})" if c else n for n, c in health[:40])})
        if i % 25 == 0:
            log(f"{i + 1}/{len(sites)} {r.site_id}: {signal} ({len(places)} places)")
    pd.DataFrame(out).to_csv(out_path, index=False)
    log(f"saved {out_path}: " + str(pd.DataFrame(out).tenant_signal.value_counts().to_dict()))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
