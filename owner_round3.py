"""Owner of record, round 3: sites still blank after rounds 1-2.

    python owner_round3.py sites/voltus_pjm_owner_round3.csv results/voltus_pjm_owner_round3.csv

For each site, candidate parcel layers come from (a) a short list of known county/state services and
(b) an ArcGIS Online search for parcel services in that county. Each candidate is checked for an owner
field, then queried at the site point (parcel under the point, else nearest within 40 m, flagged).
The first layer that returns an owner name wins.
"""
import csv, json, math, re, sys, time
import requests

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (parcel research)"
STATE = {"VA": "Virginia", "IN": "Indiana", "KY": "Kentucky", "IL": "Illinois", "TN": "Tennessee", "OH": "Ohio"}

KNOWN = {
    ("VA", "Fairfax County"): ["https://www.fairfaxcounty.gov/euclid/rest/services/GIS/Property/MapServer/1",
                               "https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/Parcels/FeatureServer/0"],
    ("IL", "Will County"): ["https://gis.willcountyillinois.com/server/rest/services/Basemap/Parcels_20/MapServer/0"],
}
STATEWIDE = {
    "TN": ["https://geoviewer.cot.tn.gov/arcgis/rest/services/GeoViewer/NonImpact_Parcels/MapServer"],
    "IL": ["https://maps.isgs.illinois.edu/arcgis/rest/services/IL_Parcels/Illinois_Parcels_Database/MapServer"],
}
PREF = ["ownname", "ownername", "own_name", "owner_name", "fullownername", "ownernme1", "owner1", "owner",
        "owner_1", "ownername1", "owner_nm", "own1", "taxpayer_name", "taxpayer", "billname", "deededowner",
        "deededownr", "prop_owner", "cama_owner_cur", "name1", "ownnam1"]
BAD = re.compile(r"addr|city|state|zip|date|type|pct|ship|code|id$|occ|_st$|str|mail|phone", re.I)

def get(url, **p):
    p.setdefault("f", "json")
    err = ""
    for i in range(3):
        try:
            return S.get(url, params=p, timeout=45).json()
        except Exception as e:
            err = str(e); time.sleep(2)
    return {"_error": err}

def norm(c):
    return re.sub(r"\b(county|city)\b", "", c, flags=re.I).replace(".", "").strip().lower()

_layers = {}
def expand(url, county):
    """Service root -> polygon parcel layers (prefers layers named for the county)."""
    if url in _layers: return _layers[url]
    if re.search(r"/\d+$", url):
        _layers[url] = [url]; return [url]
    j = get(url)
    out = []
    for l in (j.get("layers") or []):
        nm = l.get("name", "")
        if l.get("geometryType") not in (None, "esriGeometryPolygon"): continue
        if l.get("subLayerIds"): continue
        out.append((nm, f"{url}/{l['id']}"))
    _layers[url] = out
    return out

def pick(url, county):
    lays = expand(url, county)
    if lays and isinstance(lays[0], str): return lays
    c = norm(county)
    named = [u for n, u in lays if c and c in n.lower()]
    if named: return named[:2]
    return [u for n, u in lays if re.search(r"parcel|tax|cadast|property|owner", n, re.I)][:3]

_info = {}
def layer_info(url):
    if url in _info: return _info[url]
    j = get(url)
    flds = [f["name"] for f in j.get("fields") or []]
    low = {f.lower(): f for f in flds}
    own = next((low[p] for p in PREF if p in low), None)
    if not own:
        c = [f for f in flds if re.search(r"own|taxpayer", f, re.I) and not BAD.search(f)]
        own = c[0] if c else None
    addr = next((f for f in flds if re.search(r"^(siteadd|site_addr|situs|prop_?addr|loc_?addr|locaddress|address|fulladdr|addr_full|propertyaddress|prop_street|location)", f, re.I)), None)
    _info[url] = {"owner": own, "addr": addr, "err": j.get("error") or j.get("_error"), "geom": j.get("geometryType")}
    return _info[url]

_search = {}
def agol(state, county):
    key = (state, county)
    if key in _search: return _search[key]
    c = norm(county)
    terms = [f'parcels {county} {STATE[state]}', f'parcel owner {county} {STATE[state]}']
    urls = []
    for t in terms:
        j = get("https://www.arcgis.com/sharing/rest/search", q=t + ' AND (type:"Feature Service" OR type:"Map Service")', num=20)
        for it in j.get("results") or []:
            txt = (it.get("title", "") + " " + (it.get("snippet") or "") + " " + " ".join(it.get("tags") or [])).lower()
            if c in txt and re.search(r"parcel|owner|tax|property|cadast", txt) and it.get("url"):
                if it["url"] not in urls: urls.append(it["url"])
    _search[key] = urls[:6]
    print("SEARCH", state, county, "->", _search[key], flush=True)
    return _search[key]

def q(url, lon, lat, dist=None):
    p = dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326, outSR=4326,
             spatialRel="esriSpatialRelIntersects", outFields="*", returnGeometry="true")
    if dist: p.update(distance=dist, units="esriSRUnit_Meter")
    return get(f"{url}/query", **p)

def cen(g):
    if not g: return None
    pts = [p for r in g.get("rings", []) for p in r]
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None

def try_layer(u, lon, lat):
    li = layer_info(u)
    if not li["owner"]: return None
    for dist, how in ((None, "parcel under the point"), (40, "nearest parcel within 40 m")):
        j = q(u, lon, lat, dist)
        f = j.get("features") or []
        if "error" in j or "_error" in j: return None
        if f:
            if dist:
                def d(x):
                    c = cen(x.get("geometry"))
                    return math.hypot((c[0]-lon)*111320*math.cos(math.radians(lat)), (c[1]-lat)*110540) if c else 9e9
                f.sort(key=d)
            a = f[0]["attributes"]
            own = str(a.get(li["owner"]) or "").strip()
            if own:
                return dict(how=how, owner=own, parcel_address=str(a.get(li["addr"]) or "").strip() if li["addr"] else "",
                            source=u, owner_field=li["owner"])
            return None
    return None

def main(src, out):
    sites = list(csv.DictReader(open(src)))
    rows = []
    for s in sites:
        st, co = s["state"], s["county"]
        lat, lon = float(s["lat"]), float(s["lon"])
        cands = []
        for u in KNOWN.get((st, co), []) + STATEWIDE.get(st, []) + agol(st, co):
            for l in pick(u, co):
                if l not in cands: cands.append(l)
        rec = {k: s[k] for k in ("row", "site_id", "site_name", "address", "state", "county")}
        rec.update(how="", owner="", parcel_address="", source="", owner_field="", tried=len(cands))
        for l in cands[:10]:
            r = try_layer(l, lon, lat)
            if r: rec.update(r); break
        rows.append(rec)
        print(st, co, "|", s["site_name"][:35], "|", rec["owner"][:45], "|", rec["how"], "|", rec["source"][:90], "| tried", len(cands), flush=True)
    for u, i in _info.items():
        print("LAYER", u, i, flush=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"saved {out}: {len(rows)} sites, owner found {sum(1 for r in rows if r['owner'])}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
