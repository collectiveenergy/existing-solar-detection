"""Owner of record, round 2: NC statewide, Ohio statewide (OGRIP), and several Virginia localities.

    python owner_round2.py sites/voltus_pjm_owner_round2.csv results/voltus_pjm_owner_round2.csv

Each site is sent only to the service for its own state/county. The owner field is detected from the
layer's field list. Parcel under the point first, else nearest parcel within 40 m (flagged).
"""
import csv, json, math, re, sys, time
import requests

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (parcel research)"

VA = {
    "Richmond City": "https://services1.arcgis.com/k3vhq11XkBNeeOfM/ArcGIS/rest/services/Parcels/FeatureServer/0",
    "Norfolk City": "https://gisshare.norfolk.gov/pubserver/rest/services/OpenData/Parcels/MapServer/1",
    "Alexandria City": "https://maps.alexandriava.gov/arcgis/rest/services/alxLandWm/MapServer/1",
    "Arlington County": "https://arlgis.arlingtonva.us/arcgis/rest/services/Public_Maps/CPHD/MapServer/0",
    "Loudoun County": "https://logis.loudoun.gov/gis/rest/services/Projects/Stacked_Address_Owner/MapServer/0",
    "Prince William County": "https://gisweb.pwcva.gov/arcgis/rest/services/Maps/APN/MapServer/0",
}
NC = "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/FeatureServer/1"
OH_ITEM = "26ab5fad8d5d4258a7492a14de83bc0e"
OH_FALLBACK = "https://gis.ohiodnr.gov/arcgis/rest/services/OIT_Services/odnr_landbase_v2/MapServer/4"

PREF = ["ownname", "ownername", "own_name", "owner_name", "fullownername", "ownernme1", "owner1", "owner",
        "cama_owner_cur", "taxpayer_name", "billname", "deededowner", "prop_owner", "ownername1"]


def get(url, **p):
    p.setdefault("f", "json")
    for i in range(3):
        try:
            return S.get(url, params=p, timeout=60).json()
        except Exception as e:
            err = str(e); time.sleep(3)
    return {"_error": err}


def layer_info(url):
    j = get(url)
    flds = [f["name"] for f in j.get("fields") or []]
    own = None
    low = {f.lower(): f for f in flds}
    for p in PREF:
        if p in low:
            own = low[p]; break
    if not own:
        c = [f for f in flds if re.search(r"own", f, re.I) and re.search(r"name|nme|1$", f, re.I)]
        own = c[0] if c else None
    addr = next((f for f in flds if re.search(r"^(siteadd|site_addr|situs|prop_?addr|loc_?addr|address|fulladdr|ADDR_FULL|PROPERTYADDRESS)", f, re.I)), None)
    return {"fields": flds, "owner": own, "addr": addr, "error": j.get("error") or j.get("_error")}


def ohio_url():
    j = get(f"https://www.arcgis.com/sharing/rest/content/items/{OH_ITEM}")
    u = j.get("url")
    if u:
        lj = get(u)
        lays = lj.get("layers") or []
        if lays and not re.search(r"/\d+$", u):
            u = f"{u}/{lays[0]['id']}"
    return u


def q(url, lon, lat, dist=None):
    p = dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326, outSR=4326,
             spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="true")
    if dist:
        p.update(distance=dist, units="esriSRUnit_Meter")
    return get(f"{url}/query", **p)


def cen(g):
    if not g: return None
    if "x" in g: return g["x"], g["y"]
    pts = [p for r in g.get("rings", []) for p in r]
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None


def main(src, out):
    sites = list(csv.DictReader(open(src)))
    oh = ohio_url()
    print("Ohio statewide service:", oh, flush=True)
    srcs = {}
    for s in sites:
        if s["state"] == "NC": srcs[s["site_id"]] = NC
        elif s["state"] == "OH": srcs[s["site_id"]] = oh or OH_FALLBACK
        elif s["state"] == "VA" and s["county"] in VA: srcs[s["site_id"]] = VA[s["county"]]
    info = {}
    for u in set(srcs.values()):
        info[u] = layer_info(u)
        print("LAYER", u, "| owner field:", info[u]["owner"], "| addr:", info[u]["addr"], "| err:", info[u]["error"],
              "| fields:", info[u]["fields"][:40], flush=True)
    if oh and not info.get(oh, {}).get("owner"):
        info[OH_FALLBACK] = layer_info(OH_FALLBACK)
        print("LAYER", OH_FALLBACK, "| owner field:", info[OH_FALLBACK]["owner"], "| fields:", info[OH_FALLBACK]["fields"][:40], flush=True)
        if info[OH_FALLBACK]["owner"]:
            for k, v in srcs.items():
                if v == oh: srcs[k] = OH_FALLBACK
    rows = []
    for s in sites:
        u = srcs.get(s["site_id"])
        rec = {k: s[k] for k in ("site_id", "site_name", "address", "state", "county")}
        rec.update(source=u or "", how="", owner="", parcel_address="", error="")
        if u and info[u]["owner"]:
            lat, lon = float(s["lat"]), float(s["lon"])
            j = q(u, lon, lat); how = "parcel under the point"
            f = j.get("features") or []
            if not f and "error" not in j:
                j = q(u, lon, lat, 40); how = "nearest parcel within 40 m"
                f = j.get("features") or []
                def d(x):
                    c = cen(x.get("geometry"))
                    return math.hypot((c[0] - lon) * 111320 * math.cos(math.radians(lat)), (c[1] - lat) * 110540) if c else 9e9
                f.sort(key=d)
            if "error" in j or "_error" in j:
                rec["error"] = str(j.get("error") or j.get("_error"))[:200]
            elif f:
                a = f[0]["attributes"]
                rec.update(how=how, owner=str(a.get(info[u]["owner"]) or "").strip(),
                           parcel_address=str(a.get(info[u]["addr"]) or "").strip() if info[u]["addr"] else "")
        elif u:
            rec["error"] = "no owner field in this layer"
        rows.append(rec)
        print(s["state"], s["county"], s["site_name"][:40], "|", rec["owner"][:50], "|", rec["how"], rec["error"][:80], flush=True)
        time.sleep(0.3)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"saved {out}: {len(rows)} sites, owner found {sum(1 for r in rows if r['owner'])}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
