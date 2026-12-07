"""Vegakort fyrir mælaborðið: norðlenskir vegkaflar með ársmeðalumferð (ÁDU) eftir árum.

Rúmfræði: WFS-lag Vegagerðarinnar `gis:test_umferd` (vegkaflar sem línur, ÁDU nýjasta árs).
Saga: ÁDU-töflur Vegagerðarinnar (data/core/vegagerdin.adu_allir_kaflar.csv, búin til af tenginu
vegagerdin_adu). Pörun eftir vegnúmeri og kaflanúmeri. Vegkaflar eru valdir með nálgaðri útlínu
Norðurlands (config/nordurland_utlina.geojson) út frá miðju kaflans.

Úttak: web/data/vegakort.json (sér skrá til að halda dashboard.json litlu).
Rúmfræðin er geymd í data/inbox/vegagerdin/vegakort_nordurland.json og sótt aftur á 30 daga fresti.
"""
from __future__ import annotations

import csv
import json
import time
import urllib.request
from pathlib import Path

from .config import CONFIG, DATA, ROOT

WFS = ("https://gagnaveita.vegagerdin.is/geoserver/wfs?service=WFS&version=2.0.0&request=GetFeature"
       "&typeNames=gis:test_umferd&outputFormat=application/json")
CACHE = DATA / "inbox" / "vegagerdin" / "vegakort_nordurland.json"
ADU_CSV = DATA / "core" / "vegagerdin.adu_allir_kaflar.csv"
MAX_AGE_DAYS = 30


def _norm(k: str) -> str:
    return k.zfill(2) if k.isdigit() else k


def _fetch_geometry() -> dict:
    from pyproj import Transformer
    from shapely.geometry import MultiLineString, shape

    poly = shape(json.loads((CONFIG / "nordurland_utlina.geojson").read_text(encoding="utf-8"))["geometry"])
    tr = Transformer.from_crs(3057, 4326, always_xy=True)
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(WFS, headers={"User-Agent": "Mozilla/5.0"}),
                                            timeout=300).read())
    secs: dict = {}
    for f in raw["features"]:
        p = f["properties"]
        xs, ys = zip(*[(c[0], c[1]) for c in f["geometry"]["coordinates"]])
        lo, la = tr.transform(xs, ys)
        s = secs.setdefault((p["VEGNR"], p["KAFLANR"]), {"name": p.get("VEGHEITI"), "parts": []})
        s["parts"].append(list(zip(lo, la)))
    out = []
    for (v, k), s in secs.items():
        m = MultiLineString(s["parts"])
        if not poly.contains(m.centroid):
            continue
        simp = m.simplify(0.0008, preserve_topology=False)  # ~50–90 m
        geoms = [simp] if simp.geom_type == "LineString" else list(simp.geoms)
        c = m.interpolate(0.5, normalized=True) if hasattr(m, "interpolate") else m.centroid
        out.append({"v": v, "k": k, "n": s["name"],
                    "c": [round(c.x, 4), round(c.y, 4)],
                    "g": [[[round(x, 4), round(y, 4)] for x, y in g.coords] for g in geoms if len(g.coords) > 1]})
    res = {"fetched": time.strftime("%Y-%m-%d"), "source": WFS, "sections": out}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return res


def _geometry() -> dict:
    if CACHE.exists() and time.time() - CACHE.stat().st_mtime < MAX_AGE_DAYS * 86400:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    try:
        return _fetch_geometry()
    except Exception as e:  # noqa: BLE001 – nota eldra afrit ef vefþjónusta liggur niðri
        if CACHE.exists():
            print(f"  ! vegakort: WFS mistókst ({e}); nota afrit frá {time.ctime(CACHE.stat().st_mtime)}")
            return json.loads(CACHE.read_text(encoding="utf-8"))
        raise


def build(out_dir: Path) -> Path | None:
    if not ADU_CSV.exists():
        print("  ! vegakort: ÁDU-tafla fannst ekki – keyrið vegagerdin.adu fyrst")
        return None
    geo = _geometry()
    hist: dict = {}
    meta: dict = {}
    with ADU_CSV.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            key = (r["vegnr"], _norm(r["kaflanr"]))
            if r["adu"] in ("", None):
                continue
            hist.setdefault(key, {})[int(r["ar"])] = round(float(r["adu"]))
            meta[key] = (r["upphaf"], r["endir"], r["lengd_km"], r.get("sdu"), r.get("vdu"))
    years = sorted({y for h in hist.values() for y in h})
    feats = []
    for s in geo["sections"]:
        key = (s["v"], s["k"])
        if key not in hist:
            continue
        u, e, l, sdu, vdu = meta[key]
        feats.append({**s, "u": u, "e": e, "l": float(l or 0),
                      "a": {str(y): hist[key][y] for y in years if y in hist[key] and y >= 2010}})
    res = {"years": [y for y in years if y >= 2010], "geometry_fetched": geo["fetched"],
           "outline": json.loads((CONFIG / "nordurland_utlina.geojson").read_text(encoding="utf-8")),
           "sections": feats}
    path = out_dir / "vegakort.json"
    path.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Skrifaði {path} ({path.stat().st_size // 1024} KB, {len(feats)} vegkaflar)")
    return path
