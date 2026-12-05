"""Electric utility for each site, from the EIA/HIFLD Electric Retail Service Territories layer.

    python utility_lookup.py sites/<name>.csv results/<name>_utilities.csv

A point can fall in more than one territory (overlapping co-op and municipal areas); all are listed.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

LAYERS = [
    "https://eedgis.pnnl.gov/arcgis/rest/services/Hosted/Electric_Service_Territories/FeatureServer/0",
    "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/energy/FeatureServer/26",
]
S = requests.Session()
S.headers["User-Agent"] = "collective-energy-utility-check"


def lookup(lon, lat):
    for layer in LAYERS:
        for attempt in range(3):
            try:
                r = S.get(layer + "/query", params=dict(
                    geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326,
                    spatialRel="esriSpatialRelIntersects", outFields="id,name,state",
                    returnGeometry="false", f="json"), timeout=60)
                j = r.json()
                if "features" in j:
                    return [(str(f["attributes"].get("id") or f["attributes"].get("ID")),
                             f["attributes"].get("name") or f["attributes"].get("NAME")) for f in j["features"]], layer
            except Exception:
                time.sleep(2 + 3 * attempt)
    return None, "error"


def main(src, out):
    sites = pd.read_csv(src, dtype={"site_id": str})
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda r: lookup(r[1].lon, r[1].lat), sites.iterrows()))
    sites["utility_ids"] = ["; ".join(i for i, _ in h) if h is not None else "" for h, _ in res]
    sites["utility_names"] = ["; ".join(str(n) for _, n in h) if h is not None else "ERROR" for h, _ in res]
    sites["layer"] = [l for _, l in res]
    sites.to_csv(out, index=False)
    print(f"saved {out}: {len(sites)} sites, {(sites.utility_names == 'ERROR').sum()} errors")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
