"""Owner of record from free county / state parcel services, parcel under the site point.

    python county_owner.py sites/voltus_pjm_county_owner.csv results/voltus_pjm_county_owners.csv

The sites file has a `source` column naming the service below (chosen from the site's own county).
If no parcel lies under the point, the nearest parcel within 40 m is used and flagged.
"""
import csv, math, sys, time
import requests

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (parcel research)"
SRC = {
    "WV": ("https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/0",
           lambda a: a.get("FullOwnerName"), lambda a: a.get("FullPhysicalAddress"), "WV statewide parcels (WV GIS Technical Center)"),
    "STJOSEPH": ("https://gis.southbendin.gov/arcgis/rest/services/LandRecords/Parcels_County/MapServer/0",
                 lambda a: a.get("NAME_1"), lambda a: a.get("PROP_ADDR"), "St. Joseph County / City of South Bend parcels"),
    "KANE": ("https://gistech.countyofkane.org/arcgis/rest/services/KanePINList/MapServer/0",
             lambda a: a.get("TaxName"), lambda a: a.get("SiteAddress"), "Kane County parcels (tax bill name)"),
    "DUPAGE": ("https://gis.dupageco.org/arcgis/rest/services/DuPage_County_IL/ParcelsWithRealEstateCC/FeatureServer/0",
               lambda a: a.get("BILLNAME"), lambda a: a.get("PROPSTNAME"), "DuPage County parcels (tax bill name)"),
    "WINNEBAGO": ("https://rockgis.rockfordil.gov/arcgissvr/rest/services/Parcel_Ownership/MapServer/0",
                  lambda a: " ".join(x for x in [a.get("OwnerLastName"), a.get("OwnerFirstName")] if x and x.strip()),
                  lambda a: " ".join(str(a.get(k) or "") for k in ("LOPHouseNumber", "LOPStreetDirection", "LOPStreetName", "LOPStreetType")).strip(),
                  "City of Rockford parcel ownership (Winnebago County)"),
    "LAKEIL": ("https://maps.lakecountyil.gov/arcgis/rest/services/CCAO/TaxParcelViewerPro/MapServer/6",
               lambda a: a.get("taxpayer_org_name") or a.get("taxpayer_name"), lambda a: a.get("situs_cmptaddr_name_legdat"),
               "Lake County IL tax parcel viewer (taxpayer name, nearest address point)"),
}


def q(url, lon, lat, dist=None):
    p = dict(f="json", geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326, outSR=4326,
             spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="true")
    if dist:
        p.update(distance=dist, units="esriSRUnit_Meter")
    for i in range(3):
        try:
            return S.get(f"{url}/query", params=p, timeout=60).json()
        except Exception as e:
            err = str(e); time.sleep(3)
    return {"error": err}


def centroid(g):
    if not g:
        return None
    if "x" in g:
        return g["x"], g["y"]
    pts = [p for ring in g.get("rings", []) for p in ring]
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None


def main(src, out):
    rows = []
    for s in csv.DictReader(open(src)):
        url, own, addr, label = SRC[s["source"]]
        lat, lon = float(s["lat"]), float(s["lon"])
        how, j = "parcel under the point", q(url, lon, lat)
        feats = j.get("features") or []
        if not feats and "error" not in j:
            how, j = "nearest parcel within 40 m", q(url, lon, lat, 40)
            feats = j.get("features") or []
            def d(f):
                c = centroid(f.get("geometry"))
                return math.hypot((c[0] - lon) * 111320 * math.cos(math.radians(lat)), (c[1] - lat) * 110540) if c else 9e9
            feats.sort(key=d)
        rec = {"site_id": s["site_id"], "site_name": s["site_name"], "address": s["address"], "county": s["county"],
               "source": label, "how": how if feats else "", "owner": "", "parcel_address": "", "error": ""}
        if "error" in j:
            rec["error"] = str(j["error"])[:200]
        elif feats:
            a = feats[0]["attributes"]
            rec["owner"] = (own(a) or "").strip()
            rec["parcel_address"] = (addr(a) or "").strip()
        rows.append(rec)
        print(s["source"], s["site_name"][:40], "|", rec["owner"][:50], "|", rec["how"], rec["error"][:80], flush=True)
        time.sleep(0.3)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"saved {out}: {len(rows)} sites, owner found {sum(1 for r in rows if r['owner'])}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
