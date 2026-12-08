"""Owner of record from Regrid parcel API, by site point (fallback: by address).

Usage: python regrid_owner.py sites.csv out.csv
Needs env REGRID_TOKEN. Sites CSV columns: site_id, site_name, address, lat, lon.
Writes one row per site: owner, owner2, parcel address, parcel number, county,
how it matched (point / nearby / address), distance to the site point.
"""
import csv, json, math, os, sys, time
import requests

API = "https://app.regrid.com/api/v2/parcels"
TOKEN = os.environ["REGRID_TOKEN"]
S = requests.Session()


def get(path, **params):
    params["token"] = TOKEN
    params.setdefault("return_geometry", "true")
    for attempt in range(4):
        try:
            r = S.get(f"{API}/{path}", params=params, timeout=40)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1)); continue
            if r.status_code >= 400:
                return {"_error": f"{r.status_code} {r.text[:200]}"}
            return r.json()
        except Exception as e:  # network hiccup
            err = str(e); time.sleep(3)
    return {"_error": err}


def feats(js):
    p = js.get("parcels") or {}
    return p.get("features") or []


def dist_m(lat1, lon1, lat2, lon2):
    k = 111320.0
    return math.hypot((lat2 - lat1) * k, (lon2 - lon1) * k * math.cos(math.radians(lat1)))


def row_from(f, how, lat, lon):
    fl = (f.get("properties") or {}).get("fields") or {}
    d = ""
    try:
        d = round(dist_m(lat, lon, float(fl.get("lat")), float(fl.get("lon"))))
    except Exception:
        pass
    return {
        "owner": fl.get("owner") or "",
        "owner2": fl.get("owner2") or fl.get("unmodified_owner") or "",
        "parcel_address": fl.get("address") or "",
        "parcel_city": fl.get("scity") or "",
        "parcelnumb": fl.get("parcelnumb") or "",
        "county": fl.get("county") or "",
        "usedesc": fl.get("usedesc") or "",
        "how": how,
        "distance_m": d,
        "parcel_sqft": fl.get("ll_gissqft") or "",
        "geometry": json.dumps(f.get("geometry")) if f.get("geometry") else "",
    }


def main(src, out):
    sites = list(csv.DictReader(open(src)))
    cols = ["site_id", "site_name", "address", "owner", "owner2", "parcel_address", "parcel_city",
            "parcelnumb", "county", "usedesc", "how", "distance_m", "parcel_sqft", "geometry", "error"]
    rows, errors = [], 0
    for i, s in enumerate(sites, 1):
        lat, lon = float(s["lat"]), float(s["lon"])
        res, err = None, ""
        js = get("point", lat=lat, lon=lon)
        if "_error" in js:
            err = js["_error"]
        elif feats(js):
            res = row_from(feats(js)[0], "point", lat, lon)
        if res is None and not err:
            js = get("point", lat=lat, lon=lon, radius=50, limit=5)
            f = feats(js)
            if f:
                best = min((row_from(x, "nearby (within 50 m)", lat, lon) for x in f),
                           key=lambda r: r["distance_m"] if r["distance_m"] != "" else 9e9)
                res = best
        if res is None and not err:
            js = get("address", query=s["address"], limit=1)
            if "_error" in js:
                err = js["_error"]
            elif feats(js):
                res = row_from(feats(js)[0], "address", lat, lon)
        if err:
            errors += 1
            if errors >= 5 and not rows:
                sys.exit(f"stopping: first calls all failed: {err}")
        rows.append({**{k: s[k] for k in ("site_id", "site_name", "address")}, **(res or {}), "error": err})
        if i % 25 == 0 or i == len(sites):
            with open(out, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
            print(f"{i}/{len(sites)} done, owners found {sum(1 for r in rows if r.get('owner'))}, errors {errors}", flush=True)
        time.sleep(0.3)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
