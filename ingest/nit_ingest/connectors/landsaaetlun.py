"""Landsáætlun um uppbyggingu innviða til verndar náttúru og menningarsögulegum minjum – verkefni á korti.

Heimild: opin fitjuþjónusta Ferðamálastofu (GeoServer á ogc.gis.is, lag ferdamalastofa:landsaaetlun_geom).
Lagið nær yfir verkefnaáætlun 2024–2026 og sérstakt fjármagn til bráðaaðgerða 2023 og 2024.
Dálkar lagsins (sannreynt við töflur 7–8 í verkefnaáætlun 2024–2026):
  ar2023      → bráðaaðgerðir 2023
  ar2024_2025 → fjárhæð 2024 (dálkurinn „2024“ í verkefnaáætlun)
  ar22_25     → fjárhæð 2025–2026 (dálkurinn „2025-2026“)
  ar2020ser   → sérstakt fjármagn (tómt í núverandi gögnum)
Sveitarfélag fundið með því að varpa punkti á sveitarfélagamörk LMÍ (config/sveitarfelog.geojson).
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.request

from ..config import CONFIG, DATA
from ..model import IngestResult, Obs, SeriesKey

WFS = ("https://ogc.gis.is/geoserver/ferdamalastofa/ows?service=WFS&version=2.0.0&request=GetFeature"
       "&typeNames=ferdamalastofa:landsaaetlun_geom&outputFormat=application/json&srsName=EPSG:4326")
OUT = DATA / "core" / "landsaaetlun_verkefni.json"
# Leiðréttingar á augljóslega röngum hnitum í laginu (staður, rétt hnit, skýring)
COORD_FIX = {"Hveravellir": (-19.5556, 64.8667, "Hnit í laginu (64,515 N, 19,332 V) lenda í Hrunamannahreppi; Hveravellir eru í Húnabyggð")}
COLS = [("ar2023", 2023, "2023"), ("ar2020ser", 2023, "sérstakt"), ("ar2024_2025", 2024, "2024"), ("ar22_25", 2025, "2025–2026")]


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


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
        parts = {lbl: _num(p.get(col)) for col, _, lbl in COLS if _num(p.get(col))}
        kr = sum(parts.values())
        if lon is None or not kr:
            continue
        fix = COORD_FIX.get(p.get("heiti") or "")
        if fix:
            lon, lat = fix[0], fix[1]
        national = (p.get("landshluti") or "") == "Landið allt"
        pt = Point(lon, lat)
        hit = [i for i in tree.query(pt) if polys[i].contains(pt)]
        idx = hit[0] if hit else int(tree.nearest(pt))
        mp = mun[idx]["properties"]
        projects.append({"heiti": p.get("heiti"), "umsjon": p.get("umsjon"), "fjarmognun": p.get("fjarmognun"),
                         "adgerdir": p.get("adgerdir"), "landshluti_la": p.get("landshluti"), "uthlutun": p.get("uthlutun"),
                         "kr": kr, "skipting": parts, "lon": round(lon, 5), "lat": round(lat, 5),
                         "sveitarfelag": None if national else mp["name"], "region": "land" if national else mp["region"],
                         "geo_id": None if national else mp["geo_id"], "north": (not national) and mp["north"], "snapped": not hit,
                         "hnit_leidrett": fix[2] if fix else None})
        if national:
            continue
        for col, y, _ in COLS:
            amt = _num(p.get(col))
            if not amt:
                continue
            for k in ["is", mp["region"]] + (["nordurland"] if mp["north"] else []) + ([mp["geo_id"]] if mp["geo_id"] else []):
                a = agg.setdefault((k, y), [0.0, 0])
                a[0] += amt
                a[1] += 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(projects, ensure_ascii=False), encoding="utf-8")
    obs = [Obs(SeriesKey.make(ds["id"], "allocation_amount", "ISK"), k, dt.date(y, 1, 1), "year", amt, "measured")
           for (k, y), (amt, _) in agg.items()]
    return IngestResult(ds["id"], [(".json", raw)], obs,
                        warnings=[f"{len(projects)} verkefni; ár 2025 = samtala 2025–2026 í verkefnaáætlun"])
