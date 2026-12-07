"""Quick check of candidate parcel services: one known point per county, 20 s timeout, no retries."""
import json, time, requests
S = requests.Session(); S.headers["User-Agent"] = "collective-energy-parcel-check"
PTS = {"Cook": (-87.634180, 41.884112), "Kane": (-88.278088, 42.045325),
       "Franklin": (-82.945164, 40.115026), "Indiana": (-85.035721, 41.369036)}
CANDS = {
 "Cook": ["https://gis.cookcountyil.gov/hosting/rest/services/Hosted/Parcel/FeatureServer/0",
          "https://gis12.cookcountyil.gov/arcgis/rest/services/cookVwrDynmc/MapServer/44",
          "https://gis.cookcountyil.gov/traditional/rest/services/cookVwrDynmc/MapServer/44"],
 "Kane": ["https://gistech.countyofkane.org/arcgis/rest/services/Parcels/MapServer/0",
          "https://services1.arcgis.com/O0Y1rv9qDlNUDdzC/arcgis/rest/services/Parcels/FeatureServer/0"],
 "Franklin": ["https://gis.franklincountyohio.gov/hosting/rest/services/ParcelFeatures/TaxParcel_EDP/FeatureServer/0",
              "https://gis.franklincountyohio.gov/hosting/rest/services/ParcelFeatures/Parcel_Features/FeatureServer/0"],
 "Indiana": ["https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0"],
}
out = {}
for county, urls in CANDS.items():
    lon, lat = PTS[county]
    for u in urls:
        t = time.time()
        try:
            r = S.get(u + "/query", params=dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326,
                      spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="false", f="json"), timeout=20)
            j = r.json(); res = {"status": r.status_code, "n": len(j.get("features", [])), "error": j.get("error"),
                                 "first": (j.get("features") or [{}])[0].get("attributes")}
        except Exception as e:
            res = {"exception": str(e)[:200]}
        res["seconds"] = round(time.time() - t, 1)
        out[u] = res; print(county, u, json.dumps(res, default=str)[:600], flush=True)
# Cook assessor open data (names by PIN)
try:
    r = S.get("https://datacatalog.cookcountyil.gov/resource/3723-97qp.json", params={"$limit": 1}, timeout=20)
    print("Cook assessor", r.status_code, r.text[:400])
except Exception as e:
    print("Cook assessor", e)
json.dump(out, open("results/parcel_probe.json", "w"), indent=1, default=str)
