"""Outdoor room for a battery on each site's parcel.

    python battery_space.py sites/<sites>.csv results/<out>.csv

For each site (site_id, site_name, address, lat, lon, state, county):
  1. Parcel outline: the parcel polygon under the site point from a county or statewide ArcGIS parcel layer
     (known layers first, then an ArcGIS Online search for the county). Nearest parcel within 30 m if the
     point falls in a street.
  2. Buildings: every Overture building touching the parcel.
  3. Parking: Overture parking lots (from OpenStreetMap amenity=parking) and service roads, driveways and parking
     aisles (3 m each side).
  4. Unpaved ground: newest USDA NAIP aerial photo (Planetary Computer); a pixel counts as green
     (lawn, landscaping, trees) when NDVI >= GREEN_NDVI.
Then keeps CLEAR_M clear of every building and of the lot line (IFC 1207.8.3 / NFPA 855 default separation for
outdoor battery systems; barriers can shorten it, so this is on the cautious side), drops strips narrower than
MIN_WIDTH_M, and reports the largest single usable piece of ground:
  largest_green_sqft    unpaved, outside mapped parking
  largest_open_sqft     any surface outside mapped parking (green + unmapped paving such as service yards)
  largest_parking_sqft  inside mapped parking (the fallback: the battery takes parking spaces)
A picture per site goes to results/chips/space/<site_id>.png.
"""
import csv, io, json, math, os, re, sys, time, urllib.request
import numpy as np
import requests
import shapely
from shapely.geometry import Point, Polygon, LineString, box, mapping
from shapely.ops import unary_union
from pyproj import Transformer

CLEAR_M = 3.048        # 10 ft from buildings and the lot line
MIN_WIDTH_M = 3.048    # usable ground must be at least 10 ft wide
SERVICE_HALF_M = 3.0   # half-width of a driveway / parking aisle
GREEN_NDVI = 0.15
NEAR_M = 30
SQFT = 10.7639
CHIPS = "results/chips/space"
t0 = time.time()
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (parcel research)"
STATE = {"VA": "Virginia", "IN": "Indiana", "IL": "Illinois", "TN": "Tennessee", "OH": "Ohio", "WV": "West Virginia",
         "NC": "North Carolina", "KY": "Kentucky"}

KNOWN = {
    ("VA", "Fairfax County"): ["https://www.fairfaxcounty.gov/euclid/rest/services/GIS/Property/MapServer/1",
                               "https://services1.arcgis.com/ioennV6PpG5Xodq0/ArcGIS/rest/services/Parcels/FeatureServer/0"],
    ("VA", "Fairfax City"): ["https://services1.arcgis.com/ue5fMdTkPeHLCobS/arcgis/rest/services/Fairfax_City_Parcels/FeatureServer/0"],
    ("VA", "Alexandria City"): ["https://maps.alexandriava.gov/arcgis/rest/services/alxLandWm/MapServer/1"],
    ("VA", "Norfolk City"): ["https://gisshare.norfolk.gov/pubserver/rest/services/OpenData/Parcels/MapServer/1"],
    ("OH", "Franklin County"): ["https://gis.franklincountyohio.gov/hosting/rest/services/ParcelFeatures/Parcel_Features/FeatureServer/0"],
    ("IL", "DuPage County"): ["https://gis.dupageco.org/arcgis/rest/services/DuPage_County_IL/ParcelsWithRealEstateCC/FeatureServer/0"],
    ("IL", "Lake County"): ["https://maps.lakecountyil.gov/arcgis/rest/services/CCAO/TaxParcelViewerPro/MapServer/6"],
    ("IL", "Winnebago County"): ["https://rockgis.rockfordil.gov/arcgissvr/rest/services/Parcel_Ownership/MapServer/0"],
    ("IN", "St. Joseph County"): ["https://gis.southbendin.gov/arcgis/rest/services/LandRecords/Parcels_County/MapServer/0"],
    ("IL", "Will County"): ["https://gis.willcountyillinois.com/server/rest/services/Basemap/Parcels_20/MapServer/0"],
    ("IL", "Cook County"): ["https://gis.cookcountyil.gov/traditional/rest/services/cookVwrDynmc/MapServer/44",
                            "https://gis.cookcountyil.gov/hosting/rest/services/Hosted/Parcel/FeatureServer/0"],
    ("IN", "Allen County"): ["https://gis.acimap.us/arcgis/rest/services/Parcel_Owner/FeatureServer/1"],
    ("VA", "Roanoke City"): ["https://gis03.roanokeva.gov/arcgis/rest/services/Public/Parcels/FeatureServer/0"],
    ("VA", "Danville City"): ["https://gis.danvilleva.gov/arcgis/rest/services/MapInsightsTest/MapServer/5"],
    ("VA", "Prince William County"): ["https://gisweb.pwcva.gov/arcgis/rest/services/Maps/APN/MapServer/0"],
}
STATEWIDE = {
    "VA": ["https://vginmaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/FeatureServer/0",
           "https://gismaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/MapServer/0",
           "https://cmap22.vims.edu/arcgis/rest/services/VirginiaAndBaywide/VirginiaParcelsAndTables/MapServer/0"],
    "IN": ["https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0"],
    "NC": ["https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/FeatureServer/1"],
    "TN": ["https://tnmap.tn.gov/arcgis/rest/services/CADASTRAL/STATEWIDE_PARCELS_WEB_MERCATOR/MapServer/0"],
    "WV": ["https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/0",
           "https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels_WebMerc/MapServer/0"],
    "OH": ["https://gis.ohiodnr.gov/arcgis/rest/services/OIT_Services/odnr_landbase_v2/MapServer/4"],
    "IL": ["https://maps.isgs.illinois.edu/arcgis/rest/services/IL_Parcels/Illinois_Parcels_Database/MapServer"],
}


