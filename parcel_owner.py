"""Owner of record for each site's parcel, from free county / state parcel services.

    python parcel_owner.py sites/<name>.csv results/<name>_parcel_owners.json

Looks up the parcel under each site's point and keeps every attribute the service returns (owner names, PIN,
address), so the owner fields can be read afterward. Covered: Cook County IL (county GIS + Assessor open data),
Kane County IL, Franklin County OH, and all of Indiana (state parcel layer). Sites elsewhere are skipped.
"""
import json
import sys
import time

import pandas as pd
import requests

S = requests.Session()
S.headers["User-Agent"] = "collective-energy-parcel-check"
COOK_GIS = "https://gis.cookcountyil.gov/hosting/rest/services/Hosted/Parcel/FeatureServer/0"
COOK_NAMES = "https://datacatalog.cookcountyil.gov/resource/3723-97qp.json"
FRANKLIN = "https://gis.franklincountyohio.gov/hosting/rest/services/ParcelFeatures/TaxParcel_EDP/FeatureServer/0"
INDIANA = "https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0"
KANE_ROOT = "https://gistech.countyofkane.org/arcgis/rest/services"


def get(url, **params):
    for attempt in range(3):
        try:
            r = S.get(url, params=params, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            err = e
            time.sleep(2 + 3 * attempt)
    return {"error": str(err)}


def point_query(layer, lon, lat):
    j = get(layer + "/query", geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326,
            spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="false", f="json")
    if "features" in j:
        return [f["attributes"] for f in j["features"]]
    return j


def kane_layers():
    """Find polygon layers with an owner-like field in Kane County's ArcGIS services (stops after 3 minutes)."""
    found, t0 = [], time.time()
    root = get(KANE_ROOT, f="json")
    services = [s["name"] + "/" + s["type"] for s in root.get("services", [])]
    for folder in root.get("folders", []):
        sub = get(f"{KANE_ROOT}/{folder}", f="json")
        services += [s["name"] + "/" + s["type"] for s in sub.get("services", [])]
    for svc in services:
        if time.time() - t0 > 180:
            break
        if "parcel" not in svc.lower() and "pin" not in svc.lower():
            continue
        info = get(f"{KANE_ROOT}/{svc}/layers", f="json")
        for lyr in info.get("layers", []):
            names = [f["name"] for f in lyr.get("fields") or []]
            if lyr.get("geometryType") == "esriGeometryPolygon" and any(
                    k in n.lower() for n in names for k in ("own", "name", "taxpayer", "bill")):
                found.append({"url": f"{KANE_ROOT}/{svc}/{lyr['id']}", "fields": names})
    return found


def main(sites_path, out_path):
    sites = pd.read_csv(sites_path, dtype={"site_id": str})
    st = sites.address.str.extract(r",\s*([A-Z]{2})$")[0]
    kane = None
    out = {}
    for i, r in sites.iterrows():
        lat, lon, addr = float(r.lat), float(r.lon), r.address
        rec = {"site_name": r.site_name, "address": addr}
        if st[i] == "IN":
            rec["source"] = "Indiana state parcels"
            rec["parcels"] = point_query(INDIANA, lon, lat)
        elif st[i] == "OH":
            rec["source"] = "Franklin County Auditor"
            rec["parcels"] = point_query(FRANKLIN, lon, lat)
        elif st[i] == "IL":
            rec["source"] = "Cook County"
            rec["parcels"] = point_query(COOK_GIS, lon, lat)
            if isinstance(rec["parcels"], list) and rec["parcels"]:
                for p in rec["parcels"]:
                    pin = next((str(v) for k, v in p.items() if k.lower() in ("pin10", "pin14", "pin", "name") and v), None)
                    if pin:
                        pin14 = pin.replace("-", "").ljust(14, "0")
                        p["_assessor"] = get(COOK_NAMES, pin=pin14, **{"$order": "year DESC", "$limit": 1})
            else:
                if kane is None:
                    kane = kane_layers()
                    out["_kane_layers"] = kane
                rec["source"] = "Kane County"
                rec["parcels"] = [{"layer": k["url"], "hits": point_query(k["url"], lon, lat)} for k in kane[:4]]
        else:
            continue
        out[r.site_id] = rec
        if len(out) % 20 == 0:
            print(f"{len(out)} sites done", flush=True)
    json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(f"saved {out_path}: {len(out)} sites")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
