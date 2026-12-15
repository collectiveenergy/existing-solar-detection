"""Address -> point for each site (Census geocoder, then OpenStreetMap Nominatim).

    python geocode_addresses.py sites/<name>.csv sites/<name>_geo.csv
Input columns: site_id, site_name, address. Adds lat, lon, geocoder, matched_address.
"""
import sys, time
import pandas as pd, requests

S = requests.Session()
S.headers["User-Agent"] = "collective-energy-site-research/1.0 (irequena24@users.noreply.github.com)"


def census(a):
    for k in range(3):
        try:
            j = S.get("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
                      params=dict(address=a, benchmark="Public_AR_Current", format="json"), timeout=60).json()
            m = j["result"]["addressMatches"]
            if m:
                c = m[0]["coordinates"]
                return c["y"], c["x"], m[0]["matchedAddress"]
            return None
        except Exception:
            time.sleep(3 + 3 * k)
    return None


def nominatim(a):
    try:
        time.sleep(1.1)
        j = S.get("https://nominatim.openstreetmap.org/search", params=dict(q=a, format="json", limit=1, countrycodes="us,pr"),
                  timeout=60).json()
        if j:
            return float(j[0]["lat"]), float(j[0]["lon"]), j[0]["display_name"]
    except Exception:
        pass
    return None


s = pd.read_csv(sys.argv[1], dtype=str)
out = []
for r in s.itertuples():
    a = str(r.address).replace(", USA", "")
    g, src = census(a), "Census"
    if not g:
        g, src = nominatim(a), "Nominatim"
    out.append((g[0], g[1], src, g[2]) if g else (None, None, "not found", ""))
    print(r.site_id, src if g else "NOT FOUND", a, flush=True)
s["lat"], s["lon"], s["geocoder"], s["matched_address"] = zip(*out)
s.to_csv(sys.argv[2], index=False)
print("found", s.lat.notna().sum(), "of", len(s))
