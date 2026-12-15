"""Match sites to Chicago Energy Benchmarking (reported whole-building electricity use, buildings over 50,000 sq ft).

    python chicago_benchmark.py sites/voltus_chicago_bench.csv results/voltus_chicago_bench.csv
"""
import io, re, sys
import pandas as pd, requests

URL = "https://data.cityofchicago.org/api/views/xq83-jr8c/rows.csv?accessType=DOWNLOAD"
SUF = {'avenue': 'ave', 'street': 'st', 'road': 'rd', 'drive': 'dr', 'boulevard': 'blvd', 'place': 'pl', 'court': 'ct',
       'parkway': 'pkwy', 'north': 'n', 'south': 's', 'east': 'e', 'west': 'w', 'av': 'ave'}


def key(a):
    a = re.sub(r'[^a-z0-9 \-]', ' ', str(a).lower().split(',')[0])
    w = [SUF.get(t, t) for t in a.split() if t not in ('suite', 'ste', 'unit', 'fl', 'floor', 'rm')]
    if not w:
        return None, None, ''
    num = w[0]
    lo = hi = None
    m = re.match(r'^(\d+)(?:-(\d+))?$', num)
    if m:
        lo = int(m.group(1)); hi = int(m.group(2)) if m.group(2) else lo
        if hi < lo:  # 4700-20 style
            hi = int(str(lo)[:len(str(lo)) - len(m.group(2))] + m.group(2))
    street = ' '.join(t for t in w[1:3])
    return lo, hi, street


b = pd.read_csv(io.StringIO(requests.get(URL, timeout=300).text), low_memory=False)
print(len(b), list(b.columns))
b.columns = [c.strip() for c in b.columns]
b = b[pd.to_numeric(b['Electricity Use (kBtu)'], errors='coerce') > 0].copy()
b['k'] = b['Address'].map(key)
s = pd.read_csv(sys.argv[1], dtype=str)
out = []
for r in s.itertuples():
    lo, hi, st = key(r.Site_Address)
    if lo is None:
        continue
    m = b[b.k.map(lambda k: k[2] == st and k[0] is not None and k[0] <= lo <= (k[1] or k[0]) + (0 if k[1] else 0)) & (b.k.map(lambda k: True))]
    if m.empty:  # exact number only
        m = b[b.k.map(lambda k: k[2] == st and k[0] == lo)]
    if m.empty:
        continue
    m = m.sort_values('Data Year')
    last = m.iloc[-1]
    out.append(dict(site_id=r.BPHC_Assigned_Number, site_name=r.Site_Name, site_address=r.Site_Address,
                    bench_address=last['Address'], bench_name=last.get('Property Name'), data_year=last['Data Year'],
                    property_type=last.get('Primary Property Type'), bench_gfa_sqft=last.get('Gross Floor Area - Buildings (sq ft)'),
                    bench_kwh=float(last['Electricity Use (kBtu)']) / 3.412,
                    years=len(m), our_floor_area=r.floor_area_sqft_est, our_footprint=r.building_area_sqft,
                    our_floors=r.est_floors, our_kwh=r.our_kwh))
o = pd.DataFrame(out)
o.to_csv(sys.argv[2], index=False)
print(o.to_string())
