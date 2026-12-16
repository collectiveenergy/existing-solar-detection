"""Download public building benchmarking datasets and keep only the columns the floor-area check needs.

    python fetch_bench.py
Writes data/bench/<name>.csv.gz with: name, address, city, zip, year, gfa_sqft, elec_kwh, property_type, lat, lon.
"""
import io, os, re, sys, gzip
import pandas as pd, requests

SETS = {
    "dc": "arcgis:https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Environment_Energy_WebMercator/FeatureServer/45",
    "montgomery_2024": "https://data.montgomerycountymd.gov/resource/g6nn-rgwc.csv?$limit=100000",
    "montgomery_2023": "https://data.montgomerycountymd.gov/resource/ensr-8pr2.csv?$limit=100000",
    "montgomery_2022": "https://data.montgomerycountymd.gov/resource/a2za-msqw.csv?$limit=100000",
    "nyc": "https://data.cityofnewyork.us/resource/5zyy-y8am.csv?$limit=300000",
}
PAT = {
    "name": [r"^property ?name$", r"property.?name", r"building.?name", r"^name$"],
    "address": [r"address.?1", r"reported.?address", r"^address$", r"street.?address", r"address"],
    "city": [r"^city$", r"city"],
    "zip": [r"postal", r"zip"],
    "year": [r"calendar.?year", r"report.?year", r"data.?year", r"reporting.?year", r"year.?ending", r"^year$"],
    "gfa": [r"reported_property_gross", r"property_gfa_self", r"property_gfa", r"property gfa.*self", r"reported.?building.?gross", r"building.?gross.?floor", r"gross.?floor.?area", r"\bgfa\b", r"floor.?area"],
    "elec_kwh": [r"electricity_use_grid_purchase_1$", r"electricity.?use.*grid.*kwh", r"electricity.*\(kwh\)", r"electricity.?use.*kwh", r"elec.*kwh", r"electricity.*kwh"],
    "elec_kbtu": [r"electricity_use_grid_purchase$", r"electricity.?use.*grid.*kbtu", r"electricity.*\(kbtu\)", r"electricity.?use.*kbtu", r"electricity.*kbtu"],
    "property_type": [r"primary.?property.?type.*self", r"largest.?property.?use.?type$", r"primary.?property.?type", r"property.?type"],
    "lat": [r"^latitude$", r"latitude", r"^y$"],
    "lon": [r"^longitude$", r"longitude", r"^x$"],
}


def pick(cols, pats, bad=()):
    for p in pats:
        for c in cols:
            lc = c.lower()
            if re.search(p, lc) and not any(b in lc for b in bad):
                return c
    return None


os.makedirs("data/bench", exist_ok=True)
S = requests.Session(); S.headers["User-Agent"] = "collective-energy-benchmark-check"
for name, url in SETS.items():
    try:
        if url.startswith("arcgis:"):
            base = url[7:]; rows, off = [], 0
            while True:
                for k in range(5):
                    try:
                        j = S.get(base + "/query", params=dict(where="1=1", outFields="*", returnGeometry="false", f="json",
                                  resultOffset=off, resultRecordCount=1000), timeout=300).json(); break
                    except Exception:
                        import time; time.sleep(10 * (k + 1))
                f = j.get("features", [])
                rows += [x["attributes"] for x in f]
                if not f or not j.get("exceededTransferLimit"): break
                off += len(f)
            d = pd.DataFrame(rows)
        else:
            r = S.get(url, timeout=900); r.raise_for_status()
            d = pd.read_csv(io.BytesIO(r.content), low_memory=False)
        print(name, "columns:", list(d.columns))
    except Exception as e:
        print(name, "FAILED", e); continue
    cols = list(d.columns)
    m = {k: pick(cols, v, bad=("weather", "normalized", "intensity", "eui", "per ", "alert", "renewable", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "_jan", "_feb")) for k, v in PAT.items()}
    print(name, len(d), "rows;", {k: v for k, v in m.items()})
    o = pd.DataFrame({k: (d[v] if v else None) for k, v in m.items()})
    for c in ("gfa", "elec_kwh", "elec_kbtu", "lat", "lon"):
        o[c] = pd.to_numeric(o[c].astype(str).str.replace(",", "").str.strip(), errors="coerce")
    o["elec_kwh"] = o["elec_kwh"].fillna(o["elec_kbtu"] / 3.412)
    o = o.drop(columns="elec_kbtu"); o["source"] = name
    o = o[(o.elec_kwh > 0) & (o.gfa > 0)]
    o.to_csv(f"data/bench/{name}.csv.gz", index=False, compression="gzip")
    print(name, "kept", len(o))