def log(msg):
    print(f"[{time.time() - t0:6.0f}s] {msg}", flush=True)


def get(url, timeout=45, **p):
    p.setdefault("f", "json")
    err = ""
    for _ in range(3):
        try:
            return S.get(url, params=p, timeout=timeout).json()
        except Exception as e:
            err = str(e); time.sleep(2)
    return {"_error": err}


# ---------------------------------------------------------------- parcel layers
def norm(c):
    return re.sub(r"\b(county|city)\b", "", c, flags=re.I).replace(".", "").strip().lower()


_layers = {}
def polygon_layers(url, county):
    """Service or layer URL -> parcel polygon layer URLs."""
    if url in _layers:
        return _layers[url]
    if re.search(r"/\d+$", url):
        _layers[url] = [url]      # a numbered layer: let the query tell whether it works
        return _layers[url]
    if re.search(r"build|footprint|zoning|flood|address|classif|land_?use", url.rsplit("/", 2)[-2], re.I):
        _layers[url] = []
        return []
    j = get(url)
    lays = [(l.get("name", ""), f"{url}/{l['id']}") for l in (j.get("layers") or [])
            if l.get("geometryType") in (None, "esriGeometryPolygon") and not l.get("subLayerIds")]
    c = norm(county)
    NOT = r"build|footprint|zon|flood|address|struct|classif|land ?use|sale|subdiv|lot ?line|dimension|annotation|label|easement|hydro|soil"
    ok = [(n, u) for n, u in lays if re.search(r"parcel|tax|cadast|propert", n + " " + url, re.I) and not re.search(NOT, n + " " + url.rsplit("/", 2)[-2], re.I)]
    named = [u for n, u in ok if c and c in n.lower()]
    _layers[url] = (named or [u for n, u in ok])[:3]
    return _layers[url]


_search = {}
def agol(state, county):
    key = (state, county)
    if key in _search:
        return _search[key]
    c = norm(county)
    urls = []
    for t in (f"parcels {county} {STATE[state]}", f"tax parcels {county} {STATE[state]}"):
        j = get("https://www.arcgis.com/sharing/rest/search",
                q=t + ' AND (type:"Feature Service" OR type:"Map Service")', num=20)
        for it in j.get("results") or []:
            txt = (it.get("title", "") + " " + (it.get("snippet") or "") + " " + " ".join(it.get("tags") or [])).lower()
            if c in txt and re.search(r"parcel|tax|propert|cadast", txt) and it.get("url") and it["url"] not in urls:
                urls.append(it["url"])
    _search[key] = urls[:6]
    log(f"search {state} {county}: {len(urls)} services")
    return _search[key]


