import requests, json
S=requests.Session(); S.headers["User-Agent"]="Mozilla/5.0"
def g(u,**p):
    p.setdefault("f","json")
    try: return S.get(u,params=p,timeout=40).json()
    except Exception as e: return {"_e":str(e)}
for u in ["https://services6.arcgis.com/drkDXByy6E3bYW3a/arcgis/rest/services/roanoke_city_va_parcels/FeatureServer",
          "https://services6.arcgis.com/drkDXByy6E3bYW3a/arcgis/rest/services/newport_news_city_va_parcels/FeatureServer",
          "https://services1.arcgis.com/ioennV6PpG5Xodq0/arcgis/rest/services/Tax_Administration_Real_Estate_Parcels_Data/FeatureServer"]:
    j=g(u); print("ROOT",u,json.dumps({k:j.get(k) for k in ("layers","tables","error","_e")})[:800])
    for l in (j.get("layers") or [])+(j.get("tables") or []):
        lj=g(f"{u}/{l['id']}"); print("  L",l['id'],l.get('name'),lj.get("geometryType"),[f['name'] for f in lj.get('fields') or []][:60])
print("FFX parcel", json.dumps(g("https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/Parcels/FeatureServer/0/query",geometry="-77.229,38.869",geometryType="esriGeometryPoint",inSR=4326,spatialRel="esriSpatialRelIntersects",outFields="*",returnGeometry="false"))[:600])
