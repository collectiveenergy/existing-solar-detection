"""List layers and owner-like fields of candidate county parcel services, and test a point query.

    python county_probe.py
"""
import json, re, requests

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (parcel research)"
SERVICES = {
    "Allen IN (IGS)": ("https://portal.igs.indiana.edu/arcgis/rest/services/Allen_County_Data/FeatureServer", (-85.1394, 41.0793)),
    "Indiana statewide 2025": ("https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_2025/FeatureServer", (-85.1394, 41.0793)),
    "St Joseph IN": ("https://gis.southbendin.gov/arcgis/rest/services/LandRecords/Parcels/FeatureServer", (-86.2504, 41.6659)),
    "St Joseph IN county": ("https://gis.southbendin.gov/arcgis/rest/services/LandRecords/Parcels_County/MapServer", (-86.2504, 41.6659)),
    "Kane IL": ("https://gistech.countyofkane.org/arcgis/rest/services/KanePINList/MapServer", (-88.3298, 41.7659)),
    "DuPage IL": ("https://gis.dupageco.org/arcgis/rest/services/DuPage_County_IL/ParcelsWithRealEstateCC/FeatureServer", (-88.0194, 41.9001)),
    "Lake IL": ("https://maps.lakecountyil.gov/arcgis/rest/services/CCAO/TaxParcelViewerPro/MapServer", (-87.8448, 42.3636)),
    "Winnebago IL (Rockford)": ("https://rockgis.rockfordil.gov/arcgissvr/rest/services/Parcel_Ownership/MapServer", (-89.0742, 42.2656)),
    "WV statewide (WVU)": ("https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer", (-81.6368, 38.3592)),
    "WV statewide (WVDOT)": ("https://gis.transportation.wv.gov/arcgis/rest/services/Economic/MapServer", (-81.6368, 38.3592)),
    "Fairfax VA parcels": ("https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/Parcels/FeatureServer", (-77.2337, 38.8637)),
    "Fairfax VA A6": ("https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/OpenData_A6/FeatureServer", None),
    "Fairfax VA A5": ("https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/OpenData_A5/FeatureServer", None),
}
OWN = re.compile(r"OWN|BILL|DEED|TAXPAYER|NAME", re.I)


def get(url, **p):
    p.setdefault("f", "json")
    try:
        r = S.get(url, params=p, timeout=40)
        return r.json()
    except Exception as e:
        return {"_error": str(e)[:200]}


for name, (url, pt) in SERVICES.items():
    print(f"\n=== {name}: {url}")
    j = get(f"{url}/layers")
    if "_error" in j or "error" in j:
        print("  layers error:", j.get("_error") or j.get("error"))
        continue
    for lay in (j.get("layers") or []) + (j.get("tables") or []):
        flds = [f["name"] for f in lay.get("fields") or []]
        own = [f for f in flds if OWN.search(f)]
        print(f"  [{lay['id']}] {lay.get('name')} ({lay.get('type')}) owner-like: {own[:12]}")
        if pt and lay.get("type") == "Feature Layer" and lay.get("geometryType") == "esriGeometryPolygon":
            q = get(f"{url}/{lay['id']}/query", geometry=f"{pt[0]},{pt[1]}", geometryType="esriGeometryPoint",
                    inSR=4326, spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="false")
            feats = q.get("features") or []
            if feats:
                a = feats[0]["attributes"]
                print("     test hit:", json.dumps({k: v for k, v in a.items() if OWN.search(k) or re.search(r"ADD|SITE|PIN|PARC", k, re.I)})[:600])
            else:
                print("     test: no hit", (q.get("error") or q.get("_error") or "")[:200] if isinstance(q.get("error") or q.get("_error"), str) else q.get("error"))