def esri_to_shapely(g):
    """Esri polygon JSON (lon/lat) -> shapely (outer rings clockwise, holes counter-clockwise)."""
    if not g or not g.get("rings"):
        return None
    outer, holes = [], []
    for r in g["rings"]:
        if len(r) < 4:
            continue
        p = Polygon(r)
        if not p.is_valid:
            p = shapely.make_valid(p)
        a = sum((r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]) for i in range(len(r) - 1))
        (outer if a < 0 else holes).append(p)
    if not outer:
        outer, holes = holes, []
    g = unary_union(outer)
    if holes:
        g = g.difference(unary_union(holes))
    return g if not g.is_empty else None


def query_parcel(layer, lon, lat):
    """(parcel geometry lon/lat, how) or (None, error)."""
    for dist, how in ((None, "parcel under the point"), (NEAR_M, f"nearest parcel within {NEAR_M} m")):
        p = dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326, outSR=4326,
                 spatialRel="esriSpatialRelIntersects", returnGeometry="true")
        if dist:
            p.update(distance=dist, units="esriSRUnit_Meter")
        j = get(f"{layer}/query", **p)
        if "error" in j or "_error" in j:
            return None, str(j.get("error") or j.get("_error"))[:120]
        gs = [esri_to_shapely(f.get("geometry")) for f in j.get("features") or []]
        gs = [g for g in gs if g is not None]
        if gs:
            pt = Point(lon, lat)
            gs.sort(key=lambda g: (not g.contains(pt), g.distance(pt), g.area))
            return gs[0], how
    return None, "no parcel at the point"


_good, _bad = {}, {}
def find_parcel(s):
    st, co = s["state"], s["county"]
    lat, lon = float(s["lat"]), float(s["lon"])
    tried, seen = [], set()
    def cands():
        yield from _good.get((st, co), [])
        for u in KNOWN.get((st, co), []) + STATEWIDE.get(st, []):
            yield from polygon_layers(u, co)
        for u in agol(st, co):
            yield from polygon_layers(u, co)
    for l in cands():
        if l in seen or len(seen) >= 12 or _bad.get(l, 0) >= 3:
            continue
        seen.add(l)
        g, how = query_parcel(l, lon, lat)
        tried.append(f"{l} -> {how if g is None else 'ok'}")
        if g is not None and g.area * (111320 * math.cos(math.radians(lat))) * 110540 > 400_000:
            tried[-1] = f"{l} -> parcel over 100 acres, skipped"
            continue
        if g is not None:
            _good.setdefault((st, co), [])
            if l not in _good[(st, co)]:
                _good[(st, co)].insert(0, l)
            return g, how, l, tried
        if how != "no parcel at the point":
            _bad[l] = _bad.get(l, 0) + 1     # broken layer: skip it after 3 failures
    return None, "", "", tried


