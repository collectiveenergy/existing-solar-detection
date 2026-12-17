"""Battery space check where the clinic's building may span several parcels.

    python battery_space_multi.py sites/voltus_owned_sites.csv results/voltus_owned_space_multi.csv

For each site: find the parcel under the address point (as battery_space.py does), find the site's building
(Overture building containing the point, else the largest within 40 m), then ask the same parcel layer for every
parcel that the building covers. Neighboring parcels the building covers (at least 10% of the building) are
merged into the site's parcel when they have the same owner, or when the layer lists no owner (flagged).
Then the battery space check runs on the merged parcel. Pictures go to results/chips/space_multi/.
Extra output: results/<name>_parcels.csv, one row per parcel that the building touches, with its owner.
"""
import csv, re, sys
import battery_space as bs
from shapely.geometry import Point, box
from shapely.ops import unary_union

bs.CHIPS = "results/chips/space_multi"
MIN_SHARE = 0.10
OWNER_RX = re.compile(r"own|taxpayer|^name$|name1|deeded|grantee", re.I)
NOT_OWNER = re.compile(r"addr|street|city|state|zip|subdiv|file|layer|date|type|code|mail|care|town|twp|township|municip|district", re.I)

_bld, _park = bs.overture()
bs.overture = lambda: (_bld, _park)
info, plist = {}, []


def site_building(lon, lat):
    d = 0.0006
    bl = _bld((lon - d, lat - d, lon + d, lat + d))
    pt = Point(lon, lat)
    inside = [b for b in bl if b.contains(pt)]
    if inside:
        return max(inside, key=lambda g: g.area), "building at the point"
    near = [b for b in bl if b.distance(pt) < 40 / 111000]
    if near:
        return max(near, key=lambda g: g.area), "largest building within 40 m"
    return None, "no building found"


_cook = {}
def cook_owner(attrs):
    """Cook County's parcel layer has no owner: look up the taxpayer name by PIN in the Assessor's open data."""
    pin = next((re.sub(r"\D", "", str(v)) for k, v in attrs.items() if re.search(r"pin", k, re.I) and v), "")
    if len(pin) < 10:
        return ""
    pin = pin.ljust(14, "0")[:14]
    if pin not in _cook:
        j = bs.get("https://datacatalog.cookcountyil.gov/resource/3723-97qp.json", f=None, pin=pin, **{"$order": "year DESC", "$limit": 1})
        r = j[0] if isinstance(j, list) and j else {}
        _cook[pin] = (r.get("owner_address_name") or r.get("mail_address_name") or "").strip()
    return _cook[pin]


def owner_of(attrs, layer=""):
    if "cookcountyil" in layer:
        return cook_owner(attrs)
    vals = [str(v).strip() for k, v in attrs.items() if OWNER_RX.search(k) and not NOT_OWNER.search(k) and v not in (None, "", " ")]
    return " / ".join(dict.fromkeys(vals))[:120]


def normown(o):
    return re.sub(r"[^A-Z0-9]", "", o.upper().replace("INCORPORATED", "INC"))


_find = bs.find_parcel
def find_parcel(s):
    g0, how, layer, tried = _find(s)
    sid = s["site_id"]
    rec = dict(building_how="", building_sqft="", share_in_site_parcel="", parcels_touched=0, parcels_merged=0,
               owners="", merge_note="", site_owner="")
    info[sid] = rec
    if g0 is None:
        return g0, how, layer, tried
    lat, lon = float(s["lat"]), float(s["lon"])
    b, bhow = site_building(lon, lat)
    rec["building_how"] = bhow
    if b is None:
        rec["merge_note"] = "no building to test"
        return g0, how, layer, tried
    k = 111320 * bs.math.cos(bs.math.radians(lat)) * 110540 * bs.SQFT
    rec["building_sqft"] = round(b.area * k)
    rec["share_in_site_parcel"] = round(b.intersection(g0).area / b.area, 2)
    x0, y0, x1, y1 = b.bounds
    j = bs.get(f"{layer}/query", geometry=f"{x0},{y0},{x1},{y1}", geometryType="esriGeometryEnvelope", inSR=4326,
               outSR=4326, spatialRel="esriSpatialRelIntersects", returnGeometry="true", outFields="*")
    feats = j.get("features") or []
    parcels = []
    for f in feats:
        g = bs.esri_to_shapely(f.get("geometry"))
        if g is None:
            continue
        share = g.intersection(b).area / b.area
        if share <= 0.001:
            continue
        own = owner_of(f.get("attributes") or {}, layer)
        is_site = g.intersection(g0).area > 0.9 * min(g.area, g0.area)
        parcels.append((g, share, own, is_site))
    site_owner = next((o for g, s_, o, me in parcels if me and o), "")
    if not site_owner:     # the building may not sit on the address parcel: ask the layer for that parcel's owner
        jj = bs.get(f"{layer}/query", geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326,
                    spatialRel="esriSpatialRelIntersects", returnGeometry="false", outFields="*")
        for f in jj.get("features") or []:
            site_owner = owner_of(f.get("attributes") or {}, layer)
            if site_owner:
                break
    merged, notes = [g0], []
    for g, share, own, me in parcels:
        use = False
        if not me and own and site_owner:
            use = normown(own) == normown(site_owner)
            if not use and share >= MIN_SHARE:
                notes.append(f"{share:.0%} of the building is on a parcel owned by {own}")
        elif not me and share >= MIN_SHARE:
            if True:
                use = True
                notes.append(f"{share:.0%} of the building is on a neighboring parcel; owner not listed in the parcel layer, merged as if the same")
        if use:
            merged.append(g)
        plist.append(dict(site_id=sid, site_parcel="yes" if me else "", share_of_building=round(share, 2),
                          owner=own, parcel_sqft=round(g.area * k), merged="yes" if (me or use) else ""))
    rec["site_owner"] = site_owner
    rec.update(parcels_touched=len(parcels), parcels_merged=len(merged) - 1, owners=" | ".join(dict.fromkeys(o for _, _, o, _ in parcels if o)),
               merge_note="; ".join(notes))
    bs.log(f"  {sid}: building {rec['building_sqft']} sqft, {rec['share_in_site_parcel']:.0%} on site parcel, "
           f"{len(parcels)} parcels touched, {len(merged) - 1} merged | {rec['merge_note'][:200]}")
    g = unary_union(merged).buffer(0.0000005).buffer(-0.0000005) if len(merged) > 1 else g0
    return g, how + (f" + {len(merged) - 1} neighboring parcel(s)" if len(merged) > 1 else ""), layer, tried


bs.find_parcel = find_parcel
if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    bs.main(src, out)
    rows = list(csv.DictReader(open(out)))
    for r in rows:
        r.update(info.get(r["site_id"], {}))
    bs.save(out, rows)
    if plist:
        p = out.replace(".csv", "_parcels.csv")
        with open(p, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(plist[0])); w.writeheader(); w.writerows(plist)
    bs.log(f"saved {out} with parcel-merge columns")
