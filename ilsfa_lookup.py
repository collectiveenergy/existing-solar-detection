"""Illinois Solar for All (ILSFA) community check for each site.

For each site point, asks the ILSFA map layers (Elevate ArcGIS, 2026-27 update)
whether the point falls inside each layer, and keeps the layer's attributes.

Usage: python ilsfa_lookup.py sites.csv results/out.csv
Also writes results/ilsfa_layers.json with each layer's field list.
"""
import json
import sys
import time

import pandas as pd
import requests

BASE = "https://services5.arcgis.com/m2WQ05LXVkKJrwJ9/arcgis/rest/services"
LAYERS = {
    "all": "IE_2026update_allfields01",
    "adj2025": "IE_2026update_adj2025",
    "adj2026": "IE_2026update_adj2026",
    "iec2025": "IE_2026update_iec2025_01",
    "iec2026": "IE_2026update_iec202601",
    "ejc_all": "ILSFA_EJC_all20260320/FeatureServer/5",
    "ejc_adj2023": "Adjacent_EJCs_2023/FeatureServer/5",
    "ejc_adj2026_sd": "Adjacent_2026_EJC_and_SD_EJC/FeatureServer/5",
    "ejc_2023": "Designated_EJC_2023/FeatureServer/5",
    "ejc_2026": "Designated_EJC_2026/FeatureServer/5",
    "ejc_self": "Self-Designated_EJCs/FeatureServer/5",
}


def lyr(svc):
    return f"{BASE}/{svc}" if "/FeatureServer/" in svc else f"{BASE}/{svc}/FeatureServer/0"
S = requests.Session()


def get(url, params, tries=4):
    for i in range(tries):
        try:
            r = S.get(url, params=params, timeout=60)
            r.raise_for_status()
            j = r.json()
            if "error" in j:
                raise RuntimeError(j["error"])
            return j
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print("retry", url, e)
            time.sleep(2 * (i + 1))


def main(sites_path, out_path):
    sites = pd.read_csv(sites_path)
    meta = {}
    for k, svc in LAYERS.items():
        m = get(lyr(svc), {"f": "json"})
        cnt = get(f"{lyr(svc)}/query",
                  {"where": "1=1", "returnCountOnly": "true", "f": "json"})
        meta[k] = {"name": m.get("name"), "geometryType": m.get("geometryType"),
                   "count": cnt.get("count"), "description": m.get("description"),
                   "fields": [(f["name"], f.get("alias"), f["type"]) for f in m.get("fields", [])]}
        print(k, meta[k]["name"], meta[k]["count"])
    json.dump(meta, open("results/ilsfa_layers.json", "w"), indent=1)

    rows = []
    for _, s in sites.iterrows():
        row = {"site_id": s.site_id, "lat": s.lat, "lon": s.lon}
        for k, svc in LAYERS.items():
            j = get(f"{lyr(svc)}/query", {
                "geometry": f"{s.lon},{s.lat}", "geometryType": "esriGeometryPoint",
                "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                "outFields": "*", "returnGeometry": "false", "f": "json"})
            feats = j.get("features", [])
            row[f"{k}_hit"] = len(feats)
            row[f"{k}_attrs"] = json.dumps([f["attributes"] for f in feats])
        rows.append(row)
        if len(rows) % 25 == 0:
            print(len(rows), "done")
    pd.DataFrame(rows).to_csv(out_path, index=False)
    print("wrote", out_path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