# ---------------------------------------------------------------- Overture: buildings, parking, service roads
def overture():
    """(buildings(bounds) -> [geom], parking(bounds) -> ([areas], [lines])) from the newest Overture release."""
    import duckdb, pandas as pd
    with urllib.request.urlopen("https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
                                "?list-type=2&prefix=release/&delimiter=/", timeout=60) as r:
        rel = sorted(re.findall(r"<Prefix>release/([^/<]+)/</Prefix>", r.read().decode()))[-1]
    con = duckdb.connect()
    for q in ["INSTALL httpfs", "LOAD httpfs", "SET s3_region='us-west-2'", "SET enable_object_cache=true",
              "SET enable_geoparquet_conversion=false"]:
        try:
            con.execute(q)
        except duckdb.Error:
            pass

    def index(theme, typ):
        files = [f for (f,) in con.execute(
            f"SELECT file FROM glob('s3://overturemaps-us-west-2/release/{rel}/theme={theme}/type={typ}/*')").fetchall()]
        meta = con.execute(f"SELECT file_name, path_in_schema, stats_min, stats_max FROM parquet_metadata({files!r})").df()
        meta["col"] = meta.path_in_schema.str.replace(" ", "")
        ext = {}
        for f, g in meta[meta.col.isin(["bbox,xmin", "bbox,xmax", "bbox,ymin", "bbox,ymax"])].groupby("file_name"):
            v = lambda c, s: pd.to_numeric(g.loc[g.col == c, s], errors="coerce")
            ext[f] = (v("bbox,xmin", "stats_min").min(), v("bbox,xmax", "stats_max").max(),
                      v("bbox,ymin", "stats_min").min(), v("bbox,ymax", "stats_max").max())
        log(f"Overture {rel} {theme}/{typ}: {len(files)} files")
        return ext

    idx = {k: index(*k) for k in [("buildings", "building"), ("base", "infrastructure"), ("transportation", "segment")]}

    def rows(key, bounds, where=""):
        x0, y0, x1, y1 = bounds
        cand = [f for f, (a0, a1, b0, b1) in idx[key].items() if a0 <= x1 and a1 >= x0 and b0 <= y1 and b1 >= y0]
        if not cand:
            return []
        out = []
        for (g,) in con.execute(f"""SELECT geometry FROM read_parquet({cand!r})
                 WHERE bbox.xmin < {x1} AND bbox.xmax > {x0} AND bbox.ymin < {y1} AND bbox.ymax > {y0} {where}""").fetchall():
            try:
                out.append(shapely.from_wkb(bytes(g)))
            except Exception:
                pass
        return out

    def buildings(bounds):
        return rows(("buildings", "building"), bounds)

    def parking(bounds):
        areas = [g for g in rows(("base", "infrastructure"), bounds, "AND class IN ('parking', 'parking_space')")
                 if g.geom_type in ("Polygon", "MultiPolygon")]
        lines = [g for g in rows(("transportation", "segment"), bounds, "AND class = 'service'")
                 if g.geom_type in ("LineString", "MultiLineString")]
        return areas, lines
    return buildings, parking


# ---------------------------------------------------------------- NAIP green ground
_cat = None
def naip_green(geom_ll):
    """(green polygons lon/lat, photo date) or (None, reason)."""
    global _cat
    import planetary_computer, rasterio
    from rasterio import features
    from rasterio.windows import from_bounds
    from pystac_client import Client
    if _cat is None:
        _cat = Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    items = sorted(_cat.search(collections=["naip"], intersects=mapping(geom_ll.envelope)).items(),
                   key=lambda it: it.datetime, reverse=True)
    for it in items[:4]:
        try:
            with rasterio.open(planetary_computer.sign(it.assets["image"].href)) as src:
                to_r = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True).transform
                g = shapely.transform(geom_ll, lambda c: np.column_stack(to_r(c[:, 0], c[:, 1])))
                x0, y0, x1, y1 = g.buffer(20).bounds
                sb = src.bounds
                if x0 < sb.left or x1 > sb.right or y0 < sb.bottom or y1 > sb.top or src.count < 4:
                    continue
                win = from_bounds(x0, y0, x1, y1, src.transform).round_offsets().round_lengths()
                rgbn = src.read([1, 2, 3, 4], window=win)
                r, nir = rgbn[0].astype("float32"), rgbn[3].astype("float32")
                tr = src.window_transform(win)
                wb = rasterio.windows.bounds(win, src.transform)
                photo = (np.moveaxis(rgbn[:3], 0, -1), (wb[0], wb[2], wb[1], wb[3]), src.crs)
                ndvi = (nir - r) / np.maximum(nir + r, 1)
                mask = (ndvi >= GREEN_NDVI).astype("uint8")
                polys = [shapely.geometry.shape(p) for p, v in features.shapes(mask, mask=mask.astype(bool), transform=tr) if v == 1]
                to_ll = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True).transform
                gr = unary_union(polys) if polys else Polygon()
                gr = shapely.transform(gr, lambda c: np.column_stack(to_ll(c[:, 0], c[:, 1])))
                return gr, it.datetime.date().isoformat(), photo
        except Exception as e:
            log(f"  NAIP read failed {it.id}: {e}")
    return None, "no NAIP photo", None


