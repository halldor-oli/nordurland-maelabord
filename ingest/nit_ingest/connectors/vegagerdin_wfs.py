"""Vegagerðin WFS: dagsumferð síðustu 7 daga á öllum umferðarteljurum.

Glugginn er rúllandi, svo þetta tengi þarf að keyra daglega til að byggja upp sögu.
Gildi sem vantar (null) eru vistuð sem 'unavailable' og aldrei fyllt.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.request

from ..config import Geo, load_north_stations
from ..model import IngestResult, Obs, SeriesKey


def run(ds: dict, geo, source_id: str = "vegagerdin") -> IngestResult:
    req = urllib.request.Request(ds["url"], headers={"User-Agent": "north-iceland-tourism-intelligence/0.1"})
    raw = urllib.request.urlopen(req, timeout=120).read()
    fc = json.loads(raw)
    north = load_north_stations()
    obs, new_geos, seen = [], [], set()

    for f in fc["features"]:
        p = f["properties"]
        sid = int(p["IDSTOD"])
        gid = f"station.{sid}"
        if gid not in seen:
            seen.add(gid)
            x, y = f["geometry"]["coordinates"]
            meta = north.get(sid)
            new_geos.append(Geo(id=gid, level="station", name_is=p["NAFN"],
                                parent=meta["region"] if meta else None, in_north=bool(meta),
                                notes=json.dumps({"isn93": [round(x), round(y)], "key": bool(meta and meta.get("key"))})))
        direction = p.get("STEFNA") or "Samanlagt"
        # Sumar stöðvar skila tveimur færslum í sömu stefnu (OBJECTID n og 100000+n) með ólíkum gildum;
        # báðar eru geymdar aðgreindar þar til Vegagerðin staðfestir hvor gildir.
        key = SeriesKey.make(ds["id"], "vehicles", "vehicles_per_day",
                             {"direction": direction, "feature": int(p["OBJECTID"]) // 100000})
        for i in range(1, 8):
            d = p.get(f"DAGS_DAGUR{i}")
            if not d:
                continue
            day = dt.date.fromisoformat(d[:10])
            v = p.get(f"UMF_DAGUR{i}")
            obs.append(Obs(key, gid, day, "day", float(v) if v is not None else None,
                           "measured" if v is not None else "unavailable"))
    return IngestResult(ds["id"], [(".geojson", raw)], obs, new_geos=new_geos,
                        publisher_updated_at=fc.get("timeStamp"))
