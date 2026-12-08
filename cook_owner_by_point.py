"""Cook County owner of record by location, for sites whose street address did not match the Assessor's.

    python cook_owner_by_point.py results/<name>_parcel_owners.csv sites/<name>.csv results/<name>_cook_by_point.csv

Assessor Parcel Universe (datacatalog.cookcountyil.gov nj4t-kc8j) gives each PIN's latitude/longitude; the PIN
nearest the site point (within ~60 m) is taken, then its owner/mailing name from Parcel Addresses (3723-97qp).
"""
import math, sys, time
import pandas as pd, requests

S = requests.Session(); S.headers["User-Agent"] = "collective-energy-parcel-check"
UNIV = "https://datacatalog.cookcountyil.gov/resource/nj4t-kc8j.json"
NAMES = "https://datacatalog.cookcountyil.gov/resource/3723-97qp.json"


def get(url, params):
    for a in range(3):
        try:
            return S.get(url, params=params, timeout=30).json()
        except Exception as e:
            err = str(e); time.sleep(3)
    return {"error": err}


def main(owners, sites, out):
    o = pd.read_csv(owners, dtype=str).fillna("")
    s = pd.read_csv(sites, dtype=str).set_index("site_id")
    todo = o[o.source.str.contains("no address match")].site_id
    probe = get(UNIV, {"$limit": 1, "$order": "year DESC"})
    print("parcel universe fields:", list(probe[0].keys()) if isinstance(probe, list) and probe else probe, flush=True)
    keys = probe[0].keys() if isinstance(probe, list) and probe else []
    latf = next((k for k in ("lat", "latitude", "centroid_y") if k in keys), "lat")
    lonf = next((k for k in ("lon", "longitude", "centroid_x") if k in keys), "lon")
    year = get(UNIV, {"$select": "max(year)"})
    yr = list(year[0].values())[0] if isinstance(year, list) and year else None
    print("latest year", yr, latf, lonf, flush=True)
    rows = []
    for i, sid in enumerate(todo):
        lat, lon = float(s.at[sid, "lat"]), float(s.at[sid, "lon"])
        d = 0.0006
        where = f"{latf} between {lat - d} and {lat + d} AND {lonf} between {lon - d} and {lon + d}"
        if yr:
            where += f" AND year='{yr}'"
        cand = get(UNIV, {"$where": where, "$limit": 200})
        rec = {"site_id": sid, "site_name": s.at[sid, "site_name"], "address": s.at[sid, "address"], "owner": "", "pin": "",
               "distance_m": ""}
        if isinstance(cand, list) and cand:
            def dist(c):
                try:
                    return math.hypot((float(c[latf]) - lat) * 110540, (float(c[lonf]) - lon) * 111320 * math.cos(math.radians(lat)))
                except Exception:
                    return 1e9
            best = min(cand, key=dist)
            dm = dist(best)
            if dm <= 60:
                pin = best.get("pin")
                nm = get(NAMES, {"pin": pin, "$order": "year DESC", "$limit": 1})
                if isinstance(nm, list) and nm:
                    rec["owner"] = nm[0].get("owner_address_name") or nm[0].get("mail_address_name") or ""
                rec.update(pin=pin, distance_m=round(dm), parcel_address=(nm[0].get("prop_address_full") if isinstance(nm, list) and nm else ""))
        elif not isinstance(cand, list):
            rec["error"] = str(cand)[:200]
        rows.append(rec)
        if i % 10 == 0:
            pd.DataFrame(rows).to_csv(out, index=False); print(f"{i + 1}/{len(todo)}", flush=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"saved {out}: {len(rows)} sites, owner found for {sum(1 for r in rows if r['owner'])}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
