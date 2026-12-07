"""Owner of record for each site, from free county parcel data.

    python parcel_owner.py sites/<name>.csv results/<name>_parcel_owners.csv

Cook County IL: Assessor open data (Parcel Addresses, datacatalog.cookcountyil.gov 3723-97qp), matched by street
address and city, latest tax year. Franklin County OH: Auditor parcel layer (Parcel_Features), parcel under the
site point. Other counties are not covered (the Indiana state parcel layer has no owner names; Kane County has no
public parcel service we could reach). Results are saved every 25 sites.
"""
import re, sys, time
import pandas as pd, requests

S = requests.Session(); S.headers["User-Agent"] = "collective-energy-parcel-check"
COOK = "https://datacatalog.cookcountyil.gov/resource/3723-97qp.json"
FRANKLIN = "https://gis.franklincountyohio.gov/hosting/rest/services/ParcelFeatures/Parcel_Features/FeatureServer/0/query"
ABBR = {"AVENUE": "AVE", "STREET": "ST", "ROAD": "RD", "DRIVE": "DR", "BOULEVARD": "BLVD", "PLACE": "PL",
        "COURT": "CT", "LANE": "LN", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


def get(url, params, tries=2):
    for a in range(tries):
        try:
            r = S.get(url, params=params, timeout=20)
            return r.json()
        except Exception as e:
            err = str(e)
            time.sleep(2)
    return {"error": err}


def street(addr):
    s = addr.split(",")[0].upper()
    s = re.sub(r"\b(SUITE|STE|UNIT|#|FLOOR|FL|ROOM|RM)\b.*", "", s)
    s = re.sub(r"[.]", "", s)
    return " ".join(ABBR.get(w, w) for w in s.split())


def cook(addr):
    parts = [p.strip() for p in addr.split(",")]
    city = parts[-2].upper()
    st = street(addr)
    j = get(COOK, {"$where": f"prop_address_full='{st}' AND prop_address_city_name='{city}'",
                   "$order": "year DESC", "$limit": 5})
    if isinstance(j, list) and j:
        y = j[0]["year"]
        rows = [r for r in j if r["year"] == y]
        names = sorted({r.get("owner_address_name") or r.get("mail_address_name") or "" for r in rows} - {""})
        return {"owner": "; ".join(names), "parcel": "; ".join(r["pin"] for r in rows), "tax_year": y,
                "source": "Cook County Assessor (address match)"}
    return {"owner": "", "source": "Cook County Assessor: no address match" if isinstance(j, list) else f"Cook error: {j}"}


def franklin(lon, lat):
    j = get(FRANKLIN, dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326,
                           spatialRel="esriSpatialRelIntersects", outFields="PARCELID,OWNERNME1,OWNERNME2,SITEADDRESS,CLASSDSCRP,OWNEROCCUPIED",
                           returnGeometry="false", f="json"))
    f = j.get("features") if isinstance(j, dict) else None
    if f:
        a = f[0]["attributes"]
        return {"owner": "; ".join(x for x in [a.get("OWNERNME1"), a.get("OWNERNME2")] if x), "parcel": a.get("PARCELID"),
                "land_use": a.get("CLASSDSCRP"), "owner_occupied": a.get("OWNEROCCUPIED"),
                "source": "Franklin County Auditor (parcel under the point)"}
    return None


def main(src, out):
    sites = pd.read_csv(src, dtype={"site_id": str})
    rows = []
    for i, r in enumerate(sites.itertuples()):
        st = r.address.strip()[-2:]
        rec = None
        if st == "IL":
            rec = cook(r.address)
        elif st == "OH":
            rec = franklin(r.lon, r.lat)
        if rec:
            rows.append({"site_id": r.site_id, "site_name": r.site_name, "address": r.address, **rec})
        if i % 25 == 0:
            pd.DataFrame(rows).to_csv(out, index=False)
            print(f"{i + 1}/{len(sites)}", flush=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"saved {out}: {len(rows)} sites")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