# ---------------------------------------------------------------- geometry
def largest_piece(g):
    """Largest single piece at least MIN_WIDTH_M wide (morphological opening)."""
    if g is None or g.is_empty:
        return Polygon()
    o = g.buffer(-MIN_WIDTH_M / 2, join_style="mitre").buffer(MIN_WIDTH_M / 2, join_style="mitre")
    parts = list(getattr(o, "geoms", [o]))
    parts = [p for p in parts if p.area > 0]
    return max(parts, key=lambda p: p.area) if parts else Polygon()


def draw(path, sid, name, parcel, blds, park, green, usable, park_use, open_use, photo=None, parcel_ll=None, date="", blds_ll=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if photo is not None:
        fig, (axp, ax) = plt.subplots(1, 2, figsize=(10, 5.2), dpi=110)
        rgb, ext, crs = photo
        axp.imshow(rgb, extent=ext)
        to_r = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
        pr = shapely.transform(parcel_ll, lambda c: np.column_stack(to_r(c[:, 0], c[:, 1])))
        for p in getattr(pr, "geoms", [pr]):
            if p.geom_type == "Polygon":
                x, y = p.exterior.xy
                axp.plot(x, y, color="yellow", lw=1.8)
        if blds_ll is not None and not blds_ll.is_empty:
            br = shapely.transform(blds_ll, lambda c: np.column_stack(to_r(c[:, 0], c[:, 1])))
            for p in getattr(br, "geoms", [br]):
                if p.geom_type == "Polygon":
                    x, y = p.exterior.xy
                    axp.plot(x, y, color="#ff3b30", lw=1.1)
        axp.set_aspect("equal"); axp.axis("off")
        axp.set_title(f"USDA NAIP aerial photo ({date}): parcel in yellow, buildings in red", fontsize=7)
    else:
        fig, ax = plt.subplots(figsize=(5, 5), dpi=110)
    def fill(g, **kw):
        for p in getattr(g, "geoms", [g]):
            if p.is_empty or p.geom_type != "Polygon":
                continue
            x, y = p.exterior.xy
            ax.fill(x, y, **kw)
    fill(blds, facecolor="#999999", edgecolor="#555555", lw=0.5)
    fill(park, facecolor="#cfc8e8", edgecolor="none")
    fill(green, facecolor="#cde8c4", edgecolor="none")
    fill(park_use, facecolor="#7a6bc4", edgecolor="none", alpha=0.8)
    fill(usable, facecolor="#2e8b3e", edgecolor="none", alpha=0.85)
    fill(open_use, facecolor="none", edgecolor="#1b5e20", lw=1.2, linestyle="--")
    fill(parcel, facecolor="none", edgecolor="#f2c200", lw=2.2)
    ax.set_aspect("equal"); ax.axis("off")
    ax.set_title(f"{name[:48]}\nparcel yellow, buildings grey, parking lilac, green ground light green;\n"
                 f"largest usable piece: dark green = unpaved, dashed = any surface outside parking, purple = in parking", fontsize=6)
    fig.savefig(path, bbox_inches="tight"); plt.close(fig)


def main(src, out):
    sites = list(csv.DictReader(open(src)))
    os.makedirs(CHIPS, exist_ok=True)
    buildings, parking = overture()
    rows = []
    for i, s in enumerate(sites):
        lat, lon = float(s["lat"]), float(s["lon"])
        rec = {"site_id": s["site_id"], "parcel_how": "", "parcel_source": "", "parcel_sqft": "", "buildings_on_parcel": "",
               "building_sqft": "", "parking_sqft": "", "green_sqft": "", "largest_green_sqft": "",
               "largest_open_sqft": "", "largest_parking_sqft": "", "naip_date": "", "note": ""}
        try:
            tq = time.time()
            parcel, how, layer, tried = find_parcel(s)
            if parcel is None:
                rec["note"] = "no parcel outline found"
                log(f"{i+1}/{len(sites)} {s['site_id']} {s['state']} {s['county']}: no parcel | " + " ; ".join(tried)[:600])
                rows.append(rec); continue
            to_m = Transformer.from_crs("EPSG:4326", f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m", always_xy=True).transform
            M = lambda g: shapely.transform(g, lambda c: np.column_stack(to_m(c[:, 0], c[:, 1])))
            P = M(parcel)
            if P.area > 400_000:     # ~100 acres: a campus or a mismatched layer; too big to reason about
                rec.update(parcel_how=how, parcel_source=layer, parcel_sqft=round(P.area * SQFT), note="parcel over 100 acres: check")
                rows.append(rec); continue
            bb = parcel.buffer(0.0003).bounds
            bl = [b for b in buildings(bb) if b.intersects(parcel)]
            B = unary_union([M(b) for b in bl]) if bl else Polygon()
            ts = time.time()
            areas, lines = parking(bb)
            park_note = ""
            PK = unary_union([M(a) for a in (areas or [])] + [M(l).buffer(SERVICE_HALF_M) for l in (lines or [])]) if (areas or lines) else Polygon()
            PK = PK.intersection(P).difference(B)
            tp = time.time()
            gr, gdate, photo = naip_green(unary_union([parcel] + bl) if bl else parcel)   # photo covers whole buildings too
            tn = time.time()
            G = M(gr).intersection(P).difference(B).difference(PK) if gr is not None else None
            base = P.buffer(-CLEAR_M).difference(B.buffer(CLEAR_M)) if not B.is_empty else P.buffer(-CLEAR_M)
            open_np = base.difference(PK)
            u_open = largest_piece(open_np)
            u_green = largest_piece(open_np.intersection(G)) if G is not None else None
            u_park = largest_piece(base.intersection(PK))
            rec.update(parcel_how=how, parcel_source=layer, parcel_sqft=round(P.area * SQFT), buildings_on_parcel=len(bl),
                       building_sqft=round(B.intersection(P).area * SQFT), parking_sqft=round(PK.area * SQFT),
                       green_sqft=round(G.area * SQFT) if G is not None else "",
                       largest_green_sqft=round(u_green.area * SQFT) if u_green is not None else "",
                       largest_open_sqft=round(u_open.area * SQFT), largest_parking_sqft=round(u_park.area * SQFT),
                       naip_date=gdate if gr is not None else "",
                       note=(park_note + ("" if gr is not None else f"{gdate}; ")
                             + ("large parcel (over 10 acres): likely a campus or shopping center; " if P.area > 40_469 else "")).strip("; "))
            try:
                to_ll = Transformer.from_crs(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m", "EPSG:4326", always_xy=True)
                draw(f"{CHIPS}/{s['site_id']}.png", s["site_id"], s["site_name"], P, B, PK,
                     G if G is not None else Polygon(), u_green if u_green is not None else Polygon(), u_park, u_open,
                     photo=photo, parcel_ll=parcel, date=gdate if gr is not None else "",
                     blds_ll=unary_union(bl) if bl else None)
            except Exception as e:
                log(f"  picture failed: {e}")
            if len(tried) > 1:
                log("  tried: " + " ; ".join(tried)[:700])
            log(f"{i+1}/{len(sites)} {s['site_id']} {s['county']}: parcel {rec['parcel_sqft']} sqft ({how}), "
                f"bldg {rec['building_sqft']}, park {rec['parking_sqft']}, green {rec['green_sqft']} | usable green "
                f"{rec['largest_green_sqft']} open {rec['largest_open_sqft']} parking {rec['largest_parking_sqft']} "
                f"[parcel {ts - tq:.0f}s, overture {tp - ts:.0f}s, naip {tn - tp:.0f}s]")
        except Exception as e:
            import traceback
            rec["note"] = f"error: {e!r}"[:150]
            log(f"{i+1}/{len(sites)} {s['site_id']}: ERROR {e!r}\n{traceback.format_exc()[-600:]}")
        rows.append(rec)
        if (i + 1) % 25 == 0:
            save(out, rows)
    save(out, rows)
    for k, v in _good.items():
        log(f"LAYER {k}: {v}")
    n = sum(1 for r in rows if r["parcel_sqft"] != "")
    log(f"saved {out}: {len(rows)} sites, parcel found {n}")


def save(out, rows):
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
