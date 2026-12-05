"""Census incorporated place (city/town/village limits) for each site point.

    python place_lookup.py sites/<name>.csv results/<name>_places.csv
"""
import sys, time
import pandas as pd, requests

URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"


def place(lon, lat):
    for a in range(3):
        try:
            j = requests.get(URL, params=dict(x=lon, y=lat, benchmark="Public_AR_Current", vintage="Current_Current",
                                              layers="Incorporated Places,Census Designated Places", format="json"), timeout=60).json()
            g = j["result"]["geographies"]
            inc = [p["NAME"] for p in g.get("Incorporated Places", [])]
            cdp = [p["NAME"] for p in g.get("Census Designated Places", [])]
            return "; ".join(inc), "; ".join(cdp)
        except Exception:
            time.sleep(3 + 3 * a)
    return "ERROR", ""


s = pd.read_csv(sys.argv[1], dtype=str)
r = [place(row.lon, row.lat) for row in s.itertuples()]
s["incorporated_place"] = [a for a, _ in r]
s["cdp"] = [b for _, b in r]
s.to_csv(sys.argv[2], index=False)
print(s[["site_name", "incorporated_place", "cdp"]].to_string())
