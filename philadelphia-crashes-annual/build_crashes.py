"""Build Philadelphia crash points (CSV + GeoJSON per year) from PennDOT's county files.

Usage: python build_crashes.py ZIP_DIR OUT_DIR   (missing zips are downloaded to ZIP_DIR)
"""
import csv, io, json, sys, urllib.request, zipfile
from pathlib import Path

URL = "https://gis.penndot.pa.gov/gishub/crashZip/County/Philadelphia/Philadelphia_{}.zip"
YEARS = range(2006, 2026)
# shortcut: bounding box, not the city boundary; use a polygon test if near-border errors matter
LAT, LON = (39.86, 40.14), (-75.29, -74.95)


def table(z, name, year):
    text = z.read(f"{name}_PHILADELPHIA_{year}.csv").decode("utf-8-sig")
    r = csv.DictReader(io.StringIO(text))
    return r.fieldnames, list(r)


def point(row):
    if not row["DEC_LATITUDE"] or not row["DEC_LONGITUDE"]:
        return None
    lat, lon = float(row["DEC_LATITUDE"]), float(row["DEC_LONGITUDE"])
    return [lon, lat] if LAT[0] < lat < LAT[1] and LON[0] < lon < LON[1] else None


def build(year, zips, out):
    path = zips / f"{year}.zip"
    if not path.exists():
        with urllib.request.urlopen(URL.format(year), timeout=120) as r:
            path.write_bytes(r.read())
    with zipfile.ZipFile(path) as z:
        crash_cols, crashes = table(z, "CRASH", year)
        flag_cols, flag_rows = table(z, "FLAGS", year)
    flags = {f["CRN"]: f for f in flag_rows}
    assert len(flags) == len(flag_rows) == len(crashes), f"{year}: crash/flag rows differ"
    assert flags.keys() == {c["CRN"] for c in crashes}, f"{year}: CRNs do not match"
    # INTERSECTION_RELATED is in both tables, so the flag version gets a prefix.
    names = {c: f"FLAG_{c}" if c in crash_cols else c for c in flag_cols if c != "CRN"}
    cols = crash_cols + list(names.values())
    numeric = {*names.values(), *(c for c in crash_cols if c.endswith("_COUNT"))}

    rows = [{**c, **{new: flags[c["CRN"]][old] for old, new in names.items()}} for c in crashes]
    with open(out / f"all_crashes_{year}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)

    features = []
    for row in rows:
        if xy := point(row):
            props = {k: (int(float(v)) if k in numeric else v) if v.strip() else None for k, v in row.items()}
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": xy}, "properties": props})
    with open(out / f"all_crashes_{year}.geojson", "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, separators=(",", ":"))
    print(year, "crashes", len(rows), "mapped", len(features), "unmapped", len(rows) - len(features))
    return cols


if __name__ == "__main__":
    zips, out = map(Path, sys.argv[1:3])
    zips.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    schemas = {tuple(build(y, zips, out)) for y in YEARS}
    assert len(schemas) == 1, "columns differ between years"
