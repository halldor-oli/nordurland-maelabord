"""Úthlutanir Framkvæmdasjóðs ferðamannastaða (Ferðamálastofa), 2012–.

Heimild: opin fitjuþjónusta Ferðamálastofu (GeoServer á ogc.gis.is, lag ferdamalastofa:framkvsj_geom),
sem kortasjá Framkvæmdasjóðsins (geo.alta.is/fms/frla) byggir á. Hver úthlutun er punktur.
Sveitarfélag er fundið með því að varpa punktinum á sveitarfélagamörk Landmælinga Íslands
(config/sveitarfelog.geojson); punktar utan landmarka (t.d. í sjó) fá næsta sveitarfélag.

Athugið (skv. Ferðamálastofu): sumar úthlutanir eiga við stærri svæði og þá var valinn miðpunktur
svæðis eða heimilisfang styrkþega.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.request

from ..config import CONFIG, DATA
from ..model import IngestResult, Obs, SeriesKey

WFS = ("https://ogc.gis.is/geoserver/ferdamalastofa/ows?service=WFS&version=2.0.0&request=GetFeature"
       "&typeNames=ferdamalastofa:framkvsj_geom&outputFormat=application/json&srsName=EPSG:4326")
OUT = DATA / "core" / "framkvaemdasjodur_verkefni.json"


def run(ds: dict, geo, source_id: str = "ferdamalastofa") -> IngestResult:
    from shapely.geometry import Point, shape
    from shapely.strtree import STRtree

    raw = urllib.request.urlopen(urllib.request.Request(WFS, headers={"User-Agent": "Mozilla/5.0"}), timeout=180).read()
    feats = json.loads(raw)["features"]
    mun = json.loads((CONFIG / "sveitarfelog.geojson").read_text(encoding="utf-8"))["features"]
    polys = [shape(m["geometry"]) for m in mun]
    tree = STRtree(polys)
    projects, agg = [], {}
    for f in feats:
        p = f["properties"]
        lon, lat = (f["geometry"]["coordinates"][:2] if f.get("geometry") else (p.get("lng"), p.get("lat")))
        if lon is None or p.get("ar") is None:
            continue
        pt = Point(lon, lat)
        hit = [i for i in tree.query(pt) if polys[i].contains(pt)]
        idx = hit[0] if hit else int(tree.nearest(pt))
        mp = mun[idx]["properties"]
        y, amt = int(p["ar"]), float(p.get("upphaed") or 0)
        projects.append({"nr": p.get("nr"), "ar": y, "styrkthegi": p.get("styrkthegi"), "stadur": p.get("stadsetning"),
                         "verk": p.get("verkheiti"), "lysing": p.get("lysing"), "kr": amt,
                         "lon": round(lon, 5), "lat": round(lat, 5), "sveitarfelag": mp["name"],
                         "region": mp["region"], "geo_id": mp["geo_id"], "north": mp["north"], "snapped": not hit})
        keys = ["is", mp["region"]] + (["nordurland"] if mp["north"] else []) + ([mp["geo_id"]] if mp["geo_id"] else [])
        for k in keys:
            a = agg.setdefault((k, y), [0.0, 0])
            a[0] += amt
            a[1] += 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(projects, ensure_ascii=False), encoding="utf-8")
    obs = []
    region_ids = {"hofudborg", "sudurnes", "vesturland", "vestfirdir", "nv", "ne", "austurland", "sudurland",
                  "nordurland", "is"}
    for (k, y), (amt, n) in agg.items():
        if k not in region_ids and not k.startswith("mun."):
            continue
        obs.append(Obs(SeriesKey.make(ds["id"], "grant_amount", "ISK"), k, dt.date(y, 1, 1), "year", amt, "measured"))
        obs.append(Obs(SeriesKey.make(ds["id"], "grant_count", "count"), k, dt.date(y, 1, 1), "year", float(n), "measured"))
    snapped = sum(1 for p in projects if p["snapped"])
    return IngestResult(ds["id"], [(".json", raw)], obs,
                        warnings=[f"{len(projects)} úthlutanir; {snapped} utan landmarka fengu næsta sveitarfélag"])
